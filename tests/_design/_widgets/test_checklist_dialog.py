from __future__ import annotations

import pytest
from epy_export import epy_suite_connect as door
from PySide6.QtWidgets import QApplication

from epy_slides._core import _i18n
from epy_slides._design._widgets.checklist_dialog import ChecklistDialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_the_dialog_is_the_shared_one_bound_to_this_application():
    assert issubclass(ChecklistDialog, door.ChecklistDialog)
    assert ChecklistDialog.i18n is _i18n


def test_the_dialog_builds_a_checklist(qapp):
    dlg = ChecklistDialog()
    assert "- [ ] Item 1" in dlg.build_markdown()
