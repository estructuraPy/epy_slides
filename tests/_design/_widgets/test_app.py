from __future__ import annotations

import importlib.resources
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from epy_export._ui import editor_window
from epy_export.epy_suite_connect import bibtex
from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDropEvent, QPixmap
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox

from epy_slides._core import _i18n as i18n
from epy_slides._core import _themes as themes
from epy_slides._design._widgets import app as app_module
from epy_slides._design._widgets import tab as tab_module
from epy_slides._design._widgets.app import (
    SUPPORTED_EXTENSIONS,
    SlideWindow,
    _build_parser,
    _load_manual_text,
    _run_gui,
    main,
)
from epy_slides._design._widgets.tab import MarkdownTab


@pytest.fixture
def window(qapp):
    win = SlideWindow()
    yield win
    for index in range(win.tabs.count()):
        widget = win.tabs.widget(index)
        if isinstance(widget, MarkdownTab):
            widget.cleanup_preview_tmp()
    win.deleteLater()


def test_the_action_exists_and_is_in_the_export_menu(window) -> None:
    assert hasattr(window, "act_docs_export")
    titles = [action.text() for action in window.export_menu.actions()]
    assert "Export via epy_docs..." in titles


def test_it_sits_after_the_deck_exports(window) -> None:
    # ePy Docs makes documents, not decks: what it produces is the
    # handout, not the presentation. A separator says that without a
    # sentence.
    actions = list(window.export_menu.actions())
    docs = next(
        index
        for index, action in enumerate(actions)
        if action.text() == "Export via epy_docs..."
    )
    assert actions[docs - 1].isSeparator()


