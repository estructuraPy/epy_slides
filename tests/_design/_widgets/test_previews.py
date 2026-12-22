from __future__ import annotations

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

from epy_slides._core import _slide_types as slide_types
from epy_slides._design._widgets._previews import (
    LAYOUT_THUMB,
    layout_preview,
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


def test_layout_preview_for_every_design_block(qapp):
    from epy_slides._core._design import DESIGN_BLOCKS

    for kind in DESIGN_BLOCKS:
        pix = layout_preview(kind)
        assert not pix.isNull(), kind
        assert pix.size() == LAYOUT_THUMB


def test_design_block_dialog_lists_all_blocks(qapp):
    from epy_slides._core._design import DESIGN_BLOCKS
    from epy_slides._design._widgets.design_block_dialog import (
        DesignBlockDialog,
    )

    dlg = DesignBlockDialog()
    assert dlg._list.count() == len(DESIGN_BLOCKS)
    assert dlg.selected_kind() in DESIGN_BLOCKS
