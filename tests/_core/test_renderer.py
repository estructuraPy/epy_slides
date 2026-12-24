from __future__ import annotations

import re
import tempfile
import zipfile
from pathlib import Path

import pytest
from epy_export.epy_suite_connect import BackendUnavailableError

from epy_slides._core import _renderer as renderer
from epy_slides._core import _themes as themes
from epy_slides._core._epyson import is_dark
from epy_slides._core._renderer import (
    CSL_STYLES,
    _citation_options,
    _ensure_refs_slide,
    _resolve_csl,
    _resolve_reference_pptx,
    export_pptx,
    render_revealjs,
)
from epy_slides._core._revealjs_theme import reveal_css_for
from epy_slides._core._slide_types import background_region
from epy_slides._core._template import (
    DEFAULT_MARGIN,
    _read_margin,
    _watermark_css,
    reveal_config,
)
from epy_slides.epy_suite_connect._adapters import docs_bridge


def test_csl_styles_keys():
    assert "ieee" in CSL_STYLES
    assert "apa" in CSL_STYLES
    assert "chicago" in CSL_STYLES


def test_resolve_csl_ieee_returns_file():
    path = _resolve_csl("ieee", None)
    assert path is not None
    assert path.is_file()
    assert path.suffix == ".csl"


def test_resolve_csl_default_is_ieee():
    path_default = _resolve_csl(None, None)
    path_ieee = _resolve_csl("ieee", None)
    assert path_default is not None
    assert path_ieee is not None
    assert path_default == path_ieee


def test_resolve_csl_apa():
    path = _resolve_csl("apa", None)
    assert path is not None
    assert path.is_file()


def test_resolve_csl_chicago():
    path = _resolve_csl("chicago", None)
    assert path is not None
    assert path.is_file()


def test_citation_options_empty_when_no_bib():
    assert _citation_options({}, None) == (None, None)


def test_citation_options_empty_when_bib_missing(tmp_path):
    options = _citation_options({"bibliography": "nonexistent.bib"}, tmp_path)
    assert options == (None, None)


def test_citation_options_with_valid_bib(tmp_path):
    bib = tmp_path / "refs.bib"
    bib.write_text(
        "@misc{a2020, title={X}, year={2020}}\n",
        encoding="utf-8",
    )
    found, style = _citation_options(
        {"bibliography": "refs.bib", "citation-style": "apa"}, tmp_path
    )
    assert found == bib.resolve()
    assert style == "apa"


def test_citation_options_accept_an_absolute_bibliography(tmp_path):
    bib = tmp_path / "refs.bib"
    bib.write_text("@misc{k, title={T}}", encoding="utf-8")
    found, style = _citation_options({"bibliography": str(bib)}, None)
    assert found == bib
    assert style == "ieee"


def test_citation_options_pass_a_house_style_as_a_path(tmp_path):
    (tmp_path / "refs.bib").write_text("@misc{k, title={T}}", encoding="utf-8")
    house = tmp_path / "house.csl"
    house.write_text("<style/>", encoding="utf-8")
    _, style = _citation_options(
        {"bibliography": "refs.bib", "csl": "house.csl"}, tmp_path
    )
    assert style == house.resolve()


def test_ensure_refs_slide_appends_when_missing():
    source = "---\nbibliography: refs.bib\n---\n\n## Slide A\n\ntext\n"
    meta = {"bibliography": "refs.bib"}
    result = _ensure_refs_slide(source, meta)
    assert "## References" in result
    assert "{#refs}" in result


def test_ensure_refs_slide_no_duplicate_when_present():
    source = (
        "---\nbibliography: refs.bib\n---\n\n"
        "## Slide A\n\ntext\n\n"
        "## References\n\n::: {#refs}\n:::\n"
    )
    meta = {"bibliography": "refs.bib"}
    result = _ensure_refs_slide(source, meta)
    assert result.count("## References") == 1


def test_ensure_refs_slide_noop_when_no_bibliography():
    source = "## Slide A\n\ntext\n"
    result = _ensure_refs_slide(source, {})
    assert result == source


def test_render_revealjs_citation_in_section(tmp_path):
    """A deck with bibliography front matter must render citations inside a.

    <section> (a real reveal.js slide), not dangling after the deck.
    """
    bib = tmp_path / "refs.bib"
    bib.write_text(
        "@article{navarro2020,\n"
        "  author  = {Navarro, Angel},\n"
        "  title   = {Seismic assessment},\n"
        "  journal = {JOSE},\n"
        "  year    = {2020},\n"
        "}\n",
        encoding="utf-8",
    )
    source = (
        "---\n"
        "title: Test deck\n"
        "bibliography: refs.bib\n"
        "---\n\n"
        "## Introduction\n\n"
        "As shown in [@navarro2020], this works.\n"
    )
    html = render_revealjs(source, base_dir=tmp_path)
    # The citation must be resolved (not left as [@navarro2020])
    assert "[@navarro2020]" not in html
    # The references entry must be inside a <section>
    section_pattern = re.compile(
        r"<section[^>]*>.*?navarro.*?</section>",
        re.DOTALL | re.IGNORECASE,
    )
    assert section_pattern.search(html), (
        "References were not placed inside a <section> slide. "
        "Check _ensure_refs_slide."
    )