def test_it_is_offered_when_the_engine_can_be_reached(
    qapp, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Enablement is decided when the window is built, which is when ePy
    # Studio's hint is already in the environment.
    from epy_slides._design._widgets import app as app_module

    monkeypatch.setattr(app_module, "docs_available", lambda: True)
    win = SlideWindow()
    try:
        assert win.act_docs_export.isEnabled()
    finally:
        win.deleteLater()


def test_it_is_greyed_with_a_reason_when_it_cannot(
    qapp, monkeypatch: pytest.MonkeyPatch
) -> None:
    from epy_slides._design._widgets import app as app_module

    monkeypatch.setattr(app_module, "docs_available", lambda: False)
    win = SlideWindow()
    try:
        assert not win.act_docs_export.isEnabled()
        assert "epy-docs" in win.act_docs_export.toolTip()
    finally:
        win.deleteLater()


def test_an_unsaved_deck_is_asked_about_before_anything_opens(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The engine reads a FILE, so an unsaved buffer has nothing to give
    # it. Saving somebody's deck because they opened an export dialog is
    # not the export they asked for.
    from PySide6.QtWidgets import QMessageBox

    from epy_slides._design._widgets import app as app_module

    asked: list[str] = []

    def _decline(*args: object, **kwargs: object) -> object:
        asked.append("asked")
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(app_module.QMessageBox, "question", _decline)
    opened: list[str] = []
    from epy_slides._design._widgets import docs_export_dialog as ded

    monkeypatch.setattr(
        ded.DocsExportDialog,
        "exec",
        lambda self: opened.append("opened") or QDialog.DialogCode.Rejected,
    )
    window._export_via_docs()
    assert asked == ["asked"]
    assert opened == []


def test_the_render_runs_off_the_interface_thread(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A render may take minutes and may start a child interpreter.
    # Doing it on the GUI thread freezes the window for the whole of it.
    from epy_slides._design._widgets import docs_export_dialog as ded

    source = tmp_path / "charla.md"
    source.write_text("# Titulo\n\nUn parrafo.\n", encoding="utf-8")
    tab = window._current_tab()
    assert tab is not None
    # Both are read-only properties on the tab, so the type is what
    # answers: the point here is the thread, not how a tab is loaded.
    monkeypatch.setattr(type(tab), "path", property(lambda self: source))
    monkeypatch.setattr(type(tab), "dirty", property(lambda self: False))

    monkeypatch.setattr(
        ded.DocsExportDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    started: list[str] = []
    monkeypatch.setattr(
        ded._RenderWorker, "start", lambda self: started.append("started")
    )
    window._export_via_docs()
    assert started == ["started"]
    assert isinstance(window._docs_worker, ded._RenderWorker)


def test_the_engines_message_is_the_one_shown(
    window, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The library's own diagnosis is what a reader can act on; a generic
    # "export failed" sends them to the wrong place.
    from epy_slides._design._widgets import app as app_module

    shown: list[str] = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "critical",
        lambda *args, **kwargs: shown.append(args[2]),
    )
    window._on_docs_done_err("Quarto is not installed")
    assert shown
    assert "Quarto is not installed" in shown[0]


def test_success_says_where_the_documents_went(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    window._on_docs_done_ok(str(tmp_path / "out"))
    assert "out" in window.statusBar().currentMessage()


def test_no_current_tab_is_a_noop(
    window, monkeypatch: pytest.MonkeyPatch
) -> None:
    # With nothing open there is nothing to export; the dialog must never
    # even be constructed.
    from epy_slides._design._widgets import docs_export_dialog as ded

    monkeypatch.setattr(window, "_current_tab", lambda: None)
    opened: list[str] = []
    monkeypatch.setattr(
        ded.DocsExportDialog,
        "exec",
        lambda self: opened.append("opened") or QDialog.DialogCode.Rejected,
    )
    window._export_via_docs()  # must not raise
    assert opened == []


def test_a_failed_save_stops_before_the_dialog(
    window, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The person agreed to save, but the save itself did not succeed (e.g.
    # a Save As they then cancelled) — exporting must not proceed on an
    # unsaved buffer.
    from PySide6.QtWidgets import QMessageBox

    from epy_slides._design._widgets import app as app_module
    from epy_slides._design._widgets import docs_export_dialog as ded

    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *a, **k: QMessageBox.StandardButton.Save,
    )
    monkeypatch.setattr(window, "_save_current", lambda: False)
    opened: list[str] = []
    monkeypatch.setattr(
        ded.DocsExportDialog,
        "exec",
        lambda self: opened.append("opened") or QDialog.DialogCode.Rejected,
    )
    window._export_via_docs()
    assert opened == []


def test_a_path_still_missing_after_a_reported_save_is_a_noop(
    window, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Defensive guard at app.py:1300.

    Reading ``_save_current`` / ``_save_current_as`` (app.py) and
    ``Tab.save_as`` (_widgets/tab.py, 2026-09-15) shows that on any successful
    save the tab's ``.path`` is set unconditionally before ``True`` is
    returned, so under the real save flow this branch cannot fire today.
    It stands as a guard against that invariant changing, so it is
    exercised the same way the render test above already stubs tab
    state: by mocking ``_save_current`` itself to report success while
    the tab's own ``.path`` still reads ``None`` — not by forcing an
    otherwise-impossible object state.
    """
    from PySide6.QtWidgets import QMessageBox

    from epy_slides._design._widgets import app as app_module
    from epy_slides._design._widgets import docs_export_dialog as ded

    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *a, **k: QMessageBox.StandardButton.Save,
    )
    monkeypatch.setattr(window, "_save_current", lambda: True)
    tab = window._current_tab()
    assert tab is not None
    monkeypatch.setattr(type(tab), "path", property(lambda self: None))
    opened: list[str] = []
    monkeypatch.setattr(
        ded.DocsExportDialog,
        "exec",
        lambda self: opened.append("opened") or QDialog.DialogCode.Rejected,
    )
    window._export_via_docs()
    assert opened == []


def test_the_dialog_dismissed_starts_no_export(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A saved, clean deck skips the save prompt outright; dismissing the
    # export dialog itself (Cancel/Esc) must still start no worker.
    from epy_slides._design._widgets import docs_export_dialog as ded

    source = tmp_path / "charla.md"
    source.write_text("# Titulo\n\nUn parrafo.\n", encoding="utf-8")
    tab = window._current_tab()
    assert tab is not None
    monkeypatch.setattr(type(tab), "path", property(lambda self: source))
    monkeypatch.setattr(type(tab), "dirty", property(lambda self: False))

    monkeypatch.setattr(
        ded.DocsExportDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    started: list[str] = []
    monkeypatch.setattr(
        ded._RenderWorker, "start", lambda self: started.append("started")
    )
    window._export_via_docs()
    assert started == []


@pytest.fixture(scope="session", autouse=True)
def _isolate_qsettings(tmp_path_factory):
    """Redirect INI-format QSettings for the whole session to a temp dir."""
    cfg = tmp_path_factory.mktemp("qsettings")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(cfg),
    )
    return cfg


@pytest.fixture
def window_2(qapp):
    """Build a SlideWindow and clean up its tabs afterwards."""
    win = SlideWindow()
    yield win
    for i in range(win.tabs.count()):
        widget = win.tabs.widget(i)
        if isinstance(widget, MarkdownTab):
            widget.cleanup_preview_tmp()
    win.deleteLater()


def test_load_welcome_returns_deck():
    text = _load_manual_text("welcome.md")
    assert "---" in text
    assert isinstance(text, str)


def test_load_manual_text_resolves_placeholders():
    text = _load_manual_text("welcome.md")
    # The logo placeholder must be replaced (no raw token remains).
    assert "__EPY_LOGO__" not in text


def test_load_manual_text_refuses_a_missing_manual():
    with pytest.raises(FileNotFoundError):
        _load_manual_text("this_file_does_not_exist.md")


def test_load_manual_text_refuses_a_missing_image_naming_it(monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_MANUAL_IMAGES",
        {"__EPY_LOGO__": (False, "no_such_image.png")},
    )
    with pytest.raises(FileNotFoundError, match="no_such_image.png"):
        _load_manual_text("welcome.md")


def test_supported_extensions():
    assert {".md", ".markdown", ".qmd"} == SUPPORTED_EXTENSIONS


def test_load_manual_text_spanish_variant_resolves():
    # The Spanish manual stem ends with ``_es``; its screenshot resolution
    # prefers the ``*_es.png`` variants and still drops the logo token.
    text = _load_manual_text("welcome_es.md")
    assert "__EPY_LOGO__" not in text
    assert isinstance(text, str)


def test_window_builds_with_welcome_tab(window_2):
    assert window_2.tabs.count() == 1
    assert isinstance(window_2._current_tab(), MarkdownTab)
    # The toolbar dropdowns and theme actions were created.
    assert window_2._toolbar_buttons
    assert window_2.theme_controller.actions
    assert window_2.lang_actions == {
        "en": window_2.lang_actions["en"],
        "es": window_2.lang_actions["es"],
    }


def test_current_theme_is_a_known_theme(window_2):
    assert window_2._current_theme.id in themes.THEMES


def test_new_tab_adds_empty_tab(window_2):
    before = window_2.tabs.count()
    tab = window_2._new_tab()
    assert window_2.tabs.count() == before + 1
    assert tab.text() == ""
    assert window_2._current_tab() is tab


def test_open_path_loads_file(window_2, tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text("## Slide\n", encoding="utf-8")
    window_2.open_path(deck)
    tab = window_2._current_tab()
    assert tab is not None
    assert tab.text() == "## Slide\n"
    assert tab.path == deck.resolve()


def test_open_path_focuses_existing_tab(window_2, tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text("## A\n", encoding="utf-8")
    window_2.open_path(deck)
    count_after_first = window_2.tabs.count()
    window_2.open_path(deck)  # same path → must not add a new tab
    assert window_2.tabs.count() == count_after_first


def test_open_path_with_theme_front_matter_applies_it(window_2, tmp_path):
    # The deck's own `theme:` front matter is applied for display, but
    # must not overwrite the user's saved preference (persist=False).
    window_2._settings.setValue("theme", "corporate")
    deck = tmp_path / "themed.md"
    deck.write_text("---\ntheme: minimal\n---\n\n## Slide\n", encoding="utf-8")
    window_2.open_path(deck)
    assert window_2._current_theme.id == "minimal"
    assert window_2.theme_controller.actions["minimal"].isChecked()
    assert str(window_2._settings.value("theme")) == "corporate"


def test_open_path_theme_guard_counter_examples(window_2, tmp_path):
    # Counter-example: no `theme:` key, and an unknown theme id, must both
    # leave the current theme untouched.
    window_2._apply_theme("scientific", persist=True)

    no_theme = tmp_path / "plain.md"
    no_theme.write_text("## Slide\n", encoding="utf-8")
    window_2.open_path(no_theme)
    assert window_2._current_theme.id == "scientific"

    unknown_theme = tmp_path / "bogus.md"
    unknown_theme.write_text(
        "---\ntheme: no-such-theme\n---\n\n## Slide\n", encoding="utf-8"
    )
    window_2.open_path(unknown_theme)
    assert window_2._current_theme.id == "scientific"


def test_open_path_non_file_is_handled(window_2, tmp_path, monkeypatch):
    missing = tmp_path / "nope.md"
    # open_path warns via a modal QMessageBox for a non-file; stub it so
    # the static exec() does not block forever under the offscreen platform.
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: None),
    )
    # Must not raise even though the path is not a file.
    window_2.open_path(missing)


def test_close_tab_reopens_welcome_when_empty(window_2):
    # Closing the only (clean) tab should reopen a fresh welcome tab.
    assert window_2.tabs.count() == 1
    window_2._close_tab_at(0)
    assert window_2.tabs.count() == 1


def test_update_window_title_reflects_tab(window_2, tmp_path):
    deck = tmp_path / "named.md"
    deck.write_text("x", encoding="utf-8")
    window_2.open_path(deck)
    window_2._update_window_title()
    assert "named.md" in window_2.windowTitle()


def test_save_current_without_path_uses_save_as(
    window_2, tmp_path, monkeypatch
):
    tab = window_2._new_tab()
    tab.editor.setPlainText("payload")
    target = tmp_path / "saved.md"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(target), "")),
    )
    assert window_2._save_current() is True
    assert target.read_text(encoding="utf-8") == "payload"
    assert tab.path == target


def test_save_current_as_cancelled(window_2, monkeypatch):
    window_2._new_tab()
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: ("", "")),
    )
    assert window_2._save_current_as() is False


def test_save_current_with_existing_path(window_2, tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text("old", encoding="utf-8")
    window_2.open_path(deck)
    tab = window_2._current_tab()
    tab.editor.setPlainText("new content")
    assert window_2._save_current() is True
    assert deck.read_text(encoding="utf-8") == "new content"


def test_reload_current_no_path_is_noop(window_2):
    window_2._new_tab()
    window_2._reload_current()  # untitled → no-op, must not raise


def test_apply_theme_switches_current(window_2):
    window_2._apply_theme("minimal")
    assert window_2._current_theme.id == "minimal"
    # The matching radio action is ticked.
    assert window_2.theme_controller.actions["minimal"].isChecked()


def test_apply_theme_persists_to_settings(window_2):
    window_2._apply_theme("scientific", persist=True)
    saved = str(window_2._settings.value("theme"))
    assert saved == "scientific"


def test_repopulating_the_theme_menu_keeps_the_default(window_2):
    window_2.theme_controller.populate()
    assert themes.DEFAULT_THEME_ID in window_2.theme_controller.actions


def test_set_language_updates_state_and_settings(window_2):
    from epy_slides._core import _i18n as i18n

    try:
        window_2._set_language("es")
        assert i18n.current_language() == "es"
        assert str(window_2._settings.value("language")) == "es"
        assert window_2.lang_actions["es"].isChecked()
    finally:
        window_2._set_language("en")


def test_window_applies_saved_spanish_language_on_build(qapp):
    # A persisted non-English language must be applied as the window_2 builds
    # (the construction-time set_language branch).
    from epy_slides._core import _i18n as i18n

    settings = app_module.QSettings(app_module.ORGANIZATION, "epy_slides")
    settings.setValue("language", "es")
    settings.sync()
    try:
        win = SlideWindow()
        try:
            assert i18n.current_language() == "es"
        finally:
            for i in range(win.tabs.count()):
                w = win.tabs.widget(i)
                if isinstance(w, MarkdownTab):
                    w.cleanup_preview_tmp()
            win.deleteLater()
    finally:
        settings.setValue("language", "en")
        settings.sync()
        i18n.set_language("en")


def test_retranslate_ui_runs(window_2):

    try:
        window_2._set_language("es")
        window_2._retranslate_ui()
        # A captured File action should now show Spanish text.
        assert window_2.act_open.text() == "Abrir..."
    finally:
        window_2._set_language("en")


def test_apply_template_sets_theme_and_front_matter(window_2, monkeypatch):

    monkeypatch.setattr(
        app_module,
        "load_template",
        lambda app, name: {"theme": "minimal", "footer": "Confidential"},
    )
    tab = window_2._current_tab()
    tab.set_initial_text("## Slide\n")
    window_2._apply_template("whatever")
    assert window_2._current_theme.id == "minimal"
    assert "footer: Confidential" in tab.text()


def test_set_csl_style_writes_front_matter(window_2):
    tab = window_2._current_tab()
    tab.set_initial_text("## Slide\n")
    window_2._set_csl_style("apa")
    assert "citation-style: apa" in tab.text()
    assert window_2.csl_actions["apa"].isChecked()


def test_replace_buffer_preserves_text(window_2):
    tab = window_2._new_tab()
    tab.editor.setPlainText("before")
    SlideWindow._replace_buffer(tab, "after")
    assert tab.text() == "after"


def test_localize_asset_relative_unchanged(window_2):
    tab = window_2._new_tab()
    assert SlideWindow._localize_asset(tab, "figures/logo.png") == (
        "figures/logo.png"
    )


def test_localize_asset_copies_into_figures(window_2, tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text("x", encoding="utf-8")
    window_2.open_path(deck)
    tab = window_2._current_tab()
    logo = tmp_path / "external_logo.png"
    logo.write_bytes(b"\x89PNG\r\n")
    result = SlideWindow._localize_asset(tab, str(logo))
    assert result == "figures/external_logo.png"
    assert (tmp_path / "figures" / "external_logo.png").is_file()


def test_on_active_tab_forwards(window_2):
    tab = window_2._current_tab()
    tab.set_initial_text("Title")
    window_2._on_active_tab("set_heading_level", 2)
    assert tab.text().startswith("## Title")


def test_export_html_writes_file(window_2, tmp_path, monkeypatch):
    deck = tmp_path / "deck.md"
    deck.write_text("## A\n\n- one\n", encoding="utf-8")
    window_2.open_path(deck)
    out = tmp_path / "deck.html"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "")),
    )
    window_2._export_html()
    assert out.is_file()
    assert '<div class="reveal">' in out.read_text(encoding="utf-8")


def test_drop_event_opens_supported_files(window_2, tmp_path):
    deck = tmp_path / "dropped.md"
    deck.write_text("## Dropped\n", encoding="utf-8")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(deck))])
    event = QDropEvent(
        QPointF(0, 0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window_2.dropEvent(event)
    paths = [
        window_2.tabs.widget(i).path
        for i in range(window_2.tabs.count())
        if isinstance(window_2.tabs.widget(i), MarkdownTab)
        and window_2.tabs.widget(i).path is not None
    ]
    assert deck.resolve() in paths


def test_build_parser_defaults():
    parser = _build_parser()
    args = parser.parse_args([])
    assert args.files == []
    assert args.register is False
    assert args.unregister is False
    assert args.set_default is False


def test_build_parser_flags():
    parser = _build_parser()
    args = parser.parse_args(["a.md", "--register", "--as-default"])
    assert args.files == ["a.md"]
    assert args.register is True
    assert args.as_default is True


def test_on_active_tab_without_tab_is_noop(window_2, monkeypatch):
    monkeypatch.setattr(window_2, "_current_tab", lambda: None)
    # No tab → the forwarded action is silently dropped.
    window_2._on_active_tab("set_heading_level", 2)


def test_main_dispatches_unregister(monkeypatch):
    called: list[str] = []
    monkeypatch.setattr(
        app_module, "_run_unregister", lambda: called.append("u") or 0
    )
    assert main(["--unregister"]) == 0
    assert called == ["u"]


def test_main_dispatches_register(monkeypatch):
    seen: dict[str, bool] = {}

    def fake_register(make_default):
        seen["d"] = make_default
        return 0

    monkeypatch.setattr(app_module, "_run_register", fake_register)
    assert main(["--register", "--as-default"]) == 0
    assert seen["d"] is True


def test_main_dispatches_set_default(monkeypatch):
    monkeypatch.setattr(app_module, "_run_set_default", lambda: 7)
    assert main(["--set-default"]) == 7


def test_main_dispatches_gui(monkeypatch):
    monkeypatch.setattr(app_module, "_run_gui", lambda files: 0)
    assert main([]) == 0


def test_run_register_reports_changes(monkeypatch, capsys):
    from epy_export.epy_suite_connect import file_association as winreg_assoc

    monkeypatch.setattr(
        winreg_assoc,
        "register",
        lambda association, make_default: ["did A", "did B"],
    )
    monkeypatch.setattr(
        winreg_assoc, "open_default_apps_settings", lambda association: True
    )
    assert app_module._run_register(make_default=True) == 0
    out = capsys.readouterr().out
    assert "did A" in out and "did B" in out


def test_run_register_handles_runtime_error(monkeypatch, capsys):
    from epy_export.epy_suite_connect import file_association as winreg_assoc

    def boom(association, make_default):
        raise RuntimeError("not on windows")

    monkeypatch.setattr(winreg_assoc, "register", boom)
    assert app_module._run_register(make_default=False) == 2
    assert "not on windows" in capsys.readouterr().err


def test_run_unregister_nothing_to_remove(monkeypatch, capsys):
    from epy_export.epy_suite_connect import file_association as winreg_assoc

    monkeypatch.setattr(winreg_assoc, "unregister", lambda association: [])
    assert app_module._run_unregister() == 0
    assert "Nothing to remove" in capsys.readouterr().out


def test_run_unregister_reports_changes(monkeypatch, capsys):
    from epy_export.epy_suite_connect import file_association as winreg_assoc

    monkeypatch.setattr(
        winreg_assoc, "unregister", lambda association: ["removed X"]
    )
    assert app_module._run_unregister() == 0
    assert "removed X" in capsys.readouterr().out


def test_run_unregister_handles_runtime_error(monkeypatch):
    from epy_export.epy_suite_connect import file_association as winreg_assoc

    def boom(association):
        raise RuntimeError("nope")

    monkeypatch.setattr(winreg_assoc, "unregister", boom)
    assert app_module._run_unregister() == 2


def test_run_set_default_success(monkeypatch):
    from epy_export.epy_suite_connect import file_association as winreg_assoc

    monkeypatch.setattr(
        winreg_assoc, "open_default_apps_settings", lambda association: True
    )
    assert app_module._run_set_default() == 0


def test_run_set_default_failure(monkeypatch, capsys):
    from epy_export.epy_suite_connect import file_association as winreg_assoc

    monkeypatch.setattr(
        winreg_assoc, "open_default_apps_settings", lambda association: False
    )
    assert app_module._run_set_default() == 2
    assert "Could not open Settings" in capsys.readouterr().err


def test_drag_enter_accepts_urls(window_2):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QDragEnterEvent

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile("x.md")])
    event = QDragEnterEvent(
        QPoint(0, 0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window_2.dragEnterEvent(event)
    assert event.isAccepted()


def test_the_guide_walks_the_deck_steps(window_2, monkeypatch) -> None:
    """The guide names the deck route and each step has an action."""
    calls: list[str] = []
    window_2._new_tab()
    window_2._focus_active_editor()
    window_2._focus_active_preview()
    monkeypatch.setattr(window_2, "_new_tab", lambda: calls.append("new"))
    monkeypatch.setattr(
        window_2, "_focus_active_editor", lambda: calls.append("write")
    )
    monkeypatch.setattr(
        window_2.theme_controller, "browse", lambda: calls.append("design")
    )
    monkeypatch.setattr(
        window_2, "_focus_active_preview", lambda: calls.append("present")
    )
    monkeypatch.setattr(
        window_2, "_export_pdf", lambda: calls.append("export")
    )
    assert window_2.guide.step_names() == [
        "Document",
        "Write",
        "Design",
        "Present",
        "Export",
    ]
    for index in range(5):
        window_2._go_to_guide_step(index)  # noqa: SLF001
    assert calls == ["new", "write", "design", "present", "export"]
    assert window_2.guide.current() == 4


def test_the_guide_is_on_the_right_and_can_be_hidden(window_2) -> None:
    """The arrow hides it and the View action brings it back."""
    from PySide6.QtCore import Qt

    window_2.show()
    assert window_2.guide_action in window_2.view_menu.actions()
    assert window_2.dockWidgetArea(window_2.guide_dock) == (
        Qt.DockWidgetArea.RightDockWidgetArea
    )
    window_2.guide._collapse_button.click()  # noqa: SLF001
    assert not window_2.guide_dock.isVisible()
    window_2.guide_action.trigger()
    assert window_2.guide_dock.isVisible()


@pytest.mark.parametrize(
    ("language", "name"),
    [("en", "demo.md"), ("es", "demo_es.md")],
)
def test_demo_deck_path_materializes_the_bundled_demo(
    tmp_path, monkeypatch, language, name
):
    """The demo is written once under LOCALAPPDATA and reused afterwards."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(i18n, "current_language", lambda: language)
    path = app_module.demo_deck_path()
    expected = tmp_path / "ePy Suite" / "demo" / "epy_slides" / name
    assert path == expected
    assert path.is_file()
    bundled = (
        importlib.resources.files("epy_slides._config._templates")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    assert path.read_text(encoding="utf-8") == bundled
    path.write_text("edited", encoding="utf-8")
    assert app_module.demo_deck_path() == path
    assert path.read_text(encoding="utf-8") == "edited"


def test_open_demo_project_opens_the_materialized_deck(
    window_2, tmp_path, monkeypatch
):
    """The demo action loads the writable copy into a tab."""
    deck = tmp_path / "demo.md"
    deck.write_text("# Demo\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "demo_deck_path", lambda: deck)
    window_2._open_demo_project()
    tab = window_2._current_tab()
    assert tab is not None
    assert tab.path is not None
    assert tab.path.resolve() == deck.resolve()


def test_open_demo_project_warns_when_the_demo_is_unavailable(
    window_2, monkeypatch
):
    """A missing demo warns and adds no tab."""

    def _unavailable():
        raise FileNotFoundError("gone")

    monkeypatch.setattr(app_module, "demo_deck_path", _unavailable)
    warned = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: warned.update(n=warned["n"] + 1)),
    )
    before = window_2.tabs.count()
    window_2._open_demo_project()
    assert warned["n"] == 1
    assert window_2.tabs.count() == before


def test_open_updates_opens_the_release_page(window_2, monkeypatch):
    """Check for updates delegates to epy_export's release opener."""
    calls = []
    monkeypatch.setattr(
        "epy_export.open_releases",
        lambda app_id, parent: calls.append((app_id, parent)),
    )
    window_2._open_updates()
    assert calls == [("epy_slides", window_2)]


def test_set_default_theme_remembers_the_current_theme(window_2):
    """The default-theme action persists the active theme id."""
    window_2.theme_controller.set_default()
    assert window_2._settings.value("theme_default") == (
        window_2._current_theme.id
    )


def test_set_language_updates_an_installed_header(window_2):
    """When the header exists, a language switch relabels it too."""

    class _Header:
        def __init__(self):
            self.calls = []

        def set_language(self, code):
            self.calls.append(("language", code))

        def set_texts(self, title, subtitle):
            self.calls.append(("texts", title, subtitle))

    header = _Header()
    window_2.header = header
    try:
        window_2._set_language("es")
        assert header.calls[0] == ("language", "es")
        kind, title, subtitle = header.calls[1]
        assert kind == "texts"
        assert title == "ePy Slides"
        assert subtitle == i18n.tr("Presentations from one Markdown source.")
    finally:
        window_2._set_language("en")


def test_open_manual_creates_a_new_tab_when_the_manual_is_gone(
    window_2, monkeypatch
):
    """With no manual tab left, the manual opens in a fresh tab."""
    monkeypatch.setattr(
        app_module, "_load_manual_text", lambda filename: "## Manual\n"
    )
    monkeypatch.setattr(window_2, "_manual_tab", None)
    window_2._open_manual("welcome.md")
    assert window_2.tabs.count() == 2
    tab = window_2._current_tab()
    assert tab is window_2._manual_tab
    assert tab.path is None
    assert tab.text() == "## Manual\n"


def test_build_assistant_does_nothing_when_unavailable(window_2, monkeypatch):
    """No epy_draft panel means no dock and no panel construction."""
    import epy_export.epy_suite_connect as assistant_mod

    monkeypatch.setattr(assistant_mod, "assistant_available", lambda: False)
    monkeypatch.setattr(
        assistant_mod,
        "create_assistant_panel",
        lambda **kwargs: pytest.fail("create_panel must not be reached"),
    )
    window_2._build_assistant()  # must return before building the dock


def test_build_assistant_lets_a_panel_construction_error_surface(
    window_2, monkeypatch
):
    """A broken panel constructor is reported, never silently skipped."""
    import epy_export.epy_suite_connect as assistant_mod

    def _broken_panel(**kwargs):
        raise RuntimeError("assistant exploded")

    monkeypatch.setattr(assistant_mod, "assistant_available", lambda: True)
    monkeypatch.setattr(assistant_mod, "create_assistant_panel", _broken_panel)
    with pytest.raises(RuntimeError, match="assistant exploded"):
        window_2._build_assistant()


def test_assistant_context_is_empty_without_a_tab(window_2, monkeypatch):
    """With every tab closed the context carries empty document fields."""
    monkeypatch.setattr(window_2, "_current_tab", lambda: None)
    context = window_2._assistant_context()
    for key in ("steps", "stages", "current_step"):
        context.pop(key)
    assert context == {
        "title": "",
        "document": "",
        "selection": "",
        "language": i18n.current_language(),
    }


def test_assistant_context_reports_the_active_document(window_2, tmp_path):
    """The context carries the title, text, selection and path of the tab."""
    deck = tmp_path / "deck.md"
    deck.write_text("Hello world\n", encoding="utf-8")
    window_2.open_path(deck)
    tab = window_2._current_tab()
    cursor = tab.editor.textCursor()
    cursor.select(cursor.SelectionType.Document)
    tab.editor.setTextCursor(cursor)
    context = window_2._assistant_context()
    assert context["title"] == tab.title()
    assert context["document"] == "Hello world\n"
    assert "Hello world" in context["selection"]
    assert "\u2029" not in context["selection"]
    assert context["notes"] == str(tab.path)


def test_assistant_context_carries_the_declared_guide(window_2, monkeypatch):
    """The assistant gets the guide's own steps, stages and current step."""
    from epy_slides._design._widgets import app as _app

    monkeypatch.setattr(i18n, "tr", lambda text: text)
    context = window_2._assistant_context()
    assert context["steps"] == list(_app._GUIDE_STEPS)  # noqa: SLF001
    assert context["stages"] == list(_app._GUIDE_STAGES)  # noqa: SLF001
    assert [title for title, _ in context["steps"]] == (
        window_2.guide.step_names()
    )
    assert context["current_step"] == window_2.guide.current()


def test_assistant_context_follows_the_current_step(window_2, monkeypatch):
    """Moving through the guide moves the step the assistant is told."""
    monkeypatch.setattr(window_2, "_current_tab", lambda: None)
    for index in range(5):
        window_2.guide.set_current(index)
        assert window_2._assistant_context()["current_step"] == index


def test_every_guide_step_is_translated_to_spanish():
    """Each declared step and stage has its Spanish catalogue entry."""
    from epy_slides._design._widgets import app as _app

    for title, hint in _app._GUIDE_STEPS:  # noqa: SLF001
        assert title in i18n._ES and hint in i18n._ES  # noqa: SLF001
    for _first, name in _app._GUIDE_STAGES:  # noqa: SLF001
        assert name in i18n._ES  # noqa: SLF001


def test_assistant_apply_refuses_without_a_tab(window_2, monkeypatch):
    """The apply callback reports failure when no tab is open."""
    monkeypatch.setattr(window_2, "_current_tab", lambda: None)
    assert window_2._assistant_apply("proposal") is False


def test_assistant_apply_inserts_at_the_caret(window_2):
    """The apply callback inserts the proposal into the active buffer."""
    tab = window_2._new_tab()
    assert window_2._assistant_apply("Proposed text.") is True
    assert tab.editor.toPlainText() == "Proposed text."


def test_open_path_reads_the_markdown_inside_a_zepy_package(
    window_2, tmp_path
):
    """A .zepy is resolved to its Markdown document before opening."""
    from epy_export import zepy

    source = tmp_path / "deck_source"
    source.mkdir()
    inner = source / "deck.md"
    inner.write_text("# Inside\n", encoding="utf-8")
    package = zepy.pack(source, tmp_path / "bundle.zepy")
    window_2.open_path(package)
    tab = window_2._current_tab()
    assert tab is not None
    assert tab.path is not None
    assert tab.path.resolve() == (tmp_path / "bundle" / "deck.md").resolve()
    assert tab.text() == "# Inside\n"


def test_open_path_warns_when_a_zepy_package_is_broken(
    window_2, tmp_path, monkeypatch
):
    """A package without a readable manifest warns and adds no tab."""
    package = tmp_path / "broken.zepy"
    package.write_bytes(b"broken")
    warned = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: warned.update(n=warned["n"] + 1)),
    )
    before = window_2.tabs.count()
    window_2.open_path(package)
    assert warned["n"] == 1
    assert window_2.tabs.count() == before


ORIGINAL = "## A\n\n- one\n"


def _settings() -> Any:
    """The same scope the window writes to (per-test INI via conftest)."""
    return app_module.QSettings(app_module.ORGANIZATION, "epy_slides")


@pytest.fixture
def make_window(qapp: Any) -> Iterator[Callable[[], SlideWindow]]:
    """Build windows on a clean autosave setting; close them prompt-free."""
    windows: list[SlideWindow] = []

    def _make() -> SlideWindow:
        win = SlideWindow()
        windows.append(win)
        return win

    yield _make
    for win in windows:
        _any_win: Any = win
        _any_win._confirm_close = lambda _tab: True
        for i in range(win.tabs.count()):
            widget = win.tabs.widget(i)
            if isinstance(widget, MarkdownTab):
                widget.cleanup_preview_tmp()
        win.close()
        win.deleteLater()


def _open(win: SlideWindow, path: Path) -> MarkdownTab:
    """Open ``path`` (written with ``ORIGINAL`` if absent); return its tab."""
    if not path.exists():
        path.write_text(ORIGINAL, encoding="utf-8")
    win.open_path(path)
    tab = win._current_tab()
    assert tab is not None and tab.path == path
    return tab


def _edited(win: SlideWindow, path: Path) -> MarkdownTab:
    """Open ``path`` and put a dirty edit on top of it."""
    tab = _open(win, path)
    tab.editor.appendPlainText("edited")
    assert tab.dirty, "precondition: an edit marks the tab dirty"
    return tab


def _save_dialog(monkeypatch: pytest.MonkeyPatch, out: Path) -> None:
    """Make the save dialog answer ``out`` without opening."""
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *_args, **_kwargs: (str(out), "")),
    )


def test_autosave_off_by_default_writes_nothing(
    make_window: Callable[[], SlideWindow], tmp_path: Path
) -> None:
    """Off is the default and off means the timer never writes.

    If this fails a fresh install rewrites decks the person never asked to
    save.
    """
    win = make_window()
    path = tmp_path / "deck.md"
    tab = _edited(win, path)
    assert not win.act_autosave.isChecked()
    assert not win._autosave_timer.isActive()
    win._autosave_current()
    assert path.read_text(encoding="utf-8") == ORIGINAL
    assert tab.dirty


def test_autosave_on_writes_dirty_tab_with_path(
    make_window: Callable[[], SlideWindow], tmp_path: Path
) -> None:
    """On, with a path and dirty: disk changes and the flag clears.

    If this fails the option is inert.
    """
    win = make_window()
    path = tmp_path / "deck.md"
    tab = _edited(win, path)
    win.act_autosave.setChecked(True)
    win._autosave_current()
    written = path.read_text(encoding="utf-8")
    assert written != ORIGINAL and written.endswith("edited")
    assert not tab.dirty


def test_autosave_untitled_never_opens_dialog(
    make_window: Callable[[], SlideWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A buffer without a path is skipped and no dialog opens.

    A fallback through ``_save_current`` raises here; in the app it would
    block the person typing behind a modal Save As every 30 s.
    """
    win = make_window()
    tab = win._new_tab()
    win.tabs.setCurrentWidget(tab)
    tab.editor.appendPlainText("edited")
    assert tab.dirty and tab.path is None

    def _no_dialog(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a dialog opened")

    monkeypatch.setattr(
        app_module.QFileDialog, "getSaveFileName", staticmethod(_no_dialog)
    )
    win.act_autosave.setChecked(True)
    win._autosave_current()
    assert tab.dirty


def test_autosave_skips_when_export_in_flight(
    make_window: Callable[[], SlideWindow], tmp_path: Path
) -> None:
    """With an export in flight the timer does not write; after, it does.

    If this fails a timer tick rewrites the deck while an export reads it.
    """
    win = make_window()
    path = tmp_path / "deck.md"
    _edited(win, path)
    win.act_autosave.setChecked(True)
    win._exports_in_flight = 1
    win._autosave_current()
    assert path.read_text(encoding="utf-8") == ORIGINAL
    win._exports_in_flight = 0
    win._autosave_current()
    written = path.read_text(encoding="utf-8")
    assert written != ORIGINAL and written.endswith("edited")


def test_autosave_skips_a_clean_tab(
    make_window: Callable[[], SlideWindow], tmp_path: Path
) -> None:
    """A tab with a path but no unsaved edits must not be re-saved.

    If this fails, every timer tick rewrites (and re-stamps the mtime of)
    every open, unedited file.
    """
    win = make_window()
    tab = _open(win, tmp_path / "deck.md")
    assert not tab.dirty
    win.act_autosave.setChecked(True)

    def _no_save() -> bool:
        raise AssertionError("tab.save() must not run on a clean tab")

    tab.save = _no_save  # type: ignore[method-assign] — behavioral stub
    win._autosave_current()  # must not raise


def test_pdf_export_keeps_counter_raised_until_done(
    make_window: Callable[[], SlideWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The PDF counter stays raised across the async print, then drops on the.

    FAILURE callback too.

    Lowered before the callback = a timer tick writes while Chromium
    prints; not lowered on failure = autosave silently dead for the
    session after one bad export.
    """
    win = make_window()
    tab = _open(win, tmp_path / "deck.md")
    out = tmp_path / "deck.pdf"
    _save_dialog(monkeypatch, out)
    handed: list[Path] = []
    monkeypatch.setattr(
        tab,
        "export_pdf",
        lambda target, _on_done, *, identity: handed.append(target),
    )
    warnings: list[str] = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        staticmethod(lambda *args, **_kwargs: warnings.append(str(args[2]))),
    )
    win._export_pdf()
    assert handed == [out]
    assert win._exports_in_flight == 1
    win._on_pdf_done(out, False)
    assert len(warnings) == 1
    assert win._exports_in_flight == 0


def test_pdf_export_lowers_counter_when_hand_off_raises(
    make_window: Callable[[], SlideWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A hand-off that raises never reaches the callback, so it lowers the.

    counter itself; otherwise autosave is dead until restart.
    """
    win = make_window()
    tab = _open(win, tmp_path / "deck.md")
    _save_dialog(monkeypatch, tmp_path / "deck.pdf")

    def _boom(_target: Path, _on_done: Any, *, identity: str) -> None:
        raise RuntimeError("render failed")

    monkeypatch.setattr(tab, "export_pdf", _boom)
    with pytest.raises(RuntimeError):
        win._export_pdf()
    assert win._exports_in_flight == 0


def test_export_html_lowers_the_counter(
    make_window: Callable[[], SlideWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The synchronous HTML export raises and lowers the counter too.

    Every export must take part: one that does not lets the timer write
    while it runs.
    """
    win = make_window()
    _open(win, tmp_path / "deck.md")
    out = tmp_path / "deck.html"
    _save_dialog(monkeypatch, out)
    win._export_html()
    assert out.is_file()
    assert win._exports_in_flight == 0


def test_export_pptx_lowers_the_counter_on_failure(
    make_window: Callable[[], SlideWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The PowerPoint error path lowers the counter before it returns.

    A decrement placed after the early ``return`` leaves autosave disabled
    after every failed export.
    """
    win = make_window()
    _open(win, tmp_path / "deck.md")
    _save_dialog(monkeypatch, tmp_path / "deck.pptx")

    def _boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("no writer")

    monkeypatch.setattr(app_module, "export_pptx", _boom)
    errors: list[str] = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "critical",
        staticmethod(lambda *args, **_kwargs: errors.append(str(args[1]))),
    )
    win._export_pptx()
    assert errors == ["Export PowerPoint failed"]
    assert win._exports_in_flight == 0


def test_autosave_preference_persists(
    make_window: Callable[[], SlideWindow],
) -> None:
    """The choice survives reopening: a second window starts checked.

    ``trigger()`` is the user's click; it flips the box, persists the
    string and starts or stops the timer.
    """
    first = make_window()
    assert first._autosave_timer.interval() == app_module.AUTOSAVE_INTERVAL_MS
    first.act_autosave.trigger()
    assert _settings().value("autosave") == "true"
    assert first._autosave_timer.isActive()

    second = make_window()
    assert second.act_autosave.isChecked()
    assert second._autosave_timer.isActive()

    first.act_autosave.trigger()
    assert _settings().value("autosave") == "false"
    assert not first._autosave_timer.isActive()


def test_spanish_strings_exist() -> None:
    """Both new labels translate; a missing key shows English in Spanish."""
    from epy_slides._core._i18n import _ES

    assert _ES["Autosave"] == "Guardado automático"
    assert "{path}" in _ES["Autosaved: {path}"]


def test_export_pdf_stops_the_render_debounce(
    qapp: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Starting a PDF export stops a pending preview re-render.

    A debounce that fires mid-export loads the live preview into the same
    view the export is printing from: printToPdf fails and no file is
    written. epy_reports stops it; epy_slides did not.
    """
    (tmp_path / "pdf").mkdir()
    monkeypatch.setattr(
        tab_module.tempfile, "mkdtemp", lambda **_kw: str(tmp_path / "pdf")
    )
    tab = MarkdownTab()
    try:
        tab.editor.setPlainText(ORIGINAL)
        tab._render_timer.start()
        assert tab._render_timer.isActive()
        # No Chromium load: the export stops at the hand-off to the view.
        monkeypatch.setattr(tab.view, "load", lambda *_args: None)
        tab.export_pdf(tmp_path / "deck.pdf", identity="corporate")
        assert not tab._render_timer.isActive()
    finally:
        tab.cleanup_preview_tmp()
        tab.deleteLater()


@pytest.fixture(scope="session", autouse=True)
def _isolate_qsettings_2(tmp_path_factory):
    """Redirect INI QSettings to a temp dir for the whole session."""
    cfg = tmp_path_factory.mktemp("qsettings_export")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(cfg)
    )
    return cfg


@pytest.fixture
def window_3(qapp):
    """Build a SlideWindow and clean up its tabs afterwards."""
    win = SlideWindow()
    yield win
    for i in range(win.tabs.count()):
        widget = win.tabs.widget(i)
        if isinstance(widget, MarkdownTab):
            widget.cleanup_preview_tmp()
    win.deleteLater()


def test_export_pptx_writes_file(window_3, tmp_path, monkeypatch):
    deck = tmp_path / "deck.md"
    deck.write_text("## A\n\n- one\n", encoding="utf-8")
    window_3.open_path(deck)
    out = tmp_path / "deck.pptx"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "")),
    )
    window_3._export_pptx()
    assert out.is_file()
    assert out.read_bytes()[:2] == b"PK"


def test_export_pptx_appends_extension(window_3, tmp_path, monkeypatch):
    window_3._current_tab().set_initial_text("## A\n")
    target = tmp_path / "noext"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(target), "")),
    )
    window_3._export_pptx()
    assert (tmp_path / "noext.pptx").is_file()


def test_export_pptx_reports_failure(window_3, tmp_path, monkeypatch):
    window_3._current_tab().set_initial_text("## A\n")
    out = tmp_path / "x.pptx"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "")),
    )

    def boom(*a, **k):
        raise RuntimeError("export exploded")

    monkeypatch.setattr(app_module, "export_pptx", boom)
    warned = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "critical",
        staticmethod(lambda *a, **k: warned.update(n=warned["n"] + 1)),
    )
    window_3._export_pptx()
    assert warned["n"] == 1


