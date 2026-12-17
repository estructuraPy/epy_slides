from __future__ import annotations

import pytest

from epy_slides._core import _themes as themes
from epy_slides._core._design import (
    DESIGN_BLOCK_LABELS,
    DESIGN_BLOCKS,
    DISCLOSURE_KINDS,
    DISCLOSURE_PRESETS,
    DesignBlockError,
    design_block,
    design_css,
    disclosure_block,
    document_css,
)

_SELECTORS = (
    ".lead",
    ".badge",
    ".card",
    ".cards",
    ".stat",
    ".stats",
    ".timeline",
    ".agenda",
    ".disclosure",
)


def test_every_block_has_label_skeleton_and_token():
    assert len(DESIGN_BLOCKS) == 8
    for kind in DESIGN_BLOCKS:
        assert kind in DESIGN_BLOCK_LABELS
        skeleton, token = design_block(kind)
        assert skeleton.strip()
        assert token
        assert token in skeleton


def test_an_unknown_design_block_is_refused_by_name():
    with pytest.raises(DesignBlockError, match="does-not-exist"):
        design_block("does-not-exist")


def test_design_css_defines_component_selectors():
    theme = themes.get(themes.DEFAULT_THEME_ID)
    css = design_css(theme, scope="")
    for selector in _SELECTORS:
        assert selector in css


def test_design_css_scope_prefix_applied():
    theme = themes.get(themes.DEFAULT_THEME_ID)
    css = design_css(theme, scope=".reveal ")
    assert ".reveal .stat" in css


def test_document_css_wraps_components_with_root_vars():
    theme = themes.get(themes.DEFAULT_THEME_ID)
    css = document_css(theme)
    assert "--epy-primary" in css
    assert ".stat" in css


def test_stat_block_is_a_big_number_with_label():
    skeleton, _ = design_block("stat")
    assert "{.stat}" in skeleton
    assert "{.stat-label}" in skeleton
    assert "**42**" in skeleton


def test_disclosure_presets_render_a_disclosure_block():
    assert set(DISCLOSURE_KINDS) == set(DISCLOSURE_PRESETS)
    assert {"ai", "integrity"} <= set(DISCLOSURE_PRESETS)
    for kind in DISCLOSURE_KINDS:
        label, text = DISCLOSURE_PRESETS[kind]
        assert label and text
        skeleton, token = disclosure_block(kind)
        assert "{.disclosure}" in skeleton
        assert token in skeleton
    with pytest.raises(DesignBlockError, match="nope"):
        disclosure_block("nope")


def test_the_big_figure_follows_the_identitys_declared_scale():
    from epy_slides._core import _treatments

    for identity in _treatments.treatment_ids():
        scale = _treatments.treatment(identity)["figure"]["scale"]
        css = design_css(themes.get(identity), scope="")
        assert f"font-size: calc(2.2em * {scale});" in css
        assert f"calc(1.8em * {scale})" in css
        assert f"calc(1.5em * {scale})" in css


def test_the_classic_figure_is_smaller_than_the_base_figure():
    from epy_slides._core import _treatments

    classic = _treatments.treatment("classic")["figure"]["scale"]
    others = {
        _treatments.treatment(i)["figure"]["scale"]
        for i in _treatments.treatment_ids()
        if i != "classic"
    }
    assert classic < min(others)
