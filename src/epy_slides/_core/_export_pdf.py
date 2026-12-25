"""Headless reveal.js -> PDF rendering for the scriptable API.

Encapsulates the offscreen Qt WebEngine print flow (one slide per page,
metadata + grayscale watermark stamped in) so ``SlideDeck.to_pdf`` works
without the GUI. Requires PySide6; safe to import without it (the Qt import
is deferred to call time).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from epy_export.epy_suite_connect import (
    LayoutOverflowError,
    add_metadata,
    add_watermark,
    find_pdf_overflows,
    fit_dom_elements,
    page_text_block,
    require_dom_fits,
    scale_pages_to_width,
)

from epy_slides._core._template import watermark_pdf_params

PAGE_BOX = ".pdf-page"
"""The box of one printed slide in reveal's print layout."""


def slide_min_font_pt(identity: str, meta: dict[str, str]) -> float:
    """Return the smallest size a scaled element of a slide may take.

    Args:
        identity: The identity whose layout the theme carries.
        meta: The deck's front matter, for its aspect ratio.
    """
    aspect = (meta.get("aspect-ratio") or "16:9").strip()
    format_id = "slides_43" if aspect == "4:3" else "slides"
    return page_text_block(identity, format_id)[2]


def require_printed_slides_fit(pdf_path: Path) -> None:
    """Refuse a printed deck with text or pictures off its slides.

    Drawings are left out: a theme's ornaments leave the slide by design, and
    what a slide holds was already measured before printing.

    Raises:
        LayoutOverflowError: Naming slide, element and overshoot.
    """
    found = [
        item
        for item in find_pdf_overflows(
            pdf_path, margins_mm=(0.0, 0.0, 0.0, 0.0), two_sided=False
        )
        if item.kind != "drawing"
    ]
    if found:
        raise LayoutOverflowError(str(pdf_path), found)


def _readiness_report(js: Callable[[str], object]) -> str:
    """Say which readiness signal never came up.

    Reached only on failure, so four extra JS round-trips cost nothing
    that matters, and the message is the difference between "the deck
    came out blank" and knowing whether reveal, MathJax, the diagrams
    or the per-page wrappers were the one still missing.
    """
    parts = [
        f"window.{flag}={js('window.' + flag)!r}"
        for flag in ("_reveal_done", "_mathjax_done", "_diagrams_done")
    ]
    count = js('document.querySelectorAll(".pdf-page").length')
    parts.append(f"pdf-page count={count!r}")
    parts.append(f"fonts={js('document.fonts.status')!r}")
    return "deck never became ready to print (" + ", ".join(parts) + ")"


def _remove_temp(tmp: Path, pump: Callable[[int], None]) -> None:
    """Delete the staged HTML, waiting for the engine to release it.

    On Windows the web engine can still hold the file it loaded some
    hundreds of milliseconds after the view is scheduled for deletion.
    The unlink then raises WinError 32 from inside a ``finally``, which
    REPLACES whatever the export was about to report: a real render
    failure surfaced as a file-locking error. Measured on a 3 MB deck,
    that is exactly how one blank export was reported.

    Retry briefly, then give up quietly. A leftover temporary file is
    not worth losing the outcome over.
    """
    for _ in range(20):
        try:
            tmp.unlink(missing_ok=True)
            return
        except OSError:
            pump(100)


def stamp_pdf(
    pdf_path: Path,
    meta: dict[str, str],
    *,
    base_dir: Path | None,
    fallback_title: str = "",
) -> None:
    """Stamp the optional watermark and the document metadata on a PDF.

    The single place both the scriptable API and the GUI tab finish a PDF:
    the grayscale watermark named by ``watermark:`` (when the file exists),
    then title, author, subject, keywords and the copyright notice, which
    defaults to ``(c) <year> <author>`` when the deck declares none.

    Args:
        pdf_path: PDF to stamp in place.
        meta: The deck's front matter.
        base_dir: Directory a relative ``watermark:`` resolves against.
        fallback_title: Title used when the front matter declares none.
    """
    author = meta.get("author", "").strip()
    rights = meta.get("copyright", "").strip()
    if not rights and author:
        year = meta.get("date", "")[:4].strip()
        rights = f"© {year} {author}" if year.isdigit() else f"© {author}"
    watermark = meta.get("watermark", "").strip()
    if watermark:
        mark = Path(watermark)
        if not mark.is_absolute() and base_dir is not None:
            mark = base_dir / watermark
        if mark.is_file():
            ratio, opacity = watermark_pdf_params(meta)
            add_watermark(pdf_path, mark, opacity=opacity, width_ratio=ratio)
    add_metadata(
        pdf_path,
        title=meta.get("title", "").strip() or fallback_title,
        author=author,
        subject=meta.get("subtitle", "").strip(),
        keywords=meta.get("keywords", "").strip(),
        rights=rights,
        creator="epy_slides",
        producer="epy_slides — ANM Ingeniería",
    )


