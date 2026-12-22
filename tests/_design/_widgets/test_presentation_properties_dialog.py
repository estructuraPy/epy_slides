from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog

from epy_slides._core import _themes as themes
from epy_slides._design._widgets import app as app_module
from epy_slides._design._widgets.app import SlideWindow
from epy_slides._design._widgets.presentation_properties_dialog import (
    PresentationPropertiesDialog,
)
from epy_slides._design._widgets.tab import MarkdownTab


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_updates_roundtrip(qapp):
    meta = {
        "title": "T",
        "author": "A",
        "theme": "scientific",
        "aspect-ratio": "4:3",
        "transition": "fade",
        "slide-number": "true",
        "footer": "F",
        "copyright": "C",
    }
    dlg = PresentationPropertiesDialog(None, meta)
    fields = {field: value for field, value, _raw in dlg.updates()}
    assert fields["title"] == "T"
    assert fields["author"] == "A"
    assert fields["theme"] == "scientific"
    assert fields["aspect-ratio"] == "4:3"
    assert fields["transition"] == "fade"
    assert fields["slide-number"] == "true"
    assert fields["footer"] == "F"
    assert fields["copyright"] == "C"


def test_slide_number_unchecked_defaults_false(qapp):
    dlg = PresentationPropertiesDialog(None, {})
    fields = {field: value for field, value, _raw in dlg.updates()}
    assert fields["slide-number"] == "false"
    assert fields["aspect-ratio"] == "16:9"


def test_margin_field_roundtrip(qapp):
    dlg = PresentationPropertiesDialog(None, {"margin": "0.1"})
    fields = {field: value for field, value, _raw in dlg.updates()}
    assert fields["margin"] == "0.1"


def test_margin_empty_when_absent(qapp):
    dlg = PresentationPropertiesDialog(None, {})
    fields = {field: value for field, value, _raw in dlg.updates()}
    assert fields["margin"] == ""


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


def test_edit_properties_theme_change_repaints(window, monkeypatch):
    tab = window._current_tab()
    tab.set_initial_text("## Slide\n")
    current = window._current_theme.id
    target = next(tid for tid in themes.THEMES if tid != current)

    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    from epy_slides._design._widgets import (
        presentation_properties_dialog as ppd,
    )

    monkeypatch.setattr(
        ppd.PresentationPropertiesDialog,
        "updates",
        lambda self: [("theme", target, False)],
    )
    applied = {"id": None}
    monkeypatch.setattr(
        window, "_apply_theme", lambda tid, **k: applied.update(id=tid)
    )
    window._edit_properties()
    assert applied["id"] == target


def test_presentation_properties_pick_image(qapp, monkeypatch):
    from PySide6.QtWidgets import QLineEdit

    from epy_slides._design._widgets import (
        presentation_properties_dialog as ppd,
    )
    from epy_slides._design._widgets.presentation_properties_dialog import (
        PresentationPropertiesDialog,
    )

    dlg = PresentationPropertiesDialog(meta={})
    edit = QLineEdit()
    monkeypatch.setattr(
        ppd.QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *a, **k: ("img/cover.png", "")),
    )
    dlg._pick_image(edit)
    assert edit.text() == "img/cover.png"


def test_presentation_properties_pick_image_cancelled(qapp, monkeypatch):
    from PySide6.QtWidgets import QLineEdit

    from epy_slides._design._widgets import (
        presentation_properties_dialog as ppd,
    )
    from epy_slides._design._widgets.presentation_properties_dialog import (
        PresentationPropertiesDialog,
    )

    dlg = PresentationPropertiesDialog(meta={})
    edit = QLineEdit()
    edit.setText("old.png")
    monkeypatch.setattr(
        ppd.QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *a, **k: ("", "")),
    )
    dlg._pick_image(edit)
    assert edit.text() == "old.png"


def test_the_theme_is_chosen_from_thumbnails_not_text(qapp):
    from epy_export.epy_suite_connect import AppearanceGallery, identity_ids

    dlg = PresentationPropertiesDialog(None, {"theme": "scientific"})
    gallery = dlg._theme

    assert isinstance(gallery, AppearanceGallery)
    assert gallery.axis == "identity"
    assert set(identity_ids()) <= set(gallery.ids())
    assert len(gallery.ids()) == len(themes.THEMES)
    assert gallery.current_id() == "scientific"
    assert gallery.iconSize().width() > 0
    assert not gallery.item(0).icon().isNull()


def test_every_theme_id_round_trips_through_the_gallery(qapp):
    for theme_id in themes.THEMES:
        dlg = PresentationPropertiesDialog(None, {"theme": theme_id})
        fields = {field: value for field, value, _raw in dlg.updates()}
        assert fields["theme"] == theme_id


def test_an_unknown_theme_selects_the_first_tile(qapp):
    dlg = PresentationPropertiesDialog(None, {"theme": "no-such-theme"})
    assert dlg._theme.current_id() == dlg._theme.ids()[0]


def test_a_user_theme_is_a_tile_beside_the_published_ones(qapp, monkeypatch):
    from epy_slides._core._themes_base import Theme

    custom = Theme(
        id="my-own",
        display_name="My own",
        qt_palette={},
        css_vars={},
        roles={"primary": "#112233", "accent": "#445566", "page": "#FFFFFF"},
    )
    monkeypatch.setitem(themes.THEMES, "my-own", custom)

    dlg = PresentationPropertiesDialog(None, {"theme": "my-own"})

    assert "my-own" in dlg._theme.ids()
    assert dlg._theme.current_id() == "my-own"
