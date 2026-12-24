from __future__ import annotations

import json
from pathlib import Path

import pytest

from epy_slides._core import _epyson as epyson
from epy_slides._core._epyson import (
    _coerce_hex,
    _contrast_text,
    _font_stack,
    _pt,
    _rgb_to_hex,
    _safe_stem,
    build_epyson,
    delete_user_theme,
    is_dark,
    load_user_theme,
    save_user_theme,
    user_theme_ids,
    user_themes_dir,
)
from epy_slides._core._themes_base import Theme
from epy_slides.epy_suite_connect._adapters import docs_bridge


@pytest.fixture
def isolated_user_dir(tmp_path, monkeypatch):
    """Redirect the user-theme directory at a temp path for the test."""
    target = tmp_path / "themes"
    monkeypatch.setattr(epyson, "user_themes_dir", lambda: target)
    return target


def test_rgb_to_hex():
    assert _rgb_to_hex([0, 33, 126]) == "#00217E"


def test_coerce_hex_from_string_with_hash():
    assert _coerce_hex("#ABCDEF") == "#ABCDEF"


def test_coerce_hex_from_string_without_hash():
    assert _coerce_hex("ABCDEF") == "#ABCDEF"


def test_coerce_hex_from_rgb_list():
    assert _coerce_hex([255, 0, 0]) == "#FF0000"


def test_contrast_text_picks_black_on_light():
    assert _contrast_text("#FFFFFF") == "#000000"


def test_contrast_text_picks_white_on_dark():
    assert _contrast_text("#000000") == "#FFFFFF"


def test_font_stack_uses_the_declared_fallback():
    fonts = {"text": "Georgia", "text_fallback": "serif"}
    assert _font_stack(fonts, "text") == '"Georgia", serif'


def test_font_stack_defaults_per_role():
    fonts = {"text": "Georgia", "code": "Consolas"}
    assert _font_stack(fonts, "text") == '"Georgia", Arial, sans-serif'
    assert _font_stack(fonts, "code") == '"Consolas", monospace'


def test_pt_returns_size_and_weight():
    size, weight = _pt({"h1": {"size": 24, "weight": 700}}, "h1")
    assert size == "24pt"
    assert weight == "700"


def test_pt_names_a_missing_role():
    with pytest.raises(KeyError, match="h1"):
        _pt({}, "h1")


def test_is_dark_none_is_light():
    assert is_dark(None) is False


def test_is_dark_unparseable_is_light():
    assert is_dark("not-a-color") is False


def test_is_dark_accepts_rgb_triplet():
    assert is_dark([0, 0, 0]) is True
    assert is_dark([255, 255, 255]) is False


def _identity_theme(layout_id: str = "corporate") -> Theme:
    return epyson.theme_from_identity(docs_bridge.load_identity(layout_id))


def test_theme_from_identity_returns_theme():
    theme = _identity_theme()
    assert isinstance(theme, Theme)
    assert theme.id == "corporate"
    assert theme.css_vars["bg"].startswith("#")
    assert "Window" in theme.qt_palette
    # Callout colours come from the owner's callout block.
    assert "callout-note-bg" in theme.css_vars
    assert theme.treatment == "corporate"
    assert {"page", "ink", "primary", "soft"} <= set(theme.roles)


def test_theme_from_identity_reads_the_owners_colours():
    identity = docs_bridge.load_identity("corporate")
    theme = epyson.theme_from_identity(identity)
    page = identity.layout["palette"]["page"]
    assert theme.css_vars["bg"] == epyson._rgb_to_hex(page)


def test_every_identity_embeds_its_font_files():
    for layout_id in docs_bridge.list_layouts():
        theme = _identity_theme(layout_id)
        assert theme.faces
        for face in theme.faces:
            assert face.path.is_file()