def test_export_pptx_no_tab_is_noop(window_3, monkeypatch):
    monkeypatch.setattr(window_3, "_current_tab", lambda: None)
    window_3._export_pptx()  # must not raise


def test_export_pptx_cancelled_writes_nothing(window_3, tmp_path, monkeypatch):
    deck = tmp_path / "deck.md"
    deck.write_text("## A\n", encoding="utf-8")
    window_3.open_path(deck)
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: ("", "")),
    )
    window_3._export_pptx()
    assert not (tmp_path / "deck.pptx").exists()
    assert window_3._exports_in_flight == 0


def test_export_html_cancelled_writes_nothing(window_3, tmp_path, monkeypatch):
    deck = tmp_path / "deck.md"
    deck.write_text("## A\n", encoding="utf-8")
    window_3.open_path(deck)
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: ("", "")),
    )
    window_3._export_html()
    assert not (tmp_path / "deck.html").exists()
    assert window_3._exports_in_flight == 0


def test_export_html_failure_is_reported_not_swallowed(
    window_3, tmp_path, monkeypatch
):
    # If this fails, a failed export looks exactly like a successful one.
    window_3._current_tab().set_initial_text("## A\n")
    out = tmp_path / "deck.html"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "")),
    )

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(app_module, "render_revealjs", boom)
    critical = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "critical",
        staticmethod(lambda *a, **k: critical.append(a)),
    )
    window_3._export_html()
    assert len(critical) == 1
    assert "Export HTML failed" in critical[0][1]
    assert "failed" in window_3.statusBar().currentMessage()
    assert not out.exists()
    assert window_3._exports_in_flight == 0


