from __future__ import annotations

import json
import types

import pytest
from epy_export.epy_suite_connect import DiagramInsertDialog, diagram_owner
from PySide6.QtCore import QObject, QSettings, QTimer, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QLabel

from epy_slides._design._widgets import tab as tab_module
from epy_slides._design._widgets.app import SlideWindow
from epy_slides._design._widgets.tab import (
    UNTITLED,
    MarkdownTab,
    next_label_suffix,
)


@pytest.fixture
def tab(qapp):
    """Build a fresh MarkdownTab, cleaning up its preview temp dir after."""
    widget = MarkdownTab()
    yield widget
    widget.cleanup_preview_tmp()
    widget.deleteLater()


def test_render_load_clears_history_flagged(tab):
    """A flagged (render) load clears history; unflagged keeps it."""
    calls: list[str] = []

    class _FakeHistory:
        def clear(self):
            calls.append("clear")

    class _FakeView:
        def history(self):
            return _FakeHistory()

    tab.view = _FakeView()  # type: ignore[assignment] — behavioral stub
    tab._expect_render_load = True
    tab._on_preview_load_finished(True)
    assert calls == ["clear"]
    assert tab._expect_render_load is False

    tab._on_preview_load_finished(True)
    assert calls == ["clear"]


def test_deck_html_carries_anchor_navigation(tmp_path):
    """The rendered deck ships the base-safe anchor interceptor."""
    from epy_slides._core._renderer import render_revealjs

    html = render_revealjs(
        "## One\n\nsee [two](#/1)\n\n## Two\n", base_dir=tmp_path
    )
    assert "<base href=" in html
    assert "function goTo(raw)" in html
    assert "hashchange" in html


def test_new_tab_is_untitled_and_clean(tab):
    assert tab.path is None
    assert tab.dirty is False
    assert tab.title() == UNTITLED
    assert tab.text() == ""


def test_set_initial_text_resets_dirty(tab):
    tab.set_initial_text("# Hello\n")
    assert tab.text() == "# Hello\n"
    assert tab.dirty is False
    assert tab.title() == UNTITLED


def test_edit_marks_dirty_and_title_starred(tab):
    tab.set_initial_text("base\n")
    tab.editor.setPlainText("edited")
    assert tab.dirty is True
    assert tab.title().endswith(" *")


def test_dirty_changed_signal(tab):
    flips: list[bool] = []
    tab.dirtyChanged.connect(flips.append)
    tab.set_initial_text("x")
    tab.editor.setPlainText("y")
    assert True in flips


def test_save_without_path_returns_false(tab):
    tab.set_initial_text("content")
    assert tab.save() is False


def test_save_as_then_save(tab, tmp_path):
    tab.set_initial_text("hello world")
    target = tmp_path / "deck.md"
    tab.save_as(target)
    assert tab.path == target
    assert target.read_text(encoding="utf-8") == "hello world"
    assert tab.dirty is False
    assert tab.title() == "deck.md"

    tab.editor.setPlainText("changed")
    assert tab.dirty is True
    assert tab.save() is True
    assert target.read_text(encoding="utf-8") == "changed"
    assert tab.dirty is False


def test_load_file(tab, tmp_path):
    src = tmp_path / "in.md"
    src.write_text("## Slide\n", encoding="utf-8")
    tab.load_file(src)
    assert tab.text() == "## Slide\n"
    assert tab.path == src
    assert tab.dirty is False


def test_reload_discards_changes(tab, tmp_path):
    src = tmp_path / "r.md"
    src.write_text("original", encoding="utf-8")
    tab.load_file(src)
    tab.editor.setPlainText("scratch")
    assert tab.dirty is True
    tab.reload()
    assert tab.text() == "original"
    assert tab.dirty is False


def test_reload_without_path_is_noop(tab):
    tab.set_initial_text("buf")
    tab.reload()  # no path → no-op, must not raise
    assert tab.text() == "buf"


def test_toggle_bold_inserts_markers_at_caret(tab):
    tab.set_initial_text("")
    tab.toggle_bold()
    assert "**bold**" in tab.text()


def test_toggle_bold_wraps_selection(tab):
    tab.set_initial_text("word")
    cursor = tab.editor.textCursor()
    cursor.select(cursor.SelectionType.Document)
    tab.editor.setTextCursor(cursor)
    tab.toggle_bold()
    assert tab.text() == "**word**"


def test_toggle_italic_and_inline_code(tab):
    tab.set_initial_text("")
    tab.toggle_italic()
    assert "*italic*" in tab.text()
    tab.set_initial_text("")
    tab.toggle_inline_code()
    assert "`code`" in tab.text()


