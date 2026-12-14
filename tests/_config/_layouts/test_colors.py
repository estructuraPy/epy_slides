from __future__ import annotations

import json
from importlib import resources


def test_colors_declares_its_own_identity() -> None:
    text = (
        resources.files("epy_slides._config._layouts")
        .joinpath("colors.epyson")
        .read_text(encoding="utf-8")
    )
    data = json.loads(text)
    assert data["palette_id"] == "colors"
