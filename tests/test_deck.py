from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from epy_slides import SlideDeck


class TestSlideDeckMethods:
    _REQUIRED_METHODS = ["to_html", "to_pptx", "to_pdf"]
    _REQUIRED_CLASSMETHODS = ["from_file"]

    def test_required_methods_present(self):
        from epy_slides import SlideDeck

        for method in self._REQUIRED_METHODS:
            assert hasattr(SlideDeck, method), f"SlideDeck missing: {method!r}"

    def test_required_methods_callable(self):
        from epy_slides import SlideDeck

        for method in self._REQUIRED_METHODS:
            assert callable(getattr(SlideDeck, method)), (
                f"{method!r} is not callable"
            )

    def test_required_classmethods_present(self):
        from epy_slides import SlideDeck

        for method in self._REQUIRED_CLASSMETHODS:
            assert callable(getattr(SlideDeck, method)), (
                f"SlideDeck.{method!r} is not callable"
            )


class TestSlideDeckInit:
    def test_default_theme_is_corporate(self):
        from epy_slides import SlideDeck

        deck = SlideDeck("# Slide 1\n\nBody")
        assert deck.theme_id == "corporate"

    def test_custom_theme_stored(self):
        from epy_slides import SlideDeck

        deck = SlideDeck("# Slide 1\n\nBody", theme="minimal")
        assert deck.theme_id == "minimal"

    def test_source_stored(self):
        from epy_slides import SlideDeck

        deck = SlideDeck("# Slide 1\n\nBody")
        assert deck.source == "# Slide 1\n\nBody"

    def test_from_file_reads_content(self, tmp_path):
        from epy_slides import SlideDeck

        md_file = tmp_path / "sample.md"
        md_file.write_text("# Slide 1\n\nBody", encoding="utf-8")
        deck = SlideDeck.from_file(md_file)
        assert deck.source == "# Slide 1\n\nBody"
        assert deck.base_dir == md_file.parent


_DECK = "---\ntitle: Facade Deck\n---\n\n## One\n\n- a\n\n## Two\n\ntext\n"


def test_init_keeps_source_and_theme():
    deck = SlideDeck(_DECK, theme="scientific")
    assert deck.source == _DECK
    assert deck.theme_id == "scientific"
    assert deck.base_dir is None


def test_from_file_reads_text_and_sets_base_dir(tmp_path):
    md = tmp_path / "talk.md"
    md.write_text(_DECK, encoding="utf-8")
    deck = SlideDeck.from_file(md, theme="minimal")
    assert deck.source == _DECK
    assert deck.base_dir == tmp_path
    assert deck.theme_id == "minimal"


def test_from_file_accepts_str_path(tmp_path):
    md = tmp_path / "talk.md"
    md.write_text(_DECK, encoding="utf-8")
    deck = SlideDeck.from_file(str(md))
    assert deck.source == _DECK
    # Default theme is corporate.
    assert deck.theme_id == "corporate"


def test_theme_css_is_reveal_css_for_theme(qapp):
    deck = SlideDeck(_DECK, theme="corporate")
    css = deck._theme_css()
    assert "--r-background-color" in css
    assert "--r-main-color" in css


def test_to_html_writes_standalone_reveal_deck(qapp, tmp_path):
    out = tmp_path / "talk.html"
    result = SlideDeck(_DECK).to_html(out)
    assert result == out
    assert out.is_file()
    html = out.read_text(encoding="utf-8")
    assert '<div class="reveal">' in html
    assert "new Reveal(" in html
    assert "<title>Facade Deck</title>" in html


def test_to_html_continuous_mode(qapp, tmp_path):
    out = tmp_path / "scroll.html"
    SlideDeck(_DECK).to_html(out, continuous=True)
    html = out.read_text(encoding="utf-8")
    # Continuous (scroll) view is requested in the reveal config.
    assert "scroll" in html.lower()


def test_to_pptx_writes_real_powerpoint(qapp, tmp_path):
    out = tmp_path / "talk.pptx"
    result = SlideDeck(_DECK).to_pptx(out)
    assert result == out
    assert out.is_file()
    # A .pptx is an OOXML zip: it must start with the PK zip signature.
    assert out.read_bytes()[:2] == b"PK"


