"""PowerPoint composition: regions, treatment and theme, per slide type."""

from __future__ import annotations

import re
import struct
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from epy_export.epy_suite_connect import markdown_to_pptx

from epy_slides._core import _pptx_compose as compose
from epy_slides._core import _slide_types as slide_types
from epy_slides._core import _themes, _treatments
from epy_slides.deck import SlideDeck

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
FRONT = (
    "---\ntitle: All types\nsubtitle: A specimen\nauthor: Author Name\n"
    "date: 2026\ntheme: {theme}\n---\n"
)


def deck_source(theme: str) -> str:
    """Return a deck with one slide of every type that is not generated."""
    parts = [FRONT.format(theme=theme)]
    for slide in slide_types.types().values():
        if not slide.generated:
            parts.append(
                slide_types.skeleton(slide.id, {"title": slide.label["en"]})
            )
    return "\n".join(parts)


def build(tmp_path: Path, theme: str) -> Path:
    """Render the all-types deck of ``theme`` to a ``.pptx``."""
    folder = tmp_path / theme
    (folder / "figures").mkdir(parents=True)
    for name in ("image", "portrait"):
        (folder / "figures" / f"{name}.png").write_bytes(PNG)
    source = folder / "deck.md"
    source.write_text(deck_source(theme), encoding="utf-8")
    return SlideDeck.from_file(source, theme=theme).to_pptx(
        folder / "deck.pptx"
    )


def _chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return (
        struct.pack(">I", len(data))
        + body
        + struct.pack(">I", zlib.crc32(body))
    )


PNG = (
    b"\x89PNG\r\n\x1a\n"
    + _chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 40, 8, 2, 0, 0, 0))
    + _chunk(b"IDAT", zlib.compress((b"\x00" + b"\x5a\x82\xaa" * 64) * 40))
    + _chunk(b"IEND", b"")
)