def test_export_pptx_failure_reaches_the_status_bar(
    window_3, tmp_path, monkeypatch
):
    # If this fails, a failed export looks exactly like a successful one.
    window_3._current_tab().set_initial_text("## A\n")
    out = tmp_path / "deck.pptx"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "")),
    )

    def boom(*a, **k):
        raise OSError("read-only")

    monkeypatch.setattr(app_module, "export_pptx", boom)
    critical = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "critical",
        staticmethod(lambda *a, **k: critical.append(a)),
    )
    window_3._export_pptx()
    assert len(critical) == 1
    assert "Export failed" in window_3.statusBar().currentMessage()
    assert window_3._exports_in_flight == 0


def test_export_html_success_says_nothing_about_failure(
    window_3, tmp_path, monkeypatch
):
    # If this fails, a successful export is misreported as a failure.
    window_3._current_tab().set_initial_text("## A\n")
    out = tmp_path / "deck.html"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "")),
    )
    monkeypatch.setattr(
        app_module,
        "render_revealjs",
        lambda *a, **k: "<html>ok</html>",
    )
    critical = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "critical",
        staticmethod(lambda *a, **k: critical.append(a)),
    )
    window_3._export_html()
    assert out.is_file()
    assert "failed" not in window_3.statusBar().currentMessage().lower()
    assert critical == []


