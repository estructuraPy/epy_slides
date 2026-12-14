from __future__ import annotations

import importlib.machinery
import sys
import types

import pytest

from epy_slides.epy_suite_connect._studio import assistant


def _fake_agent(monkeypatch, panel_ok: bool):
    built: dict[str, object] = {}
    module = types.ModuleType("epy_agent")
    module.__spec__ = importlib.machinery.ModuleSpec("epy_agent", None)
    monkeypatch.setattr(
        module, "panel_available", lambda: panel_ok, raising=False
    )

    def create_panel(**arguments):
        built.update(arguments)
        return "panel"

    monkeypatch.setattr(module, "create_panel", create_panel, raising=False)
    monkeypatch.setitem(sys.modules, "epy_agent", module)
    return built


def test_available_is_false_without_epy_agent(monkeypatch):
    monkeypatch.setattr(
        assistant.importlib.util, "find_spec", lambda name: None
    )
    assert assistant.available() is False


@pytest.mark.parametrize("panel_ok", [True, False])
def test_available_follows_the_panel_probe(monkeypatch, panel_ok):
    _fake_agent(monkeypatch, panel_ok)
    assert assistant.available() is panel_ok


def test_create_panel_refuses_when_unavailable(monkeypatch):
    monkeypatch.setattr(assistant, "available", lambda: False)
    with pytest.raises(assistant.AssistantUnavailableError, match="epy_agent"):
        assistant.create_panel(
            app_id="x",
            profile="p",
            context_provider=dict,
            apply_callback=None,
            language="en",
        )


def test_create_panel_forwards_every_argument(monkeypatch):
    built = _fake_agent(monkeypatch, True)
    panel = assistant.create_panel(
        app_id="epy_slides",
        profile="profile",
        context_provider=dict,
        apply_callback=None,
        language="es",
    )
    assert panel == "panel"
    assert built == {
        "app_id": "epy_slides",
        "profile": "profile",
        "context_provider": dict,
        "apply_callback": None,
        "language": "es",
    }