def test_to_pdf_delegates_to_render_deck_pdf(qapp, tmp_path, monkeypatch):
    # to_pdf must forward source/out/base_dir/theme_css/timeout to the
    # headless renderer (the real Chromium print is mocked at the boundary).
    captured: dict = {}

    def fake_render(
        source, out, *, base_dir, theme_css, identity, timeout_ms
    ):
        captured.update(
            source=source,
            out=out,
            base_dir=base_dir,
            theme_css=theme_css,
            identity=identity,
            timeout_ms=timeout_ms,
        )
        Path(out).write_bytes(b"%PDF-1.4\n")

    monkeypatch.setattr(
        "epy_slides._core._export_pdf.render_deck_pdf", fake_render
    )
    out = tmp_path / "deck.pdf"
    result = SlideDeck(_DECK, base_dir=tmp_path, theme="minimal").to_pdf(
        out, timeout_ms=1234
    )
    assert result == out
    assert captured["source"] == _DECK
    assert captured["out"] == out
    assert captured["base_dir"] == tmp_path
    assert captured["timeout_ms"] == 1234
    assert captured["identity"] == "minimal"
    # The theme CSS for "minimal" is resolved and passed through.
    assert "--r-background-color" in captured["theme_css"]


def test_to_pptx_respects_resource_path(qapp, tmp_path):
    # base_dir is forwarded so relative image paths resolve; the export
    # must still succeed when an image fence references a local file.
    img = tmp_path / "pic.png"
    # 1x1 transparent PNG.
    img.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010806"
            "0000001f15c4890000000d49444154789c6360000002000100"
            "05fe02fea7e1c5a40000000049454e44ae426082"
        )
    )
    src = "## Slide\n\n![cap](pic.png)\n"
    out = tmp_path / "withimg.pptx"
    SlideDeck(src, base_dir=tmp_path).to_pptx(out)
    assert out.is_file()
    assert out.read_bytes()[:2] == b"PK"


_DECK_2 = "---\ntitle: Deck\n---\n\n## One\n\ntext\n"


class TestSlideDeckConstruction:
    def test_default_theme_is_corporate(self):
        assert SlideDeck(_DECK_2).theme_id == "corporate"

    def test_from_file_reads_and_sets_base_dir(self, tmp_path):
        md = tmp_path / "talk.md"
        md.write_text(_DECK_2, encoding="utf-8")
        deck = SlideDeck.from_file(md, theme="scientific")
        assert deck.source == _DECK_2
        assert deck.base_dir == tmp_path
        assert deck.theme_id == "scientific"


_TABLE_DECK = (
    "---\ntitle: Table\nauthor: A\nlang: en\ntheme: {theme}\n"
    "brand: B\nproject_code: P-1\nshort_title: T\ndate: 2026-12-17\n"
    "client: C\nversion: 0.1\nrevision: A\nchapter: One\n---\n\n"
    "## Results\n\n| Member | DCR |\n|---|---|\n| B1 | 0.82 |\n"
    "| C3 | 0.91 |\n"
)


@pytest.mark.parametrize("theme", ["creative", "technical"])
def test_the_last_table_row_keeps_its_bottom_border_in_the_pdf(
    qapp, tmp_path, theme
):
    """Reveal's own theme removes the border under a table's last row.

    A treatment that draws cell borders must put it back: the last row's
    vertical borders then measure the same length as the row above them.
    """
    out = tmp_path / "table.pdf"
    SlideDeck(
        _TABLE_DECK.format(theme=theme), base_dir=tmp_path, theme=theme
    ).to_pdf(out)
    with pymupdf.open(str(out)) as doc:
        drawings = doc[1].get_drawings()
    # A treatment that fills the cells paints one rectangle per cell; a
    # ruled one paints each border as a thin rectangle. Measure what the
    # treatment paints, row by row, and compare the last two rows.
    filled: dict[int, float] = {}
    ruled: dict[int, float] = {}
    for d in drawings:
        rect = d["rect"]
        if (
            d.get("fill") is not None
            and 50 < rect.width < 300
            and 40 < rect.height < 80
        ):
            filled[round(rect.y0)] = rect.height
        for item in d["items"]:
            thin = item[1]
            if item[0] == "re" and thin.width <= 3 and 30 < thin.height < 80:
                top = round(thin.y0)
                ruled[top] = max(ruled.get(top, 0.0), thin.height)
    rows = filled if len(filled) >= 2 else ruled
    body = [rows[top] for top in sorted(rows)][-2:]
    assert len(body) == 2
    assert abs(body[0] - body[1]) <= 1, rows