def test_export_pdf_invokes_tab_export(window_3, tmp_path, monkeypatch):
    deck = tmp_path / "deck.md"
    deck.write_text("## A\n", encoding="utf-8")
    window_3.open_path(deck)
    out = tmp_path / "deck.pdf"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "")),
    )
    captured: dict = {}

    def fake_export_pdf(self, target, on_done, *, identity):
        captured["target"] = target
        on_done(target, True)

    monkeypatch.setattr(MarkdownTab, "export_pdf", fake_export_pdf)
    window_3._export_pdf()
    assert captured["target"] == out


def test_export_pdf_appends_extension(window_3, tmp_path, monkeypatch):
    window_3._current_tab().set_initial_text("## A\n")
    target = tmp_path / "slides"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(target), "")),
    )
    captured: dict = {}
    monkeypatch.setattr(
        MarkdownTab,
        "export_pdf",
        lambda self, target, on_done, *, identity: captured.update(t=target),
    )
    window_3._export_pdf()
    assert captured["t"] == target.with_suffix(".pdf")


def test_export_pdf_cancelled_is_noop(window_3, monkeypatch):
    window_3._new_tab()
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: ("", "")),
    )
    called = {"n": 0}
    monkeypatch.setattr(
        MarkdownTab,
        "export_pdf",
        lambda self, *a, **k: called.update(n=called["n"] + 1),
    )
    window_3._export_pdf()
    assert called["n"] == 0


def test_export_pdf_no_tab_is_noop(window_3, monkeypatch):
    monkeypatch.setattr(window_3, "_current_tab", lambda: None)
    window_3._export_pdf()  # must not raise


def test_on_pdf_done_success_sets_status(window_3):
    window_3._on_pdf_done(Path("out.pdf"), True)
    # Status text reflects success; the call must not raise.
    assert "out.pdf" in window_3.statusBar().currentMessage()


def test_on_pdf_done_failure_warns(window_3, monkeypatch):
    warned = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: warned.update(n=warned["n"] + 1)),
    )
    window_3._on_pdf_done(Path("bad.pdf"), False)
    assert warned["n"] == 1


def test_print_document_accepted_calls_page_print(window_3, monkeypatch):
    tab = window_3._current_tab()
    tab.set_initial_text("## A\n")
    from PySide6.QtPrintSupport import QPrintDialog

    monkeypatch.setattr(
        QPrintDialog,
        "exec",
        lambda self: QPrintDialog.DialogCode.Accepted,
    )
    printed: dict = {}

    class _FakePage:
        def print(self, printer, cb):  # noqa: A003
            printed["ok"] = True
            cb(True)

    monkeypatch.setattr(tab.view, "page", lambda: _FakePage())
    window_3._print_document()
    assert printed["ok"] is True


def test_print_document_cancelled_is_noop(window_3, monkeypatch):
    tab = window_3._current_tab()
    tab.set_initial_text("## A\n")
    from PySide6.QtPrintSupport import QPrintDialog

    monkeypatch.setattr(
        QPrintDialog,
        "exec",
        lambda self: QPrintDialog.DialogCode.Rejected,
    )
    called = {"n": 0}

    class _FakePage:
        def print(self, *a, **k):  # noqa: A003
            called["n"] += 1

    monkeypatch.setattr(tab.view, "page", lambda: _FakePage())
    window_3._print_document()
    assert called["n"] == 0


def test_print_document_no_tab_is_noop(window_3, monkeypatch):
    monkeypatch.setattr(window_3, "_current_tab", lambda: None)
    window_3._print_document()  # must not raise


def test_run_gui_boots_and_opens_files(qapp, monkeypatch, tmp_path):
    # _run_gui builds a QApplication, shows the window_3 and runs the event
    # loop. Patch the app class and exec so nothing blocks; assert the
    # existing deck on disk is opened and the loop's return code propagates.
    deck = tmp_path / "boot.md"
    deck.write_text("## Boot\n", encoding="utf-8")
    missing = tmp_path / "ghost.md"

    opened: list[Path] = []
    shown = {"n": 0}

    class _FakeApp:
        def __init__(self, *_a, **_k):
            pass

        def setWindowIcon(self, *_a):  # noqa: N802
            pass

        def setStyleSheet(self, *_a):  # noqa: N802
            pass

        def exec(self):  # noqa: A003
            return 0

    class _FakeWindow:
        def show(self):
            shown["n"] += 1

        def open_path(self, p):
            opened.append(p)

    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(
        "epy_export.epy_suite_connect.apply_theme", lambda _app: None
    )
    monkeypatch.setattr(
        app_module, "install_header", lambda *_a, **_k: object()
    )
    monkeypatch.setattr(app_module, "SlideWindow", lambda: _FakeWindow())
    monkeypatch.setattr(
        app_module, "_load_branding_pixmap", lambda name: QPixmap()
    )

    assert _run_gui([str(deck), str(missing)]) == 0
    assert shown["n"] == 1
    assert deck in opened
    assert missing not in opened


def test_run_gui_sets_window_icon_when_logo_present(monkeypatch):
    icon_set = {"n": 0}

    class _FakeApp:
        def __init__(self, *_a, **_k):
            pass

        def setWindowIcon(self, *_a):  # noqa: N802
            icon_set["n"] += 1

        def setStyleSheet(self, *_a):  # noqa: N802
            pass

        def exec(self):  # noqa: A003
            return 3

    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(
        "epy_export.epy_suite_connect.apply_theme", lambda _app: None
    )
    monkeypatch.setattr(
        app_module, "install_header", lambda *_a, **_k: object()
    )
    monkeypatch.setattr(
        app_module,
        "SlideWindow",
        lambda: type("W", (), {"show": lambda self: None})(),
    )
    monkeypatch.setattr(
        app_module,
        "_load_branding_pixmap",
        lambda name: _NonNullPixmap(),
    )
    monkeypatch.setattr(app_module, "QIcon", lambda *a, **k: object())
    assert _run_gui([]) == 3
    assert icon_set["n"] == 1


def test_run_gui_studio_door_uses_the_shared_launcher(
    qapp,
    monkeypatch,
):
    """The header's Studio callback is the shared launcher of its window."""
    captured = {}

    class _FakeApp:
        def __init__(self, argv):
            pass

        def setWindowIcon(self, icon):  # noqa: N802 - Qt API name
            pass

        def setStyleSheet(self, sheet):  # noqa: N802 - Qt API name
            pass

        def exec(self):  # noqa: A003
            return 0

    class _FakeWindow:
        def show(self):
            pass

        def open_path(self, path):
            pass

    def _fake_install_header(parent, **kwargs):
        captured["on_studio"] = kwargs["on_studio"]
        return object()

    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(
        "epy_export.epy_suite_connect.apply_theme", lambda _app: None
    )
    monkeypatch.setattr(
        app_module, "install_header", lambda *_a, **_k: object()
    )
    monkeypatch.setattr(app_module, "SlideWindow", _FakeWindow)
    monkeypatch.setattr(
        app_module, "_load_branding_pixmap", lambda name: QPixmap()
    )
    monkeypatch.setattr(app_module, "install_header", _fake_install_header)
    made = []

    def _fake_launcher(window):
        made.append(window)
        return sentinel

    sentinel = object()
    monkeypatch.setattr(app_module, "studio_launcher", _fake_launcher)
    assert app_module._run_gui([]) == 0
    assert captured["on_studio"] is sentinel
    assert len(made) == 1 and isinstance(made[0], _FakeWindow)


class _NonNullPixmap:
    def isNull(self):  # noqa: N802  # matches the Qt API surface being faked
        return False


@pytest.fixture(scope="session", autouse=True)
def _isolate_qsettings_3(tmp_path_factory):
    """Redirect INI QSettings to a temp dir for the whole session."""
    cfg = tmp_path_factory.mktemp("qsettings_handlers")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(cfg)
    )
    return cfg


@pytest.fixture
def window_4(qapp):
    """Build a SlideWindow and clean up its tabs afterwards."""
    win = SlideWindow()
    yield win
    for i in range(win.tabs.count()):
        widget = win.tabs.widget(i)
        if isinstance(widget, MarkdownTab):
            widget.cleanup_preview_tmp()
    win.deleteLater()


