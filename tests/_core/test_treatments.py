from __future__ import annotations

import hashlib
import json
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


def _faces_of(theme_id: str) -> str:
    return _treatments.font_face_css(_themes.THEMES[theme_id].faces)


def _families(css: str) -> list[str]:
    """Return the family of every ``@font-face`` rule, in order."""
    return [
        part.split('font-family: "', 1)[1].split('"', 1)[0]
        for part in css.split("@font-face")[1:]
    ]


def test_every_rule_names_the_roles_that_use_its_file() -> None:
    css = _faces_of("professional")
    assert css.count("/*epy-face ") == css.count("@font-face")
    assert "body/regular" in css
    assert "code/bold_italic" in css


def test_a_plain_deck_embeds_no_code_table_or_italic_face() -> None:
    css = _faces_of("professional")
    pruned = _treatments.prune_font_faces(css, "<h2>A</h2><p>text</p>")
    kept = _families(pruned)
    assert "Roboto Mono" not in kept
    assert len(pruned) < len(css) / 2
    assert 'font-style: italic' not in pruned


def test_code_in_the_deck_brings_the_code_faces_back() -> None:
    css = _faces_of("professional")
    pruned = _treatments.prune_font_faces(css, "<pre><code>x = 1</code></pre>")
    assert "Roboto Mono" in _families(pruned)


def test_emphasis_in_the_deck_brings_the_italic_faces_back() -> None:
    css = _faces_of("professional")
    plain = _treatments.prune_font_faces(css, "<p>text</p>")
    emphasised = _treatments.prune_font_faces(css, "<p><em>text</em></p>")
    assert len(emphasised) > len(plain)
    assert "font-style: italic" in emphasised


def test_a_table_face_is_kept_only_for_a_table() -> None:
    css = _faces_of("professional")
    without = _treatments.prune_font_faces(css, "<p>text</p>")
    with_table = _treatments.prune_font_faces(css, "<table></table>")
    assert len(with_table) > len(without)


def test_pruning_leaves_the_rest_of_the_stylesheet_alone() -> None:
    css = _faces_of("minimal") + ":root { --x: 1; }\n.a { color: red; }"
    pruned = _treatments.prune_font_faces(css, "<p>text</p>")
    assert pruned.endswith(":root { --x: 1; }\n.a { color: red; }")
    assert _treatments.prune_font_faces("", "<p>x</p>") == ""


def test_a_face_without_a_catalogue_style_is_refused() -> None:
    from epy_slides._core._themes_base import FontFace

    odd = FontFace("X", 500, "normal", Path("x.ttf"), ("body",))
    with pytest.raises(_treatments.UnknownTreatmentError, match="500"):
        _treatments._style_name(odd)


# The corporate identity centres a flow slide's body; no other one moves.
# ``treatment_css_digests.json`` holds the SHA-256 of every identity's
# treatment stylesheet: the digests of the identities other than
# ``corporate`` were taken before the body placement existed, so a change to
# any of them fails here; the ``corporate`` digest is the reference output of
# the centred placement and is regenerated only on purpose.
# ``creative``, ``scientific`` and ``technical`` were regenerated once for the
# last-row table border (reveal's theme removes it; the grid and loud tables
# put it back). ``creative`` was regenerated again when its decorative dot
# grid moved clear of the content area and gave it its own staggered body
# placement (E2-35). Every identity's digest moved once when the full-bleed
# footer rule (on-image text colour, the caption's own rule) became part of
# the stylesheet: it is emitted for all identities, flat or not, and touches
# no palette, font or other rule.

DIGESTS = json.loads(
    (Path(__file__).with_name("treatment_css_digests.json")).read_text(
        encoding="utf-8"
    )
)


def _digest(theme_id: str) -> str:
    css = _treatments.treatment_css(_themes.THEMES[theme_id])
    return hashlib.sha256(css.encode("utf-8")).hexdigest()


def test_the_digest_file_covers_every_identity() -> None:
    assert sorted(DIGESTS) == sorted(_themes.THEMES)


@pytest.mark.parametrize(
    "theme_id", sorted(t for t in _themes.THEMES if t != "corporate")
)
def test_no_other_identity_changes(theme_id: str) -> None:
    assert _digest(theme_id) == DIGESTS[theme_id]


def test_the_corporate_reference_output_is_the_recorded_one() -> None:
    assert _digest("corporate") == DIGESTS["corporate"]


def test_corporate_centres_the_body_for_the_preview_and_the_print() -> None:
    css = _treatments.treatment_css(_themes.THEMES["corporate"])
    assert "> h2 + *, html.print-pdf" in css
    assert "margin-top:auto" in css and "margin-bottom:auto" in css
    assert "height:100% !important" in css


@pytest.mark.parametrize(
    "theme_id", sorted(t for t in _themes.THEMES if t != "corporate")
)
def test_the_others_keep_the_body_at_the_top(theme_id: str) -> None:
    css = _treatments.treatment_css(_themes.THEMES[theme_id])
    assert "margin-top:auto" not in css


@pytest.mark.parametrize("theme_id", sorted(_themes.THEMES))
def test_every_identity_prints_the_fullbleed_footer_in_the_on_image_colour(
    theme_id: str,
) -> None:
    css = _treatments.treatment_css(_themes.THEMES[theme_id])
    assert "slide-image-fullbleed) > [class^=\"epy-chrome-\"]" in css
    assert "color:#ffffff !important" in css


def test_creative_staggers_its_body_and_the_others_do_not() -> None:
    creative = _treatments.treatment_css(_themes.THEMES["creative"])
    assert "slide-two-column .r-right" in creative
    assert "rotate(-0.8deg)" in creative
    for theme_id in sorted(t for t in _themes.THEMES if t != "creative"):
        css = _treatments.treatment_css(_themes.THEMES[theme_id])
        assert "slide-two-column .r-right" not in css


def test_creative_varies_list_items_without_moving_their_left_edge() -> None:
    """A flat list keeps one left edge: indentation would read as nesting."""
    css = _treatments.treatment_css(_themes.THEMES["creative"])
    blocks = [
        block
        for block in css.split("}")
        if "> ul > li:nth-child(" in block.split("{")[0]
    ]
    assert blocks
    for block in blocks:
        declarations = block.split("{")[1]
        assert "rotate(" in declarations
        properties = {
            part.split(":")[0].strip()
            for part in declarations.split(";")
            if ":" in part
        }
        assert properties == {"transform", "transform-origin"}
        assert "translate" not in declarations
