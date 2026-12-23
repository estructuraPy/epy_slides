"""epy_slides.epy_suite_connect — ePy Suite interoperability bridge.

epy_slides is the Markdown slide-editor library (live reveal.js preview, PDF /
HTML / PPTX export). This package is the ONLY cross-suite interconnection
point for epy_slides.

App-GUI family (shared toolkit with epy_reports / epy_papers / epy_draft). It
currently exposes the suite identity contract (``get_suite_info``) and hosts
the suite registry manifest.

This module is import-clean: only the standard library, so importing
epy_slides never pulls a sibling in. The bridges under ``_adapters``
are the only modules in epy_slides that may name another ``epy_*``
package, and they reach the optional engines through ``epy_export``,
which answers whether one can be reached at all before anything is
loaded.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

from ._studio_hooks import (
    StudioManifest,
    content,
    diff,
    launch_hint,
    manifest,
    register,
    restore,
    unregister,
    version_diff,
    versions,
)

__all__ = [
    "SHIPPED_FIXES",
    "get_suite_info",
    "launch_hint",
    "manifest",
    "register",
    "SlideDeck",
    "StudioManifest",
    "content",
    "diff",
    "restore",
    "unregister",
    "version_diff",
    "versions",
]

if TYPE_CHECKING:
    from epy_slides.deck import SlideDeck

# Fixes the library ships, as module/literal pairs a consumer can look for in
# the named module's source (the module is a full dotted import path).
SHIPPED_FIXES: tuple[dict[str, str], ...] = (
    {
        "module": "epy_slides._design._widgets.app",
        "literal": "AUTOSAVE_INTERVAL_MS",
    },
)

_LAZY = {
    "SlideDeck": "epy_slides.deck",
}


def __getattr__(name: str) -> object:
    """Publish the library's public entry points on the door, lazily.

    The classes are imported on first access, so importing the door stays
    free of Qt and of the heavy modules behind them.
    """
    module = _LAZY.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(module), name)


def get_suite_info() -> dict:
    """Return package metadata for the cross-suite registry."""
    import epy_slides as _pkg

    return {
        "pkg": "epy_slides",
        "version": getattr(_pkg, "__version__", "0.0.0"),
        "author": getattr(_pkg, "__author__", ""),
    }
