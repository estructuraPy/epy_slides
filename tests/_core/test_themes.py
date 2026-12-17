from __future__ import annotations

import re

import pytest
from epy_export.epy_suite_connect import chrome_blend

from epy_slides._core import _themes as themes
from epy_slides._core._epyson import qss_for
from epy_slides._core._themes import (
    DEFAULT_THEME_ID,
    THEMES,
    Theme,
    get,
    reload,
)
from epy_slides._core._themes_base import Theme as BaseTheme


def test_theme_alias_is_base_theme():
    assert Theme is BaseTheme


def test_themes_dict_populated():
    assert len(THEMES) >= 9
    assert DEFAULT_THEME_ID in THEMES


def test_get_known_id():
    theme = get("corporate")
    assert theme.id == "corporate"


def test_get_unknown_id_falls_back_to_default():
    theme = get("no-such-theme")
    assert theme.id == DEFAULT_THEME_ID


def test_get_none_falls_back_to_default():
    assert get(None).id == DEFAULT_THEME_ID


def test_get_empty_when_no_default(monkeypatch):
    """When the default id is missing, get() returns any registered theme."""
    fake = {"alpha": THEMES[DEFAULT_THEME_ID]}
    monkeypatch.setattr(themes, "THEMES", fake)
    monkeypatch.setattr(themes, "DEFAULT_THEME_ID", "missing")
    result = themes.get("also-missing")
    assert result.id in {"corporate", DEFAULT_THEME_ID}


def test_get_empty_catalogue_raises_named_error(monkeypatch):
    """With no themes at all, get() raises and names the catalogue sources."""
    monkeypatch.setattr(themes, "THEMES", {})
    monkeypatch.setattr(themes, "DEFAULT_THEME_ID", "missing")
    with pytest.raises(themes.EmptyThemeCatalogueError) as err:
        themes.get(None)
    assert "catalogue is empty" in str(err.value)
    assert "list_layouts" in str(err.value)
    assert "user_themes_dir" in str(err.value)


def test_reload_returns_same_dict_instance():
    before = THEMES
    result = reload()
    assert result is THEMES
    assert before is THEMES  # not rebound
    assert DEFAULT_THEME_ID in THEMES


_HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")


# Qt also accepts 8-digit (#RRGGBBAA); we only emit 6-digit codes.
_BAD_HEX_RE = re.compile(r"#[0-9A-Fa-f]{1,5}\b|#[0-9A-Fa-f]{7}\b")


@pytest.mark.parametrize("theme_id", sorted(THEMES.keys()))
def test_qss_non_empty(theme_id: str):
    """qss_for returns a non-empty string for every theme."""
    theme = THEMES[theme_id]
    qss = qss_for(theme)
    assert isinstance(qss, str)
    assert len(qss.strip()) > 200, (
        f"QSS for {theme_id!r} is unexpectedly short"
    )


@pytest.mark.parametrize("theme_id", sorted(THEMES.keys()))
def test_qss_no_malformed_hex(theme_id: str):
    """All hex codes emitted in the QSS are valid 6-digit #RRGGBB."""
    theme = THEMES[theme_id]
    qss = qss_for(theme)
    bad = _BAD_HEX_RE.findall(qss)
    assert not bad, (
        f"Malformed hex codes in QSS for {theme_id!r}: {bad}"
    )


@pytest.mark.parametrize("theme_id", sorted(THEMES.keys()))
def test_qss_contains_theme_colors(theme_id: str):
    """The Fluent QSS embeds the theme accent and a derived neutral fill."""
    theme = THEMES[theme_id]
    qss = qss_for(theme)
    window = theme.qt_palette.get("Window", "#FFFFFF")
    text = theme.qt_palette.get("WindowText", "#000000")
    highlight = theme.qt_palette.get("Highlight", "#0066CC")
    subtle = chrome_blend(text, window, 0.94)

    assert highlight.upper() in qss.upper(), (
        f"accent {highlight!r} not found in QSS for {theme_id!r}"
    )
    assert subtle.upper() in qss.upper(), (
        f"subtle fill {subtle!r} not found in QSS for {theme_id!r}"
    )


@pytest.mark.parametrize("theme_id", sorted(THEMES.keys()))
def test_qss_key_widgets_present(theme_id: str):
    """QSS covers the main widget types that need tonal styling."""
    theme = THEMES[theme_id]
    qss = qss_for(theme)
    for widget in (
        "QToolBar",
        "QToolButton",
        "QTabBar",
        "QMenu",
        "QStatusBar",
        "QScrollBar",
    ):
        assert widget in qss, (
            f"{widget} selector missing in QSS for {theme_id!r}"
        )


def test_label_names_a_published_identity_in_the_requested_language():
    from epy_export.epy_suite_connect import appearance_label, identity_ids

    identity = identity_ids()[0]
    theme = themes.THEMES[identity]
    assert themes.label(theme, "es") == appearance_label(
        "identity", identity, "es"
    )
    assert themes.label(theme, "en") == appearance_label(
        "identity", identity, "en"
    )


def test_label_keeps_the_name_a_user_typed():
    own = themes.Theme(
        id="my-own", display_name="My Own", qt_palette={}, css_vars={}
    )
    assert themes.label(own, "es") == "My Own"
