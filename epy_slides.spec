# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for epy_slides: portable onedir build.

from pathlib import Path as _Path

_ICON = str(_Path("src/epy_slides/_config/_media/epy_slides.ico"))
from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_submodules,
)

datas = []
# The Markdown engine (epy_export) reads its declared data (citation styles,
# highlight classes, LaTeX symbols, writer looks) by path; python-docx and
# python-pptx carry their default templates as package data.
datas += collect_data_files("epy_export", include_py_files=False)
datas += collect_data_files("docx", include_py_files=False)
datas += collect_data_files("pptx", include_py_files=False)
# epy_slides is built from src/ via pathex (it may not be pip-installed), so
# collect_data_files cannot resolve it reliably — bundle the assets tree
# explicitly. Keeping the epy_slides/_config/<folder>/... layout preserves
# importlib.resources lookups at runtime.
_ASSETS = _Path("src/epy_slides/_config")
datas += [
    (str(p), str(_Path("epy_slides") / p.relative_to("src/epy_slides").parent))
    for p in _ASSETS.rglob("*")
    if p.is_file() and p.suffix != ".py"
]

binaries = []

hiddenimports = []
# The engine modules are imported inside functions of epy_export's door and
# Pygments loads its lexers by name, so neither is visible statically.
hiddenimports += collect_submodules("epy_export._core")
hiddenimports += collect_submodules("markdown_it")
hiddenimports += collect_submodules("mdit_py_plugins")
hiddenimports += collect_submodules("linkify_it")
hiddenimports += collect_submodules("pygments")
# importlib.resources.files("epy_slides._config._catalogs") imports
# these packages dynamically; PyInstaller cannot detect that statically.
hiddenimports += [
    "epy_slides._config",
    "epy_slides._config._citations",
    "epy_slides._config._catalogs",
    "epy_slides._config._settings",
    "epy_slides._config._media",
    "epy_slides._config._templates",
    "epy_slides._config._vendor",
    # Lazy-imported inside _pdf_footer.add_watermark for the grayscale
    # watermark; PyInstaller may miss the in-function import.
    "PIL",
    "PIL.Image",
]

a = Analysis(
    ["launch.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "test",
        "unittest",
        # The build env may carry other Qt bindings (PyQt5 via matplotlib,
        # pulled in by sibling libs). epy_slides uses PySide6 exclusively.
        "PyQt5",
        "PyQt6",
        # Heavy scientific stack reachable through optional epy_docs paths;
        # never imported by the frozen editor itself.
        "matplotlib",
        "pandas",
        "numpy",
        "epy_docs",
    ],
    noarchive=False,
)

# Strip any ICU DLL picked up from the build environment. PySide6 >= 6.9
# links Qt6Core against the Windows system ICU (System32); a conda ICU
# copy bundled into _internal would shadow it on end-user machines and
# kill every Qt import with WinError 127. WebEngine's icudtl.dat is a
# data file, not a DLL — unaffected.
a.binaries = [
    entry
    for entry in a.binaries
    if not (
        (_n := _Path(entry[0]).name.lower()).startswith("icu")
        and _n.endswith(".dll")
    )
]


# The app is QtWidgets-only: the QML runtime is never loaded. The PySide6
# wheel's qml/ tree is large and carries build debris
# (objects-Debug/*.obj) whose deep paths break the installer compile
# (MAX_PATH). Qt6Qml*.dll stay: they are link-time deps of WebEngine.
def _not_qml(entry) -> bool:
    return not entry[0].replace("\\", "/").lower().startswith("pyside6/qml/")


a.binaries = [entry for entry in a.binaries if _not_qml(entry)]
a.datas = [entry for entry in a.datas if _not_qml(entry)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="epy_slides",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=_ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="epy_slides",
)
