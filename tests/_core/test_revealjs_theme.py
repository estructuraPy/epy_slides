from epy_slides._core import _themes as themes
from epy_slides._core._revealjs_theme import reveal_css_for


def test_reveal_css_has_core_tokens():
    css = reveal_css_for(themes.get("corporate"))
    for token in (
        "--r-background-color",
        "--r-main-color",
        "--r-heading-color",
        "--r-link-color",
        ".reveal .columns",
        ".reveal .callout-note",
    ):
        assert token in css


def test_reveal_css_differs_by_theme():
    corporate = reveal_css_for(themes.get("corporate"))
    scientific = reveal_css_for(themes.get("scientific"))
    assert corporate != scientific


def test_reveal_css_covers_all_callouts():
    css = reveal_css_for(themes.get("academic"))
    for kind in ("note", "tip", "warning", "important", "caution"):
        assert f".reveal .callout-{kind}" in css


def test_reveal_css_big_stat_is_responsive():
    css = reveal_css_for(themes.get("corporate"))
    # Figures shrink as more stats share the row so they keep fitting.
    assert ".stats:has(.stat:nth-child(4)) .stat strong" in css
    assert ".stats:has(.stat:nth-child(5)) .stat strong" in css
    # Numbers never wrap mid-value and columns may shrink below content.
    assert "white-space: nowrap" in css
    assert "min-width: 0" in css


def test_reveal_css_embeds_the_owner_fonts_and_the_table_font():
    css = reveal_css_for(themes.get("handwritten"))
    assert "@font-face" in css
    assert "data:font/" in css
    assert ".reveal table { font-family:" in css


def test_reveal_css_places_every_grid_region_and_applies_the_treatment():
    from epy_slides._core import _slide_types

    css = reveal_css_for(themes.get("creative"))
    assert _slide_types.type_css() in css
    assert "--epy-transition" in css
    assert "data:image/svg+xml" in css


def test_the_formal_identity_has_the_same_structure_whatever_its_data():
    css = reveal_css_for(themes.get("corporate"))
    assert "data:image/svg+xml" not in css
    assert "text-transform:uppercase; letter-spacing:0.12em" not in css


def test_reveal_css_lays_the_bibliography_out_with_hanging_labels():
    css = reveal_css_for(themes.get("academic"))
    # Entries read left-aligned and a numeric label stays on its entry's line.
    assert ".reveal #refs { text-align: left;" in css
    assert ".reveal #refs .csl-entry { display: flex;" in css
    assert ".reveal #refs .csl-left-margin" in css
    # Continuation pages of a paginated bibliography keep the same layout.
    assert ".reveal .refs-page .csl-entry" in css
