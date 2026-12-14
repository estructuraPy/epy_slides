from __future__ import annotations

import json
from importlib import resources


def test_academic_declares_its_own_identity() -> None:
    text = (
        resources.files("epy_slides._config._layouts")
        .joinpath("academic.epyson")
        .read_text(encoding="utf-8")
    )
    data = json.loads(text)
    assert data["layout_id"] == "academic"
