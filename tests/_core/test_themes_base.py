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


def test_theme_dataclass_to_css_empty():
    theme = BaseTheme(id="x", display_name="X", qt_palette={}, css_vars={})
    assert theme.to_css() == ""