def test_save_template_writes_file(window_4, tmp_path, monkeypatch):
    # _save_template imports QInputDialog locally, so patch the real class.
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *a, **k: ("HouseStyle", True)),
    )
    monkeypatch.setattr(
        app_module,
        "save_template",
        lambda app, name, data: captured.update(app=app, name=name, data=data),
    )
    captured: dict = {}
    tab = window_4._current_tab()
    tab.set_initial_text("---\nfooter: Conf\n---\n\n## A\n")
    window_4._save_template()
    assert captured["name"] == "HouseStyle"
    assert captured["data"]["theme"] == window_4._current_theme.id
    assert captured["data"]["footer"] == "Conf"


def test_save_template_cancelled_is_noop(window_4, monkeypatch):
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *a, **k: ("", False)),
    )
    called = {"saved": False}
    monkeypatch.setattr(
        app_module,
        "save_template",
        lambda *a: called.update(saved=True),
    )
    window_4._save_template()
    assert called["saved"] is False


def test_apply_template_missing_warns_and_returns(window_4, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "load_template",
        lambda app, name: (_ for _ in ()).throw(FileNotFoundError("nope")),
    )
    warned = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: warned.update(n=warned["n"] + 1)),
    )
    window_4._apply_template("ghost")
    assert warned["n"] == 1


def test_delete_template_confirmed(window_4, monkeypatch):
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    deleted = {"name": None}
    monkeypatch.setattr(
        editor_window,
        "delete_template",
        lambda app, name: deleted.update(app=app, name=name),
    )
    window_4._delete_template("Old")
    assert deleted["name"] == "Old"


def test_delete_template_declined_is_noop(window_4, monkeypatch):
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    called = {"deleted": False}
    monkeypatch.setattr(
        editor_window,
        "delete_template",
        lambda *a: called.update(deleted=True),
    )
    window_4._delete_template("Old")
    assert called["deleted"] is False


def test_edit_properties_writes_front_matter(window_4, monkeypatch):
    tab = window_4._current_tab()
    tab.set_initial_text("## Slide\n")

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
        lambda self: [("footer", "Page footer", False)],
    )
    window_4._edit_properties()
    assert "footer: Page footer" in tab.text()


def test_edit_properties_cancelled_is_noop(window_4, monkeypatch):
    tab = window_4._current_tab()
    tab.set_initial_text("## Slide\n")
    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    before = tab.text()
    window_4._edit_properties()
    assert tab.text() == before


def test_insert_citation_without_entries_informs(window_4, monkeypatch):
    tab = window_4._current_tab()
    tab.set_initial_text("## Slide\n")
    informed = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "information",
        staticmethod(lambda *a, **k: informed.update(n=informed["n"] + 1)),
    )
    window_4._insert_citation()
    assert informed["n"] == 1


def test_insert_citation_inserts_key(window_4, tmp_path, monkeypatch):
    bib = tmp_path / "refs.bib"
    bib.write_text(
        "@article{smith2020,\n  title = {T},\n  author = {Smith, J},\n"
        "  year = {2020},\n  journal = {J}\n}\n",
        encoding="utf-8",
    )
    deck = tmp_path / "deck.md"
    deck.write_text(
        "---\nbibliography: refs.bib\n---\n\n## Slide\n", encoding="utf-8"
    )
    window_4.open_path(deck)
    tab = window_4._current_tab()

    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    from epy_export.epy_suite_connect import Label

    from epy_slides._design._widgets.xref_dialog import CrossRefDialog

    monkeypatch.setattr(
        CrossRefDialog,
        "selected_label",
        lambda self: Label(kind="cite", name="smith2020"),
    )
    window_4._insert_citation()
    assert "[@smith2020]" in tab.text()


def test_insert_citation_cancelled_inserts_nothing(
    window_4, tmp_path, monkeypatch
):
    bib = tmp_path / "refs.bib"
    bib.write_text(
        "@article{a2020, title={T}, author={X, Y}, year={2020}, "
        "journal={J}}\n",
        encoding="utf-8",
    )
    deck = tmp_path / "deck.md"
    deck.write_text(
        "---\nbibliography: refs.bib\n---\n\n## Slide\n", encoding="utf-8"
    )
    window_4.open_path(deck)
    before = window_4._current_tab().text()
    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    window_4._insert_citation()
    assert window_4._current_tab().text() == before


def test_insert_citation_accepted_without_label_is_noop(
    window_4, tmp_path, monkeypatch
):
    bib = tmp_path / "refs.bib"
    bib.write_text(
        "@article{a2020, title={T}, author={X, Y}, year={2020}, "
        "journal={J}}\n",
        encoding="utf-8",
    )
    deck = tmp_path / "deck.md"
    deck.write_text(
        "---\nbibliography: refs.bib\n---\n\n## Slide\n", encoding="utf-8"
    )
    window_4.open_path(deck)
    before = window_4._current_tab().text()
    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    from epy_slides._design._widgets.xref_dialog import CrossRefDialog

    monkeypatch.setattr(CrossRefDialog, "selected_label", lambda self: None)
    window_4._insert_citation()
    assert window_4._current_tab().text() == before


def test_insert_citation_no_tab_is_noop(window_4, monkeypatch):
    # Force a bib-bearing tab check, then no current tab on the second call.
    monkeypatch.setattr(window_4, "_current_tab", lambda: None)
    window_4._insert_citation()  # must not raise


def test_new_bib_entry_cancelled_writes_nothing(
    window_4, tmp_path, monkeypatch
):
    bib = tmp_path / "refs.bib"
    bib.write_text("@misc{seed, title={Z}}\n", encoding="utf-8")
    deck = tmp_path / "deck.md"
    deck.write_text(
        "---\nbibliography: refs.bib\n---\n\n## Slide\n", encoding="utf-8"
    )
    window_4.open_path(deck)
    before = bib.read_text(encoding="utf-8")
    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    window_4._new_bib_entry()
    assert bib.read_text(encoding="utf-8") == before


def test_link_bibliography_no_tab_is_noop(window_4, monkeypatch):
    monkeypatch.setattr(window_4, "_current_tab", lambda: None)
    window_4._link_bibliography()  # must not raise


def test_set_csl_style_no_tab_is_noop(window_4, monkeypatch):
    monkeypatch.setattr(window_4, "_current_tab", lambda: None)
    window_4._set_csl_style("apa")  # must not raise


def test_link_bibliography_writes_front_matter(
    window_4, tmp_path, monkeypatch
):
    bib = tmp_path / "library.bib"
    bib.write_text("@misc{x,\n  title = {Y}\n}\n", encoding="utf-8")
    tab = window_4._current_tab()
    tab.set_initial_text("## Slide\n")
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *a, **k: (str(bib), "")),
    )
    window_4._link_bibliography()
    assert "bibliography:" in tab.text()
    assert "library.bib" in tab.text()


def test_link_bibliography_cancelled_is_noop(window_4, monkeypatch):
    tab = window_4._current_tab()
    tab.set_initial_text("## Slide\n")
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *a, **k: ("", "")),
    )
    before = tab.text()
    window_4._link_bibliography()
    assert tab.text() == before


def test_new_bib_entry_without_bib_informs(window_4, monkeypatch):
    tab = window_4._current_tab()
    tab.set_initial_text("## Slide\n")
    informed = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "information",
        staticmethod(lambda *a, **k: informed.update(n=informed["n"] + 1)),
    )
    window_4._new_bib_entry()
    assert informed["n"] == 1


def test_new_bib_entry_appends_to_file(window_4, tmp_path, monkeypatch):
    bib = tmp_path / "refs.bib"
    bib.write_text("@misc{seed,\n  title = {Z}\n}\n", encoding="utf-8")
    deck = tmp_path / "deck.md"
    deck.write_text(
        "---\nbibliography: refs.bib\n---\n\n## Slide\n", encoding="utf-8"
    )
    window_4.open_path(deck)

    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    from epy_slides._design._widgets.bib_dialog import BibEntryDialog

    monkeypatch.setattr(
        BibEntryDialog,
        "build_draft",
        lambda self: bibtex.BibEntryDraft(
            type="article",
            key="new2021",
            author="Doe, J",
            title="New",
            year="2021",
            journal="J",
        ),
    )
    window_4._new_bib_entry()
    text = bib.read_text(encoding="utf-8")
    assert "@article{new2021," in text


def test_open_dialog_loads_selected_files(window_4, tmp_path, monkeypatch):
    deck = tmp_path / "picked.md"
    deck.write_text("## Picked\n", encoding="utf-8")
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getOpenFileNames",
        staticmethod(lambda *a, **k: ([str(deck)], "")),
    )
    window_4._open_dialog()
    titles = [
        window_4.tabs.widget(i).path
        for i in range(window_4.tabs.count())
        if isinstance(window_4.tabs.widget(i), MarkdownTab)
        and window_4.tabs.widget(i).path is not None
    ]
    assert deck.resolve() in titles


def test_reload_current_dirty_declined_keeps_buffer(
    window_4, tmp_path, monkeypatch
):
    deck = tmp_path / "deck.md"
    deck.write_text("on disk\n", encoding="utf-8")
    window_4.open_path(deck)
    tab = window_4._current_tab()
    tab.editor.setPlainText("edited in memory")
    assert tab.dirty is True
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    window_4._reload_current()
    # Declined → the in-memory edit is preserved (no reload from disk).
    assert tab.text() == "edited in memory"


def test_reload_current_dirty_confirmed_reloads(
    window_4, tmp_path, monkeypatch
):
    deck = tmp_path / "deck.md"
    deck.write_text("on disk\n", encoding="utf-8")
    window_4.open_path(deck)
    tab = window_4._current_tab()
    tab.editor.setPlainText("edited in memory")
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    window_4._reload_current()
    assert tab.text() == "on disk\n"
    assert tab.dirty is False


def test_set_csl_style_checks_action_and_writes(window_4):
    tab = window_4._current_tab()
    tab.set_initial_text("## Slide\n")
    window_4._set_csl_style("nature")
    assert "citation-style: nature" in tab.text()
    assert window_4.csl_actions["nature"].isChecked()


@pytest.fixture(scope="session", autouse=True)
def _isolate_qsettings_4(tmp_path_factory):
    cfg = tmp_path_factory.mktemp("qsettings_menus")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(cfg)
    )
    return cfg


@pytest.fixture
def window_5(qapp):
    win = SlideWindow()
    yield win
    for i in range(win.tabs.count()):
        widget = win.tabs.widget(i)
        if isinstance(widget, MarkdownTab):
            widget.cleanup_preview_tmp()
    win.deleteLater()


def test_the_theme_menu_is_the_shared_controller_over_the_slides_store(
    window_5,
):
    from epy_export.epy_suite_connect import ThemeController

    from epy_slides._core._theme_store import SlidesThemeStore

    controller = window_5.theme_controller
    assert isinstance(controller, ThemeController)
    assert isinstance(controller.store, SlidesThemeStore)
    assert controller.menu is window_5.theme_sub
    assert set(controller.actions) == set(themes.THEMES)
    assert controller.actions[window_5._current_theme.id].isChecked()


