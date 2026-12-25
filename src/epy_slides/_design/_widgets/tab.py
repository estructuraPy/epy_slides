"""A single editor/preview tab used by the epy_slides window.

The left pane is a plain-text Markdown editor; the right pane is a live
reveal.js preview rendered from the same source by
:func:`epy_slides._core._renderer.render_revealjs`. Slide and content
blocks are inserted through small dialogs that drop Markdown snippets at
the caret.
"""

from __future__ import annotations

import shutil
import tempfile
import weakref
from collections.abc import Callable
from pathlib import Path

from epy_export.epy_suite_connect import (
    DiagramInsertDialog,
    EditorTabMixin,
    PreviewView,
    bibtex,
    diagram_owner,
    dom_fit_script,
    dom_overflow_script,
    error_page,
    next_label_suffix,
    parse_front_matter,
    require_dom_fits,
    set_metadata_field,
    snippet_template,
    write_text_atomic,
)
from PySide6.QtCore import (
    QMarginsF,
    QSizeF,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QFont,
    QFontDatabase,
    QKeySequence,
    QPageLayout,
    QPageSize,
    QShortcut,
)
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QInputDialog,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from epy_slides._core import _i18n as i18n
from epy_slides._core._diagram_blocks import (
    document_language,
    drawing_identity,
)
from epy_slides._core._export_pdf import (
    PAGE_BOX,
    require_printed_slides_fit,
    slide_min_font_pt,
    stamp_pdf,
)
from epy_slides._core._renderer import render_revealjs
from epy_slides._design._widgets.checklist_dialog import ChecklistDialog
from epy_slides._design._widgets.equation_dialog import EquationDialog
from epy_slides._design._widgets.figure_dialog import FigureDialog
from epy_slides._design._widgets.slide_dialogs import (
    BulletListDialog,
    NewSlideDialog,
    QuoteDialog,
    SpeakerNotesDialog,
    TwoColumnDialog,
)
from epy_slides._design._widgets.table_dialog import TableDialog

RENDER_DEBOUNCE_MS = 250
POS_POLL_MS = 400
UNTITLED = "untitled.md"

# Export readiness poll (reveal print layout + MathJax typeset) before
# giving up, plus a short settle so the freshly built print pages paint.
_EXPORT_TIMEOUT_MS = 60_000
_EXPORT_POLL_MS = 100
_EXPORT_SETTLE_MS = 300

# Reads the slide reveal is showing so the next preview render can return to
# it (see ``_RESTORE_FN`` in template.py). Returns "" before reveal exists.
_CAPTURE_POS_JS = (
    "(function () {"
    "  try {"
    "    var d = window._epyDeck;"
    "    if (d && d.getIndices) {"
    "      var i = d.getIndices();"
    "      return 'epypos=v:' + (i.h || 0) + '.' + (i.v || 0);"
    "    }"
    "  } catch (e) {}"
    "  return '';"
    "})()"
)


