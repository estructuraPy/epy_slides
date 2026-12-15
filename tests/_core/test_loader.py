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
    assert data["catalog_id"] == "slide_treatments"
    assert "corporate" in data["treatments"]


def test_write_then_read_user_theme_json_round_trips(tmp_path):
    """A written user theme file reads back with the same payload."""
    path = tmp_path / "custom.epyson"
    payload = {"layout_name": "custom", "display_name": "Custom"}
    _loader.write_user_theme_json(path, payload)
    assert _loader.read_user_theme_json(path) == payload


def test_read_user_theme_json_bad_json_raises(tmp_path):
    """Malformed JSON on disk raises JSONDecodeError, not silently ignored."""
    path = tmp_path / "broken.epyson"
    path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        _loader.read_user_theme_json(path)


def test_list_user_theme_files_empty_dir_absent(tmp_path):
    """A non-existent user-theme dir yields an empty list, not an error."""
    assert _loader.list_user_theme_files(tmp_path / "does_not_exist") == []


def test_list_user_theme_files_lists_epyson_only(tmp_path):
    """Only ``.epyson`` files in the directory are listed, sorted by name."""
    (tmp_path / "b.epyson").write_text("{}", encoding="utf-8")
    (tmp_path / "a.epyson").write_text("{}", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignore me", encoding="utf-8")
    files = _loader.list_user_theme_files(tmp_path)
    assert [p.name for p in files] == ["a.epyson", "b.epyson"]
