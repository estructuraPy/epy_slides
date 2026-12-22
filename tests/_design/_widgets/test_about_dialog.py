from __future__ import annotations

import importlib.resources
import struct
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QLabel

from epy_slides._design._widgets.about_dialog import AboutDialog

_app: QCoreApplication | QApplication | None = None


@pytest.fixture(scope="module")
def qapp():
    """Provide a module-scoped QApplication instance."""
    global _app
    if _app is None:
        _app = QApplication.instance() or QApplication([])
    return _app


@pytest.mark.parametrize(
    "filename",
    [
        "epy_slides.png",
        "estructurapy.png",
        "imagotipo_anm.png",
    ],
)
def test_branding_resource_non_empty(filename: str):
    """Each branding image resolves via importlib.resources."""
    pkg = importlib.resources.files("epy_slides._config._media")
    data = (pkg / filename).read_bytes()
    assert len(data) > 0, f"{filename} is empty"


def test_ico_has_four_sizes():
    """_config/_media/epy_slides.ico ICONDIR count == 4."""
    ico_path = (
        Path(__file__).resolve().parents[3]
        / "src"
        / "epy_slides"
        / "_config"
        / "_media"
        / "epy_slides.ico"
    )
    assert ico_path.exists(), f"ICO not found: {ico_path}"
    with open(ico_path, "rb") as fh:
        _reserved, _type, count = struct.unpack("<HHH", fh.read(6))
    assert count == 4, f"Expected 4 ICO sizes, got {count}"


def test_about_dialog_author_strings(qapp):
    """AboutDialog shows the author name and site, and no personal address."""
    dlg = AboutDialog()
    all_label_text = " ".join(lbl.text() for lbl in dlg.findChildren(QLabel))
    assert "Navarro-Mora" in all_label_text, (
        "Author name not found in AboutDialog labels"
    )
    assert "anmingenieria.com" in all_label_text, (
        "Author site not found in AboutDialog labels"
    )
    assert "mailto:" not in all_label_text


def test_branding_pixmap_refuses_a_missing_image_naming_it(qapp):
    from epy_slides._design._widgets import about_dialog

    with pytest.raises(FileNotFoundError, match="does_not_exist.png"):
        about_dialog._load_branding_pixmap("does_not_exist.png")


def test_branding_pixmap_refuses_bytes_that_are_not_an_image(qapp):
    from epy_slides._design._widgets import about_dialog

    with pytest.raises(ValueError, match="media_assets.epyson"):
        about_dialog._load_branding_pixmap("media_assets.epyson")
