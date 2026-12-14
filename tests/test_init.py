from __future__ import annotations

import re

import epy_slides as es
from epy_slides import SlideDeck, __version__


class TestImportability:
    def test_package_importable(self):
        assert es is not None

    def test_slidedeck_importable(self):
        from epy_slides import SlideDeck

        assert isinstance(SlideDeck, type)


class TestVersion:
    def test_version_attribute_exists(self):
        assert hasattr(es, "__version__")

    def test_version_is_string(self):
        assert isinstance(es.__version__, str)

    def test_version_semver_format(self):
        parts = es.__version__.split(".")
        assert len(parts) == 3, f"Expected 3 version parts, got {parts}"

    def test_version_parts_are_numeric(self):
        for part in es.__version__.split("."):
            assert re.match(r"^\d+", part), (
                f"Non-numeric version part: {part!r}"
            )


class TestAllContract:
    _EXPECTED = [
        "SlideDeck",
        "export_pptx",
        "parse_front_matter",
        "render_revealjs",
        "reveal_css_for",
        "themes",
        "__version__",
    ]

    def test_all_exists(self):
        assert hasattr(es, "__all__")

    def test_all_matches_declared_contract(self):
        assert sorted(es.__all__) == sorted(self._EXPECTED)

    def test_all_symbols_importable(self):
        for name in es.__all__:
            assert hasattr(es, name), (
                f"__all__ member {name!r} not found on module"
            )


def test_public_exports():
    assert isinstance(__version__, str)
    assert SlideDeck.__module__.startswith("epy_slides")
