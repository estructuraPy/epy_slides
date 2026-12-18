from __future__ import annotations

import re

import pytest

from epy_slides._core import _slide_types as st


def test_get_returns_a_type_with_its_regions() -> None:
    slide = st.get("three-column")
    assert slide.placement == "grid"
    assert [r.id for r in slide.regions] == [
        "title", "first", "second", "third",
    ]  # fmt: skip


def test_an_unknown_type_names_every_type_offered() -> None:
    with pytest.raises(st.UnknownSlideTypeError) as caught:
        st.get("no-such-type")
    message = str(caught.value)
    assert "no-such-type" in message
    for type_id in st.layout_ids():
        assert type_id in message


def test_an_unknown_region_names_the_regions_of_the_type() -> None:
    with pytest.raises(KeyError, match="first, second, third"):
        st.get("three-column").region("fourth")
    assert st.get("two-column").region("left").kind == "text"


def test_centered_types_come_from_the_catalogue() -> None:
    assert "section" in st.centered_types()
    assert "table" not in st.centered_types()


def test_kind_takes_speaks_both_languages() -> None:
    assert st.kind_takes("image") != st.kind_takes("image", "es")
    assert st.kind_takes("heading", "en")


def test_skeleton_fills_values_and_placeholders() -> None:
    filled = st.skeleton("team", {"title": "Crew", "person1": "Ana"})
    assert filled.startswith("## Crew\n")
    assert "Ana" in filled
    assert "@person" not in filled
    assert "Nombre 1" in st.skeleton("team", None, "es")


def test_skeleton_rejects_a_region_the_type_lacks() -> None:
    with pytest.raises(KeyError):
        st.skeleton("team", {"nobody": "x"})


def test_a_region_marker_round_trips() -> None:
    marker = st.region_marker("team", "person2")
    assert st.parse_region_marker(marker) == ("team", "person2")
    assert st.parse_region_marker("Ordinary title") is None


def test_type_css_places_every_region_of_every_grid_type() -> None:
    css = st.type_css()
    for slide in st.types().values():
        if slide.placement != "grid":
            continue
        for region in slide.regions:
            if st.background_region(slide.id) is region:
                continue
            x, y, w, h = region.rect
            rule = re.search(
                rf"section\.slide-{slide.id} {re.escape(region.match)} "
                r"\{[^}]*\}",
                css,
            )
            assert rule is not None, (slide.id, region.id)
            for decl in (f"left:{x:g}%", f"top:{y:g}%", f"width:{w:g}%"):
                assert decl in rule.group(0), (slide.id, region.id, decl)


def test_a_region_with_alignment_and_scale_emits_them() -> None:
    css = st.type_css()
    assert "text-align:" in css
    assert "justify-content:" in css
    assert "font-size:calc(1em *" in css


def test_a_background_region_is_found_only_where_declared() -> None:
    back = st.background_region("image-fullbleed")
    assert back is not None
    assert back.match.startswith(st.metric("marker_token"))
    assert st.background_region("blank") is None


def test_fit_panel_layer_and_rows_are_declared_and_emitted() -> None:
    css = st.type_css()
    assert st.metric("fit_css")["cover"] in css
    assert st.metric("panel_css") in css
    regions = [r for t in st.types().values() for r in t.regions]
    assert any(r.fit == "cover" for r in regions)
    assert any(r.panel for r in regions)
    assert any(r.layer == "back" for r in regions)
    assert any(r.rows == "fit" for r in regions)


def test_the_image_caption_skeleton_writes_a_picture() -> None:
    assert "![](x.png)" in st.skeleton("image-caption", {"figure": "x.png"})


def test_process_steps_increment_the_step_counter() -> None:
    assert "counter-increment:epystep" in st.type_css()


def test_the_code_slide_skeleton_is_a_fenced_block_in_both_languages():
    from epy_slides._core import _slide_types as st

    assert "```python\ncode_here()\n```" in st.skeleton("code")
    spanish = st.skeleton("code", language="es")
    assert "```python\ncodigo_aqui()\n```" in spanish


def test_placeholder_figures_are_written_once_and_never_overwritten(tmp_path):
    md = st.skeleton("image-caption")
    written = st.materialize_placeholder_figures(md, tmp_path, "en")
    assert [p.name for p in written] == ["image.png"]
    assert written[0].read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    written[0].write_bytes(b"mine")
    assert st.materialize_placeholder_figures(md, tmp_path, "en") == []
    assert written[0].read_bytes() == b"mine"


def test_a_skeleton_without_a_placeholder_writes_nothing(tmp_path):
    md = st.skeleton("image-caption", {"figure": "own.png"})
    assert st.materialize_placeholder_figures(md, tmp_path, "es") == []
    assert list(tmp_path.iterdir()) == []


def test_the_spanish_placeholder_has_its_own_name(tmp_path):
    md = st.skeleton("image-caption", None, "es")
    written = st.materialize_placeholder_figures(md, tmp_path, "es")
    assert [p.name for p in written] == ["imagen.png"]