def render_deck_pdf(
    source: str,
    out_path: Path,
    *,
    base_dir: Path | None,
    theme_css: str,
    identity: str,
    timeout_ms: int = 60000,
) -> None:
    """Render slide Markdown ``source`` to a one-slide-per-page PDF.

    Raises:
        RuntimeError: When the deck never became ready or did not print.
        LayoutOverflowError: When anything crosses its slide, naming the
            slide, the element and the overshoot; no PDF is left behind.
    """
    from epy_export.epy_suite_connect import (  # noqa: PLC0415
        parse_front_matter,
    )
    from PySide6.QtCore import (  # noqa: PLC0415
        QElapsedTimer,
        QEventLoop,
        QMarginsF,
        QSizeF,
        Qt,
        QUrl,
    )
    from PySide6.QtGui import QPageLayout, QPageSize  # noqa: PLC0415
    from PySide6.QtWebEngineCore import (  # noqa: PLC0415
        QWebEnginePage,
        QWebEngineProfile,
    )
    from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: PLC0415
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    from epy_slides._core._renderer import render_revealjs  # noqa: PLC0415

    meta = parse_front_matter(source)
    aspect = (meta.get("aspect-ratio") or "16:9").strip()
    # Match reveal's PDF page pixel size at 96 px/inch (960x540 / 960x720).
    width_in, height_in = (10.0, 7.5) if aspect == "4:3" else (10.0, 5.625)
    # The 16:9 page reveal produces reads small next to a PowerPoint deck;
    # after printing, scale the vector PDF to the 13.333 in widescreen width
    # (crisp — it is vector). 4:3 already prints at the 10x7.5 in PowerPoint
    # size, so it is left as-is.
    pdf_target_w = None if aspect == "4:3" else 13.333

    app = QApplication.instance() or QApplication([])
    html = render_revealjs(
        source, base_dir=base_dir, theme_css=theme_css, for_export=True
    )
    tmp = out_path.with_suffix(".tmp.html")
    tmp.write_text(html, encoding="utf-8")

    # One off-the-record profile and page per render: nothing is cached on
    # disk, no cookie or storage outlives the export, and a render never
    # sees what an earlier one left in the shared default profile.
    profile = QWebEngineProfile()
    page = QWebEnginePage(profile)
    view = QWebEngineView()
    view.setPage(page)
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    view.resize(960, 700)
    view.show()

    size = QPageSize(
        QSizeF(width_in, height_in),
        QPageSize.Unit.Inch,
        "slide",
        QPageSize.SizeMatchPolicy.ExactMatch,
    )
    layout = QPageLayout(
        size,
        QPageLayout.Orientation.Portrait,
        QMarginsF(0, 0, 0, 0),
        QPageLayout.Unit.Inch,
    )

    state = {"printed": False, "ok": False}

    def pump(ms: int) -> None:
        timer = QElapsedTimer()
        timer.start()
        while timer.elapsed() < ms:
            app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)

    def js(expr: str, wait_ms: int = 4000) -> object:
        box: dict[str, object] = {"v": None}
        page.runJavaScript(expr, lambda v: box.__setitem__("v", v))
        timer = QElapsedTimer()
        timer.start()
        while box["v"] is None and timer.elapsed() < wait_ms:
            app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
        return box["v"]

    try:
        loaded = {"ok": False}
        view.loadFinished.connect(lambda ok: loaded.__setitem__("ok", ok))
        url = QUrl.fromLocalFile(str(tmp.resolve()))
        url.setQuery("print-pdf")
        view.load(url)
        # A clock per wait. One shared clock made every later budget the
        # leftover of the earlier stage, so a slow load bought the
        # readiness wait nothing -- and what that produces is a blank
        # deck reported as a success, which is the failure below.
        load_clock = QElapsedTimer()
        load_clock.start()
        while not loaded["ok"] and load_clock.elapsed() < timeout_ms:
            app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
        # In print-pdf mode the flags flip true as soon as reveal initialises,
        # but the per-page .pdf-page wrappers are built one frame later — wait
        # for them too, or the print captures a single blank page.
        ready_js = (
            "window._reveal_done === true && window._mathjax_done === true"
            " && window._diagrams_done === true"
            " && document.fonts.status === 'loaded'"
            " && document.querySelectorAll('.pdf-page').length > 0"
        )
        ready_clock = QElapsedTimer()
        ready_clock.start()
        while js(ready_js) is not True and ready_clock.elapsed() < timeout_ms:
            pump(150)
        # An ASSERTION, not a wait. Measured: with the readiness wait
        # given no budget, reveal reports nothing, .pdf-page count is 0,
        # the print goes ahead and Chromium reports SUCCESS -- because
        # printing nothing is a successful print. The check below cannot
        # tell that apart, so a one-page blank deck shipped as done.
        if js(ready_js) is not True:
            raise RuntimeError(_readiness_report(js))
        pump(200)

        # Measuring a long deck takes longer than reading a flag.
        def measure(expr: str) -> object:
            return js(expr, timeout_ms)

        fit_dom_elements(
            measure, PAGE_BOX, min_font_pt=slide_min_font_pt(identity, meta)
        )
        require_dom_fits(measure, PAGE_BOX, source=out_path.name)

        def on_printed(_p: str, ok: bool) -> None:
            state["ok"] = ok
            state["printed"] = True

        page.pdfPrintingFinished.connect(on_printed)
        page.printToPdf(str(out_path), layout)
        print_clock = QElapsedTimer()
        print_clock.start()
        while (
            not state["printed"] and print_clock.elapsed() < timeout_ms + 10000
        ):
            app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
    finally:
        # The profile must outlive its page, and the page its view's use.
        view.deleteLater()
        page.deleteLater()
        profile.deleteLater()
        pump(20)
        _remove_temp(tmp, pump)

    if not (state["ok"] and out_path.exists()):
        raise RuntimeError("PDF export failed (reveal/print did not complete)")

    if pdf_target_w is not None:
        scale_pages_to_width(out_path, pdf_target_w)

    stamp_pdf(out_path, meta, base_dir=base_dir)
    try:
        require_printed_slides_fit(out_path)
    except RuntimeError:
        out_path.unlink()
        raise