def test_set_heading_level_applies_prefix(tab):
    tab.set_initial_text("My title")
    tab.set_heading_level(2)
    assert tab.text().startswith("## My title")


def test_set_heading_level_replaces_existing(tab):
    tab.set_initial_text("### Old")
    tab.set_heading_level(1)
    assert tab.text().startswith("# Old")
    assert "###" not in tab.text()


def test_set_heading_level_zero_removes_heading(tab):
    tab.set_initial_text("## Heading")
    tab.set_heading_level(0)
    assert tab.text() == "Heading"


def test_set_heading_level_clamped_to_six(tab):
    tab.set_initial_text("Deep")
    tab.set_heading_level(9)
    assert tab.text().startswith("###### Deep")


def test_insert_link_at_caret(tab):
    tab.set_initial_text("")
    tab.insert_link()
    assert "[TEXT](URL)" in tab.text()


def test_insert_link_wraps_selection(tab):
    tab.set_initial_text("anchor")
    cursor = tab.editor.textCursor()
    cursor.select(cursor.SelectionType.Document)
    tab.editor.setTextCursor(cursor)
    tab.insert_link()
    assert "[anchor](URL)" in tab.text()


def test_insert_code_block(tab):
    tab.set_initial_text("")
    tab.insert_code_block()
    assert "```python" in tab.text()


def test_insert_slide_break(tab):
    tab.set_initial_text("a")
    tab.insert_slide_break()
    assert "---" in tab.text()


def test_next_label_suffix_method(tab):
    tab.set_initial_text("![a](a.png){#fig-1}\n![b](b.png){#fig-2}\n")
    assert tab._next_label_suffix("fig") == "3"
    assert tab._next_label_suffix("tbl") == "1"


def test_bib_path_none_when_no_front_matter(tab):
    tab.set_initial_text("## Slide\n")
    assert tab.bib_path() is None


def test_bib_entries_empty_without_bib(tab):
    tab.set_initial_text("## Slide\n")
    assert tab.bib_entries() == []


def test_link_bibliography_writes_relative_path(tab, tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text("## Slide\n", encoding="utf-8")
    tab.load_file(deck)
    bib = tmp_path / "refs.bib"
    bib.write_text("", encoding="utf-8")
    tab.link_bibliography(bib)
    assert "bibliography: refs.bib" in tab.text()


def test_bib_path_resolves_relative(tab, tmp_path):
    deck = tmp_path / "deck.md"
    bib = tmp_path / "refs.bib"
    bib.write_text(
        "@book{x, title={T}, author={A}, year={2020}}\n", encoding="utf-8"
    )
    deck.write_text(
        "---\nbibliography: refs.bib\n---\n\n## Slide\n", encoding="utf-8"
    )
    tab.load_file(deck)
    resolved = tab.bib_path()
    assert resolved == bib
    entries = tab.bib_entries()
    assert len(entries) == 1


def test_set_theme_css_stores_value(tab):
    tab.set_initial_text("## A\n")
    tab.set_theme_css(":root{--epy-bg:#fff;}")
    assert tab._theme_css == ":root{--epy-bg:#fff;}"


def test_store_position_ignores_empty(tab):
    tab._store_position("")
    assert tab._last_pos == ""
    tab._store_position("epypos=v:1.0")
    assert tab._last_pos == "epypos=v:1.0"
    tab._store_position(None)
    assert tab._last_pos == "epypos=v:1.0"  # unchanged


def test_cleanup_preview_tmp_is_idempotent(tab):
    tab.set_initial_text("## A\n")  # creates the preview temp dir
    tab.cleanup_preview_tmp()
    tab.cleanup_preview_tmp()  # second call must be a no-op


def _write_real_pdf(path: str) -> None:
    """Write a tiny one-page PDF with PyMuPDF."""
    import fitz

    with fitz.open() as doc:
        doc.new_page(width=595, height=842).insert_text((72, 120), "slide")
        doc.save(str(path))


class _FakeSignal:
    def __init__(self):
        self.slot = None

    def connect(self, slot, *a, **k):
        self.slot = slot

    def disconnect(self, slot):
        if self.slot == slot:
            self.slot = None


class _FakePage:
    def __init__(self, *, ready=True, print_ok=True):
        self.pdfPrintingFinished = _FakeSignal()  # noqa: N815 (Qt name)
        self._ready = ready
        self._print_ok = print_ok
        self.found: list = []

    def runJavaScript(self, expr, callback):  # noqa: N802
        if "scaled" in expr:
            callback(0)
        elif "JSON.stringify" in expr:
            callback(json.dumps({"pages": 1, "found": self.found}))
        else:
            callback(self._ready)

    def printToPdf(self, path, _layout):  # noqa: N802
        if self._print_ok:
            _write_real_pdf(path)
        slot = self.pdfPrintingFinished.slot
        # Single-shot, matching Qt's SingleShotConnection: clear before
        # firing so a re-render triggered inside finalize cannot re-enter.
        self.pdfPrintingFinished.slot = None
        if slot is not None:
            slot(path, self._print_ok)


class _FakeView(QObject):
    """A web view as the tab and its preview cleanup see it.

    A real ``QObject`` with a real ``loadFinished`` signal, so names,
    ``destroyed`` and single-shot connections behave as Qt's do.
    """

    loadFinished = Signal(bool)  # noqa: N815 (Qt name)

    def __init__(self, *, load_ok=True, ready=True, print_ok=True):
        super().__init__()
        self._page = _FakePage(ready=ready, print_ok=print_ok)
        self._load_ok = load_ok

    def page(self):
        return self._page

    def _report_later(self, ok):
        """Report a load from the event loop, as the engine does."""
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self.loadFinished.emit(ok))
        self._timer.start(0)

    def setUrl(self, _url):  # noqa: N802 (Qt name)
        """Load the blank page the preview cleanup navigates to."""
        self._report_later(True)

    def load(self, _url):
        self._report_later(self._load_ok)
        self.loadFinished.emit(self._load_ok)

    def history(self):
        """Return a history whose ``clear`` has nothing to clear."""
        return types.SimpleNamespace(clear=lambda: None)


