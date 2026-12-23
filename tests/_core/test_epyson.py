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


def test_font_stack_uses_defaults():
    assert _font_stack({}) == '"Calibri", Arial, sans-serif'


def test_font_stack_uses_given_primary_and_fallback():
    stack = _font_stack({"primary": "Georgia", "fallback": "serif"})
    assert stack == '"Georgia", serif'


def test_pt_returns_size_and_weight():
    size, weight = _pt({"h1": {"size": 24, "weight": 700}}, "h1", 12)
    assert size == "24pt"
    assert weight == "700"


def test_pt_uses_defaults_when_role_missing():
    size, weight = _pt({}, "h1", 18)
    assert size == "18pt"
    assert weight == "400"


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
        "page_bg": "#FFFFFF",
        "text": "#101010",
        "heading": "#00217E",
        "primary": "#0050C8",
        "secondary": "#0969DA",
        "border": "#C8C8C8",
        "code_bg": "#F5F5F5",
        "mark": "#CA9A24",
        "text_font": "Calibri",
        "code_font": "Consolas",
        "scales": {
            "h1": {"size": 24.0, "weight": "700"},
            "text": {"size": 12.0, "weight": "400"},
        },
        "callouts": {
            "note": {"bg": "#EAF2FB", "border": "#2F6FBF"},
        },
        "treatment": "creative",
    }


def test_build_epyson_shape_and_round_trip():
    payload = build_epyson(_form_values())
    assert payload["display_name"] == "My Theme"
    assert payload["palette"]["page"]["background"] == [255, 255, 255]
    assert payload["palette"]["colors"]["primary"] == [0, 80, 200]
    assert payload["font_families"]["default"]["primary"] == "Calibri"
    assert payload["callouts"]["types"]["note"]["bg"] == "#EAF2FB"
    # The payload must load back into a coherent Theme.
    theme = epyson._theme_from_raw(payload, "my-theme")
    assert theme.display_name == "My Theme"
    assert theme.css_vars["callout-note-bg"] == "#EAF2FB"
    assert theme.treatment == "creative"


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


def test_user_theme_ids_names_a_corrupt_file(isolated_user_dir):
    isolated_user_dir.mkdir(parents=True, exist_ok=True)
    broken = isolated_user_dir / "broken.epyson"
    broken.write_text("{ not json", encoding="utf-8")
    with pytest.raises(epyson.UserThemeError, match="broken.epyson"):
        user_theme_ids()


def test_user_theme_ids_lists_a_good_file(isolated_user_dir):
    isolated_user_dir.mkdir(parents=True, exist_ok=True)
    good = build_epyson(_form_values())
    (isolated_user_dir / "good.epyson").write_text(
        json.dumps({**good, "layout_name": "good"}), encoding="utf-8"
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


def test_load_all_themes_names_a_corrupt_user_theme(tmp_path, monkeypatch):
    user_dir = tmp_path / "themes"
    user_dir.mkdir()
    (user_dir / "broken.epyson").write_text("{ not json", encoding="utf-8")
    monkeypatch.setattr(epyson, "user_themes_dir", lambda: user_dir)
    with pytest.raises(epyson.UserThemeError) as err:
        epyson.load_all_themes()
    assert "broken.epyson" in str(err.value)
    assert "delete" in str(err.value)


def test_a_theme_without_a_treatment_points_at_the_migration(tmp_path):
    raw = build_epyson(_form_values())
    del raw["treatment"]
    path = tmp_path / "old.epyson"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(epyson.UserThemeError) as err:
        load_user_theme(path)
    assert "'treatment'" in str(err.value)
    assert "migrate_user_theme" in str(err.value)
    epyson.migrate_user_theme(path, "corporate")
    assert load_user_theme(path).treatment == "corporate"


def test_migrating_to_an_unknown_identity_lists_the_identities(tmp_path):
    path = tmp_path / "old.epyson"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(epyson.UserThemeError, match="corporate"):
        epyson.migrate_user_theme(path, "nowhere")


def test_migrating_an_unreadable_file_names_it(tmp_path):
    path = tmp_path / "gone.epyson"
    with pytest.raises(epyson.UserThemeError, match="gone.epyson"):
        epyson.migrate_user_theme(path, "corporate")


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
            "types": {
                kind: {"bg": "#EAF2FB", "border": "#2F6FBF"}
                for kind in epyson._CALLOUT_KINDS
            }
        }
    )
    assert out["callout-note-bg"] == "#EAF2FB"
    assert out["callout-caution-border"] == "#2F6FBF"
