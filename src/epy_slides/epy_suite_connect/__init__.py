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

__all__ = ["get_suite_info"]  # noqa: E501


def get_suite_info() -> dict:
    """Return package metadata for the cross-suite registry."""
    import epy_slides as _pkg

    return {
        "pkg": "epy_slides",
        "version": getattr(_pkg, "__version__", "0.0.0"),
        "author": getattr(_pkg, "__author__", ""),
    }

from ._studio import (  # noqa: E402, F401
    Handoff,
    StudioConnectError,
    StudioManifest,
    available,
    command,
    content,
    diff,
    handoff,
    launch_hint,
    manifest,
    open_app,
    register,
    restore,
    unregister,
    version_diff,
    versions,
)

__all__ = [*globals().get("__all__", []), *["Handoff", "StudioConnectError", "StudioManifest", "available", "command", "content", "diff", "handoff", "launch_hint", "manifest", "open_app", "register", "restore", "unregister", "version_diff", "versions"]]  # noqa: E501
