"""The assistant door of epy_slides is the one ``epy_export`` owns."""

from __future__ import annotations

from epy_export import epy_suite_connect as door

from epy_slides.epy_suite_connect._studio_hooks import assistant


def test_the_assistant_is_the_shared_one() -> None:
    assert assistant.available is door.assistant_available
    assert assistant.create_panel is door.create_assistant_panel
    assert (
        assistant.AssistantUnavailableError is door.AssistantUnavailableError
    )
