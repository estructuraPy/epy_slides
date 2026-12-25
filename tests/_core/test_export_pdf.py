from __future__ import annotations

import ast
import json
import re
import struct
import zlib
from pathlib import Path

import fitz
import pytest

from epy_slides._core import _export_pdf
from epy_slides._core import _slide_types as _types
from epy_slides.deck import SlideDeck

SRC = Path(__file__).resolve().parents[2] / "src"


REQUIRED = {
    "add_metadata": {"creator", "producer"},
}


"""Function name -> keywords it will not default for the caller."""


def _calls(tree: ast.AST) -> list[ast.Call]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


def _called_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def test_every_stamping_call_passes_the_keywords_it_must() -> None:
    missing: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for call in _calls(tree):
            name = _called_name(call)
            needed = REQUIRED.get(name)
            if needed is None:
                continue
            given = {kw.arg for kw in call.keywords if kw.arg}
            absent = needed - given
            if absent:
                where = path.relative_to(SRC)
                missing.append(
                    f"{where}:{call.lineno} calls {name} without "
                    f"{', '.join(sorted(absent))}"
                )
    assert not missing, "\n".join(missing)


def test_the_check_can_actually_see_a_missing_keyword() -> None:
    # The control. Without it, a walker that found no calls at all --
    # a wrong root, a changed attribute shape -- would pass the test
    # above forever while checking nothing.
    tree = ast.parse("stamp.add_metadata(path, title='t', creator='c')")
    call = _calls(tree)[0]
    given = {kw.arg for kw in call.keywords if kw.arg}
    assert REQUIRED["add_metadata"] - given == {"producer"}


def test_the_check_actually_reaches_the_real_call_sites() -> None:
    # The second control: prove the walk FINDS the calls it is meant to
    # guard. A green run over zero call sites is not a green run.
    found = 0
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        found += sum(
            1 for call in _calls(tree) if _called_name(call) in REQUIRED
        )
    assert found == 1, f"expected the one stamping call site, saw {found}"


def _write_real_pdf(path: str) -> None:
    """Write a tiny one-page PDF with PyMuPDF."""
    with fitz.open() as doc:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 120), "Slide body")
        doc.save(str(path))


def _dom_answer(expr, otherwise, found=()):
    """Answer the fitting and overflow probes as a page that fits would."""
    if "scaled" in expr:
        return 0
    if "JSON.stringify" in expr:
        return json.dumps({"pages": 1, "found": list(found)})
    return otherwise


_CROSSING = {
    "page": 1,
    "kind": "table",
    "excerpt": "wide",
    "edge": "right",
    "excess": 40.0,
}


class _FakeSignal:
    """A minimal Qt-signal stand-in that stores the connected slot."""

    def __init__(self) -> None:
        self.slot = None

    def connect(self, slot, *args, **kwargs) -> None:
        self.slot = slot

    def disconnect(self, slot) -> None:
        """Drop ``slot`` the way a Qt signal does, so retries behave alike."""
        if self.slot == slot:
            self.slot = None


class _FakePage:
    """Fake QWebEnginePage: synchronous JS + an in-process printToPdf."""

    def __init__(self) -> None:
        self.pdfPrintingFinished = _FakeSignal()  # noqa: N815 (Qt name)

    def runJavaScript(self, expr, callback) -> None:  # noqa: N802
        # The readiness probe and any other JS resolve to True at once.
        callback(_dom_answer(expr, True))

    def printToPdf(self, path, _layout) -> None:  # noqa: N802
        _write_real_pdf(path)
        if self.pdfPrintingFinished.slot is not None:
            self.pdfPrintingFinished.slot(path, True)

    def deleteLater(self) -> None:  # noqa: N802
        self.deleted = True


class _FakeProfile:
    """Fake off-the-record QWebEngineProfile."""

    deleted = False

    def deleteLater(self) -> None:  # noqa: N802
        self.deleted = True


