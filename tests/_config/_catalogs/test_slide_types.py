"""The slide-type catalogue: its shape, its coverage and its single home."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from epy_slides._core import _loader
from epy_slides._core import _slide_types as slide_types
from epy_slides._core._design import DESIGN_BLOCKS

SRC = Path(__file__).resolve().parents[3] / "src" / "epy_slides"
REQUIRED = {
    "title", "section", "agenda", "statement", "big-stat", "quote",
    "two-column", "three-column", "image-fullbleed", "image-left",
    "image-right", "comparison", "timeline", "process-steps", "table",
    "image-caption", "equation-step", "code", "team", "closing",
}  # fmt: skip


def _raw() -> dict:
    return _loader.read_slide_types()


def test_the_file_stem_is_the_catalog_id() -> None:
    assert _raw()["catalog_id"] == "slide_types"
    assert (SRC / "_config" / "_catalogs" / "slide_types.epyson").is_file()


def test_every_required_type_is_offered() -> None:
    assert set(slide_types.layout_ids()) >= REQUIRED


def test_every_type_has_regions_inside_the_slide() -> None:
    for slide in slide_types.types().values():
        assert slide.regions, slide.id
        for region in slide.regions:
            x, y, w, h = region.rect
            assert x >= 0 and y >= 0 and w > 0 and h > 0, (slide.id, region.id)
            assert x + w <= 100.0 and y + h <= 100.0, (slide.id, region.id)


def test_every_skeleton_token_names_a_region_and_every_region_is_written() -> (
    None
):
    token = re.compile(r"@([a-z0-9]+)@")
    for slide in slide_types.types().values():
        if slide.generated:
            continue
        used = set(token.findall(slide.skeleton))
        assert used == {r.id for r in slide.regions}, slide.id


def test_every_region_kind_is_declared_in_both_languages() -> None:
    kinds = _raw()["kinds"]
    for slide in slide_types.types().values():
        for region in slide.regions:
            assert region.kind in kinds, (slide.id, region.id)
            assert kinds[region.kind]["takes"]
            assert kinds[region.kind]["takes_es"]


def test_every_type_is_labelled_in_both_languages() -> None:
    for slide in slide_types.types().values():
        assert slide.label["en"] and slide.label["es"], slide.id
        assert slide.description["en"] and slide.description["es"], slide.id


def test_leaf_objects_are_written_on_one_line() -> None:
    text = (SRC / "_config" / "_catalogs" / "slide_types.epyson").read_text(
        encoding="utf-8"
    )
    # A leaf holds only scalars: a region's rect is the example. An
    # expanded leaf would leave a line that is just a number and a comma.
    assert not re.search(r"^\s*-?\d+(\.\d+)?,?$", text, re.MULTILINE)


def _catalogue_strings(node: ast.AST) -> list[str]:
    # The design blocks (cards, timeline...) are components a slide holds,
    # not slide types, so their own table is not a second list of types.
    shared = set(DESIGN_BLOCKS) | {"title", "code", "table", "quote"}
    ids = set(slide_types.layout_ids()) - shared
    return [
        child.value
        for child in ast.walk(node)
        if isinstance(child, ast.Constant) and child.value in ids
    ]


def test_no_module_keeps_a_second_list_of_the_types() -> None:
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            is_literal = isinstance(
                node, (ast.Tuple, ast.List, ast.Set, ast.Dict)
            )
            if is_literal and len(set(_catalogue_strings(node))) >= 3:
                offenders.append(f"{path.name}:{node.lineno}")
    assert not offenders, offenders


def test_the_diagram_type_has_one_region_that_fits_both_ratios() -> None:
    slide = slide_types.types()["diagram"]
    regions = [r for r in slide.regions if r.kind == "diagram"]
    assert len(regions) == 1
    assert slide.placement == "grid"
    _, _, w, h = regions[0].rect
    for ratio in (16 / 9, 4 / 3):
        # Physical width over height of the region on that canvas.
        assert w * ratio / h > 1.0, ratio
    assert "@diagram@" in slide.skeleton
    assert _raw()["kinds"]["diagram"]["takes_es"]
