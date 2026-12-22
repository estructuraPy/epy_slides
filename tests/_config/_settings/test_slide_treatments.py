"""The slide treatments: one per identity the owner publishes."""

from __future__ import annotations

import epy_export

from epy_slides._core import _loader, _treatments

FAMILIES = {
    "title_slide", "heading", "background", "bullets", "divider",
    "frames", "table", "typography", "transition", "figure", "body",
}  # fmt: skip


def test_the_identity_ids_equal_the_owners_set() -> None:
    assert set(_treatments.treatment_ids()) == set(epy_export.appearances())


def test_the_file_stem_is_the_catalog_id() -> None:
    assert _loader.read_slide_treatments()["setting_id"] == "slide_treatments"


def test_every_treatment_declares_every_family_with_a_known_variant() -> None:
    data = _loader.read_slide_treatments()
    for name, spec in data["treatments"].items():
        assert set(spec) == FAMILIES, name
        for family, variants in data["parts"].items():
            assert spec[family]["variant"] in variants, (name, family)
        for which in ("slide", "title"):
            assert spec["background"][which] in data["shapes"], name
        assert spec["transition"] in data["metrics"]["pptx_transitions"]


def test_the_formal_identities_add_no_structure() -> None:
    data = _loader.read_slide_treatments()
    for name in ("corporate", "professional"):
        spec = data["treatments"][name]
        assert spec["heading"]["variant"] == "formal"
        assert spec["title_slide"]["variant"] == "centered"
        assert data["parts"]["heading"]["formal"] == []
        assert data["parts"]["title_slide"]["centered"] == []
        assert data["shapes"][spec["background"]["slide"]] == []


def test_there_is_no_quotation_identity() -> None:
    assert "quotation" not in _treatments.treatment_ids()


def test_the_looser_identities_differ_from_each_other() -> None:
    data = _loader.read_slide_treatments()["treatments"]
    looks = {
        name: (
            spec["title_slide"]["variant"],
            spec["heading"]["variant"],
            spec["bullets"].get("glyph"),
            spec["frames"]["variant"],
        )
        for name, spec in data.items()
    }
    assert len(set(looks.values())) >= 8
