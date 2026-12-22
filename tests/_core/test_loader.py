from __future__ import annotations

import json

import pytest

from epy_slides._core import _loader


def test_read_epyson_loads_a_bundled_catalogue():
    """A real bundled catalogue parses into a dict with its id."""
    data = _loader.read_epyson(_loader.CATALOGS_PACKAGE, "slide_types.epyson")
    assert data["catalog_id"] == "slide_types"


def test_read_epyson_missing_file_raises():
    """A missing bundled asset raises FileNotFoundError naming the file."""
    with pytest.raises(FileNotFoundError, match="does_not_exist.epyson"):
        _loader.read_epyson(_loader.CATALOGS_PACKAGE, "does_not_exist.epyson")


def test_read_slide_types_is_the_catalogue():
    assert "two-column" in _loader.read_slide_types()["types"]


def test_read_slide_treatments_holds_one_treatment_per_identity():
    data = _loader.read_slide_treatments()
    assert data["setting_id"] == "slide_treatments"
    assert "corporate" in data["treatments"]


def test_read_user_theme_json_reads_a_theme_file(tmp_path):
    """A user theme file on disk parses back into its payload."""
    path = tmp_path / "custom.epyson"
    payload = {"layout_name": "custom", "display_name": "Custom"}
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert _loader.read_user_theme_json(path) == payload


def test_read_user_theme_json_bad_json_raises(tmp_path):
    """Malformed JSON on disk raises JSONDecodeError, not silently ignored."""
    path = tmp_path / "broken.epyson"
    path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        _loader.read_user_theme_json(path)
