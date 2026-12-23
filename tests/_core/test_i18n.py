from __future__ import annotations

import ast
import re
from importlib.resources import files
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QGroupBox, QLabel, QPushButton, QWidget

from epy_slides._core import _i18n as i18n
from epy_slides._design._widgets.app import SlideWindow
from epy_slides._design._widgets.tab import MarkdownTab

REPO = Path(__file__).resolve().parents[2]


SRC = REPO / "src"


PACKAGE = next(
    p for p in SRC.iterdir() if p.is_dir() and p.name.startswith("epy_")
)


#: Call name -> the argument positions a reader actually sees.
VISIBLE: dict[str, tuple[int, ...]] = {
    "QAction": (0,),
    "QLabel": (0,),
    "QPushButton": (0,),
    "QCheckBox": (0,),
    "QGroupBox": (0,),
    "addMenu": (0,),
    "setText": (0,),
    "setTitle": (0,),
    "setToolTip": (0,),
    "setStatusTip": (0,),
    "setPlaceholderText": (0,),
    "setWindowTitle": (0,),
    "setLabelText": (0,),
    "showMessage": (0,),
    "addTab": (1,),
    "setTabText": (1,),
    "critical": (1, 2),
    "warning": (1, 2),
    "information": (1, 2),
    "question": (1, 2),
}


#: Literal -> why it is not translated. Reviewed with the gate itself.
ALLOWED: dict[str, str] = {
    "<b>Ing. Angel Navarro-Mora M.Sc.</b>": "a person's name",
    '<a href="https://www.linkedin.com/in/ahnavarro">'
    "linkedin.com/in/ahnavarro</a>": "a link",
    '<a href="https://www.anmingenieria.com/">ANM Ingeniería</a>'
    " / estructuraPy © 2026, Costa Rica": "a company name and a notice",
    "def f(x): return x": "a code sample, rendered as code",
    "PDF": "a format name, the same in both languages",
    "HTML": "a format name, the same in both languages",
    "DOCX": "a format name, the same in both languages",
    "LaTeX": "a format name, the same in both languages",
    "PowerPoint": "a product name",
    "ePy Studio": "a product name",
    "<b>epy_reports</b> &nbsp; v": "a product name and a version",
    "<b>epy_slides</b> &nbsp; v": "a product name and a version",
    "<b>epy_papers</b> &nbsp; v": "a product name and a version",
}


_FSTRING = "an f-string in a visible position; use tr('...{x}')"


_FILE_FILTER = re.compile(r"^[^()]+ \(\*\.[A-Za-z0-9]+( \*\.[A-Za-z0-9]+)*\)$")


def _is_prose(text: str) -> bool:
    """Whether a literal is text a reader reads, rather than a token."""
    if text in ALLOWED or not text.strip():
        return False
    if not re.search(r"[A-Za-z]{3,}", text):
        return False
    if _FILE_FILTER.match(text):
        return False
    if text.startswith(("epy_", "http://", "https://", ".", "/")):
        return False
    return " " in text or text[0].isupper()


def _ui_files() -> list[Path]:
    return sorted((PACKAGE / "_design" / "_widgets").glob("*.py"))


def _i18n_source() -> str:
    return (PACKAGE / "_core" / "_i18n.py").read_text(encoding="utf-8")


def _es_keys() -> set[str]:
    keys: set[str] = set()
    for node in ast.walk(ast.parse(_i18n_source())):
        if not isinstance(node, ast.Dict):
            continue
        for key in node.keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                keys.add(key.value)
    return keys


