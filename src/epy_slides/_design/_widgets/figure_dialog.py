"""Modal dialog for inserting a figure with caption and reference ID."""

from __future__ import annotations

from epy_export.epy_suite_connect import FigureDialog as _FigureDialog

from epy_slides._core import _i18n as i18n

__all__ = ["FigureDialog"]


class FigureDialog(_FigureDialog):
    """Ask the user for image path, caption, width, and reference ID."""

    i18n = i18n