def test_ensure_refs_slide_noop_when_heading_present_without_div():
    # A "## References" heading (no {#refs} div) must still suppress the
    # auto-appended slide — exercising the heading short-circuit branch.
    source = (
        "---\nbibliography: refs.bib\n---\n\n"
        "## Slide A\n\ntext\n\n"
        "## References\n\nManual list here\n"
    )
    result = _ensure_refs_slide(source, {"bibliography": "refs.bib"})
    assert result.count("## References") == 1
    assert "{#refs}" not in result


def test_resolve_reference_pptx_unknown_theme_is_none():
    assert _resolve_reference_pptx("definitely-not-a-theme") is None


def test_resolve_csl_relative_document_file(tmp_path):
    # A non-builtin csl name is resolved relative to the document dir.
    custom = tmp_path / "house.csl"
    custom.write_text("<style/>", encoding="utf-8")
    resolved = _resolve_csl("house.csl", tmp_path)
    assert resolved == custom


def test_resolve_csl_relative_missing_is_none(tmp_path):
    assert _resolve_csl("missing.csl", tmp_path) is None


def test_resolve_csl_refuses_when_epy_docs_is_unreachable(monkeypatch):
    def absent(module, *, why):
        raise BackendUnavailableError(f"{why} needs {module}")

    monkeypatch.setattr(docs_bridge, "load_backend", absent)
    with pytest.raises(BackendUnavailableError):
        _resolve_csl("ieee", None)


def test_citation_options_pass_a_published_style_by_its_id(tmp_path):
    (tmp_path / "refs.bib").write_text("@misc{k, title={T}}", encoding="utf-8")
    _, style = _citation_options(
        {"bibliography": "refs.bib", "csl": "apa"}, tmp_path
    )
    assert style == "apa"


def test_resolve_reference_pptx_resource_error_returns_none(monkeypatch):
    # If the reference_pptx package cannot be resolved, return None.
    def boom(_package):
        raise ModuleNotFoundError("no reference_pptx")

    monkeypatch.setattr(renderer.resources, "files", boom)
    assert _resolve_reference_pptx("corporate") is None


def test_export_pptx_with_diagram_and_incremental(qapp, tmp_path):
    # A deck with an owner fence and incremental: true: the owner draws the
    # picture, and the incremental flag and the temp-dir cleanup still run.
    src = (
        "---\ntitle: Diag\nincremental: true\n---\n\n"
        "## Flow\n\n```flowchart\nflowchart LR\nA-->B\n```\n"
    )
    out = tmp_path / "diag.pptx"
    export_pptx(src, out, base_dir=tmp_path, theme_id="corporate")
    assert out.is_file()
    assert out.read_bytes()[:2] == b"PK"
    with zipfile.ZipFile(out) as archive:
        assert any(n.startswith("ppt/media/") for n in archive.namelist())


_DECK = """---
title: math probe
---

## Fracciones

$$
MC = \\frac{m_a}{m_s} \\times 100
$$

Inline: la fracción $\\frac{a}{b}$ y el producto $x^2$.
"""


def test_revealjs_keeps_tex_for_mathjax():
    html = render_revealjs(_DECK)
    # Every formula stays TeX inside a math span for the bundled MathJax;
    # legacy HTML math (italic <em> runs) must not appear for equations.
    assert 'class="math display"' in html
    assert 'class="math inline"' in html


def test_revealjs_fraction_not_degraded():
    # The TeX of a fraction survives verbatim for MathJax; it is never
    # degraded to raw text outside a math span.
    html = render_revealjs(_DECK)
    assert "\\frac{m_a}{m_s}" in html
    assert "\\frac{a}{b}" in html


_DECK_2 = """---
title: Deck
theme: corporate
---

## One

- a
- b

## Two

<!-- layout: two-column -->

:::: {.columns}
::: {.column width="50%"}
Left
:::
::: {.column width="50%"}
Right
:::
::::
"""


def test_export_pptx_is_valid_package():
    out = Path(tempfile.mkdtemp()) / "deck.pptx"
    export_pptx(_DECK_2, out, theme_id="corporate")
    assert zipfile.is_zipfile(out)
    names = zipfile.ZipFile(out).namelist()
    assert "ppt/presentation.xml" in names
    slides = [
        n
        for n in names
        if n.startswith("ppt/slides/slide") and n.endswith(".xml")
    ]
    assert len(slides) >= 2


