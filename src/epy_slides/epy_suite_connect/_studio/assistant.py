"""The assistant capability as exposed by the ePy Studio contract.

The app does not import epy_agent directly. It asks this module whether
the capability is present and, when it is, builds the shared panel. The
capability itself lives once in ``epy_export``; this module is the name
the interface imports it by.
"""

from __future__ import annotations

from epy_export.epy_suite_connect import (
    AssistantUnavailableError,
)
from epy_export.epy_suite_connect import (
    assistant_available as available,
)
from epy_export.epy_suite_connect import (
    create_assistant_panel as create_panel,
)

__all__ = ["AssistantUnavailableError", "available", "create_panel"]