class MarkdownTab(EditorTabMixin, QWidget):
    """Editor + live reveal.js preview for one slide-deck buffer.

    Signals:
        pathChanged: Emitted when the on-disk path is set or changed.
        dirtyChanged: Emitted with the new dirty flag when it flips.
    """

    _preview_prefix = "epy_slides_preview_"

    pathChanged = Signal()  # noqa: N815 (Qt signal naming convention)
    dirtyChanged = Signal(bool)  # noqa: N815 (Qt signal naming)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the editor, the web preview and the debounce timer."""
        super().__init__(parent)

        self._path: Path | None = None
        self._dirty = False
        self._suppress_change = False
        self._theme_css: str = ""
        self.export_error: str = ""
        """Why the last export was refused; empty when it was not."""
        self._preview_tmp_dir: Path | None = None
        self._preview_tmp_finalizer: weakref.finalize | None = None

        self.editor = QPlainTextEdit(self)
        self._setup_editor()

        self.view = PreviewView(self)
        # Render loads must not pollute the session history: Back should
        # mean "return from a link jump", never "step through old debounce
        # renders". Loads issued by _render_into_view carry the flag;
        # navigation loads keep their history.
        self._expect_render_load = False
        self.view.loadFinished.connect(self._on_preview_load_finished)
        back = QShortcut(QKeySequence("Alt+Left"), self.view)
        back.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        back.activated.connect(self.view.back)
        forward = QShortcut(QKeySequence("Alt+Right"), self.view)
        forward.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        forward.activated.connect(self.view.forward)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self.editor)
        splitter.addWidget(self.view)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([480, 640])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(RENDER_DEBOUNCE_MS)
        self._render_timer.timeout.connect(self._render_scheduled)

        # The current slide is polled into ``_last_pos`` on a timer so a
        # re-render can return to it WITHOUT making the reload depend on an
        # async callback (a dropped callback used to leave the preview, and
        # theme switches, never updating).
        self._last_pos = ""
        # A monotonic query param makes every preview URL unique. Loading the
        # same file path with only a changed ``#fragment`` is an in-page
        # navigation that does NOT reload — which silently swallowed theme
        # switches; the changing ``?r=`` forces a full reload every time.
        self._render_seq = 0
        self._pos_timer = QTimer(self)
        self._pos_timer.setInterval(POS_POLL_MS)
        self._pos_timer.timeout.connect(self._poll_position)
        self._pos_timer.start()

        self.editor.textChanged.connect(self._on_text_changed)

    def _setup_editor(self) -> None:
        """Configure the editor with a monospace font and 4-space tabs."""
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        if font.pointSize() < 1:
            font = QFont("Consolas")
        font.setPointSize(11)
        self.editor.setFont(font)
        metrics = self.editor.fontMetrics()
        self.editor.setTabStopDistance(4 * metrics.horizontalAdvance(" "))
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.editor.setPlaceholderText(
            i18n.tr(
                "Write slides in Markdown. Separate slides with '## '. "
                "Preview updates on the right."
            )
        )

    # ------------------------------------------------------------- API

    @property
    def path(self) -> Path | None:
        """Return the on-disk path, or ``None`` for unsaved buffers."""
        return self._path

    @property
    def dirty(self) -> bool:
        """Return ``True`` if the buffer has unsaved changes."""
        return self._dirty

    def title(self) -> str:
        """Return the tab title, suffixed with ``*`` when dirty."""
        base = self._path.name if self._path is not None else UNTITLED
        return f"{base} *" if self._dirty else base

    def text(self) -> str:
        """Return the current editor text."""
        return self.editor.toPlainText()

    def load_file(self, path: Path) -> None:
        """Load a Markdown file from disk into this tab."""
        text = path.read_text(encoding="utf-8")
        self.set_initial_text(text, path)

    def save(self) -> bool:
        """Save the buffer to its current path (False if no path yet)."""
        if self._path is None:
            return False
        # Atomic: a save that dies mid-write must not truncate the only
        # copy, and the autosave timer makes that write far more frequent.
        write_text_atomic(self._path, self.editor.toPlainText())
        self._set_dirty(False)
        return True

    def reload(self) -> None:
        """Reload the buffer from disk, discarding in-memory changes."""
        if self._path is None:
            return
        self.load_file(self._path)

    def set_theme_css(self, css: str) -> None:
        """Update the preview's reveal theme CSS and re-render."""
        self._theme_css = css
        # Same deck, only the theme changed — keep the current slide.
        self._render_now(preserve=True)

    # --------------------------------------------------- slide blocks

    def _insert_block(self, md: str) -> None:
        """Insert a multi-line block at the caret on its own line."""
        cursor = self.editor.textCursor()
        if cursor.positionInBlock() != 0:
            cursor.insertText("\n")
        cursor.insertText(md if md.endswith("\n") else md + "\n")
        self.editor.setFocus()

    def insert_new_slide(self) -> None:
        """Open the layout picker and insert the chosen slide skeleton."""
        dialog = NewSlideDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.build_markdown())

    def insert_slide_break(self) -> None:
        """Insert a manual blank slide break (``---``)."""
        self._insert_block("\n---\n")

    def insert_bullet_list(self) -> None:
        """Open the bullet-list dialog and insert the list."""
        dialog = BulletListDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.build_markdown())

    def insert_speaker_notes(self) -> None:
        """Open the speaker-notes dialog and insert the notes block."""
        dialog = SpeakerNotesDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.build_markdown())

    def insert_two_column(self) -> None:
        """Open the two-column dialog and insert the columns block."""
        dialog = TwoColumnDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.build_markdown())

    def insert_quote(self) -> None:
        """Open the quote dialog and insert the blockquote."""
        dialog = QuoteDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.build_markdown())

    def insert_diagram(self) -> None:
        """Open the shared diagram dialog and insert its fenced block."""
        metadata = parse_front_matter(self.editor.toPlainText())
        dialog = DiagramInsertDialog(
            diagram_owner(),
            language=document_language(metadata),
            identity_id=drawing_identity(metadata.get("theme")),
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.markdown())

    # --------------------------------------------- reused content blocks

    def _next_label_suffix(self, kind: str) -> str:
        """Return the next sequential integer suffix for ``kind``."""
        return next_label_suffix(self.editor.toPlainText(), kind)

    def insert_figure(self) -> None:
        """Open FigureDialog; insert figure Markdown on accept."""
        dialog = FigureDialog(self, default_id=self._next_label_suffix("fig"))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.build_markdown())

    def insert_table(self) -> None:
        """Open TableDialog; insert a pipe table with caption."""
        dialog = TableDialog(self, default_id=self._next_label_suffix("tbl"))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.build_markdown())

    def insert_equation(self) -> None:
        """Open EquationDialog; insert a display equation on accept."""
        dialog = EquationDialog(self, default_id=self._next_label_suffix("eq"))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._insert_block(dialog.build_markdown())

    def insert_checklist(self) -> None:
        """Open ChecklistDialog; insert task-list items at the caret."""
        dialog = ChecklistDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        cursor = self.editor.textCursor()
        cursor.insertText(dialog.build_markdown())
        self.editor.setFocus()

    def bib_path(self) -> Path | None:
        """Return the .bib path declared in the front matter, if any."""
        text = self.editor.toPlainText()
        meta = parse_front_matter(text)
        bib_value = meta.get("bibliography")
        if not bib_value:
            return None
        candidate = Path(bib_value)
        if not candidate.is_absolute() and self._path is not None:
            candidate = (self._path.parent / candidate).resolve()
        return candidate if candidate.is_file() else None

    def bib_entries(self):
        """Return parsed BibEntry list from the linked .bib, or []."""
        bib = self.bib_path()
        if bib is None:
            return []
        return bibtex.parse_bib_file(bib)

    def link_bibliography(self, bib_path: Path) -> None:
        """Write ``bibliography: <path>`` into the deck's YAML front matter.

        The path is stored relative to the deck file when possible so
        the deck stays portable; otherwise the absolute path is used.
        """
        if self._path is not None:
            try:
                rel = bib_path.relative_to(self._path.parent)
                value = str(rel).replace("\\", "/")
            except ValueError:
                value = str(bib_path).replace("\\", "/")
        else:
            value = str(bib_path).replace("\\", "/")
        text = self.editor.toPlainText()
        updated = set_metadata_field(text, "bibliography", value)
        if updated != text:
            cursor = self.editor.textCursor()
            cursor.beginEditBlock()
            cursor.select(cursor.SelectionType.Document)
            cursor.insertText(updated)
            cursor.endEditBlock()

    def insert_code_block(self) -> None:
        """Insert a fenced Python code-block skeleton."""
        self._insert_template(snippet_template("code"), "CODE")

    def insert_design_block(self, kind: str = "stat") -> None:
        """Insert a shared design block (card, big stat, timeline, ...)."""
        from epy_slides._core._design import design_block  # noqa: PLC0415

        skeleton, token = design_block(kind)
        self._insert_template(skeleton, token)

    def insert_disclosure(self, kind: str = "ai") -> None:
        """Insert a disclosure note (AI use, document integrity, ...)."""
        from epy_slides._core._design import disclosure_block  # noqa: PLC0415

        skeleton, token = disclosure_block(kind)
        self._insert_template(skeleton, token)

    def insert_image_from_dialog(self) -> None:
        """Pick an image file, copy it to ``figures/`` and insert it."""
        start_dir = str(self._path.parent) if self._path is not None else ""
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Insert image",
            start_dir,
            "Images (*.png *.jpg *.jpeg *.gif *.svg *.webp *.bmp)"
            ";;All files (*)",
        )
        if not filename:
            return
        src = Path(filename)
        figures_dir = (
            self._path.parent / "figures"
            if self._path is not None
            else Path.cwd() / "figures"
        )
        figures_dir.mkdir(parents=True, exist_ok=True)
        dst = figures_dir / src.name
        counter = 1
        while dst.exists():
            dst = figures_dir / f"{src.stem}-{counter}{src.suffix}"
            counter += 1
        shutil.copy2(str(src), str(dst))
        rel = (
            dst.relative_to(self._path.parent)
            if self._path is not None
            else dst
        )
        md_path = str(rel).replace("\\", "/")
        caption, ok = QInputDialog.getText(
            self, "Image caption", "Caption:", text=src.stem
        )
        caption = (caption or src.stem) if ok else src.stem
        width, ok = QInputDialog.getText(
            self, "Image width", "Width (e.g. 70%, 300px):", text="70%"
        )
        if not ok or not width.strip():
            width = "70%"
        md = f"![{caption}]({md_path}){{width={width}}}"
        self._insert_block(md)

    # ----------------------------------------------- text formatting

    def toggle_bold(self) -> None:
        """Wrap the current selection (or caret) in ``**...**``."""
        self._wrap_selection("**", "**", placeholder="bold")

    def toggle_italic(self) -> None:
        """Wrap the current selection (or caret) in ``*...*``."""
        self._wrap_selection("*", "*", placeholder="italic")

    def toggle_inline_code(self) -> None:
        """Wrap the current selection (or caret) in ``` `...` ```."""
        self._wrap_selection("`", "`", placeholder="code")

    def insert_link(self) -> None:
        """Insert ``[text](url)``; uses the current selection as text."""
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText()
            cursor.insertText(f"[{text}](URL)")
        else:
            self._insert_template(snippet_template("link"), "TEXT")
        self.editor.setFocus()

    # ----------------------------------------------------- PDF export

    def export_pdf(
        self,
        target: Path,
        on_done: Callable[[Path, bool], None] | None = None,
        *,
        identity: str,
    ) -> None:
        """Export the deck to ``target`` as a PDF via reveal's print mode.

        Renders an export deck, loads it with the ``?print-pdf`` query so
        reveal lays one slide per page, waits for reveal init and MathJax,
        prints with a slide-sized landscape page (zero margins), then
        stamps PDF metadata (including the copyright notice) and the
        optional grayscale watermark before delivering the file. A deck with
        anything crossing its slide is not delivered; :attr:`export_error`
        says what crosses.

        Args:
            target: Destination ``.pdf`` path.
            on_done: Optional callback ``(target, ok)`` invoked when the
                export finishes (success or failure).
            identity: The identity whose layout the theme carries.
        """
        text = self.editor.toPlainText()
        # Stop the live-preview debounce so a pending re-render cannot fire
        # mid-export and load the preview deck into the same view the export
        # is printing from (which would make printToPdf fail and the file
        # never be written). It re-arms on the next edit (single-shot).
        self._render_timer.stop()
        meta = parse_front_matter(text)
        base_dir = self._path.parent if self._path is not None else None
        title = self._path.name if self._path is not None else UNTITLED
        self.export_error = ""
        min_font_pt = slide_min_font_pt(identity, meta)

        width_in, height_in = self._slide_inches(meta)
        export_html = render_revealjs(
            text,
            base_dir=base_dir,
            title=title,
            theme_css=self._theme_css,
            for_export=True,
        )

        tmp_dir = Path(tempfile.mkdtemp(prefix="epy_slides_pdf_"))
        html_file = tmp_dir / "deck.html"
        out_pdf = tmp_dir / "export.pdf"
        html_file.write_text(export_html, encoding="utf-8")

        def finalize(ok: bool) -> None:
            result_ok = ok
            try:
                if ok:
                    stamp_pdf(
                        out_pdf, meta, base_dir=base_dir, fallback_title=title
                    )
                    require_printed_slides_fit(out_pdf)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(out_pdf), str(target))
            except (OSError, RuntimeError) as exc:
                self.export_error = str(exc)
                result_ok = False
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                self._render_now()
            if on_done is not None:
                on_done(target, result_ok)

        def do_print() -> None:
            self.view.page().pdfPrintingFinished.connect(
                lambda _p, ok: finalize(ok),
                Qt.ConnectionType.SingleShotConnection,
            )
            self.view.page().printToPdf(
                str(out_pdf), self._slide_page_layout(width_in, height_in)
            )

        def check(answer: object) -> None:
            try:
                require_dom_fits(
                    lambda _script: answer, PAGE_BOX, source=title
                )
            except RuntimeError as exc:
                self.export_error = str(exc)
                finalize(False)
                return
            do_print()

        def measure(_scaled: object) -> None:
            self.view.page().runJavaScript(
                dom_overflow_script(PAGE_BOX), check
            )

        def fit() -> None:
            self.view.page().runJavaScript(
                dom_fit_script(PAGE_BOX, min_font_pt), measure
            )

        def on_loaded(ok: bool) -> None:
            if not ok:
                finalize(False)
                return
            self._wait_for_export_ready(fit)

        self.view.loadFinished.connect(
            on_loaded, Qt.ConnectionType.SingleShotConnection
        )
        url = QUrl.fromLocalFile(str(html_file.resolve()))
        url.setQuery("print-pdf")
        self.view.load(url)

    @staticmethod
    def _slide_inches(meta: dict[str, str]) -> tuple[float, float]:
        """Return the slide page size in inches for the deck aspect ratio.

        reveal lays out each PDF page at the slide's *pixel* size (960x540
        for 16:9, 960x720 for 4:3). At the CSS standard 96 px/inch that is
        10 x 5.625 in and 10 x 7.5 in. The print page MUST match exactly, or
        every PDF page is offset from its slide and shows parts of two
        (the wide 13.333 x 7.5 used before drifted ~33% per page).
        """
        aspect = (meta.get("aspect-ratio") or "16:9").strip()
        return (10.0, 7.5) if aspect == "4:3" else (10.0, 5.625)

    @staticmethod
    def _slide_page_layout(width_in: float, height_in: float) -> QPageLayout:
        """Return a slide-sized, zero-margin page layout (one slide/page).

        The size is given already landscape-shaped (``width_in`` >
        ``height_in``); Qt keeps a custom :class:`QPageSize` verbatim under
        ``Portrait`` orientation, whereas ``Landscape`` would swap it back
        to portrait. So Portrait is what yields the wide slide page.
        """
        size = QPageSize(
            QSizeF(width_in, height_in),
            QPageSize.Unit.Inch,
            "slide",
            QPageSize.SizeMatchPolicy.ExactMatch,
        )
        return QPageLayout(
            size,
            QPageLayout.Orientation.Portrait,
            QMarginsF(0.0, 0.0, 0.0, 0.0),
            QPageLayout.Unit.Inch,
        )

    def _wait_for_export_ready(self, then: Callable[[], None]) -> None:
        """Poll until reveal's print layout is ready and MathJax has typeset.

        In ``?print-pdf`` mode the readiness flags (``_reveal_done`` etc.) flip
        true as soon as reveal *initialises*, but reveal builds the per-page
        ``.pdf-page`` wrappers one animation frame LATER. Printing on the flags
        alone captures a single blank page, so the poll also requires the print
        pages to exist, then lets one more paint settle before printing.
        """
        elapsed = [0]

        def fire() -> None:
            QTimer.singleShot(_EXPORT_SETTLE_MS, then)

        def check() -> None:
            def handle(done: object) -> None:
                if done is True:
                    fire()
                    return
                elapsed[0] += _EXPORT_POLL_MS
                if elapsed[0] >= _EXPORT_TIMEOUT_MS:
                    fire()
                    return
                QTimer.singleShot(_EXPORT_POLL_MS, check)

            self.view.page().runJavaScript(
                "window._reveal_done === true && "
                "window._mathjax_done === true && "
                "window._diagrams_done === true && "
                "document.querySelectorAll('.pdf-page').length > 0",
                handle,
            )

        check()

    # -------------------------------------------- editor primitives

    # ----------------------------------------------------- internals

    def _on_text_changed(self) -> None:
        """React to user edits: flag dirty and schedule a re-render."""
        if self._suppress_change:
            return
        if not self._dirty:
            self._set_dirty(True)
        self._render_timer.start()

    def _render_scheduled(self) -> None:
        """Debounced re-render after an edit; keeps the current slide."""
        self._render_now(preserve=True)

    def _render_now(self, *, preserve: bool = False) -> None:
        """Render the buffer into the preview via a temp ``file://`` URL.

        The deck embeds reveal.js and the ~2 MB MathJax bundle inline, so
        ``setHtml`` (capped at 2 MB) would truncate it; writing to a temp
        file and using ``view.load`` removes the cap. The ``<base href>``
        still points at the document directory so relative images resolve.

        When ``preserve`` is set (an edit or a theme change to the same
        deck), the slide reveal is currently showing is captured and
        re-applied after the reload, so the preview does not jump back to
        the first slide on every keystroke.
        """
        text = self.editor.toPlainText()
        base_dir = self._path.parent if self._path is not None else None
        title = self._path.name if self._path is not None else UNTITLED
        try:
            html = render_revealjs(
                text, base_dir=base_dir, title=title, theme_css=self._theme_css
            )
        except Exception as exc:
            html = error_page("Render error", exc)
        self._show_preview_html(html, preserve=preserve)

    def _poll_position(self) -> None:
        """Cache the slide reveal is showing for the next preview render."""
        page = self.view.page()
        if page is not None:
            page.runJavaScript(_CAPTURE_POS_JS, self._store_position)

    def _store_position(self, pos: object) -> None:
        """Record a captured ``epypos=…`` token (ignore empty/None)."""
        if isinstance(pos, str) and pos:
            self._last_pos = pos
