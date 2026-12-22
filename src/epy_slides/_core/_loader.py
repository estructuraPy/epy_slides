"""Canonical ``.epyson`` loader for epy_slides's bundled assets.

Every raw read of the slide-type catalogue, the slide treatments or a
user-saved theme ``.epyson`` file goes through this module -- no other
module should hand-build a ``Path``/``importlib.resources`` lookup and
call ``json.load``/``read_text`` directly for these assets. Business
logic (Theme construction, colour math, Qt styling) lives in
``epy_slides._core._epyson``, which consumes these loaders. The visual
identities themselves are not read here: ePy Docs owns them.
"""
from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Any

from epy_kepygit.epy_suite_connect import read_epyson as _door_read_epyson

CATALOGS_PACKAGE = "epy_slides._config._catalogs"
TREATMENTS_PACKAGE = "epy_slides._config._settings"


def read_epyson(package: str, filename: str) -> dict[str, Any]:
    """Load and parse ``filename`` from the bundled asset ``package``.

    Args:
        package: Dotted name of a ``_config`` sub-package.
        filename: Asset filename (e.g. ``"slide_types.epyson"``).

    Returns:
        Parsed JSON content.

    Raises:
        FileNotFoundError: If ``filename`` does not exist in ``package``
            -- a broken or incomplete install, never silently substituted
            with an empty mapping.
    """
    asset = resources.files(package).joinpath(filename)
    try:
        with resources.as_file(asset) as path:
            return _door_read_epyson(path)
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"epy_slides asset '{filename}' not found in package "
            f"'{package}'. Reinstall epy_slides -- no fallback data "
            f"exists."
        ) from exc


def read_slide_types() -> dict[str, Any]:
    """Load the slide-type catalogue, the one source of the slide types."""
    return read_epyson(CATALOGS_PACKAGE, "slide_types.epyson")


def read_slide_treatments() -> dict[str, Any]:
    """Load the per-identity slide treatments and their style parts."""
    return read_epyson(TREATMENTS_PACKAGE, "slide_treatments.epyson")


def read_user_theme_json(path: Path) -> dict[str, Any]:
    """Load and parse a user theme ``.epyson`` file from disk.

    Args:
        path: Path to the user theme file.

    Returns:
        Parsed JSON content.

    Raises:
        OSError: If ``path`` cannot be read.
        json.JSONDecodeError: If ``path`` does not contain valid JSON
            (the epy_kepygit reader parses it).
    """
    return _door_read_epyson(path)