def test_export_pptx_falls_back_without_reference():
    out = Path(tempfile.mkdtemp()) / "deck.pptx"
    export_pptx(_DECK_2, out, theme_id="does-not-exist")
    assert zipfile.is_zipfile(out)


_DECK_3 = "---\ntitle: T\n---\n\n## A\n\n- x\n\n## B\n"


def test_render_produces_reveal_deck():
    html = render_revealjs(_DECK_3)
    assert '<div class="reveal">' in html
    assert '<div class="slides">' in html
    # title slide + two content slides
    assert html.count("<section") >= 3
    assert "new Reveal(" in html


def test_render_embeds_theme_css():
    html = render_revealjs(
        "## A\n", theme_css=reveal_css_for(themes.get("corporate"))
    )
    assert "--r-background-color" in html


def test_render_title_from_front_matter():
    html = render_revealjs(_DECK_3)
    assert "<title>T</title>" in html
    assert "title-slide" in html


def test_is_dark_light_and_dark():
    assert is_dark("#ffffff") is False
    assert is_dark("#0b0b0b") is True
    assert is_dark([255, 255, 255]) is False
    assert is_dark("not-a-color") is False
    assert is_dark(None) is False


def test_read_margin_default_and_parsing():
    assert _read_margin({}) == DEFAULT_MARGIN
    assert _read_margin({"margin": "0.1"}) == 0.1
    assert _read_margin({"margin": "8%"}) == 0.08
    assert _read_margin({"margin": "9"}) == 0.3  # clamped to the max
    assert _read_margin({"margin": "junk"}) == DEFAULT_MARGIN


def test_reveal_config_margin_from_front_matter():
    cfg = reveal_config(
        {"margin": "0.12"}, width=960, height=540, for_export=False
    )
    assert cfg["margin"] == 0.12
    default = reveal_config({}, width=960, height=540, for_export=False)
    assert default["margin"] == DEFAULT_MARGIN


def test_watermark_css_absent_is_empty():
    assert _watermark_css({}) == ""


def test_watermark_css_light_theme_uses_multiply():
    light = reveal_css_for(themes.get("corporate"))
    css = _watermark_css({"watermark": "logo.png"}, light)
    assert "mix-blend-mode: multiply" in css
    assert "grayscale(1)" not in css
    assert "opacity: 0.12" in css
    # full-bleed slides always get a difference blend so they never wash out
    assert "slide-image-fullbleed::after" in css
    assert "mix-blend-mode: difference" in css


def test_watermark_css_dark_theme_inverts():
    dark_css = "--r-background-color: #101014;"
    css = _watermark_css({"watermark": "logo.png"}, dark_css)
    assert "mix-blend-mode: screen" in css
    assert "invert(1)" in css


def test_watermark_opacity_override():
    light = reveal_css_for(themes.get("corporate"))
    css = _watermark_css(
        {"watermark": "logo.png", "watermark-opacity": "0.3"}, light
    )
    assert "opacity: 0.3" in css


def test_citation_options_refuse_a_style_that_resolves_to_nothing(tmp_path):
    from epy_export.epy_suite_connect import CitationStyleError

    (tmp_path / "refs.bib").write_text("@misc{k, title={T}}", encoding="utf-8")
    with pytest.raises(CitationStyleError, match="missing-style.csl"):
        _citation_options(
            {
                "bibliography": "refs.bib",
                "citation-style": "missing-style.csl",
            },
            tmp_path,
        )


# ---- every slide type, rendered to reveal.js -------------------------------

from epy_slides._core import _slide_types  # noqa: E402

_TYPES = [t for t in _slide_types.types().values() if not t.generated]


def _section_of(html: str, type_id: str) -> str:
    start = html.index(f'class="slide level2 slide-{type_id}')
    end = html.find("<section", start + 1)
    return html[start : end if end > 0 else len(html)]


def _type_deck(type_id: str) -> str:
    return _slide_types.skeleton(type_id, {"title": "Specimen"})


@pytest.mark.parametrize("slide", _TYPES, ids=lambda t: t.id)
def test_every_type_renders_each_of_its_regions_in_reveal(slide):
    html = render_revealjs(
        _type_deck(slide.id),
        theme_css=reveal_css_for(themes.get("corporate")),
    )
    section = _section_of(html, slide.id)
    for region in slide.regions:
        if region.match == "@background":
            assert "data-background-image" in html
        elif region.match.startswith("."):
            assert region.match[1:] in section, (slide.id, region.id)
        else:
            assert f"<{region.match}" in section, (slide.id, region.id)


