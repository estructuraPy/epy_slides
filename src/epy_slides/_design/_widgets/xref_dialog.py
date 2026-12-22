"""Citation / cross-reference picker used by the References menu."""

from __future__ import annotations

from epy_export.epy_suite_connect import CrossRefDialog as _CrossRefDialog

from epy_slides._core import _i18n as i18n

__all__ = ["CrossRefDialog"]


class CrossRefDialog(_CrossRefDialog):
    """List labels and citation keys; return the one the user selects."""

    i18n = i18n
