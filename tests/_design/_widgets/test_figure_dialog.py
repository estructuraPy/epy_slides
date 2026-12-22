from __future__ import annotations

import pytest
from epy_export import epy_suite_connect as door
from PySide6.QtWidgets import QApplication

from epy_slides._core import _i18n
from epy_slides._design._widgets.figure_dialog import FigureDialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_the_dialog_is_the_shared_one_bound_to_this_application():
    assert issubclass(FigureDialog, door.FigureDialog)
    assert FigureDialog.i18n is _i18n


def test_the_dialog_builds_a_figure(qapp):
    dlg = FigureDialog(default_id="3")
    dlg.path_edit.setText("a.png")
    assert "{#fig-3 width=80%}" in dlg.build_markdown()