def _patch_core(monkeypatch, page) -> None:
    """Make ``QWebEnginePage(profile)`` hand back the fakes' ``page``."""
    from PySide6 import QtWebEngineCore

    monkeypatch.setattr(QtWebEngineCore, "QWebEngineProfile", _FakeProfile)
    monkeypatch.setattr(
        QtWebEngineCore, "QWebEnginePage", lambda _profile: page
    )


class _FakeView:
    """Fake QWebEngineView that fires loadFinished immediately on load."""

    def __init__(self) -> None:
        self.loadFinished = _FakeSignal()  # noqa: N815 (Qt name)
        self._page = _FakePage()
        self._deleted = False

    def setAttribute(self, *_a, **_k) -> None:  # noqa: N802
        pass

    def resize(self, *_a) -> None:
        pass

    def show(self) -> None:
        pass

    def setPage(self, _page) -> None:  # noqa: N802
        pass

    def page(self):
        return self._page

    def load(self, _url) -> None:
        if self.loadFinished.slot is not None:
            self.loadFinished.slot(True)

    def deleteLater(self) -> None:  # noqa: N802
        self._deleted = True


class _FakeApp:
    """Fake QApplication: processEvents is a no-op so the pumps exit fast."""

    def __init__(self, *_a, **_k) -> None:
        pass

    def processEvents(self, *_a, **_k) -> None:  # noqa: N802
        pass


class _DeferredApp:
    """Fake QApplication whose processEvents drains one queued action.

    The view enqueues its signal/JS resolutions instead of firing them
    synchronously, so the ``while ... processEvents`` polling loops in
    :func:`render_deck_pdf` actually iterate at least once each.
    """

    def __init__(self, *_a, **_k) -> None:
        self.queue: list = []

    def processEvents(self, *_a, **_k) -> None:  # noqa: N802
        if self.queue:
            self.queue.pop(0)()


class _DeferredPage:
    """Page whose JS first returns ``None`` then ``True`` via the queue."""

    def __init__(self, app: _DeferredApp) -> None:
        self.app = app
        self.pdfPrintingFinished = _FakeSignal()  # noqa: N815 (Qt name)
        self._ready_calls = 0

    def runJavaScript(self, expr, callback) -> None:  # noqa: N802
        # Every probe defers its result by one processEvents so the js()
        # poll-loop body runs at least once. The readiness probe reports
        # "not ready" on the first poll so the outer readiness loop body
        # (pump) executes too, then becomes ready.
        if "_reveal_done" in expr:
            self._ready_calls += 1
            value = self._ready_calls >= 2
        else:
            value = _dom_answer(expr, True)
        self.app.queue.append(lambda: callback(value))

    def printToPdf(self, path, _layout) -> None:  # noqa: N802
        # Defer the finished signal so the print-wait loop body executes.
        def finish() -> None:
            _write_real_pdf(path)
            if self.pdfPrintingFinished.slot is not None:
                self.pdfPrintingFinished.slot(path, True)

        self.app.queue.append(finish)

    def deleteLater(self) -> None:  # noqa: N802
        self.deleted = True


class _DeferredView:
    """View that defers loadFinished so the load-wait loop body runs."""

    def __init__(self, app: _DeferredApp) -> None:
        self.app = app
        self.loadFinished = _FakeSignal()  # noqa: N815 (Qt name)
        self._page = _DeferredPage(app)

    def setAttribute(self, *_a, **_k) -> None:  # noqa: N802
        pass

    def resize(self, *_a) -> None:
        pass

    def show(self) -> None:
        pass

    def setPage(self, _page) -> None:  # noqa: N802
        pass

    def page(self):
        return self._page

    def load(self, _url) -> None:
        def fire() -> None:
            if self.loadFinished.slot is not None:
                self.loadFinished.slot(True)

        self.app.queue.append(fire)

    def deleteLater(self) -> None:  # noqa: N802
        pass


