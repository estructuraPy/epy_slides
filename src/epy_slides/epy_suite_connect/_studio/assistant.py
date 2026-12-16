"""The assistant capability as exposed by the ePy Studio contract.

The app does not import epy_agent directly. It asks this module whether
the capability is present and, when it is, builds the shared panel. This
is the only door the interface uses.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

__all__ = ["AssistantUnavailableError", "available", "create_panel"]


class AssistantUnavailableError(RuntimeError):
    """epy_agent or its assistant panel is not installed."""


def available() -> bool:
    """Return whether the shared assistant panel can be built."""
    if importlib.util.find_spec("epy_agent") is None:
        return False
    from epy_agent.epy_suite_connect import panel_available  # noqa: PLC0415

    return panel_available()


def create_panel(
    *,
    app_id: str,
    profile: str,
    context_provider: Callable[[], Mapping[str, Any]],
    apply_callback: Callable[[str], bool] | None,
    language: str,
) -> QWidget:
    """Build the shared assistant panel, or name what is missing."""
    if not available():
        raise AssistantUnavailableError(
            "epy_agent is not installed: the assistant needs its panel and "
            "provider layer."
        )
    from epy_agent.epy_suite_connect import (
        create_panel as build,  # noqa: PLC0415
    )

    return cast(
        "QWidget",
        build(
            app_id=app_id,
            profile=profile,
            context_provider=context_provider,
            apply_callback=apply_callback,
            language=language,
        ),
    )