def parts_of(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {n: archive.read(n) for n in archive.namelist()}


def slides_of(path: Path) -> list[ET.Element]:
    """Return the slide roots of a deck, in presentation order."""
    parts = parts_of(path)
    return [ET.fromstring(parts[n]) for n in compose._slide_names(parts)]


def shapes_of(slide: ET.Element, size: tuple[int, int]) -> list[dict]:
    """Return text, kind and rectangle (percent of the slide) per shape."""
    out = []
    tree = slide.find("p:cSld/p:spTree", NS)
    assert tree is not None
    for node in tree:
        tag = node.tag.split("}")[1]
        if tag not in ("sp", "pic", "graphicFrame"):
            continue
        xfrm = node.find(".//a:xfrm", NS)
        if xfrm is None:
            xfrm = node.find("p:xfrm", NS)
        text = "".join(t.text or "" for t in node.iter(f"{{{NS['a']}}}t"))
        rect = None
        off = None if xfrm is None else xfrm.find("a:off", NS)
        ext = None if xfrm is None else xfrm.find("a:ext", NS)
        if off is not None and ext is not None:
            rect = (
                int(off.attrib["x"]) * 100 / size[0],
                int(off.attrib["y"]) * 100 / size[1],
                int(ext.attrib["cx"]) * 100 / size[0],
                int(ext.attrib["cy"]) * 100 / size[1],
            )
        out.append({"tag": tag, "text": text, "rect": rect})
    return out


def find_slide(slides: list[ET.Element], title: str, size) -> list[dict]:
    for slide in slides:
        shapes = shapes_of(slide, size)
        if any(s["text"] == title for s in shapes):
            return shapes
    raise AssertionError(f"no slide titled {title!r}")


@pytest.fixture(scope="module")
def corporate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build(tmp_path_factory.mktemp("pptx"), "corporate")


@pytest.fixture(scope="module")
def creative(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build(tmp_path_factory.mktemp("pptx"), "creative")


def size_of(path: Path) -> tuple[int, int]:
    return compose._slide_size(parts_of(path))


GRID = [s for s in slide_types.types().values() if s.placement == "grid"]
FLOW = [
    s
    for s in slide_types.types().values()
    if s.placement == "flow" and not s.generated
]
KINDS_WITH_TEXT = {"heading", "text", "list", "caption", "card", "quote"}


def words(markdown: str) -> list[str]:
    return re.findall(r"[A-Za-z]{4,}", markdown)


def test_no_scratch_slide_survives(corporate: Path) -> None:
    prefix = slide_types.metric("region_slide_prefix")
    for slide in slides_of(corporate):
        assert prefix not in ET.tostring(slide, encoding="unicode")


def inside(
    rect: tuple[float, ...], box: tuple[float, ...], tol: float
) -> bool:
    """Whether ``rect`` lies inside ``box``.

    A contained picture or a fitted table is smaller than its region but
    never outside it.
    """
    return (
        rect[0] >= box[0] - tol
        and rect[1] >= box[1] - tol
        and rect[0] + rect[2] <= box[0] + box[2] + tol
        and rect[1] + rect[3] <= box[1] + box[3] + tol
    )


@pytest.mark.parametrize("slide", GRID, ids=lambda s: s.id)
def test_a_grid_type_places_each_region_at_its_rectangle(
    corporate: Path, slide: slide_types.SlideType
) -> None:
    size = size_of(corporate)
    shapes = find_slide(slides_of(corporate), slide.label["en"], size)
    tolerance = slide_types.metric("region_tolerance_pct")
    placed = [s["rect"] for s in shapes if s["rect"] is not None]
    for region in slide.regions:
        near = [r for r in placed if inside(r, region.rect, tolerance)]
        assert near, (slide.id, region.id, region.rect, placed)


@pytest.mark.parametrize("slide", FLOW, ids=lambda s: s.id)
def test_a_flow_type_writes_the_text_of_its_regions(
    corporate: Path, slide: slide_types.SlideType
) -> None:
    size = size_of(corporate)
    shapes = find_slide(slides_of(corporate), slide.label["en"], size)
    text = " ".join(s["text"] for s in shapes)
    for region in slide.regions:
        if region.kind not in KINDS_WITH_TEXT or region.id == "title":
            continue
        probe = words(region.placeholder["en"])
        assert probe, (slide.id, region.id)
        assert probe[0].lower() in text.lower(), (slide.id, region.id, text)


def test_the_title_slide_carries_the_deck_properties(corporate: Path) -> None:
    first = slides_of(corporate)[0]
    text = " ".join(s["text"] for s in shapes_of(first, size_of(corporate)))
    assert "All types" in text and "A specimen" in text


def test_every_slide_has_a_transition(corporate: Path) -> None:
    for slide in slides_of(corporate):
        assert slide.find("p:transition", NS) is not None


def test_the_loose_identity_paints_background_shapes(
    creative: Path, corporate: Path
) -> None:
    def decor(path: Path) -> int:
        return sum(
            "decor" in (n.get("name") or "")
            for slide in slides_of(path)
            for n in slide.iter(f"{{{NS['p']}}}cNvPr")
        )

    assert decor(creative) > 0
    assert decor(corporate) == 0


def test_the_deck_theme_is_the_identitys(creative: Path) -> None:
    theme = _themes.get("creative")
    xml = parts_of(creative)["ppt/theme/theme1.xml"].decode("utf-8")
    assert theme.roles["primary"].lstrip("#").upper() in xml
    head = theme.css_vars["font-family-headings"].split(",")[0].strip('" ')
    assert f'typeface="{head}"' in xml


def test_titles_follow_the_treatments_alignment(
    creative: Path, corporate: Path
) -> None:
    def aligns(path: Path) -> set[str]:
        return {
            p.attrib["algn"]
            for slide in slides_of(path)
            for p in slide.iter(f"{{{NS['a']}}}pPr")
            if "algn" in p.attrib
        }

    assert "l" in aligns(creative)
    assert "ctr" in aligns(corporate)


def test_a_highlighted_heading_marks_its_text_runs(
    creative: Path, corporate: Path
) -> None:
    from epy_export.epy_suite_connect import chrome_blend

    from epy_slides._core import _treatments

    theme = _themes.get("creative")
    mix = _treatments.treatment("creative")["heading"]["highlight_mix"]
    accent = (
        chrome_blend(theme.roles["accent"], theme.roles["page"], float(mix))
        .lstrip("#")
        .upper()
    )

    def marks(path: Path) -> list[str]:
        return [
            c.attrib["val"]
            for slide in slides_of(path)
            for c in slide.findall(".//a:highlight/a:srgbClr", NS)
        ]

    assert accent in marks(creative)
    assert marks(corporate) == []


def test_the_deck_front_matter_transition_overrides_the_treatment(
    tmp_path: Path,
) -> None:
    source = tmp_path / "deck.md"
    source.write_text(
        "---\ntitle: T\ntheme: corporate\ntransition: fade\n---\n\n"
        "## One\n\n- a\n",
        encoding="utf-8",
    )
    deck = SlideDeck.from_file(source, theme="corporate")
    out = deck.to_pptx(tmp_path / "deck.pptx")
    assert "<p:fade" in "".join(
        ET.tostring(s, encoding="unicode") for s in slides_of(out)
    )


def test_a_slide_with_a_picture_keeps_it_linked(corporate: Path) -> None:
    parts = parts_of(corporate)
    for name in compose._slide_names(parts):
        xml = parts[name].decode("utf-8")
        if "<p:pic>" not in xml:
            continue
        rels = {
            e["Id"]: e["Target"]
            for e in compose._read_rels(parts[compose._rels_name(name)])
        }
        for rid in re.findall(r'r:embed="(rId\d+)"', xml):
            assert rid in rels
            media = "ppt/" + rels[rid].removeprefix("../")
            assert media in parts


def test_a_deck_without_a_slide_size_is_refused() -> None:
    with pytest.raises(ValueError, match="slide size"):
        compose._slide_size({"ppt/presentation.xml": b"<p:presentation/>"})


def test_a_picture_in_a_grid_region_is_fitted_and_stays_linked(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "pic"
    (folder / "figures").mkdir(parents=True)
    (folder / "figures" / "a.png").write_bytes(PNG)
    source = folder / "deck.md"
    source.write_text(
        "---\ntitle: T\n---\n\n"
        + slide_types.skeleton(
            "three-column",
            {"title": "Pics", "first": "![](figures/a.png)"},
        ),
        encoding="utf-8",
    )
    out = SlideDeck.from_file(source, theme="corporate").to_pptx(
        folder / "deck.pptx"
    )
    size = size_of(out)
    shapes = find_slide(slides_of(out), "Pics", size)
    region = slide_types.get("three-column").region("first")
    pics = [s for s in shapes if s["tag"] == "pic"]
    assert len(pics) == 1
    x, y, w, h = pics[0]["rect"]
    rx, ry, rw, rh = region.rect
    assert rx - 0.5 <= x and x + w <= rx + rw + 0.5
    assert ry - 0.5 <= y and y + h <= ry + rh + 0.5
    parts = parts_of(out)
    name = next(
        n for n in compose._slide_names(parts) if b"<p:pic>" in parts[n]
    )
    rels = {
        e["Id"]
        for e in compose._read_rels(parts[compose._rels_name(name)])
    }
    assert set(re.findall(r'r:embed="(rId\d+)"', parts[name].decode())) <= rels


def test_a_transition_of_none_adds_no_transition(tmp_path: Path) -> None:
    source = tmp_path / "deck.md"
    source.write_text(
        "---\ntitle: T\ntheme: corporate\ntransition: none\n---\n\n"
        "## One\n\n- a\n",
        encoding="utf-8",
    )
    out = SlideDeck.from_file(source, theme="corporate").to_pptx(
        tmp_path / "deck.pptx"
    )
    assert all(s.find("p:transition", NS) is None for s in slides_of(out))


def test_lines_are_drawn_as_a_run_of_thin_rectangles() -> None:
    theme = _themes.get("handwritten")
    size = (1000, 500)
    for geom, key in (("hlines", 3), ("vlines", 2)):
        shape = {
            "geom": geom,
            "rect": [0, 0, 100, 100],
            "step": 25.0,
            "stroke": "rule",
            "stroke_w": 0.2,
        }
        xml = compose._decoration(shape, theme, size, 10)
        assert xml.count("<p:sp>") == 5
        assert key > 0


def test_every_way_of_placing_a_transform_is_covered() -> None:
    new = compose._xfrm(1, 2, 3, 4)
    frame = "<p:graphicFrame><p:xfrm><a:off/></p:xfrm></p:graphicFrame>"
    assert 'cx="3"' in compose._set_xfrm(frame, new)
    assert "<p:xfrm>" in compose._set_xfrm(frame, new)
    empty = "<p:sp><p:spPr /></p:sp>"
    assert compose._set_xfrm(empty, new).count("<a:xfrm") == 1
    held = (
        '<p:sp><p:spPr><a:xfrm><a:off x="9" y="9"/></a:xfrm></p:spPr></p:sp>'
    )
    assert 'x="1"' in compose._set_xfrm(held, new)
    plain = "<p:sp><p:spPr><a:prstGeom/></p:spPr></p:sp>"
    assert compose._set_xfrm(plain, new).startswith("<p:sp><p:spPr><a:xfrm")
    assert compose._xfrm(1, 2, 3, 4, rot=2.0).count("rot=") == 1


def test_title_text_skips_other_shapes_and_may_find_none() -> None:
    body = '<p:sp><p:nvPr><p:ph type="body"/></p:nvPr><a:t>x</a:t></p:sp>'
    title = '<p:sp><p:nvPr><p:ph type="title"/></p:nvPr><a:t>T</a:t></p:sp>'
    assert compose._title_text(body) == ""
    assert compose._title_text(body + title) == "T"


def test_paragraphs_get_bullets_alignment_and_size() -> None:
    shape = (
        '<p:sp><a:p><a:pPr lvl="1" /><a:r><a:rPr /><a:t>x</a:t></a:r></a:p>'
        '<a:p><a:pPr marL="0"><a:buNone /></a:pPr>'
        "<a:endParaRPr /></a:p></p:sp>"
    )
    out = compose._paragraphs(shape, "ctr", 20.0)
    assert 'algn="ctr"' in out
    assert "<a:buChar" in out
    assert 'sz="2000"' in out
    assert out.count("<a:buChar") == 1


def test_a_stray_line_between_regions_is_dropped_for_pptx() -> None:
    from epy_slides._core._slide_md import expand_for_pptx

    source = (
        "## T\n<!-- layout: three-column -->\n\n:::: {.comp}\n"
        "stray text\n::: {.region .r-first}\nA\n:::\n::::\n"
    )
    out = expand_for_pptx(source)
    assert "stray" not in out
    assert out.count("epy:") == 1


def test_a_caption_after_a_background_image_stays_on_its_slide() -> None:
    from epy_slides._core._slide_md import expand_for_pptx

    source = (
        '## T {background-image="a.png"}\n<!-- layout: image-fullbleed -->\n'
        "\n:::: {.comp}\n::: {.region .r-caption}\nSeen from the south\n"
        ":::\n::::\n"
    )
    out = expand_for_pptx(source)
    assert "![](a.png)" in out
    assert "epy:image-fullbleed:image" in out
    assert "epy:image-fullbleed:caption" in out
    assert "Seen from the south" in out
    assert ":::" not in out


def test_the_title_slide_is_composed_from_the_title_regions(
    corporate: Path,
) -> None:
    size = size_of(corporate)
    shapes = shapes_of(slides_of(corporate)[0], size)
    kind = slide_types.get("title")
    tol = slide_types.metric("region_tolerance_pct")
    by_text = {s["text"]: s["rect"] for s in shapes}
    title = by_text["All types"]
    want = kind.region("title").rect
    assert all(abs(a - b) <= tol for a, b in zip(title, want, strict=True))
    date = by_text["2026"]
    want = kind.region("date").rect
    assert all(abs(a - b) <= tol for a, b in zip(date, want, strict=True))
    sub = next(r for t, r in by_text.items() if "A specimen" in t)
    assert sub[1] <= kind.region("subtitle").rect[1] + tol
    assert sub[1] + sub[3] >= kind.region("author").rect[1] + tol


def test_the_base_point_size_is_declared_data() -> None:
    assert slide_types.metric("pptx_base_pt") == 24.0


def test_a_table_region_without_fit_keeps_the_regions_frame() -> None:
    import dataclasses

    region = dataclasses.replace(
        slide_types.get("big-stat").regions[1], rows=None
    )
    xml = (
        '<p:graphicFrame><p:xfrm><a:off x="0" y="0"/><a:ext cx="1" cy="1"/>'
        '</p:xfrm><a:tbl><a:tblGrid><a:gridCol w="10"/></a:tblGrid>'
        '<a:tr h="0"><a:tc/></a:tr></a:tbl></p:graphicFrame>'
    )
    placed = compose._place_table(
        xml, (100, 200, 3000, 4000), region, 24.0, (12192000, 6858000)
    )
    assert 'cy="4000"' in placed
    assert '<a:tr h="0"' in placed


@pytest.fixture(scope="module", params=_treatments.treatment_ids())
def identity_deck(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[str, Path]:
    """The all-types deck of one identity, built once for the module."""
    return request.param, build(
        tmp_path_factory.mktemp("identity"), request.param
    )


def test_every_slide_part_of_every_identity_parses_as_xml(
    identity_deck: tuple[str, Path],
) -> None:
    """No identity ships a part with an undeclared namespace prefix."""
    identity, path = identity_deck
    parts = parts_of(path)
    slides = [
        n for n in parts if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)
    ]
    assert slides, identity
    for name in slides:
        ET.fromstring(parts[name])  # raises ParseError on an unbound prefix


def _without_inline_a14(path: Path) -> None:
    """Rewrite a deck so its math uses ``a14:`` with no declaration."""
    with zipfile.ZipFile(path) as archive:
        entries = [(n, archive.read(n)) for n in archive.namelist()]
    declaration = (
        b' xmlns:a14="http://schemas.microsoft.com/office/'
        b'drawing/2010/main"'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in entries:
            out.writestr(name, data.replace(declaration, b""))


def test_composing_declares_the_namespace_an_undeclared_writer_leaves_out(
    tmp_path: Path,
) -> None:
    """Composition itself repairs ``a14:`` math, before any fitting step."""
    raw = tmp_path / "raw.pptx"
    markdown_to_pptx(
        "## One\n\n$$x^2$$\n\n## Two\n\n| a |\n|---|\n| $y$ |\n", raw
    )
    _without_inline_a14(raw)
    before = parts_of(raw)
    names = [n for n in before if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
    assert any(b"a14:m" in before[n] for n in names)
    with pytest.raises(ET.ParseError):
        for n in names:
            ET.fromstring(before[n])
    compose.compose_pptx(raw, _themes.get("corporate"), None)
    after = parts_of(raw)
    carrying = [n for n in names if b"a14:m" in after[n]]
    assert carrying
    for n in names:
        ET.fromstring(after[n])
        root_tag = re.search(rb"<p:sld\b[^>]*>", after[n])
        assert root_tag is not None
        if n in carrying:
            assert b"xmlns:a14=" in root_tag.group(0)


def test_titles_take_the_heading_colour_of_the_web_deck(
    identity_deck: tuple[str, Path],
) -> None:
    """A PowerPoint title is painted with the PDF's ``heading-color``."""
    identity, path = identity_deck
    wanted = (
        _themes.get(identity).css_vars["heading-color"].lstrip("#").upper()
    )
    colours = set()
    for slide in slides_of(path):
        for shape in slide.iter(f"{{{NS['p']}}}sp"):
            ph = shape.find(".//p:nvPr/p:ph", NS)
            kind = None if ph is None else ph.attrib.get("type")
            if kind not in {"title", "ctrTitle"}:
                continue
            for run in shape.findall(".//a:r/a:rPr", NS):
                fill = run.find("a:solidFill/a:srgbClr", NS)
                assert fill is not None, identity
                colours.add(fill.attrib["val"])
    overlay = slide_types.get("image-fullbleed").overlay
    assert overlay is not None
    # A full-bleed picture slide sets its caption in the scrim's own text
    # colour; every other title is the heading colour.
    assert wanted in colours
    assert colours <= {wanted, overlay["text"].lstrip("#").upper()}
