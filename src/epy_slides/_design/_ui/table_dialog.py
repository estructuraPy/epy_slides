"""Modal dialog for inserting a pipe table (size, header, caption)."""

from __future__ import annotations

from epy_export.epy_suite_connect import TableDialog as _TableDialog

from epy_slides._core import _i18n as i18n

__all__ = ["TableDialog"]


class TableDialog(_TableDialog):
    """Ask the user for table dimensions, header option, and caption."""

    i18n = i18n