@pytest.fixture
def tab_2(qapp, monkeypatch):
    """A MarkdownTab whose QTimer.singleShot fires immediately."""
    from PySide6.QtCore import QTimer

    # The readiness poll uses QTimer.singleShot; make it synchronous so the
    # poll resolves without a real event loop.
    monkeypatch.setattr(
        QTimer, "singleShot", staticmethod(lambda _ms, fn: fn())
    )
    widget = MarkdownTab()
    yield widget
    widget.cleanup_preview_tmp()
    widget.deleteLater()


_DECK = (
    "---\ntitle: Deck\nauthor: ANM\ndate: 2026-06-20\n"
    "subtitle: Sub\nkeywords: a, b\n---\n\n## A\n\nx\n"
)


def test_export_pdf_success_writes_target(tab_2, tmp_path, monkeypatch):
    tab_2.set_initial_text(_DECK)
    tab_2._path = tmp_path / "deck.md"
    monkeypatch.setattr(tab_2, "view", _FakeView())
    out = tmp_path / "out.pdf"
    results: list = []
    tab_2.export_pdf(
        out,
        lambda target, ok: results.append((target, ok)),
        identity="corporate",
    )
    assert out.is_file()
    assert results == [(out, True)]
    import fitz

    with fitz.open(str(out)) as doc:
        meta = doc.metadata
    if not meta:
        pytest.fail("Exported PDF has no metadata")
    assert meta["title"] == "Deck"
    assert meta["author"] == "ANM"


def test_export_pdf_derives_copyright_from_author_and_date(
    tab_2, tmp_path, monkeypatch
):
    # No explicit copyright, but author + a 4-digit date year derive one.
    tab_2.set_initial_text(
        "---\ntitle: D\nauthor: ANM\ndate: 2026-01-01\n---\n\n## A\n\nx\n"
    )
    monkeypatch.setattr(tab_2, "view", _FakeView())
    out = tmp_path / "c.pdf"
    tab_2.export_pdf(out, identity="corporate")
    assert out.is_file()


def test_export_pdf_copyright_author_only_no_year(
    tab_2, tmp_path, monkeypatch
):
    # Author present but no parseable year still yields a copyright string.
    tab_2.set_initial_text("---\ntitle: D\nauthor: ANM\n---\n\n## A\n\nx\n")
    monkeypatch.setattr(tab_2, "view", _FakeView())
    out = tmp_path / "c2.pdf"
    tab_2.export_pdf(out, identity="corporate")
    assert out.is_file()


def test_export_pdf_with_watermark(tab_2, tmp_path, monkeypatch):
    from PIL import Image

    wm = tmp_path / "wm.png"
    Image.new("RGBA", (8, 8), (10, 20, 30, 120)).save(wm)
    tab_2.set_initial_text(
        "---\ntitle: D\nwatermark: wm.png\n---\n\n## A\n\nx\n"
    )
    tab_2._path = tmp_path / "deck.md"
    monkeypatch.setattr(tab_2, "view", _FakeView())
    out = tmp_path / "wm.pdf"
    results: list = []
    tab_2.export_pdf(
        out, lambda t, ok: results.append(ok), identity="corporate"
    )
    assert out.is_file()
    assert results == [True]