def _form_values() -> dict:
    return {
        "display_name": "My Theme",
        "colors": {
            "primary": "#0050c8",
            "accent": "#0969da",
            "surface": "#ffffff",
            "surface_alt": "#f5f5f5",
            "text": "#101010",
            "muted": "#666666",
            "border": "#c8c8c8",
            "on_primary": "#ffffff",
        },
        "document_layout": "creative",
        "typography": {
            "fonts": {"text": "Calibri", "code": "Consolas"},
            "scales": {
                role: {"size": 12.0 + i, "weight": 700 if i < 6 else 400}
                for i, role in enumerate(
                    ("h1", "h2", "h3", "h4", "h5", "h6", "text", "caption")
                )
            },
            "heading_color": "#00217e",
            "mark_color": "#ca9a24",
        },
        "callouts": {
            kind: {"bg": "#eaf2fb", "border": "#2f6fbf"}
            for kind in ("note", "tip", "warning", "important", "caution")
        },
    }


def test_build_epyson_is_the_suite_theme_shape():
    payload = build_epyson(_form_values())
    assert set(payload) == {
        "display_name",
        "palette",
        "document_layout",
        "typography",
        "callouts",
    }
    assert payload["palette"]["primary"] == "#0050c8"
    assert payload["document_layout"] == "creative"
    assert payload["typography"]["heading_color"] == "#00217e"
    assert build_epyson({**_form_values(), "id": "mine"})["id"] == "mine"


def _loaded(tmp_path, payload) -> Theme:
    path = tmp_path / "my-theme.epyson"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return load_user_theme(path)


def test_a_stored_theme_loads_into_a_coherent_theme(tmp_path):
    theme = _loaded(tmp_path, build_epyson(_form_values()))
    assert theme.id == "my-theme"
    assert theme.display_name == "My Theme"
    assert theme.css_vars["callout-note-bg"] == "#eaf2fb"
    assert theme.css_vars["heading-color"] == "#00217e"
    assert theme.css_vars["mark-bg"] == "#ca9a24"
    assert theme.css_vars["bg"] == "#ffffff"
    assert theme.css_vars["font-family-code"] == '"Consolas", monospace'
    assert theme.css_vars["h1-size"] == "12pt"
    assert theme.treatment == "creative"


def test_a_theme_without_typography_or_callouts_is_refused(tmp_path):
    for part in ("typography", "callouts"):
        payload = build_epyson(_form_values())
        del payload[part]
        with pytest.raises(epyson.UserThemeError, match="my-theme"):
            _loaded(tmp_path, payload)


def test_a_theme_without_a_heading_or_mark_colour_is_refused(tmp_path):
    for key in ("heading_color", "mark_color"):
        payload = build_epyson(_form_values())
        del payload["typography"][key]
        with pytest.raises(epyson.UserThemeError, match=key):
            _loaded(tmp_path, payload)


OLD_SLIDES_SHAPE = {
    "display_name": "Old",
    "treatment": "corporate",
    "font_family_ref": "default",
    "font_families": {"default": {"primary": "Calibri", "fallback": "Arial"}},
    "typography": {"scales": {}},
    "palette": {"page": {"background": [255, 255, 255]}},
    "callouts": {"types": {}},
}


def test_the_old_slides_shape_is_refused_by_file_and_key(tmp_path):
    path = tmp_path / "old.epyson"
    path.write_text(json.dumps(OLD_SLIDES_SHAPE), encoding="utf-8")
    with pytest.raises(epyson.UserThemeError, match=r"old\.epyson.*treatment"):
        load_user_theme(path)


def test_user_theme_ids_empty_when_no_dir(isolated_user_dir):
    assert user_theme_ids() == set()


def test_save_and_load_user_theme_round_trip(isolated_user_dir):
    payload = build_epyson(_form_values())
    theme_id = save_user_theme(payload)
    assert theme_id == "my-theme"
    assert isolated_user_dir.is_dir()
    assert theme_id in user_theme_ids()

    path = isolated_user_dir / f"{theme_id}.epyson"
    loaded = load_user_theme(path)
    assert loaded.id == "my-theme"
    assert loaded.display_name == "My Theme"


