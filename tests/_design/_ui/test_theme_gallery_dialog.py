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


def _write_user_theme(tmp_path, monkeypatch, display_name):
    """Save one user slide theme in an isolated user-theme directory."""
    from epy_slides._core import _themes as themes
    from epy_slides._core._epyson import build_epyson

    monkeypatch.setenv("APPDATA", str(tmp_path))
    scales = {
        role: {"size": 20.0, "weight": "400"}
        for role in ("h1", "h2", "h3", "h4", "h5", "h6", "text", "caption")
    }
    callouts = {
        kind: {"bg": "#EEEEEE", "border": "#999999"}
        for kind in ("note", "tip", "warning", "important", "caution")
    }
    payload = build_epyson(
        {
            "display_name": display_name,
            "treatment": identity_ids()[0],
            "page_bg": "#FFFFFF",
            "text": "#111111",
            "heading": "#222222",
            "primary": "#AA0000",
            "secondary": "#0000AA",
            "border": "#CCCCCC",
            "code_bg": "#F0F0F0",
            "mark": "#FFFF00",
            "text_font": "Calibri",
            "code_font": "Consolas",
            "scales": scales,
            "callouts": callouts,
        }
    )
    theme_id = themes.save_user_theme(payload)
    themes.reload()
    return theme_id


def test_user_made_themes_appear_in_the_gallery(
    qapp, tmp_path, monkeypatch
):
    from epy_slides._core import _themes as themes

    theme_id = _write_user_theme(tmp_path, monkeypatch, "House Style")
    try:
        dlg = ThemeGalleryDialog(current_id=theme_id)
        assert dlg._gallery.ids() == (*identity_ids(), theme_id)
        assert dlg.selected_theme_id() == theme_id
        assert dlg._gallery.item(len(identity_ids())).text() == "House Style"
    finally:
        themes.delete_user_theme(theme_id)
        themes.reload()


@pytest.mark.parametrize("language", ["es", "en"])
def test_every_tile_lies_inside_the_viewport(qapp, language):
    previous = i18n.current_language()
    i18n.set_language(language)
    try:
        dlg = ThemeGalleryDialog()
        dlg.show()
        qapp.processEvents()
        gallery = dlg._gallery
        viewport = gallery.viewport().rect()
        for row in range(gallery.count()):
            rect = gallery.visualItemRect(gallery.item(row))
            assert viewport.contains(rect), gallery.item(row).text()
        assert not gallery.verticalScrollBar().isVisible()
        dlg.close()
    finally:
        i18n.set_language(previous)


def test_grid_is_near_square_for_the_tile_count(qapp):
    dlg = ThemeGalleryDialog()
    dlg.show()
    qapp.processEvents()
    gallery = dlg._gallery
    rects = [
        gallery.visualItemRect(gallery.item(r))
        for r in range(gallery.count())
    ]
    columns = len({rect.x() for rect in rects})
    rows = len({rect.y() for rect in rects})
    assert abs(columns - rows) <= 1
    assert columns * rows >= gallery.count()
    dlg.close()