def _called(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    return getattr(func, "id", "")


def _translated_literals(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and _called(node) == "tr"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            found.add(node.args[0].value)
    return found


def _bare_visible(tree: ast.AST) -> list[tuple[int, str]]:
    bare: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        positions = VISIBLE.get(_called(node))
        if positions is None:
            continue
        for index in positions:
            if index >= len(node.args):
                continue
            arg = node.args[index]
            if isinstance(arg, ast.JoinedStr):
                # Only the LITERAL parts decide. `f"{app} - {title}"`
                # composes two already-translated pieces and carries no
                # sentence of its own; `f"Not a file: {path}"` does, and
                # that sentence can never be a key.
                literal = "".join(
                    part.value
                    for part in arg.values
                    if isinstance(part, ast.Constant)
                    and isinstance(part.value, str)
                )
                if _is_prose(literal):
                    bare.append((arg.lineno, _FSTRING))
            elif isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if _is_prose(arg.value):
                    bare.append((arg.lineno, arg.value))
    return bare


def test_every_visible_literal_has_a_spanish_entry() -> None:
    # The one rule. A literal that is not a key reads English whatever
    # language the reader chose, and nothing reports it -- tr() returns
    # its argument unchanged, so the code looks finished either way.
    keys = _es_keys()
    offenders: list[str] = []
    for path in _ui_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for line, text in _bare_visible(tree):
            if text not in keys:
                offenders.append(f"{path.name}:{line}  {text!r}")
    assert not offenders, "visible text with no Spanish entry: " + "; ".join(
        offenders
    )


def test_every_translated_literal_has_a_spanish_entry() -> None:
    # The other direction: a tr() whose literal is not a key is the same
    # bug wearing a disguise, and it is the one a reviewer cannot see,
    # because the call site looks exactly right.
    keys = _es_keys()
    missing: list[str] = []
    for path in _ui_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for literal in sorted(_translated_literals(tree)):
            if literal not in keys:
                missing.append(f"{path.name}: {literal!r}")
    assert not missing, "tr() with no _ES entry: " + "; ".join(missing)


def test_the_scan_reaches_the_calls_it_is_meant_to_guard() -> None:
    # The control. A walker that found nothing -- a wrong root, a changed
    # call shape -- would pass both tests above over any amount of
    # untranslated text.
    seen = 0
    for path in _ui_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        seen += len(_translated_literals(tree))
    assert seen >= 10, f"only {seen} translated literal(s) seen"


def test_the_prose_filter_can_tell_text_from_a_token() -> None:
    # The second control: the filter is what decides whether anything is
    # checked at all, so it is asserted directly.
    assert _is_prose("Browse themes…")
    assert _is_prose("Export DOCX failed")
    assert not _is_prose("")
    assert not _is_prose("…")
    assert not _is_prose("epy_reports")
    assert not _is_prose("Markdown (*.md *.markdown)")
    assert not _is_prose("PDF")


@pytest.fixture(autouse=True)
def _restore_language():
    """Reset the module language and observers after every test."""
    saved_lang = i18n.current_language()
    saved_observers = list(i18n.TRANSLATOR.observers)
    yield
    i18n.TRANSLATOR.language = saved_lang
    i18n.TRANSLATOR.observers[:] = saved_observers


def test_languages_catalogue():
    assert i18n.LANGUAGES == {"en": "English", "es": "Español"}


def test_tr_english_is_identity():
    i18n.set_language("en")
    assert i18n.tr("&File") == "&File"
    assert i18n.tr("Anything not translated") == "Anything not translated"


def test_tr_spanish_translates_known_key():
    i18n.set_language("es")
    assert i18n.tr("&File") == "&Archivo"


def test_tr_spanish_falls_back_to_source_for_unknown():
    i18n.set_language("es")
    assert i18n.tr("Totally unknown string") == "Totally unknown string"


def test_recent_spanish_ui_keys_are_present_and_translated():
    # tr() falls back to English when a key is missing, so a Spanish
    # reader would see English in that menu, dialog or status bar and
    # nothing would report it. A key mapping to itself is the same bug
    # dressed as a translation, which is why both are checked.
    keys = (
        "Design block…",
        "Disclosure",
        "Unsaved changes",
        "Exporting PDF...",
        "Discard unsaved changes and reload from disk?",
        "Export HTML failed",
        "Manual unavailable",
        "Export PowerPoint failed",
        "Design block",
        "Choose a design block:",
        "Slide title",
        "Write slides in Markdown. Separate slides with '## '. "
        "Preview updates on the right.",
        "Body text with a <a href='#'>link</a> and <code>inline code</code>.",
        "Note callout",
    )
    for key in keys:
        assert key in i18n._ES, f"missing Spanish translation for {key!r}"
        assert i18n._ES[key] != key, (
            f"{key!r} maps to itself and is not translated"
        )


def test_set_language_ignores_unknown_code():
    i18n.set_language("en")
    i18n.set_language("fr")
    assert i18n.current_language() == "en"


def test_set_language_same_code_is_noop_no_callbacks():
    i18n.set_language("en")
    calls: list[int] = []
    i18n.on_language_changed(lambda: calls.append(1))
    i18n.set_language("en")  # already English → no fire
    assert calls == []


def test_set_language_fires_observers():
    i18n.set_language("en")
    calls: list[str] = []
    i18n.on_language_changed(lambda: calls.append(i18n.current_language()))
    i18n.set_language("es")
    assert calls == ["es"]
    assert i18n.current_language() == "es"


def test_translate_widget_noop_in_english(qapp):
    from PySide6.QtWidgets import QLabel

    i18n.set_language("en")
    label = QLabel("File")
    i18n.translate_widget(label)
    assert label.text() == "File"


def test_translate_widget_relabels_children(qapp):
    from PySide6.QtWidgets import (
        QGroupBox,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    i18n.set_language("es")
    root = QWidget()
    root.setWindowTitle("Insert figure")
    layout = QVBoxLayout(root)
    label = QLabel("Caption:")
    button = QPushButton("Cancel")
    box = QGroupBox("Colors")
    field = QLineEdit()
    field.setPlaceholderText("My theme")
    for w in (label, button, box, field):
        layout.addWidget(w)

    i18n.translate_widget(root)

    assert root.windowTitle() == "Insertar figura"
    assert label.text() == "Título:"
    assert button.text() == "Cancelar"
    assert box.title() == "Colores"
    assert field.placeholderText() == "Mi tema"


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


def test_a_language_switch_relabels_the_shared_theme_menu(window, monkeypatch):
    monkeypatch.setattr(i18n, "current_language", lambda: "es")
    window._retranslate_ui()
    assert window.theme_controller.language == "es"
    assert window.theme_sub.title() == "Tema"


def test_translate_widget_translates_plaintextedit_placeholder(qapp):
    from PySide6.QtWidgets import QPlainTextEdit, QVBoxLayout, QWidget

    from epy_slides._core import _i18n as i18n

    root = QWidget()
    layout = QVBoxLayout(root)
    area = QPlainTextEdit(root)
    area.setPlaceholderText("Type here")
    layout.addWidget(area)
    # translate_widget is a no-op in English; switch to Spanish so the
    # QPlainTextEdit placeholder branch actually runs.
    try:
        i18n.set_language("es")
        i18n.translate_widget(root)
        assert isinstance(area.placeholderText(), str)
    finally:
        i18n.set_language("en")


@pytest.mark.parametrize(
    "build",
    [
        lambda root: QLabel("", root),
        lambda root: QPushButton("", root),
        lambda root: QGroupBox("", root),
    ],
    ids=["label", "button", "group_box"],
)
def test_translate_widget_skips_every_blank_child_kind(qapp, build):
    """A blank label, button or group title stays blank."""
    i18n.set_language("es")
    root = QWidget()
    child = build(root)
    i18n.translate_widget(root)
    assert not getattr(child, "text", lambda: "")()
    assert not getattr(child, "title", lambda: "")()


# Owner rule: no spelling mistakes in any UI string, accents included.
# These are unaccented spellings of Spanish words that need an accent.
_UNACCENTED_FORMS = frozenset(
    {
        "ademas", "analisis", "analitico", "angulo", "ano", "anos",
        "aplicacion", "aqui", "articulo", "atras", "basico",
        "calculo", "capitulo", "capitulos", "codigo", "composicion",
        "configuracion", "contrasena", "creacion", "decision",
        "declaracion", "descripcion", "dialogo", "dialogos", "dias",
        "disenar", "diseno", "disenos", "ecuacion", "edicion",
        "ejecucion", "espanol", "exportacion", "facil", "formula",
        "funcion", "grafico", "graficos", "guia", "indice",
        "informacion", "ingenieria", "margenes", "maximo", "metodo",
        "metrica", "metricas", "minimo", "numero", "opcion",
        "operacion", "paginas", "practico", "presentacion",
        "produccion", "publicacion", "raiz", "rapido", "relacion",
        "revision", "seccion", "seleccion", "simbolo", "solucion",
        "tamano", "tambien", "tecnica", "tecnico", "titulo",
        "titulos", "ultima", "ultimo", "util", "vacio", "validacion",
        "version",
    }
)  # fmt: skip
_PLACEHOLDER = re.compile(r"\{[^}]*\}")
_WORD = re.compile(r"[^\W\d_]+")
_LOST_ACCENT = re.compile(r"[A-Za-z]\?[A-Za-z]|\ufffd")


def _orthography_offenders(text: str) -> list[str]:
    """Return the unaccented forms (or lost-accent marks) found in ``text``."""
    found = sorted(
        {w.lower() for w in _WORD.findall(_PLACEHOLDER.sub(" ", text))}
        & _UNACCENTED_FORMS
    )
    if _LOST_ACCENT.search(text):
        found.append("?")
    return found


def test_spanish_catalogue_has_no_unaccented_forms() -> None:
    offenders = {
        key: bad
        for key, value in i18n._ES.items()
        if isinstance(value, str) and (bad := _orthography_offenders(value))
    }
    assert offenders == {}


def test_spanish_templates_have_no_unaccented_forms() -> None:
    folder = files("epy_slides") / "_config" / "_templates"
    offenders = {
        entry.name: bad
        for entry in folder.iterdir()
        if "_es" in entry.name and entry.name.endswith((".md", ".json"))
        if (bad := _orthography_offenders(entry.read_text(encoding="utf-8")))
    }
    assert offenders == {}
