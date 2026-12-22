"""Modal dialog for inserting a Markdown task-list (checklist)."""

from __future__ import annotations

from epy_export.epy_suite_connect import ChecklistDialog as _ChecklistDialog

from epy_slides._core import _i18n as i18n

__all__ = ["ChecklistDialog"]


class ChecklistDialog(_ChecklistDialog):
    """Ask the user for item count and an optional title."""

    i18n = i18n