@pytest.fixture
def patched_qt(monkeypatch):
    """Patch the Qt classes used by ``render_deck_pdf`` to fakes."""
    from PySide6 import QtWebEngineWidgets, QtWidgets

    view = _FakeView()
    monkeypatch.setattr(
        QtWebEngineWidgets, "QWebEngineView", lambda *a, **k: view
    )
    monkeypatch.setattr(
        QtWidgets.QApplication, "instance", staticmethod(lambda: _FakeApp())
    )
    _patch_core(monkeypatch, view.page())
    return view


_DECK = (
    "---\ntitle: Export Deck\nauthor: ANM\nsubtitle: Sub\n"
    "copyright: (c) ANM\n---\n\n## One\n\n- a\n\n## Two\n\ntext\n"
)


def test_render_deck_pdf_writes_pdf_and_stamps_metadata(
    qapp, patched_qt, tmp_path
):
    out = tmp_path / "deck.pdf"
    _export_pdf.render_deck_pdf(
        _DECK,
        out,
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=2000,
    )
    assert out.is_file()

    with fitz.open(str(out)) as doc:
        meta = doc.metadata
    assert meta
    assert meta["title"] == "Export Deck"
    assert meta["author"] == "ANM"


def test_render_deck_pdf_4x3_aspect_ratio(qapp, patched_qt, tmp_path):
    # The 4:3 branch picks a 10x7.5in page; only the page-size selection
    # differs, so assert the export still produces a readable PDF.
    deck = '---\ntitle: Wide\naspect-ratio: "4:3"\n---\n\n## A\n\nx\n'
    out = tmp_path / "fourthree.pdf"
    _export_pdf.render_deck_pdf(
        deck,
        out,
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=2000,
    )
    assert out.is_file()


def test_render_deck_pdf_applies_watermark(qapp, patched_qt, tmp_path):
    # A resolvable watermark file drives the add_watermark branch.
    from PIL import Image

    wm = tmp_path / "wm.png"
    Image.new("RGBA", (8, 8), (200, 0, 0, 128)).save(wm)
    deck = "---\ntitle: Marked\nwatermark: wm.png\n---\n\n## A\n\nx\n"
    out = tmp_path / "marked.pdf"
    _export_pdf.render_deck_pdf(
        deck,
        out,
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=2000,
    )
    assert out.is_file()


def test_render_deck_pdf_raises_when_print_fails(qapp, monkeypatch, tmp_path):
    # A page whose printToPdf never reports success must raise RuntimeError.
    from PySide6 import QtWebEngineWidgets, QtWidgets

    class _FailPage(_FakePage):
        def printToPdf(self, path, _layout) -> None:  # noqa: N802
            if self.pdfPrintingFinished.slot is not None:
                self.pdfPrintingFinished.slot(path, False)

    class _FailView(_FakeView):
        def __init__(self) -> None:
            super().__init__()
            self._page = _FailPage()

    fail_view = _FailView()
    monkeypatch.setattr(
        QtWebEngineWidgets, "QWebEngineView", lambda *a, **k: fail_view
    )
    _patch_core(monkeypatch, fail_view.page())
    monkeypatch.setattr(
        QtWidgets.QApplication, "instance", staticmethod(lambda: _FakeApp())
    )
    out = tmp_path / "nope.pdf"
    with pytest.raises(RuntimeError):
        _export_pdf.render_deck_pdf(
            _DECK,
            out,
            base_dir=tmp_path,
            theme_css="",
            identity="corporate",
            timeout_ms=200,
        )


def test_render_deck_pdf_drives_polling_loops(qapp, monkeypatch, tmp_path):
    # Drive the asynchronous poll loops: the deferred view resolves its
    # load/JS/print signals only on processEvents, so every ``while ...
    # processEvents`` body iterates at least once before completing.
    from PySide6 import QtWebEngineWidgets, QtWidgets

    app = _DeferredApp()
    view = _DeferredView(app)
    monkeypatch.setattr(
        QtWebEngineWidgets, "QWebEngineView", lambda *a, **k: view
    )
    _patch_core(monkeypatch, view.page())
    monkeypatch.setattr(
        QtWidgets.QApplication, "instance", staticmethod(lambda: app)
    )
    out = tmp_path / "polled.pdf"
    _export_pdf.render_deck_pdf(
        _DECK,
        out,
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=5000,
    )
    assert out.is_file()