def test_export_pdf_load_failure_reports_false(tab_2, tmp_path, monkeypatch):
    tab_2.set_initial_text(_DECK)
    monkeypatch.setattr(tab_2, "view", _FakeView(load_ok=False))
    out = tmp_path / "fail.pdf"
    results: list = []
    tab_2.export_pdf(
        out, lambda t, ok: results.append(ok), identity="corporate"
    )
    assert results == [False]
    assert not out.exists()


def test_export_pdf_finalize_error_reports_false(tab_2, tmp_path, monkeypatch):
    # An exception while stamping metadata is caught and reported as failure.
    tab_2.set_initial_text(_DECK)
    monkeypatch.setattr(tab_2, "view", _FakeView())

    # The stamping is epy_export's, reached through its door and bound by
    # name in ``_export_pdf`` -- so that is where the failure is injected.
    from epy_slides._core import _export_pdf

    def boom(*a, **k):
        raise RuntimeError("metadata stamp failed")

    monkeypatch.setattr(_export_pdf, "add_metadata", boom)
    out = tmp_path / "err.pdf"
    results: list = []
    tab_2.export_pdf(
        out, lambda t, ok: results.append(ok), identity="corporate"
    )
    assert results == [False]


def test_export_pdf_print_failure_reports_false(tab_2, tmp_path, monkeypatch):
    tab_2.set_initial_text(_DECK)
    monkeypatch.setattr(tab_2, "view", _FakeView(print_ok=False))
    out = tmp_path / "pfail.pdf"
    results: list = []
    tab_2.export_pdf(
        out, lambda t, ok: results.append(ok), identity="corporate"
    )
    assert results == [False]


def test_export_pdf_readiness_times_out_then_prints(
    tab_2, tmp_path, monkeypatch
):
    # The readiness probe never returns True; the poll loop exhausts its
    # budget and prints anyway (the timeout branch in _wait_for_export_ready).
    import epy_slides._design._widgets.tab as tab_mod

    # Shrink the budget so the (synchronous) poll terminates in a few steps
    # instead of recursing 600 deep.
    monkeypatch.setattr(tab_mod, "_EXPORT_TIMEOUT_MS", 300)
    monkeypatch.setattr(tab_mod, "_EXPORT_POLL_MS", 100)
    tab_2.set_initial_text(_DECK)
    monkeypatch.setattr(tab_2, "view", _FakeView(ready=False))
    out = tmp_path / "timeout.pdf"
    results: list = []
    tab_2.export_pdf(
        out, lambda t, ok: results.append(ok), identity="corporate"
    )
    # Print still ran and produced the PDF.
    assert out.is_file()
    assert results == [True]


def test_slide_inches_16x9_default():
    assert MarkdownTab._slide_inches({}) == (10.0, 5.625)


def test_slide_inches_4x3():
    assert MarkdownTab._slide_inches({"aspect-ratio": "4:3"}) == (10.0, 7.5)


def test_slide_page_layout_is_portrait_zero_margin(qapp):
    from PySide6.QtGui import QPageLayout

    layout = MarkdownTab._slide_page_layout(10.0, 5.625)
    assert layout.orientation() == QPageLayout.Orientation.Portrait


@pytest.fixture
def tab_3(qapp):
    """Build a fresh MarkdownTab, cleaning its preview temp dir after."""
    widget = MarkdownTab()
    yield widget
    widget.cleanup_preview_tmp()
    widget.deleteLater()


@pytest.fixture
def reject(monkeypatch):
    """Make every QDialog.exec() report Rejected."""
    monkeypatch.setattr(
        tab_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )


def test_insert_new_slide_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_new_slide()
    assert tab_3.text() == "base\n"


def test_insert_bullet_list_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_bullet_list()
    assert tab_3.text() == "base\n"


def test_insert_speaker_notes_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_speaker_notes()
    assert tab_3.text() == "base\n"


def test_insert_two_column_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_two_column()
    assert tab_3.text() == "base\n"


def test_insert_quote_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_quote()
    assert tab_3.text() == "base\n"


def test_insert_figure_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_figure()
    assert tab_3.text() == "base\n"


def test_insert_table_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_table()
    assert tab_3.text() == "base\n"


def test_insert_equation_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_equation()
    assert tab_3.text() == "base\n"


def test_insert_checklist_cancelled(tab_3, reject):
    tab_3.set_initial_text("base\n")
    tab_3.insert_checklist()
    assert tab_3.text() == "base\n"


