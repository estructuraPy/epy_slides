from __future__ import annotations

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

from epy_slides._core import _slide_types as slide_types
from epy_slides._core import _themes as themes
from epy_slides._design._ui import _previews
from epy_slides._design._ui._previews import (
    LAYOUT_THUMB,
    THEME_THUMB,
    layout_preview,
    theme_preview,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_layout_preview_for_every_layout(qapp):
    for layout_id in slide_types.layout_ids():
        pix = layout_preview(layout_id)
        assert not pix.isNull()
        assert pix.size() == LAYOUT_THUMB


def test_layout_preview_unknown_id_falls_back(qapp):
    pix = layout_preview("no-such-layout")
    assert not pix.isNull()
    assert pix.size() == LAYOUT_THUMB


def test_layout_preview_draws_a_type_from_its_regions(qapp):
    drawn = {
        layout_id: layout_preview(layout_id).toImage()
        for layout_id in ("two-column", "team", "image-left", "code")
    }
    assert len({bytes(img.constBits()) for img in drawn.values()}) == 4


def test_layout_preview_custom_size(qapp):
    pix = layout_preview("section", QSize(48, 30))
    assert pix.size() == QSize(48, 30)


def test_theme_preview_for_every_theme(qapp):
    assert themes.THEMES, "the theme catalogue must not be empty"
    for theme in themes.THEMES.values():
        pix = theme_preview(theme)
        assert not pix.isNull()
        assert pix.size() == THEME_THUMB


def test_theme_preview_custom_size(qapp):
    theme = themes.get("corporate")
    pix = theme_preview(theme, QSize(120, 76))
    assert pix.size() == QSize(120, 76)


def test_layout_preview_for_every_design_block(qapp):
    from epy_slides._core._design import DESIGN_BLOCKS

    for kind in DESIGN_BLOCKS:
        pix = layout_preview(kind)
        assert not pix.isNull(), kind
        assert pix.size() == LAYOUT_THUMB


def test_design_block_dialog_lists_all_blocks(qapp):
    from epy_slides._core._design import DESIGN_BLOCKS
    from epy_slides._design._ui.design_block_dialog import DesignBlockDialog

    dlg = DesignBlockDialog()
    assert dlg._list.count() == len(DESIGN_BLOCKS)
    assert dlg.selected_kind() in DESIGN_BLOCKS


def test_theme_gallery_lists_all_themes(qapp):
    from epy_slides._design._ui.theme_gallery_dialog import ThemeGalleryDialog

    dlg = ThemeGalleryDialog(current_id=themes.DEFAULT_THEME_ID)
    assert dlg._list.count() == len(themes.THEMES)
    assert dlg.selected_theme_id()


def test_color_falls_back_to_string_fallback():
    from PySide6.QtGui import QColor

    # An invalid value with a string fallback returns a QColor of the string.
    result = _previews._color("not-a-color", "#112233")
    assert isinstance(result, QColor)
    assert result.name().lower() == "#112233"


def test_color_returns_qcolor_fallback_object():
    from PySide6.QtGui import QColor

    fallback = QColor("#445566")
    result = _previews._color(None, fallback)
    assert result is fallback


def test_primary_family_empty_for_blank_stack():
    assert _previews._primary_family(None) == ""
    assert _previews._primary_family("") == ""


def test_primary_family_strips_quotes():
    assert _previews._primary_family('"Segoe UI", sans-serif') == "Segoe UI"
