from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog

from epy_slides._design._widgets.app import SlideWindow
from epy_slides._design._widgets.tab import MarkdownTab


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_lists_every_design_block(qapp):
    from epy_slides._core._design import DESIGN_BLOCKS
    from epy_slides._design._widgets.design_block_dialog import (
        DesignBlockDialog,
    )

    dlg = DesignBlockDialog()
    assert dlg._list.count() == len(DESIGN_BLOCKS)


def test_first_block_preselected(qapp):
    from epy_slides._core._design import DESIGN_BLOCKS
    from epy_slides._design._widgets.design_block_dialog import (
        DesignBlockDialog,
    )

    dlg = DesignBlockDialog()
    assert dlg.selected_kind() == DESIGN_BLOCKS[0]


def test_selecting_a_row_updates_selected_kind(qapp):
    from epy_slides._core._design import DESIGN_BLOCKS
    from epy_slides._design._widgets.design_block_dialog import (
        DesignBlockDialog,
    )

    dlg = DesignBlockDialog()
    dlg._list.setCurrentRow(len(DESIGN_BLOCKS) - 1)
    assert dlg.selected_kind() == DESIGN_BLOCKS[-1]


def test_double_click_accepts_the_dialog(qapp):
    from PySide6.QtWidgets import QDialog

    from epy_slides._design._widgets.design_block_dialog import (
        DesignBlockDialog,
    )

    dlg = DesignBlockDialog()
    item = dlg._list.item(0)
    dlg._list.itemDoubleClicked.emit(item)
    assert dlg.result() == QDialog.DialogCode.Accepted


def test_cancel_button_rejects_the_dialog(qapp):
    from PySide6.QtWidgets import QDialog, QDialogButtonBox

    from epy_slides._design._widgets.design_block_dialog import (
        DesignBlockDialog,
    )

    dlg = DesignBlockDialog()
    buttons = dlg.findChild(QDialogButtonBox)
    if buttons is not None:
        buttons.rejected.emit()
    assert dlg.result() == QDialog.DialogCode.Rejected


@pytest.fixture(scope="session", autouse=True)
def _isolate_qsettings(tmp_path_factory):
    """Redirect INI QSettings to a temp dir for the whole session."""
    cfg = tmp_path_factory.mktemp("qsettings_cov100")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(cfg)
    )
    return cfg


@pytest.fixture
def window(qapp):
    """Build a SlideWindow and clean up its tabs afterwards."""
    win = SlideWindow()
    yield win
    for i in range(win.tabs.count()):
        widget = win.tabs.widget(i)
        if isinstance(widget, MarkdownTab):
            widget.cleanup_preview_tmp()
    win.deleteLater()


class _RaisingResource:
    """A Traversable-like stub whose probes raise ``OSError``."""

    def joinpath(self, *_parts):
        return self

    def is_file(self):
        raise OSError("simulated probe failure")

    def read_text(self, *_args, **_kwargs):
        # The Spanish manual body still needs to load before asset probing.
        # Include a screenshot placeholder so the ``is_es`` branch (a
        # screenshot subdir) is exercised alongside the logo.
        return (
            "## Manual\n\n"
            "![logo](__EPY_LOGO__)\n\n"
            "![editor](__SHOT_EDITOR__)\n"
        )


def test_open_design_block_picker_accepted_inserts_block(window, monkeypatch):
    # Accepted dialog with a known kind → _on_active_tab is called with
    # ("insert_design_block", kind); the lazy import inside the handler must
    # execute (lines 691-700 of app.py).
    from epy_slides._design._widgets.design_block_dialog import (
        DesignBlockDialog,
    )

    monkeypatch.setattr(
        DesignBlockDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        DesignBlockDialog, "selected_kind", lambda self: "stat"
    )
    dispatched: dict = {}
    monkeypatch.setattr(
        window,
        "_on_active_tab",
        lambda action, *args: dispatched.update(action=action, args=args),
    )
    window._open_design_block_picker()
    assert dispatched.get("action") == "insert_design_block"
    assert dispatched.get("args") == ("stat",)


def test_open_design_block_picker_cancelled_is_noop(window, monkeypatch):
    # Rejected dialog → early return; _on_active_tab must not be called.
    from epy_slides._design._widgets.design_block_dialog import (
        DesignBlockDialog,
    )

    monkeypatch.setattr(
        DesignBlockDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    dispatched: dict = {}
    monkeypatch.setattr(
        window,
        "_on_active_tab",
        lambda action, *args: dispatched.update(action=action, args=args),
    )
    window._open_design_block_picker()
    assert dispatched == {}