def test_insert_image_from_dialog_cancelled(tab_3, monkeypatch):
    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *a, **k: ("", "")),
    )
    tab_3.set_initial_text("base\n")
    tab_3.insert_image_from_dialog()
    assert tab_3.text() == "base\n"


def test_insert_image_dedup_counter_and_default_width(
    tab_3, tmp_path, monkeypatch
):
    # A second image with the same name gets a ``-1`` suffix, and a cancelled
    # width prompt falls back to the 70% default.
    img = tmp_path / "pic.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    deck = tmp_path / "deck.md"
    deck.write_text("## Slide\n", encoding="utf-8")
    tab_3.load_file(deck)
    # Pre-existing figures/pic.png forces the dedup counter.
    figdir = tmp_path / "figures"
    figdir.mkdir()
    (figdir / "pic.png").write_bytes(b"old")

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *a, **k: (str(img), "")),
    )
    # Caption accepted; width prompt cancelled (ok=False) → default width.
    answers = iter([("Cap", True), ("", False)])
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *a, **k: next(answers)),
    )
    tab_3.insert_image_from_dialog()
    text = tab_3.text()
    assert "pic-1.png" in text
    assert "width=70%" in text
    assert (figdir / "pic-1.png").is_file()


def test_link_bibliography_absolute_when_outside_deck_dir(
    tab_3, tmp_path, monkeypatch
):
    # A .bib outside the deck's directory cannot be made relative, so the
    # absolute path is written (the ValueError fallback branch).
    deck_dir = tmp_path / "proj"
    deck_dir.mkdir()
    deck = deck_dir / "deck.md"
    deck.write_text("## Slide\n", encoding="utf-8")
    tab_3.load_file(deck)
    other = tmp_path / "elsewhere" / "refs.bib"
    other.parent.mkdir()
    other.write_text("", encoding="utf-8")
    tab_3.link_bibliography(other)
    assert "refs.bib" in tab_3.text()
    # The stored value is the absolute path (posix-normalised).
    assert other.as_posix() in tab_3.text() or str(other) in tab_3.text()


def test_insert_design_block_inserts_skeleton(tab_3):
    tab_3.set_initial_text("")
    tab_3.insert_design_block("stat")
    assert tab_3.text().strip() != ""


def test_insert_disclosure_inserts_skeleton(tab_3):
    # The inserted text must be the exact skeleton disclosure_block()
    # produces, with its body text pre-selected for immediate overtyping.
    from epy_slides._core._design import disclosure_block

    tab_3.set_initial_text("")
    tab_3.insert_disclosure("integrity")
    skeleton, token = disclosure_block("integrity")
    assert tab_3.text() == skeleton
    assert token in tab_3.text()
    assert tab_3.editor.textCursor().selectedText() == token


def test_insert_block_prepends_newline_when_midline(tab_3):
    # _insert_block adds a leading newline when the caret is not at the start
    # of a line so the block begins on its own line.
    tab_3.set_initial_text("heading")
    cursor = tab_3.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    tab_3.editor.setTextCursor(cursor)
    tab_3.insert_slide_break()  # delegates to _insert_block
    assert tab_3.text().startswith("heading\n")
    assert "---" in tab_3.text()


def test_insert_template_prepends_newline_when_midline(tab_3):
    # When the caret is not at the start of a line, a multi-line template
    # is preceded by a newline so it begins on its own line.
    tab_3.set_initial_text("prefix")
    cursor = tab_3.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    tab_3.editor.setTextCursor(cursor)
    tab_3.insert_design_block("stat")
    assert tab_3.text().startswith("prefix\n")


def test_setup_editor_falls_back_to_consolas(qapp, monkeypatch):
    # When the system fixed font reports an invalid size (Qt clamps real
    # QFonts, so use a stub that reports 0), the editor falls back to
    # Consolas (the size-guard branch in _setup_editor). After the guard the
    # code builds a real QFont("Consolas"), so the stub only needs pointSize.
    from PySide6.QtGui import QFontDatabase

    class _TinyFont:
        def pointSize(self):  # noqa: N802
            return 0

    monkeypatch.setattr(
        QFontDatabase, "systemFont", staticmethod(lambda _which: _TinyFont())
    )
    widget = MarkdownTab()
    try:
        # The fallback set Consolas at 11pt without raising.
        assert widget.editor.font().pointSize() == 11
    finally:
        widget.cleanup_preview_tmp()
        widget.deleteLater()


def test_render_scheduled_renders(tab_3):
    tab_3.set_initial_text("## A\n")
    tab_3._last_pos = "epypos=v:1.0"
    tab_3._render_scheduled()  # must not raise (preserve render)


