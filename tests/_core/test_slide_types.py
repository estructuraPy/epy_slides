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