def test_render_deck_pdf_constructs_app_when_none(qapp, monkeypatch, tmp_path):
    # When QApplication.instance() is None the function constructs one;
    # patch the class to a fake so no second real app is created.
    from PySide6 import QtWebEngineWidgets, QtWidgets

    view = _FakeView()
    monkeypatch.setattr(
        QtWebEngineWidgets, "QWebEngineView", lambda *a, **k: view
    )
    _patch_core(monkeypatch, view.page())

    class _FakeAppClass(_FakeApp):
        @staticmethod
        def instance():
            return None

    monkeypatch.setattr(QtWidgets, "QApplication", _FakeAppClass)
    out = tmp_path / "made.pdf"
    _export_pdf.render_deck_pdf(
        _DECK,
        out,
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=2000,
    )
    assert out.is_file()


class _NeverReadyPage(_FakePage):
    """A page whose readiness probe never comes up.

    What the real engine does under load: reveal has not run, so the
    per-page wrappers do not exist yet and the deck has nothing on it.
    """

    def __init__(self) -> None:
        super().__init__()
        self.print_calls = 0

    def runJavaScript(self, expr, callback) -> None:  # noqa: N802
        if "_reveal_done" in expr and "pdf-page" in expr:
            callback(False)
        elif "pdf-page" in expr:
            callback(0)
        elif "window._" in expr:
            callback("")
        else:
            callback(True)

    def printToPdf(self, path, _layout) -> None:  # noqa: N802
        self.print_calls += 1
        super().printToPdf(path, _layout)


def _never_ready(monkeypatch) -> _NeverReadyPage:
    """Wire a view whose deck never becomes printable."""
    from PySide6 import QtWebEngineWidgets, QtWidgets

    page = _NeverReadyPage()

    class _View(_FakeView):
        def __init__(self) -> None:
            super().__init__()
            self._page = page

    monkeypatch.setattr(
        QtWebEngineWidgets, "QWebEngineView", lambda *a, **k: _View()
    )
    _patch_core(monkeypatch, page)
    monkeypatch.setattr(
        QtWidgets.QApplication, "instance", staticmethod(lambda: _FakeApp())
    )
    return page


def test_a_deck_that_never_becomes_ready_is_never_printed(
    qapp, monkeypatch, tmp_path
):
    # Measured against the real engine before this guard existed: with
    # the readiness wait given no budget, reveal reported nothing, the
    # .pdf-page count was 0, the print went ahead anyway and Chromium
    # reported SUCCESS -- printing nothing IS a successful print. The
    # exit check could not tell that apart, so a one-page blank deck
    # shipped as done. The guarantee is that printToPdf is not reached.
    page = _never_ready(monkeypatch)
    out = tmp_path / "blank.pdf"
    with pytest.raises(RuntimeError):
        _export_pdf.render_deck_pdf(
            _DECK,
            out,
            base_dir=tmp_path,
            theme_css="",
            identity="corporate",
            timeout_ms=200,
        )
    assert page.print_calls == 0, "a deck with no slides was printed"
    assert not out.exists()


def test_the_failure_names_which_signal_was_missing(
    qapp, monkeypatch, tmp_path
):
    # "PDF export failed" does not say whether reveal, MathJax, the
    # diagrams or the page wrappers were the one still missing, and the
    # PDF is gone by the time anyone looks.
    _never_ready(monkeypatch)
    with pytest.raises(RuntimeError) as raised:
        _export_pdf.render_deck_pdf(
            _DECK,
            tmp_path / "blank.pdf",
            base_dir=tmp_path,
            theme_css="",
            identity="corporate",
            timeout_ms=200,
        )
    message = str(raised.value)
    assert "pdf-page count=0" in message
    assert "_reveal_done" in message