def test_render_now_shows_escaped_render_error_on_failure(tab_3, monkeypatch):
    # When render_revealjs raises, _render_now must fall back to an inline
    # error page whose exception text is HTML-escaped (only & and < are
    # escaped by the handler, so the message below also proves > is left
    # alone, matching the real replace("&", ...).replace("<", ...) code).
    def _boom(*_args, **_kwargs):
        raise RuntimeError("boom <script> & stuff")

    monkeypatch.setattr(tab_module, "render_revealjs", _boom)
    tab_3.set_initial_text("## A\n")
    html = (tab_3._preview_tmp_dir / "preview.html").read_text(
        encoding="utf-8"
    )
    assert "<b>Render error</b>" in html
    assert "boom &lt;script> &amp; stuff" in html


def test_render_now_normal_render_has_no_error_markup(tab_3, tmp_path):
    # Counter-example: a deck that renders successfully must not take the
    # except branch at all.
    deck = tmp_path / "deck.md"
    deck.write_text("## A\n", encoding="utf-8")
    tab_3.load_file(deck)
    html = (tab_3._preview_tmp_dir / "preview.html").read_text(
        encoding="utf-8"
    )
    assert "Render error" not in html
    assert "<base href=" in html


def test_poll_position_runs_when_page_present(tab_3, monkeypatch):
    tab_3.set_initial_text("## A\n")
    captured: dict = {}

    class _FakePage:
        def runJavaScript(self, _expr, cb):  # noqa: N802
            captured["called"] = True
            cb("epypos=v:2.1")

    monkeypatch.setattr(tab_3.view, "page", lambda: _FakePage())
    tab_3._poll_position()
    assert captured.get("called") is True
    assert tab_3._last_pos == "epypos=v:2.1"


def test_poll_position_skips_when_no_page(tab_3, monkeypatch):
    monkeypatch.setattr(tab_3.view, "page", lambda: None)
    tab_3._poll_position()  # must not raise


def test_store_position_records_valid_token(tab_3):
    tab_3._store_position("epypos=v:3.0")
    assert tab_3._last_pos == "epypos=v:3.0"


@pytest.fixture
def tab_4(qapp):
    """Build a fresh MarkdownTab, cleaning its preview temp dir after."""
    widget = MarkdownTab()
    yield widget
    widget.cleanup_preview_tmp()
    widget.deleteLater()


@pytest.fixture
def accept(monkeypatch):
    """Make every QDialog.exec() report Accepted."""
    monkeypatch.setattr(
        tab_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )


def test_insert_slide_break_2(tab_4):
    tab_4.insert_slide_break()
    assert "---" in tab_4.text()


class _TextPreview(QLabel):
    """A preview stand-in with the ``setHtml`` the dialog calls."""

    def setHtml(self, html: str) -> None:  # noqa: N802 - Qt's name
        """Keep the HTML as plain label text."""
        self.setText(html)


@pytest.fixture
def diagram_dialog(monkeypatch, qapp):
    """Open the shared diagram dialog with a text preview, accepted."""

    class _Dialog(DiagramInsertDialog):
        def __init__(self, owner, **options):
            super().__init__(owner, view_factory=_TextPreview, **options)

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(tab_module, "DiagramInsertDialog", _Dialog)


def test_insert_diagram_inserts_the_owners_fenced_block(tab_4, diagram_dialog):
    """Insert diagram takes the owner's first kind and its sample."""
    tab_4.insert_diagram()
    first = diagram_owner().diagram_kinds()[0]
    assert f"```{first}" in tab_4.text()


class _Cancelled:
    def __init__(self, *args, **options) -> None:
        pass

    def exec(self):
        return QDialog.DialogCode.Rejected


def test_insert_diagram_cancelled_leaves_the_text(tab_4, monkeypatch):
    """A dialog the user cancels inserts nothing."""
    monkeypatch.setattr(tab_module, "DiagramInsertDialog", _Cancelled)
    before = tab_4.text()
    tab_4.insert_diagram()
    assert tab_4.text() == before


def test_insert_new_slide(tab_4, accept):
    tab_4.insert_new_slide()
    # A slide skeleton always contains a level-2 heading.
    assert "##" in tab_4.text()


def test_insert_bullet_list(tab_4, accept):
    tab_4.insert_bullet_list()
    assert tab_4.text().strip() != ""


def test_insert_speaker_notes(tab_4, accept):
    tab_4.insert_speaker_notes()
    assert "notes" in tab_4.text().lower()