@pytest.fixture
def themes_folder(tmp_path, monkeypatch):
    """Send the custom themes to a temporary folder; restore the catalogue."""
    from epy_slides._core import _epyson

    monkeypatch.setattr(_epyson, "user_themes_dir", lambda: tmp_path)
    themes.reload()
    yield tmp_path
    monkeypatch.undo()
    themes.reload()


def test_a_theme_made_in_the_shared_editor_is_saved_and_selected(
    window_5, monkeypatch, themes_folder
):
    from epy_export._ui import theme_manager as tm

    monkeypatch.setattr(
        tm.ThemeEditorDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        tm.ThemeEditorDialog, "theme_name", lambda self: "My Theme"
    )
    window_5.theme_controller.create()
    assert (themes_folder / "my-theme.epyson").is_file()
    assert window_5._current_theme.id == "my-theme"
    assert "my-theme" in window_5.theme_controller.actions
    assert str(window_5._settings.value("theme")) == "my-theme"


def test_a_cancelled_theme_editor_saves_nothing(
    window_5, monkeypatch, themes_folder
):
    from epy_export._ui import theme_manager as tm

    before = window_5._current_theme.id
    monkeypatch.setattr(
        tm.ThemeEditorDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    window_5.theme_controller.create()
    assert list(themes_folder.iterdir()) == []
    assert window_5._current_theme.id == before


def test_editing_a_bundled_theme_clones_it_into_a_custom_one(
    window_5, monkeypatch, themes_folder
):
    from epy_export._ui import theme_manager as tm

    monkeypatch.setattr(
        tm.ThemeEditorDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        tm.ThemeEditorDialog, "theme_name", lambda self: "Clone"
    )
    base = window_5._current_theme.id
    window_5.theme_controller.edit()
    assert window_5._current_theme.id == "clone"
    assert window_5.theme_controller.store.is_custom("clone")
    assert not window_5.theme_controller.store.is_custom(base)


def test_the_shared_gallery_applies_the_selection(window_5, monkeypatch):
    from epy_export._ui import theme_manager as tm

    monkeypatch.setattr(
        tm.ThemeGalleryDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        tm.ThemeGalleryDialog, "selected_theme_id", lambda self: "minimal"
    )
    window_5.theme_controller.browse()
    assert window_5._current_theme.id == "minimal"


def test_the_shared_gallery_cancelled_keeps_the_theme(window_5, monkeypatch):
    from epy_export._ui import theme_manager as tm

    before = window_5._current_theme.id
    monkeypatch.setattr(
        tm.ThemeGalleryDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    window_5.theme_controller.browse()
    assert window_5._current_theme.id == before


def test_deleting_the_active_custom_theme_falls_back(
    window_5, monkeypatch, themes_folder
):
    from epy_export._ui import theme_manager as tm

    saved = window_5.theme_controller.store.save(
        "Short Lived",
        window_5.theme_controller.store.palette(themes.DEFAULT_THEME_ID),
        theme_id=None,
        document_layout="corporate",
        typography=None,
        callouts=None,
    )
    window_5.theme_controller.populate()
    window_5.theme_controller.apply(saved)
    assert window_5._current_theme.id == saved
    monkeypatch.setattr(
        tm.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    window_5.theme_controller.delete(saved)
    assert not (themes_folder / f"{saved}.epyson").exists()
    fallback = window_5.theme_controller.store.fallback_id()
    assert window_5._current_theme.id == fallback
    assert saved not in window_5.theme_controller.actions


def test_show_about_execs_dialog(window_5, monkeypatch):
    from epy_slides._design._widgets import about_dialog

    execed = {"n": 0}
    monkeypatch.setattr(
        about_dialog.AboutDialog,
        "exec",
        lambda self: execed.update(n=execed["n"] + 1),
    )
    window_5._show_about()
    assert execed["n"] == 1


def test_populate_apply_template_menu_empty(window_5, monkeypatch):
    monkeypatch.setattr(editor_window, "list_templates", lambda app: [])
    window_5._populate_apply_template_menu()
    # A disabled placeholder action is added when there are no templates.
    actions = window_5.apply_template_menu.actions()
    assert len(actions) == 1
    assert not actions[0].isEnabled()


def test_populate_apply_template_menu_lists_names(window_5, monkeypatch):
    monkeypatch.setattr(
        editor_window, "list_templates", lambda app: ["A", "B"]
    )
    window_5._populate_apply_template_menu()
    texts = [a.text() for a in window_5.apply_template_menu.actions()]
    assert texts == ["A", "B"]


def test_populate_delete_template_menu_empty(window_5, monkeypatch):
    monkeypatch.setattr(editor_window, "list_templates", lambda app: [])
    window_5._populate_delete_template_menu()
    actions = window_5.delete_template_menu.actions()
    assert len(actions) == 1
    assert not actions[0].isEnabled()


def test_populate_delete_template_menu_lists_names(window_5, monkeypatch):
    monkeypatch.setattr(editor_window, "list_templates", lambda app: ["One"])
    window_5._populate_delete_template_menu()
    texts = [a.text() for a in window_5.delete_template_menu.actions()]
    assert texts == ["One"]


def test_save_template_reports_error(window_5, monkeypatch):
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *a, **k: ("Name", True)),
    )

    def boom(name, data, *a, **k):
        raise OSError("cannot write template")

    monkeypatch.setattr(app_module, "save_template", boom)
    warned = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: warned.update(n=warned["n"] + 1)),
    )
    window_5._current_tab().set_initial_text("## A\n")
    window_5._save_template()
    assert warned["n"] == 1


def test_apply_template_without_tab_returns(window_5, monkeypatch):
    monkeypatch.setattr(
        app_module, "load_template", lambda app, name: {"theme": "minimal"}
    )
    monkeypatch.setattr(window_5, "_current_tab", lambda: None)
    # No tab → applies theme then returns before touching front matter.
    window_5._apply_template("whatever")
    assert window_5._current_theme.id == "minimal"


def test_edit_properties_no_tab_is_noop(window_5, monkeypatch):
    monkeypatch.setattr(window_5, "_current_tab", lambda: None)
    window_5._edit_properties()  # must not raise


def test_edit_properties_localizes_logo_asset(window_5, tmp_path, monkeypatch):
    # An accepted properties dialog that returns a logo path triggers the
    # asset-localisation copy into figures/.
    deck = tmp_path / "deck.md"
    deck.write_text("## Slide\n", encoding="utf-8")
    window_5.open_path(deck)
    logo = tmp_path / "brand.png"
    logo.write_bytes(b"\x89PNG\r\n")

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
        lambda self: [("logo", str(logo), False)],
    )
    window_5._edit_properties()
    assert "figures/brand.png" in window_5._current_tab().text()
    assert (tmp_path / "figures" / "brand.png").is_file()


def test_export_html_no_tab_is_noop(window_5, monkeypatch):
    monkeypatch.setattr(window_5, "_current_tab", lambda: None)
    window_5._export_html()  # must not raise


def test_open_manual_unavailable_warns(window_5, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_load_manual_text",
        lambda filename: (_ for _ in ()).throw(FileNotFoundError("x")),
    )
    warned = {"n": 0}
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: warned.update(n=warned["n"] + 1)),
    )
    window_5._open_manual("ghost.md")
    assert warned["n"] == 1


def test_open_manual_loads_into_its_single_tab(window_5, monkeypatch):
    monkeypatch.setattr(
        app_module, "_load_manual_text", lambda filename: "## Manual\n"
    )
    before = window_5.tabs.count()
    window_5._open_manual("welcome.md")
    assert window_5.tabs.count() == before
    assert window_5._current_tab() is window_5._manual_tab


def test_confirm_close_clean_tab_returns_true(window_5):
    tab = window_5._current_tab()
    tab.set_initial_text("clean\n")  # resets dirty
    assert window_5._confirm_close(tab) is True


def test_confirm_close_dirty_save_choice(window_5, tmp_path, monkeypatch):
    deck = tmp_path / "d.md"
    deck.write_text("disk\n", encoding="utf-8")
    window_5.open_path(deck)
    tab = window_5._current_tab()
    tab.editor.setPlainText("edited")
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Save),
    )
    assert window_5._confirm_close(tab) is True
    assert deck.read_text(encoding="utf-8") == "edited"


def test_confirm_close_dirty_discard_choice(window_5, monkeypatch):
    tab = window_5._current_tab()
    tab.set_initial_text("base\n")
    tab.editor.setPlainText("dirty edit")

    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard),
    )
    assert window_5._confirm_close(tab) is True


def test_close_event_aborts_when_cancelled(window_5, monkeypatch):
    from PySide6.QtGui import QCloseEvent

    tab = window_5._current_tab()
    tab.set_initial_text("base\n")
    tab.editor.setPlainText("dirty")
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Cancel),
    )
    event = QCloseEvent()
    window_5.closeEvent(event)
    assert not event.isAccepted()


def test_close_event_accepts_when_clean(window_5):
    from PySide6.QtGui import QCloseEvent

    window_5._current_tab().set_initial_text("clean\n")
    event = QCloseEvent()
    window_5.closeEvent(event)
    assert event.isAccepted()


def test_close_current_tab_via_shortcut(window_5):
    window_5._current_tab().set_initial_text("clean\n")
    window_5._close_current_tab()  # must not raise; reopens welcome if empty
    assert window_5.tabs.count() >= 1


def test_close_tab_at_non_markdown_index_is_noop(window_5):
    # Index out of range yields a non-MarkdownTab widget (None) → no-op.
    window_5._close_tab_at(999)
    assert window_5.tabs.count() >= 1


@pytest.fixture(scope="session", autouse=True)
def _isolate_qsettings_5(tmp_path_factory):
    """Redirect INI QSettings to a temp dir for the whole session."""
    cfg = tmp_path_factory.mktemp("qsettings_cov100")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(cfg)
    )
    return cfg


@pytest.fixture
def window_6(qapp):
    """Build a SlideWindow and clean up its tabs afterwards."""
    win = SlideWindow()
    yield win
    for i in range(win.tabs.count()):
        widget = win.tabs.widget(i)
        if isinstance(widget, MarkdownTab):
            widget.cleanup_preview_tmp()
    win.deleteLater()


def test_export_html_adds_default_suffix(window_6, tmp_path, monkeypatch):
    # A target with no extension must gain ``.html`` before the (real, but
    # pure-string) reveal.js export writes the file. No Chromium involved.
    tab = window_6._current_tab()
    tab.set_initial_text("## Slide\n")
    bare = tmp_path / "deck_no_ext"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(bare), "")),
    )
    window_6._export_html()
    assert (tmp_path / "deck_no_ext.html").is_file()


def test_save_current_as_adds_default_suffix(window_6, tmp_path, monkeypatch):
    tab = window_6._current_tab()
    tab.set_initial_text("## Slide\n")
    bare = tmp_path / "untitled_no_ext"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(bare), "")),
    )
    saved = {"target": None}
    monkeypatch.setattr(
        type(tab),
        "save_as",
        lambda self, target: saved.update(target=target),
    )
    assert window_6._save_current_as() is True
    assert str(saved["target"]).endswith(".md")


def test_save_current_without_tab_returns_false(window_6, monkeypatch):
    monkeypatch.setattr(window_6, "_current_tab", lambda: None)
    assert window_6._save_current() is False


