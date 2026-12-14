from __future__ import annotations

import json
from importlib import resources

FOLDER = "epy_slides._config._citations"


def _declared() -> set[str]:
    text = (
        resources.files(FOLDER)
        .joinpath("citation_styles.epyson")
        .read_text(encoding="utf-8")
    )
    data = json.loads(text)
    assert data["manifest_id"] == "citation_styles"
    names: set[str] = set()
    for value in data.values():
        if isinstance(value, list):
            names.update(value)
    return names


def test_every_declared_asset_ships_in_the_folder() -> None:
    folder = resources.files(FOLDER)
    missing = sorted(
        n for n in _declared() if not folder.joinpath(n).is_file()
    )
    assert missing == []


def test_every_shipped_asset_is_declared() -> None:
    shipped = {
        item.name
        for item in resources.files(FOLDER).iterdir()
        if item.is_file()
        and not item.name.endswith(".epyson")
        and item.name != "__init__.py"
    }
    assert shipped == _declared()