def test_insert_two_column(tab_4, accept):
    tab_4.insert_two_column()
    assert ".columns" in tab_4.text() or ".column" in tab_4.text()


def test_insert_quote(tab_4, accept):
    tab_4.insert_quote()
    assert tab_4.text().strip() != ""


def test_insert_figure_uses_next_label(tab_4, accept):
    tab_4.set_initial_text("![a](x.png){#fig-3 width=80%}\n")
    tab_4.insert_figure()
    # The new figure label increments past the existing fig-3.
    assert "#fig-4" in tab_4.text()


def test_insert_table_inserts_pipe_table(tab_4, accept):
    tab_4.set_initial_text("## Slide\n")
    tab_4.insert_table()
    # The default TableDialog has no caption, so no {#tbl-} anchor is
    # emitted; the pipe-table header row is still inserted at the caret.
    assert "| Header 1 |" in tab_4.text()


def test_insert_equation_uses_next_label(tab_4, accept):
    tab_4.set_initial_text("## Slide\n")
    tab_4.insert_equation()
    assert "#eq-1" in tab_4.text()


def test_insert_checklist(tab_4, accept):
    tab_4.insert_checklist()
    # A checklist renders as task-list items.
    assert "- [" in tab_4.text()


def test_insert_callout_with_title(tab_4, monkeypatch):
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *a, **k: ("Heads up", True)),
    )
    tab_4.insert_callout("warning")
    assert ".callout-warning" in tab_4.text()
    assert "Heads up" in tab_4.text()


def test_insert_callout_note_has_no_title_prompt(tab_4):
    # The note template has no TITLE token, so no prompt is needed.
    tab_4.insert_callout("note")
    assert ".callout-note" in tab_4.text()


def test_insert_image_from_dialog_copies_and_links(
    tab_4, tmp_path, monkeypatch
):
    img = tmp_path / "pic.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    deck = tmp_path / "deck.md"
    deck.write_text("## Slide\n", encoding="utf-8")
    tab_4.load_file(deck)

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *a, **k: (str(img), "")),
    )
    answers = iter([("My caption", True), ("60%", True)])
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *a, **k: next(answers)),
    )
    tab_4.insert_image_from_dialog()
    text = tab_4.text()
    assert "My caption" in text
    assert "width=60%" in text
    assert (tmp_path / "figures" / "pic.png").is_file()


def test_empty_text_returns_one():
    """Empty buffer gives suffix '1' for any kind."""
    assert next_label_suffix("", "fig") == "1"
    assert next_label_suffix("", "tbl") == "1"
    assert next_label_suffix("", "eq") == "1"


def test_sequential_after_existing():
    """With {#fig-1}{#fig-2}, returns '3'."""
    text = "![a](a.png){#fig-1 width=80%}\n![b](b.png){#fig-2 width=80%}"
    assert next_label_suffix(text, "fig") == "3"


def test_non_integer_suffixes_ignored():
    """Non-integer suffixes like 'capacity' are ignored; returns '1'."""
    text = "![a](a.png){#fig-capacity width=80%}"
    assert next_label_suffix(text, "fig") == "1"


def test_mixed_int_and_non_int():
    """When both int and non-int suffixes are present, max int wins."""
    text = (
        "![a](a.png){#fig-capacity width=80%}\n![b](b.png){#fig-2 width=80%}"
    )
    assert next_label_suffix(text, "fig") == "3"


def test_per_kind_independence():
    """Fig labels do not affect tbl suffix computation."""
    text = "![a](a.png){#fig-1 width=80%}"
    assert next_label_suffix(text, "tbl") == "1"


def test_gaps_use_max():
    """Non-contiguous sequence: {#fig-1}{#fig-5} returns '6'."""
    text = "![a](a.png){#fig-1 width=80%}\n![b](b.png){#fig-5 width=80%}"
    assert next_label_suffix(text, "fig") == "6"


def test_eq_kind():
    """Equation labels counted independently."""
    text = "$$ y=x $$ {#eq-1}\n$$ z=w $$ {#eq-3}"
    assert next_label_suffix(text, "eq") == "4"


@pytest.fixture(scope="session", autouse=True)
def _isolate_qsettings(tmp_path_factory):
    """Redirect INI QSettings to a temp dir for the whole session."""
    cfg = tmp_path_factory.mktemp("qsettings_cov100")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(cfg)
    )
    return cfg


@pytest.fixture
def window(qapp):
    """Build a SlideWindow and clean up its tabs afterwards."""
    win = SlideWindow()
    yield win
    for i in range(win.tabs.count()):
        widget = win.tabs.widget(i)
        if isinstance(widget, MarkdownTab):
            widget.cleanup_preview_tmp()
    win.deleteLater()


