from __future__ import annotations

from pathlib import Path

import pytest

from epy_slides._core import _themes, _treatments


def test_an_unknown_treatment_names_those_offered() -> None:
    with pytest.raises(_treatments.UnknownTreatmentError) as caught:
        _treatments.treatment("quotation")
    for name in _treatments.treatment_ids():
        assert name in str(caught.value)


def test_weights_and_face_styles_are_data() -> None:
    assert _treatments.weight_names()["bold"] == "700"
    assert _treatments.face_styles()["italic"] == (400, "italic")


def test_every_identity_builds_its_css() -> None:
    for theme in _themes.THEMES.values():
        if theme.treatment not in _treatments.treatment_ids():
            continue
        css = _treatments.treatment_css(theme)
        assert "--epy-transition" in css
        assert "$" not in css


def test_the_formal_identity_adds_no_background_and_no_title_rules() -> None:
    css = _treatments.treatment_css(_themes.THEMES["corporate"])
    assert "url(" not in css
    assert "slide-title" not in css


def test_a_loose_identity_paints_a_background_and_restyles_headings() -> None:
    theme = _themes.THEMES["creative"]
    css = _treatments.treatment_css(theme)
    assert "data:image/svg+xml" in css
    assert "slide-title" in css
    assert css != _treatments.treatment_css(_themes.THEMES["handwritten"])


def test_a_flat_title_page_keeps_the_slide_background_off_itself() -> None:
    css = _treatments.treatment_css(_themes.THEMES["academic"])
    assert "background:none !important" in css
    assert "pdf-page:has(> section.slide-title)" in css
    assert "pdf-page > section { background:none; }" in css


def test_background_shapes_filter_by_target() -> None:
    for name in _treatments.treatment_ids():
        for which in ("slide", "title"):
            both = _treatments.background_shapes(name, which, "reveal")
            assert isinstance(both, list)
    corporate = _themes.THEMES["corporate"]
    assert _treatments.svg_background(corporate, "slide") == ""


def test_every_geometry_draws_as_svg() -> None:
    drawn = 0
    for theme in _themes.THEMES.values():
        for which in ("slide", "title"):
            svg = _treatments.svg_background(theme, which)
            drawn += svg.startswith('url("data:image/svg+xml,')
    assert drawn >= 6


def test_a_transition_resolves_for_powerpoint() -> None:
    assert "<p:transition" in _treatments.transition_xml("corporate")
    assert _treatments.transition_xml("corporate", "fade") != (
        _treatments.transition_xml("corporate")
    )
    with pytest.raises(_treatments.UnknownTreatmentError, match="slide"):
        _treatments.transition_xml("corporate", "spin")


def test_fonts_are_embedded_once_per_file() -> None:
    theme = _themes.THEMES["handwritten"]
    css = _treatments.font_face_css(theme.faces)
    assert css.count("@font-face") == len({f.path for f in theme.faces})
    assert "base64," in css
    assert _treatments.font_face_css(()) == ""


def test_the_owner_font_files_exist() -> None:
    for theme in _themes.THEMES.values():
        for face in theme.faces:
            assert Path(face.path).is_file(), face
