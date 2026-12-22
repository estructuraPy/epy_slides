from __future__ import annotations

import pytest
from epy_export import epy_suite_connect as door
from PySide6.QtWidgets import QApplication

from epy_slides._core import _i18n
from epy_slides._design._widgets.xref_dialog import CrossRefDialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_the_dialog_is_the_shared_one_bound_to_this_application():
    assert issubclass(CrossRefDialog, door.CrossRefDialog)
    assert CrossRefDialog.i18n is _i18n


def test_the_dialog_lists_the_labels_it_is_given(qapp):
    from epy_export.epy_suite_connect import Label

    dlg = CrossRefDialog([Label(kind="fig", name="fig-a")])
    assert dlg.list_widget.count() == 1
    assert dlg.selected_label() is not None
