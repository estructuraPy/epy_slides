"""A dialog that chooses an identity from the shared thumbnail gallery.

The gallery itself is the suite's own :class:`AppearanceGallery` (published by
``epy_export`` through its ``epy_suite_connect`` door): every identity is shown
as a miniature page with its localized name, so the look of a deck is seen
before it is applied. This dialog only frames it with the usual OK / Cancel.
"""

from __future__ import annotations

import math

from epy_export.epy_suite_connect import AppearanceGallery, CustomTile
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from epy_slides._core import _i18n as i18n
from epy_slides._core import _themes as themes

#: Chips drawn along the foot of a user-made theme's miniature: the
#: colour roles of the theme, by name.
_CHIP_ROLES = ("primary", "accent", "page")

#: Blank space around a tile, in pixels, on top of its icon and text.
_CELL_PAD = 16

#: Text lines a tile reserves under its miniature.
_LABEL_LINES = 2


class ThemeGalleryDialog(QDialog):
    """Pick an identity from a grid of miniature pages."""

    def __init__(
        self, parent: QWidget | None = None, *, current_id: str | None = None
    ) -> None:
        """Build the gallery and pre-select ``current_id`` when it is shown."""
        super().__init__(parent)
        self.setWindowTitle("Themes")

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Choose a theme:"))

        language = i18n.current_language()
        self._gallery = AppearanceGallery(
            "identity",
            language=language,
            custom=user_tiles(language),
            parent=self,
        )
        self._fit_to_tiles()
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

    def _fit_to_tiles(self) -> None:
        """Size the gallery from its tile count: a near-square grid.

        Every tile gets one grid cell wide enough for its widest name and
        tall enough for the miniature plus its text; the viewport is
        ``columns x rows`` such cells, so no scroll bar is needed.
        """
        gallery = self._gallery
        icon = gallery.iconSize()
        metrics = QFontMetrics(gallery.font())
        names = [gallery.item(row).text() for row in range(gallery.count())]
        cell = QSize(
            max(icon.width(), *(metrics.horizontalAdvance(n) for n in names))
            + _CELL_PAD,
            icon.height() + _LABEL_LINES * metrics.lineSpacing() + _CELL_PAD,
        )
        columns = math.ceil(math.sqrt(gallery.count()))
        rows = math.ceil(gallery.count() / columns)
        gallery.setGridSize(cell)
        gallery.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        gallery.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        slack = 2 * (gallery.frameWidth() + gallery.spacing())
        gallery.setFixedSize(
            columns * cell.width() + slack,
            rows * cell.height() + slack,
        )

    def selected_theme_id(self) -> str:
        """Return the id of the highlighted identity."""
        return self._gallery.current_id()


def user_tiles(language: str) -> tuple[CustomTile, ...]:
    """Return one gallery tile per user-made slide theme.

    A user theme is drawn as the miniature of the identity whose slide
    treatment it is presented with, with its own colours as chips.

    Args:
        language: ``"es"`` or ``"en"``, for the tile names.
    """
    tiles: list[CustomTile] = []
    for theme_id in sorted(themes.user_theme_ids()):
        theme = themes.THEMES[theme_id]
        tiles.append(
            CustomTile(
                theme.id,
                themes.label(theme, language),
                theme.treatment,
                tuple(theme.roles[role] for role in _CHIP_ROLES),
            )
        )
    return tuple(tiles)
