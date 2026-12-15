from __future__ import annotations

from epy_slides._core._themes_base import Theme as BaseTheme


def test_theme_dataclass_to_css():
    theme = BaseTheme(
        id="x", display_name="X",
        qt_palette={}, css_vars={"bg": "#fff", "fg": "#000"},
    )
    css = theme.to_css()
    assert css.startswith(":root {")
    assert "--bg: #fff;" in css
    assert "--fg: #000;" in css
    assert css.rstrip().endswith("}")


def test_theme_carries_roles_treatment_and_faces():
    from pathlib import Path

    from epy_slides._core._themes_base import FontFace

    face = FontFace("Hand", 400, "normal", Path("hand.ttf"), ("body",))
    theme = BaseTheme(
        id="x", display_name="X", qt_palette={}, css_vars={},
        roles={"ink": "#000000"}, treatment="creative", faces=(face,),
    )
    assert theme.roles["ink"] == "#000000"
    assert theme.treatment == "creative"
    assert theme.faces == (face,)
    plain = BaseTheme(id="y", display_name="Y", qt_palette={}, css_vars={})
    assert plain.faces == ()
    assert plain.treatment == ""


def test_theme_dataclass_to_css_empty():
    theme = BaseTheme(id="x", display_name="X", qt_palette={}, css_vars={})
    assert theme.to_css() == ""