@pytest.mark.parametrize(
    "slide",
    [t for t in _TYPES if t.placement == "grid"],
    ids=lambda t: t.id,
)
def test_a_grid_type_carries_the_rectangles_of_its_regions_in_its_css(slide):
    html = render_revealjs(
        _type_deck(slide.id),
        theme_css=reveal_css_for(themes.get("corporate")),
    )
    for region in slide.regions:
        if region is background_region(slide.id):
            continue
        x, y, w, h = region.rect
        for decl in (f"left:{x:g}%", f"top:{y:g}%", f"width:{w:g}%"):
            assert decl in html, (slide.id, region.id, decl)


def test_the_title_slide_marks_its_regions():
    html = render_revealjs(
        "---\ntitle: T\nsubtitle: S\nauthor: A\ndate: D\n---\n\n## x\n"
    )
    for cls in ("deck-title", "deck-subtitle", "deck-author", "deck-date"):
        assert cls in html


def test_an_unknown_type_is_refused_while_rendering():
    with pytest.raises(_slide_types.UnknownSlideTypeError, match="agenda"):
        render_revealjs("## T\n<!-- layout: nonsense -->\n")


def test_pptx_export_composes_the_deck(tmp_path):
    out = tmp_path / "deck.pptx"
    export_pptx("## One\n\n- a\n", out, theme_id="creative")
    with zipfile.ZipFile(out) as z:
        assert "<p:transition" in z.read("ppt/slides/slide1.xml").decode()


def test_render_revealjs_draws_a_suite_diagram_block() -> None:
    from epy_export.epy_suite_connect import diagram_owner

    owner = diagram_owner()
    kind = owner.diagram_kinds()[0]
    sample = owner.diagram_sample(kind, "en")
    head = "---\ntitle: T\ntheme: corporate\nlang: en\n---\n\n## One\n\n"
    deck = f"{head}```{kind}\n{sample}\n```\n"
    html = render_revealjs(deck)
    assert "epy-diagram" in html


def test_export_pptx_places_a_suite_diagram_as_a_picture(
    tmp_path: Path,
) -> None:
    from epy_export.epy_suite_connect import diagram_owner

    owner = diagram_owner()
    kind = owner.diagram_kinds()[0]
    sample = owner.diagram_sample(kind, "en")
    head = "---\ntitle: T\nlang: en\n---\n\n## One\n\n"
    deck = f"{head}```{kind}\n{sample}\n```\n"
    target = tmp_path / "d.pptx"
    export_pptx(deck, target, theme_id="corporate")
    with zipfile.ZipFile(target) as archive:
        media = [n for n in archive.namelist() if n.startswith("ppt/media/")]
    assert media


def _refs_body(n: int) -> str:
    entries = "".join(
        f'<div id="ref-k{i}" class="csl-entry" role="listitem">'
        f'<div class="csl-left-margin">[{i}] </div>'
        f'<div class="csl-right-inline">Entry {i}.</div></div>\n'
        for i in range(1, n + 1)
    )
    return (
        '<section id="a" class="slide level2"><h2>A</h2><p>x</p></section>\n'
        '<section id="references" class="slide level2">\n<h2>References</h2>\n'
        '<div id="refs" class="references csl-bib-body" role="list">\n'
        f"{entries}</div>\n</section>"
    )


def test_a_long_bibliography_is_split_over_several_slides():
    from epy_slides._core._renderer import _paginate_references

    out = _paginate_references(_refs_body(10), 4)
    assert out.count('class="slide level2"') == 1 + 3
    assert "<h2>References (1/3)</h2>" in out
    assert "<h2>References (3/3)</h2>" in out
    assert 'id="references-2"' in out and 'id="refs-3"' in out
    assert out.count('class="csl-entry"') == 10
    assert (
        out.index("Entry 4.")
        < out.index("References (2/3)")
        < out.index("Entry 5.")
    )


def test_a_short_bibliography_stays_on_one_slide():
    from epy_slides._core._renderer import _paginate_references

    body = _refs_body(3)
    assert _paginate_references(body, 4) == body
    assert _paginate_references("<section><h2>x</h2></section>", 4) == (
        "<section><h2>x</h2></section>"
    )


def test_a_references_per_slide_that_is_no_number_uses_the_default(
    tmp_path,
):
    source = (
        "---\n"
        "title: Test deck\n"
        "references-per-slide: many\n"
        "---\n\n"
        "## Intro\n\nBody text.\n"
    )
    html = render_revealjs(source, base_dir=tmp_path)
    assert "<section" in html
    assert "Body text." in html


def test_reveal_config_export_asks_reveal_for_no_margin():
    """Reveal widens each printed page by the margin; the sheet must not."""
    cfg = reveal_config(
        {"margin": "0.12"}, width=960, height=540, for_export=True
    )
    assert cfg["margin"] == 0
