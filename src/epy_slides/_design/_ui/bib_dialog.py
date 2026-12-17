"""Modal dialog for creating a new BibTeX entry.

The dialog only produces a ``BibEntryDraft``; the caller decides where to
write it (typically by appending to the ``bibliography:`` file linked from
the document's YAML).
"""

from __future__ import annotations

from epy_export.epy_suite_connect import BibEntryDialog as _BibEntryDialog

from epy_slides._core import _i18n as i18n

__all__ = ["BibEntryDialog"]


class BibEntryDialog(_BibEntryDialog):
    """Modal dialog to compose a new BibTeX entry."""

    i18n = i18n