def test_the_deck_waits_for_its_fonts_before_printing(
    qapp, monkeypatch, tmp_path
):
    # Printing while a face is still loading prints the fallback face.
    seen: list[str] = []
    probes: list[str] = []

    class _Page(_FakePage):
        def runJavaScript(self, expr, callback) -> None:  # noqa: N802
            probes.append(expr)
            callback(_dom_answer(expr, True))

    page = _Page()

    class _View(_FakeView):
        def __init__(self) -> None:
            super().__init__()
            self._page = page

    from PySide6 import QtWebEngineWidgets, QtWidgets

    monkeypatch.setattr(
        QtWebEngineWidgets, "QWebEngineView", lambda *a, **k: _View()
    )
    monkeypatch.setattr(
        QtWidgets.QApplication, "instance", staticmethod(lambda: _FakeApp())
    )
    _patch_core(monkeypatch, page)
    _export_pdf.render_deck_pdf(
        _DECK,
        tmp_path / "f.pdf",
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=2000,
    )
    seen.extend(p for p in probes if "document.fonts.status" in p)
    assert seen, "readiness never asked whether the fonts were loaded"
    assert "'loaded'" in seen[0]


def test_each_render_gets_its_own_off_the_record_profile(
    qapp, monkeypatch, tmp_path
):
    # A shared default profile keeps a disk cache and storage between
    # renders; the profile built here has no name, which is what makes it
    # off the record, and it is released with the page after the render.
    from PySide6 import QtWebEngineCore, QtWebEngineWidgets, QtWidgets

    built: list[tuple] = []
    profiles: list[_FakeProfile] = []
    view = _FakeView()

    def make_profile(*args):
        built.append(args)
        profiles.append(_FakeProfile())
        return profiles[-1]

    monkeypatch.setattr(QtWebEngineCore, "QWebEngineProfile", make_profile)
    monkeypatch.setattr(
        QtWebEngineCore, "QWebEnginePage", lambda _profile: view.page()
    )
    monkeypatch.setattr(
        QtWebEngineWidgets, "QWebEngineView", lambda *a, **k: view
    )
    monkeypatch.setattr(
        QtWidgets.QApplication, "instance", staticmethod(lambda: _FakeApp())
    )
    _export_pdf.render_deck_pdf(
        _DECK,
        tmp_path / "p.pdf",
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=2000,
    )
    assert built == [()], "the profile must be built without a name"
    assert profiles[0].deleted
    assert view.page().deleted


def test_a_ready_deck_is_still_printed(qapp, patched_qt, tmp_path):
    # The control. Without it, raising unconditionally satisfies both
    # tests above and retires the export.
    out = tmp_path / "ready.pdf"
    _export_pdf.render_deck_pdf(
        _DECK,
        out,
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=2000,
    )
    assert out.is_file()


def test_a_held_temporary_file_does_not_replace_the_outcome(
    qapp, monkeypatch, tmp_path
):
    # On Windows the engine can still hold the HTML it loaded when the
    # unlink runs, and an OSError raised inside a finally REPLACES what
    # the export was about to report. Measured on a 3 MB deck: a blank
    # render surfaced as WinError 32, which sends the reader looking for
    # a file-locking problem that is not the defect.
    from pathlib import Path as _Path

    _never_ready(monkeypatch)

    def _locked(self, missing_ok=False):
        raise OSError(32, "held by another process")

    monkeypatch.setattr(_Path, "unlink", _locked)
    with pytest.raises(RuntimeError) as raised:
        _export_pdf.render_deck_pdf(
            _DECK,
            tmp_path / "blank.pdf",
            base_dir=tmp_path,
            theme_css="",
            identity="corporate",
            timeout_ms=200,
        )
    assert "never became ready" in str(raised.value)


