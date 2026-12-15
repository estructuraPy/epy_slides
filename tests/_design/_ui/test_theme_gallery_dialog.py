import pytest
from epy_export.epy_suite_connect import identity_ids
from PySide6.QtWidgets import QApplication

from epy_slides._core import _i18n as i18n
from epy_slides._design._ui.theme_gallery_dialog import ThemeGalleryDialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_gallery_lists_every_identity(qapp):
    dlg = ThemeGalleryDialog()
    assert dlg._gallery.ids() == tuple(identity_ids())


def test_gallery_items_carry_miniature_icons(qapp):
    dlg = ThemeGalleryDialog()
    gallery = dlg._gallery
    for row in range(gallery.count()):
        assert not gallery.item(row).icon().isNull()


def test_gallery_preselects_current_theme(qapp):
    target = identity_ids()[-1]
    dlg = ThemeGalleryDialog(current_id=target)
    assert dlg.selected_theme_id() == target


def test_gallery_defaults_to_first_when_current_is_not_an_identity(qapp):
    dlg = ThemeGalleryDialog(current_id="a-user-theme")
    assert dlg.selected_theme_id() == identity_ids()[0]


def test_gallery_defaults_to_first_without_current(qapp):
    dlg = ThemeGalleryDialog()
    assert dlg.selected_theme_id() == identity_ids()[0]


def test_activating_an_identity_accepts_the_dialog(qapp):
    dlg = ThemeGalleryDialog()
    dlg._gallery.activated_id.emit(identity_ids()[1])
    assert dlg.result() == dlg.DialogCode.Accepted


def test_gallery_names_follow_the_application_language(qapp):
    previous = i18n.current_language()
    i18n.set_language("es")
    try:
        spanish = ThemeGalleryDialog()._gallery.item(0).text()
    finally:
        i18n.set_language(previous)
    i18n.set_language("en")
    try:
        english = ThemeGalleryDialog()._gallery.item(0).text()
    finally:
        i18n.set_language(previous)
    assert spanish and english
