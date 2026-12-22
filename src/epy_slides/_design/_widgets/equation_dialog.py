"""Modal dialog for inserting a display equation with a reference ID."""

from __future__ import annotations

from epy_export.epy_suite_connect import EquationDialog as _EquationDialog

from epy_slides._core import _i18n as i18n
from epy_slides.epy_suite_connect._adapters import docs_bridge

__all__ = ["EquationDialog"]


class EquationDialog(_EquationDialog):
    """Ask the user for LaTeX body and a short reference ID."""

    i18n = i18n
    symbol_categories = staticmethod(docs_bridge.latex_symbol_categories)