def test_the_temporary_file_is_removed_when_it_can_be(tmp_path):
    staged = tmp_path / "deck.tmp.html"
    staged.write_text("x", encoding="utf-8")
    _export_pdf._remove_temp(staged, lambda _ms: None)
    assert not staged.exists()


@pytest.mark.parametrize(
    "absolute", [True, False], ids=["absolute", "missing"]
)
def test_render_deck_pdf_watermark_path_variants(
    qapp, patched_qt, tmp_path, absolute
):
    """An absolute watermark is used as given; a missing file is skipped."""
    from PIL import Image

    wm = tmp_path / "wm.png"
    Image.new("RGBA", (8, 8), (200, 0, 0, 128)).save(wm)
    value = str(wm) if absolute else "no_such_mark.png"
    deck = f"---\ntitle: Marked\nwatermark: '{value}'\n---\n\n## A\n\nx\n"
    out = tmp_path / "marked.pdf"
    _export_pdf.render_deck_pdf(
        deck,
        out,
        base_dir=tmp_path,
        theme_css="",
        identity="corporate",
        timeout_ms=2000,
    )
    assert out.is_file()


@pytest.mark.parametrize(
    ("meta", "rights"),
    [
        ({"author": "Ada", "date": "2026-01-02"}, "© 2026 Ada"),
        ({"author": "Ada", "date": "soon"}, "© Ada"),
        ({"author": "Ada", "copyright": "© Own"}, "© Own"),
        ({}, ""),
    ],
    ids=["dated", "undated", "declared", "anonymous"],
)
def test_stamp_pdf_derives_the_copyright_notice(
    tmp_path, monkeypatch, meta, rights
):
    seen: dict[str, str] = {}
    monkeypatch.setattr(
        _export_pdf, "add_metadata", lambda _p, **kw: seen.update(kw)
    )
    _export_pdf.stamp_pdf(
        tmp_path / "x.pdf", meta, base_dir=None, fallback_title="Fallback"
    )
    assert seen["rights"] == rights
    assert seen["title"] == "Fallback"


# --------------------------------------------------------------------------
# Every slide type, rendered for real: where each region lands on its page.
# --------------------------------------------------------------------------
_TEXT_KINDS = {"text", "card", "caption", "list", "heading", "quote"}


def _png_bytes() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return (
            struct.pack(">I", len(data))
            + body
            + struct.pack(">I", zlib.crc32(body))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 40, 8, 2, 0, 0, 0))
        + chunk(
            b"IDAT",
            zlib.compress((b"\x00" + b"\x5a\x82\xaa" * 64) * 40),
        )
        + chunk(b"IEND", b"")
    )


def _all_types_source() -> str:
    parts = [
        "---\ntitle: All types\nsubtitle: A specimen\nlang: en\nbrand: B\n"
        "project-code: P\nshort-title: S\n---\n"
    ]
    for slide in _types.types().values():
        if not slide.generated:
            parts.append(
                _types.skeleton(slide.id, {"title": slide.label["en"]})
            )
    return "\n".join(parts)


def _words_at(page) -> list[tuple[str, float, float]]:
    """Return ``(word, x%, y% from the top)`` for every word of a page."""
    width, height = page.rect.width, page.rect.height
    return [
        (
            re.sub(r"[^a-z]", "", word.lower()),
            x0 / width * 100.0,
            y0 / height * 100.0,
        )
        for x0, y0, _x1, _y1, word, *_rest in page.get_text("words")
    ]


@pytest.fixture(scope="module")
def all_types_pdf(qapp, tmp_path_factory):
    folder = tmp_path_factory.mktemp("pdf_types")
    (folder / "figures").mkdir()
    for name in ("image", "portrait"):
        (folder / "figures" / f"{name}.png").write_bytes(_png_bytes())
    source = folder / "deck.md"
    source.write_text(_all_types_source(), encoding="utf-8")
    out = SlideDeck.from_file(source, theme="corporate").to_pdf(
        folder / "deck.pdf"
    )
    return fitz.open(str(out))


