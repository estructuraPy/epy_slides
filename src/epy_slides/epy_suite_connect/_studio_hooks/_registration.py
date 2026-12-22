"""Registration and launch hint, stated by the application itself.

Studio's installer calls ``--register`` on every application that claims a
document type. An application that authors no document type claims
nothing, and the shared words (``epy_export``) say so out loud rather than
returning silence: "register ran and did nothing" and "register never ran"
must not look the same from the installer's log.

Nothing here imports Qt, and nothing here writes the registry.
"""

from __future__ import annotations

from typing import Any

from epy_export.epy_suite_connect import (
    registration_lines,
    studio_launch_hint,
    unregistration_lines,
)

from epy_slides.epy_suite_connect._studio_hooks._manifest import manifest

__all__ = ["launch_hint", "register", "unregister"]


def register(argv: list[str] | None = None) -> list[str]:
    """Register this application's document types, or say it claims none.

    Args:
        argv: The installer's arguments, inspected for ``--as-default``.

    Returns:
        One line per thing done, for the installer to print.
    """
    return registration_lines(manifest(), argv)


def unregister() -> list[str]:
    """Remove this application's registration, or say there is none."""
    return unregistration_lines(manifest())


def launch_hint() -> dict[str, Any]:
    """Return the launch hint this application wants Studio to pass."""
    return studio_launch_hint(manifest())
