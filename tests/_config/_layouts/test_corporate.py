from __future__ import annotations

import json
from importlib import resources


def test_corporate_declares_its_own_identity() -> None:
    text = (
        resources.files("epy_slides._config._layouts")
        .joinpath("corporate.epyson")
        .read_text(encoding="utf-8")
    )
    data = json.loads(text)
    assert data["layout_id"] == "corporate"