def _squash(text: str) -> str:
    """Lower-case letters only: a tracked heading prints as spaced capitals."""
    return re.sub(r"[^a-z]", "", text.lower())


def _page_of(document, title: str):
    for page in document:
        if _squash(title) in _squash(page.get_text()):
            return page
    raise AssertionError(f"no page carries {title!r}")


@pytest.mark.parametrize(
    "slide",
    [s for s in _types.types().values() if not s.generated],
    ids=lambda s: s.id,
)
def test_each_type_prints_its_regions_where_the_catalogue_puts_them(
    all_types_pdf, slide
):
    page = _page_of(all_types_pdf, slide.label["en"])
    runs = _words_at(page)
    tolerance = _types.metric("region_tolerance_pct")
    for region in slide.regions:
        if region.kind not in _TEXT_KINDS or region.id == "title":
            continue
        probe = re.findall(r"[A-Za-z]{4,}", region.placeholder["en"])
        if not probe:
            continue  # a formula or number: no word to look for
        hits = [(x, y) for w, x, y in runs if w == probe[0].lower()]
        assert hits, (slide.id, region.id, probe[0])
        if slide.placement != "grid":
            continue  # flow types are placed by the document flow
        x0, y0, w, h = region.rect
        assert any(
            x0 - tolerance <= x <= x0 + w + tolerance
            and y0 - tolerance <= y <= y0 + h + tolerance
            for x, y in hits
        ), (slide.id, region.id, region.rect, hits)


def test_the_title_page_prints_the_deck_properties(all_types_pdf):
    text = all_types_pdf[0].get_text()
    assert "All types" in text and "A specimen" in text


def test_a_slide_that_crosses_its_box_is_refused_and_not_printed(
    qapp, patched_qt, tmp_path
):
    patched_qt.page().runJavaScript = lambda expr, callback: callback(
        _dom_answer(expr, True, [_CROSSING])
    )
    out = tmp_path / "deck.pdf"
    with pytest.raises(RuntimeError, match="table"):
        _export_pdf.render_deck_pdf(
            _DECK,
            out,
            base_dir=tmp_path,
            theme_css="",
            identity="corporate",
            timeout_ms=2000,
        )
    assert not out.exists()


def test_a_printed_page_that_leaves_the_sheet_is_not_left_behind(
    qapp, patched_qt, tmp_path, monkeypatch
):
    def refuse(*_a, **_k):
        raise RuntimeError("off the sheet")

    monkeypatch.setattr(_export_pdf, "require_printed_slides_fit", refuse)
    out = tmp_path / "deck.pdf"
    with pytest.raises(RuntimeError, match="off the sheet"):
        _export_pdf.render_deck_pdf(
            _DECK,
            out,
            base_dir=tmp_path,
            theme_css="",
            identity="corporate",
            timeout_ms=2000,
        )
    assert not out.exists()


@pytest.mark.parametrize("aspect", ["16:9", "4:3"])
def test_the_smallest_slide_size_comes_from_the_layout(aspect):
    size = _export_pdf.slide_min_font_pt("corporate", {"aspect-ratio": aspect})
    assert size > 0


@pytest.mark.parametrize(
    ("draw", "refused"),
    [("text", True), ("ornament", False)],
)
def test_a_printed_slide_refuses_text_off_it_but_not_an_ornament(
    tmp_path, draw, refused
):
    out = tmp_path / "s.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=720, height=405)
        if draw == "text":
            page.insert_text((690, 100), "runs off the slide", fontsize=20)
        else:
            page.draw_circle((720, 0), 90, fill=(0.5, 0.5, 0.5))
        doc.save(out)
    if refused:
        with pytest.raises(RuntimeError, match="overflow"):
            _export_pdf.require_printed_slides_fit(out)
    else:
        _export_pdf.require_printed_slides_fit(out)
