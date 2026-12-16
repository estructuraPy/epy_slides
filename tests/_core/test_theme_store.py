"""The slides ThemeStore maps the shared theme model over the payload."""

from __future__ import annotations

from pathlib import Path

import pytest
from epy_export.epy_suite_connect import theme_palette

from epy_slides._core import _epyson
from epy_slides._core import _themes as themes
from epy_slides._core._theme_store import SlidesThemeStore
from epy_slides.epy_suite_connect._adapters import docs_bridge

COLORS = {
    "primary": "#112233",
    "accent": "#445566",
    "surface": "#fafafa",
    "surface_alt": "#eeeeee",
    "text": "#101010",
    "muted": "#777777",
    "border": "#cccccc",
    "on_primary": "#ffffff",
}


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A store over an empty themes folder, the catalogue restored after."""
    monkeypatch.setattr(_epyson, "user_themes_dir", lambda: tmp_path)
    themes.reload()
    yield SlidesThemeStore()
    monkeypatch.undo()
    themes.reload()


def test_the_store_offers_the_catalogue_and_a_fallback(store) -> None:
    assert store.ids() == list(themes.THEMES)
    assert store.fallback_id() == themes.DEFAULT_THEME_ID
    assert set(docs_bridge.list_layouts()) <= set(store.ids())


def test_an_identity_is_built_in_and_carries_itself(store) -> None:
    identity = docs_bridge.list_layouts()[0]
    assert not store.is_custom(identity)
    assert store.stored(identity) is None
    assert store.document_layout(identity) == identity
    assert store.palette(identity) == dict(theme_palette(identity))
    assert store.display_name(identity)
    assert store.custom_ids() == []


def test_a_saved_theme_round_trips_the_shared_model(store) -> None:
    layout = "academic"
    typography = {
        "fonts": {"text": "Georgia", "code": "Consolas"},
        "scales": {
            role: {"size": 10.0 + i, "weight": 400 if i % 2 else 700}
            for i, role in enumerate(
                ("h1", "h2", "h3", "h4", "h5", "h6", "text", "caption")
            )
        },
        "heading_color": "#0a0b0c",
        "mark_color": "#c0c0c0",
    }
    callouts = {
        kind: {"bg": "#eeeeee", "border": "#222222"}
        for kind in ("note", "tip", "warning", "important", "caution")
    }

    saved = store.save(
        "My Deck",
        COLORS,
        theme_id=None,
        document_layout=layout,
        typography=typography,
        callouts=callouts,
    )

    assert saved == "my-deck"
    assert store.is_custom(saved) and store.custom_ids() == [saved]
    assert store.display_name(saved) == "My Deck"
    assert store.document_layout(saved) == layout
    assert themes.THEMES[saved].treatment == layout
    stored = store.stored(saved)
    assert stored is not None
    assert stored.document_layout == layout
    for key in (
        "primary",
        "accent",
        "surface",
        "surface_alt",
        "text",
        "muted",
        "border",
    ):
        assert stored.palette[key] == COLORS[key], key
    assert stored.typography is not None
    assert stored.typography["heading_color"] == "#0a0b0c"
    assert stored.typography["mark_color"] == "#c0c0c0"
    assert stored.typography["fonts"]["text"] == "Georgia"
    assert stored.typography["scales"]["h1"] == {"size": 10.0, "weight": 700}
    assert stored.callouts == callouts
    assert store.palette(saved) == stored.palette


def test_sections_left_off_follow_the_identity(store) -> None:
    saved = store.save(
        "Follows",
        COLORS,
        theme_id=None,
        document_layout="classic",
        typography=None,
        callouts=None,
    )
    stored = store.stored(saved)
    css = themes.THEMES["classic"].css_vars
    assert stored is not None and stored.typography is not None
    assert stored.typography["heading_color"] == css["heading-color"].lower()
    assert stored.typography["scales"]["h1"]["size"] == float(
        css["h1-size"].removesuffix("pt")
    )
    assert stored.callouts is not None
    assert stored.callouts["note"]["bg"] == css["callout-note-bg"].lower()


def test_saving_over_an_id_edits_that_theme(store) -> None:
    first = store.save(
        "One",
        COLORS,
        theme_id=None,
        document_layout="corporate",
        typography=None,
        callouts=None,
    )
    again = store.save(
        "Renamed",
        {**COLORS, "primary": "#abcdef"},
        theme_id=first,
        document_layout="minimal",
        typography=None,
        callouts=None,
    )
    assert again == first
    assert store.display_name(first) == "Renamed"
    assert store.document_layout(first) == "minimal"
    assert store.palette(first)["primary"] == "#abcdef"
    assert store.custom_ids() == [first]


def test_a_nameless_theme_an_identity_id_or_an_unknown_style_is_refused(
    store,
) -> None:
    def save(name: str, theme_id: str | None, layout: str) -> str:
        return store.save(
            name,
            COLORS,
            theme_id=theme_id,
            document_layout=layout,
            typography=None,
            callouts=None,
        )

    with pytest.raises(_epyson.UserThemeError, match="display name"):
        save("  ", None, "corporate")
    with pytest.raises(_epyson.UserThemeError, match="identity of ePy Docs"):
        save("X", "corporate", "corporate")
    with pytest.raises(_epyson.UserThemeError, match="'nope'"):
        save("X", None, "nope")
    assert store.custom_ids() == []


def test_deleting_a_theme_removes_it_from_the_catalogue(store) -> None:
    saved = store.save(
        "Gone",
        COLORS,
        theme_id=None,
        document_layout="corporate",
        typography=None,
        callouts=None,
    )
    store.delete(saved)
    assert saved not in store.ids()
    assert store.custom_ids() == []
    assert store.stored(saved) is None
