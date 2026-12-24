from __future__ import annotations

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