def test_delete_user_theme(isolated_user_dir):
    payload = build_epyson(_form_values())
    theme_id = save_user_theme(payload)
    assert theme_id in user_theme_ids()
    delete_user_theme(theme_id)
    assert theme_id not in user_theme_ids()


def test_delete_user_theme_missing_is_noop(isolated_user_dir):
    delete_user_theme("does-not-exist")  # must not raise


def test_user_theme_ids_lists_a_good_file(isolated_user_dir):
    isolated_user_dir.mkdir(parents=True, exist_ok=True)
    (isolated_user_dir / "good.epyson").write_text(
        json.dumps(build_epyson(_form_values())), encoding="utf-8"
    )
    assert "good" in user_theme_ids()


def test_safe_stem_slugifies():
    assert _safe_stem("My Cool Theme!") == "my-cool-theme"
    assert _safe_stem("   ") == "custom-theme"


def test_user_themes_dir_is_under_epy_slides(qapp):
    # Real call (needs a QApplication for QStandardPaths) — must point at an
    # epy_slides/themes subtree.
    path = user_themes_dir()
    assert path.name == "themes"
    assert path.parent.name == "epy_slides"


def test_apply_palette_sets_window_color(qapp):
    from PySide6.QtGui import QPalette

    theme = _identity_theme()
    epyson.apply_palette(qapp, theme)
    window = qapp.palette().color(QPalette.ColorRole.Window).name().upper()
    assert window == theme.qt_palette["Window"].upper()


def test_load_all_themes_offers_the_owners_identities(monkeypatch):
    import epy_export

    monkeypatch.setattr(epyson, "user_themes_dir", lambda: Path("nowhere"))
    themes = epyson.load_all_themes()
    assert set(themes) == set(epy_export.appearances())


def test_load_all_themes_names_a_refused_user_theme(tmp_path, monkeypatch):
    user_dir = tmp_path / "themes"
    user_dir.mkdir()
    (user_dir / "broken.epyson").write_text("{ not json", encoding="utf-8")
    monkeypatch.setattr(epyson, "user_themes_dir", lambda: user_dir)
    with pytest.raises(epyson.UserThemeError) as err:
        epyson.load_all_themes()
    assert "broken.epyson" in str(err.value)


def test_apply_palette_font_fallback_and_unknown_role(qapp, monkeypatch):
    # Force the Segoe-UI-Variable family check to miss (so the Segoe UI
    # fallback runs) and inject an unknown palette role (so the skip runs).
    from PySide6.QtGui import QFont

    from epy_slides._core import _epyson as epyson
    real_qfont = QFont

    def fake_qfont(*args):
        # The Segoe UI Variable request resolves to a family that does NOT
        # contain "segoe ui variable", driving the fallback branch.
        if args and "Variable" in args[0]:
            return real_qfont("ArialStub")
        return real_qfont(*args)

    monkeypatch.setattr("PySide6.QtGui.QFont", fake_qfont)

    theme = _identity_theme()
    # Add a bogus role name that QPalette.ColorRole does not define.
    theme.qt_palette["NotARealRole"] = "#123456"
    epyson.apply_palette(qapp, theme)
    # Window colour from the theme was still applied.
    from PySide6.QtGui import QPalette

    window = qapp.palette().color(QPalette.ColorRole.Window).name().upper()
    assert window == theme.qt_palette["Window"].upper()


def test_callout_vars_resolves_a_user_themes_colours():
    out = epyson._callout_vars(
        {
            kind: {"bg": "#EAF2FB", "border": "#2F6FBF"}
            for kind in epyson._CALLOUT_KINDS
        }
    )
    assert out["callout-note-bg"] == "#EAF2FB"
    assert out["callout-caution-border"] == "#2F6FBF"
