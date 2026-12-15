"""A dialog that chooses an identity from the shared thumbnail gallery.

The gallery itself is the suite's own :class:`AppearanceGallery` (published by
``epy_export`` through its ``epy_suite_connect`` door): every identity is shown
as a miniature page with its localized name, so the look of a deck is seen
before it is applied. This dialog only frames it with the usual OK / Cancel.
"""

from __future__ import annotations

from epy_export.epy_suite_connect import AppearanceGallery
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from epy_slides._core import _i18n as i18n


class ThemeGalleryDialog(QDialog):
    """Pick an identity from a grid of miniature pages."""

    def __init__(
        self, parent: QWidget | None = None, *, current_id: str | None = None
    ) -> None:
        """Build the gallery and pre-select ``current_id`` when it is shown."""
        super().__init__(parent)
        self.setWindowTitle("Themes")
        self.setMinimumSize(760, 520)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Choose a theme:"))

        language = i18n.current_language()
        self._gallery = AppearanceGallery(
            "identity", language=language, parent=self
        )
        if current_id in self._gallery.ids():
            self._gallery.set_current_id(str(current_id))
        self._gallery.activated_id.connect(lambda _id: self.accept())
        layout.addWidget(self._gallery)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        i18n.translate_widget(self)

    def selected_theme_id(self) -> str:
        """Return the id of the highlighted identity."""
        return self._gallery.current_id()