def test_save_current_as_without_tab_returns_false(window_6, monkeypatch):
    monkeypatch.setattr(window_6, "_current_tab", lambda: None)
    assert window_6._save_current_as() is False


def test_close_tab_at_declined_keeps_tab(window_6, tmp_path, monkeypatch):
    deck = tmp_path / "deck.md"
    deck.write_text("on disk\n", encoding="utf-8")
    window_6.open_path(deck)
    tab = window_6._current_tab()
    tab.editor.setPlainText("dirty edit")
    index = window_6.tabs.indexOf(tab)
    before = window_6.tabs.count()
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Cancel),
    )
    window_6._close_tab_at(index)
    # Declined → tab is still present.
    assert window_6.tabs.count() == before


def test_capture_i18n_skips_blank_actions_menus_and_non_action_values(
    window_6,
):
    """Separators and empty titles are not snapshotted for translation."""
    from PySide6.QtGui import QAction, QActionGroup
    from PySide6.QtWidgets import QMenu

    blank_action = QAction(window_6)
    blank_menu = QMenu(window_6)
    group = QActionGroup(window_6)
    group.addAction(QAction(window_6))
    window_6.blank_holder = {
        "blank": QAction(window_6),
        "text": "not an action",
    }
    window_6.blank_action = blank_action
    window_6.blank_menu = blank_menu
    window_6.blank_group = group
    window_6._capture_i18n()
    assert blank_action not in window_6._tr_actions
    assert blank_menu not in window_6._tr_menus
    assert all(act.text() for act in window_6._tr_actions)


def test_theme_change_skips_a_tab_that_is_not_a_markdown_tab(window_6):
    from PySide6.QtWidgets import QWidget

    window_6.tabs.addTab(QWidget(), "other")
    window_6._apply_theme("minimal")  # must not raise on the plain widget
    assert window_6._current_theme.id == "minimal"


def test_apply_theme_without_a_menu_action_for_it_still_applies(window_6):
    window_6.theme_controller.actions.clear()
    window_6._apply_theme("minimal")
    assert window_6._current_theme.id == "minimal"


def test_the_shared_gallery_accepted_with_no_choice_changes_nothing(
    window_6, monkeypatch
):
    from epy_export._ui import theme_manager as tm

    before = window_6._current_theme.id
    monkeypatch.setattr(
        tm.ThemeGalleryDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        tm.ThemeGalleryDialog, "selected_theme_id", lambda self: ""
    )
    window_6.theme_controller.browse()
    assert window_6._current_theme.id == before


def test_design_block_picker_accepted_with_no_kind_inserts_nothing(
    window_6, monkeypatch
):
    from epy_slides._design._widgets import design_block_dialog as dbd

    tab = window_6._current_tab()
    tab.set_initial_text("## Slide\n")
    monkeypatch.setattr(
        dbd.DesignBlockDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        dbd.DesignBlockDialog, "selected_kind", lambda self: ""
    )
    window_6._open_design_block_picker()
    assert tab.text() == "## Slide\n"


def test_apply_template_without_a_theme_keeps_the_current_one(
    window_6, monkeypatch
):
    monkeypatch.setattr(
        app_module,
        "load_template",
        lambda app, name: {"footer": "Confidential"},
    )
    before = window_6._current_theme.id
    tab = window_6._current_tab()
    tab.set_initial_text("## Slide\n")
    window_6._apply_template("whatever")
    assert window_6._current_theme.id == before
    assert "footer: Confidential" in tab.text()


def test_apply_template_twice_leaves_the_buffer_untouched_the_second_time(
    window_6, monkeypatch
):
    monkeypatch.setattr(
        app_module,
        "load_template",
        lambda app, name: {"footer": "Confidential"},
    )
    tab = window_6._current_tab()
    tab.set_initial_text("## Slide\n")
    window_6._apply_template("whatever")
    first = tab.text()
    window_6._apply_template("whatever")
    assert tab.text() == first


def test_edit_properties_with_no_change_leaves_the_buffer_untouched(
    window_6, monkeypatch
):
    from epy_slides._design._widgets import (
        presentation_properties_dialog as ppd,
    )

    tab = window_6._current_tab()
    tab.set_initial_text("## Slide\n")
    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        ppd.PresentationPropertiesDialog, "updates", lambda self: []
    )
    window_6._edit_properties()
    assert tab.text() == "## Slide\n"


def test_set_csl_style_twice_and_for_an_unlisted_key(window_6):
    tab = window_6._current_tab()
    tab.set_initial_text("## Slide\n")
    window_6._set_csl_style("apa")
    first = tab.text()
    window_6._set_csl_style("apa")
    assert tab.text() == first
    window_6._set_csl_style("my-own-style")
    assert "citation-style: my-own-style" in tab.text()


def test_localize_asset_keeps_an_asset_already_in_figures(window_6, tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text("x", encoding="utf-8")
    window_6.open_path(deck)
    tab = window_6._current_tab()
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG\r\n")
    assert SlideWindow._localize_asset(tab, str(logo)) == "figures/logo.png"
    # Second time the copy already exists; third time the source IS the copy.
    assert SlideWindow._localize_asset(tab, str(logo)) == "figures/logo.png"
    inside = tmp_path / "figures" / "logo.png"
    assert SlideWindow._localize_asset(tab, str(inside)) == "figures/logo.png"


def test_open_manual_keeps_unsaved_edits_in_the_open_manual_tab(window_6):
    window_6._open_manual("welcome.md")
    manual = window_6._manual_tab
    manual.editor.appendPlainText("my notes")
    window_6._open_manual("welcome.md")
    assert "my notes" in manual.text()
    assert window_6.tabs.currentWidget() is manual


def test_refresh_title_of_a_background_tab_keeps_the_window_title(window_6):
    first = window_6._current_tab()
    second = window_6._new_tab()
    window_6.tabs.setCurrentWidget(second)
    title = window_6.windowTitle()
    window_6._refresh_tab_title(first)
    assert window_6.windowTitle() == title


def test_open_path_reuses_an_empty_untitled_tab(window_6, tmp_path):
    window_6._current_tab().set_initial_text("")
    deck = tmp_path / "deck.md"
    deck.write_text("## Opened\n", encoding="utf-8")
    before = window_6.tabs.count()
    window_6.open_path(deck)
    assert window_6.tabs.count() == before
    assert window_6._current_tab().path == deck.resolve()


def test_reload_current_of_a_clean_tab_reloads_without_asking(
    window_6, tmp_path, monkeypatch
):
    deck = tmp_path / "deck.md"
    deck.write_text("on disk\n", encoding="utf-8")
    window_6.open_path(deck)

    def _never(*_a, **_k):
        raise AssertionError("a clean buffer needs no confirmation")

    monkeypatch.setattr(app_module.QMessageBox, "question", _never)
    window_6._reload_current()
    assert window_6._current_tab().text() == "on disk\n"


def test_close_tab_at_does_not_reopen_welcome_while_tabs_remain(
    window_6, monkeypatch
):
    monkeypatch.setattr(window_6, "_confirm_close", lambda _t: True)
    window_6._new_tab()
    assert window_6.tabs.count() == 2
    window_6._close_tab_at(1)
    assert window_6.tabs.count() == 1


def test_drag_enter_ignores_a_drag_without_urls(window_6):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QDragEnterEvent

    mime = QMimeData()  # keep a reference: the event does not own it
    event = QDragEnterEvent(
        QPoint(0, 0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    event.setAccepted(False)
    window_6.dragEnterEvent(event)
    assert not event.isAccepted()


def test_drop_event_ignores_an_unsupported_extension(window_6, tmp_path):
    other = tmp_path / "notes.txt"
    other.write_text("x", encoding="utf-8")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(other))])
    event = QDropEvent(
        QPointF(0, 0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    before = window_6.tabs.count()
    window_6.dropEvent(event)
    assert window_6.tabs.count() == before


def test_run_register_without_make_default_skips_the_settings_page(
    monkeypatch, capsys
):
    from epy_export.epy_suite_connect import file_association as winreg_assoc

    monkeypatch.setattr(
        winreg_assoc, "register", lambda association, make_default: ["did A"]
    )

    def _never(association) -> bool:
        raise AssertionError("not asked for")

    monkeypatch.setattr(winreg_assoc, "open_default_apps_settings", _never)
    assert app_module._run_register(make_default=False) == 0
    assert "did A" in capsys.readouterr().out


def test_focus_helpers_without_a_current_tab_do_nothing(window_6, monkeypatch):
    monkeypatch.setattr(window_6, "_current_tab", lambda: None)
    window_6._focus_active_editor()
    window_6._focus_active_preview()


def test_insert_diagram_action_opens_the_shared_dialog(window_2, monkeypatch):
    """Content > Insert diagram forwards to the active tab's single action."""
    calls: list[tuple] = []
    monkeypatch.setattr(
        window_2,
        "_on_active_tab",
        lambda name, *args: calls.append((name, args)),
    )
    window_2.act_diagram.trigger()
    assert calls == [("insert_diagram", ())]


def test_closing_the_window_leaves_no_preview_directory(window, qapp) -> None:
    """A window closed by the user removes every tab's preview directory."""
    tab = window._new_tab()
    tab.editor.setPlainText("# Close me\n")
    tab._render_now()
    folder = tab._preview_tmp_dir
    assert folder is not None and folder.is_dir()
    for index in range(window.tabs.count()):
        window.tabs.widget(index)._dirty = False
    assert window.close()
    qapp.processEvents()
    assert not folder.exists()


def test_design_block_picker_rejected_inserts_nothing(window_6, monkeypatch):
    from epy_slides._design._widgets import design_block_dialog as dbd

    calls: list[tuple] = []
    monkeypatch.setattr(
        window_6,
        "_on_active_tab",
        lambda name, *args: calls.append((name, args)),
    )
    monkeypatch.setattr(
        dbd.DesignBlockDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    window_6._open_design_block_picker()
    assert calls == []


def test_design_block_picker_accepted_inserts_the_chosen_kind(
    window_6, monkeypatch
):
    from epy_slides._design._widgets import design_block_dialog as dbd

    calls: list[tuple] = []
    monkeypatch.setattr(
        window_6,
        "_on_active_tab",
        lambda name, *args: calls.append((name, args)),
    )
    monkeypatch.setattr(
        dbd.DesignBlockDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        dbd.DesignBlockDialog, "selected_kind", lambda self: "callout"
    )
    window_6._open_design_block_picker()
    assert calls == [("insert_design_block", ("callout",))]


def test_edit_properties_with_a_theme_update_applies_the_theme(
    window_6, monkeypatch
):
    from epy_slides._design._widgets import (
        presentation_properties_dialog as ppd,
    )

    theme_id = next(iter(app_module.themes.THEMES))
    window_6._current_tab().set_initial_text("## Slide\n")
    applied: list[str] = []
    monkeypatch.setattr(window_6, "_apply_theme", applied.append)
    monkeypatch.setattr(
        app_module.QDialog,
        "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    monkeypatch.setattr(
        ppd.PresentationPropertiesDialog,
        "updates",
        lambda self: [("theme", theme_id, False)],
    )
    window_6._edit_properties()
    assert applied == [theme_id]