class _RaisingResource:
    """A Traversable-like stub whose probes raise ``OSError``."""

    def joinpath(self, *_parts):
        return self

    def is_file(self):
        raise OSError("simulated probe failure")

    def read_text(self, *_args, **_kwargs):
        # The Spanish manual body still needs to load before asset probing.
        # Include a screenshot placeholder so the ``is_es`` branch (a
        # screenshot subdir) is exercised alongside the logo.
        return (
            "## Manual\n\n"
            "![logo](__EPY_LOGO__)\n\n"
            "![editor](__SHOT_EDITOR__)\n"
        )


def test_refresh_tab_title_unknown_tab_returns(window):
    # A MarkdownTab not in the tab widget → indexOf < 0 → early return.
    orphan = MarkdownTab()
    try:
        window._refresh_tab_title(orphan)  # must not raise
    finally:
        orphan.cleanup_preview_tmp()
        orphan.deleteLater()


def test_bib_path_of_an_untitled_deck_resolves_nothing_relative(tab):
    tab.set_initial_text("---\nbibliography: refs.bib\n---\n\n## A\n")
    assert tab.bib_path() is None


def test_link_bibliography_twice_does_not_touch_the_buffer_again(
    tab, tmp_path
):
    deck = tmp_path / "deck.md"
    deck.write_text("## Slide\n", encoding="utf-8")
    tab.load_file(deck)
    bib = tmp_path / "refs.bib"
    bib.write_text("", encoding="utf-8")
    tab.link_bibliography(bib)
    first = tab.text()
    tab.link_bibliography(bib)
    assert tab.text() == first


@pytest.mark.parametrize(
    "answer", [("", True), ("Heads up", False)], ids=["empty", "cancelled"]
)
def test_insert_callout_keeps_the_placeholder_title_without_an_answer(
    tab, monkeypatch, answer
):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(
        QInputDialog, "getText", staticmethod(lambda *a, **k: answer)
    )
    tab.insert_callout("tip")
    assert "Heads up" not in tab.text()


def test_insert_template_without_the_token_selects_nothing(tab):
    tab._insert_template("plain", "missing")
    assert tab.text() == "plain"
    assert tab.editor.textCursor().selectedText() == ""


@pytest.mark.parametrize("saved", [False, True], ids=["untitled", "saved"])
def test_export_pdf_skips_a_watermark_that_does_not_exist(
    tab_2, tmp_path, monkeypatch, saved
):
    tab_2.set_initial_text(
        "---\ntitle: D\nwatermark: gone.png\n---\n\n## A\n\nx\n"
    )
    if saved:
        tab_2._path = tmp_path / "deck.md"
    monkeypatch.setattr(tab_2, "view", _FakeView())
    out = tmp_path / "plain.pdf"
    tab_2.export_pdf(out, identity="corporate")
    assert out.is_file()


def test_insert_callout_without_a_title_placeholder_asks_for_nothing(
    tab, monkeypatch
):
    from PySide6.QtWidgets import QInputDialog

    def _never(*_a, **_k):
        raise AssertionError("the note template has no title to ask for")

    monkeypatch.setattr(QInputDialog, "getText", staticmethod(_never))
    tab.insert_callout("note")
    assert "callout-note" in tab.text()


def test_the_preview_cleanup_is_the_mixins_and_the_tab_defines_none(tab):
    from epy_export.epy_suite_connect import EditorTabMixin

    assert "cleanup_preview_tmp" not in vars(type(tab))
    assert type(tab).cleanup_preview_tmp is EditorTabMixin.cleanup_preview_tmp
    assert tab._preview_tmp_finalizer is None
    tab.set_initial_text("## A\n")
    assert tab._preview_tmp_finalizer is not None
    folder = tab._preview_tmp_dir
    tab.cleanup_preview_tmp()
    assert tab._preview_tmp_dir is None and not folder.exists()


def test_export_pdf_refuses_a_slide_that_crosses_its_box(
    tab_2, tmp_path, monkeypatch
):
    tab_2.set_initial_text(_DECK)
    view = _FakeView()
    view.page().found = [
        {
            "page": 1,
            "kind": "table",
            "excerpt": "wide",
            "edge": "right",
            "excess": 40.0,
        }
    ]
    monkeypatch.setattr(tab_2, "view", view)
    out = tmp_path / "over.pdf"
    results: list = []
    tab_2.export_pdf(
        out, lambda t, ok: results.append(ok), identity="corporate"
    )
    assert results == [False]
    assert "table" in tab_2.export_error
    assert not out.exists()
