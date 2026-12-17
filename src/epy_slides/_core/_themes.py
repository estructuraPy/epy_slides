"""Theme catalogue assembled from the identities the owner publishes.

Every theme — for both the Qt chrome and the rendered preview — is
derived from an identity read through ``epy_docs`` (colours, fonts) plus
the slide treatment ``epy_slides`` keeps for that identity id.

Public API:

* :data:`THEMES` — ``dict[id, Theme]`` keyed by ``layout_name``.
* :data:`DEFAULT_THEME_ID` — theme used on first launch.
* :func:`get` — look up a theme by id; raises when the catalogue is empty.
* :func:`apply_palette` — repaint the Qt application using a theme.
* :func:`qss_for` — build a Qt stylesheet for a theme so widgets
  beyond what ``QPalette`` reaches still follow the visual identity.
"""

from __future__ import annotations

from epy_export.epy_suite_connect import (
    appearance_label,
    identity_ids,
    pick_theme,
)

from epy_slides._core._epyson import (
    UserThemeError,
    apply_palette,
    build_epyson,
    delete_user_theme,
    load_all_themes,
    migrate_user_theme,
    qss_for,
    save_user_theme,
    user_theme_ids,
    user_themes_dir,
)
from epy_slides._core._themes_base import Theme


class EmptyThemeCatalogueError(LookupError):
    """No theme is registered; the message names where themes are read."""


DEFAULT_THEME_ID = "corporate"

THEMES: dict[str, Theme] = load_all_themes()


def reload() -> dict[str, Theme]:
    """Re-scan bundled + user themes and refresh :data:`THEMES` in place.

    Mutates the existing ``THEMES`` dict (rather than rebinding it) so any
    module that imported it keeps a live reference. Returns it.
    """
    THEMES.clear()
    THEMES.update(load_all_themes())
    return THEMES


def label(theme: Theme, language: str) -> str:
    """Return the name of ``theme`` as text in ``language``.

    A published identity is named by the owner's localized table (read
    through ``epy_export``); a user-made theme keeps the name its author
    typed.

    Args:
        theme: A theme of :data:`THEMES`.
        language: ``"es"`` or ``"en"``.
    """
    if theme.id in identity_ids():
        return appearance_label("identity", theme.id, language)
    return theme.display_name


def get(theme_id: str | None) -> Theme:
    """Return the theme for ``theme_id``.

    The order is: requested id, then :data:`DEFAULT_THEME_ID`, then any
    registered theme.

    Raises:
        EmptyThemeCatalogueError: When no theme is registered at all; no
            invented theme stands in for the missing catalogue.
    """
    chosen = pick_theme(THEMES, theme_id, DEFAULT_THEME_ID)
    if chosen is None:
        raise EmptyThemeCatalogueError(
            "the theme catalogue is empty: it is read from the layout "
            "identities that ePy Docs publishes (docs_bridge.list_layouts) "
            "and from the user themes folder (user_themes_dir()); restore "
            "the identities or save a user theme there"
        )
    return chosen


__all__ = [
    "DEFAULT_THEME_ID",
    "EmptyThemeCatalogueError",
    "THEMES",
    "Theme",
    "UserThemeError",
    "apply_palette",
    "build_epyson",
    "delete_user_theme",
    "get",
    "label",
    "migrate_user_theme",
    "qss_for",
    "reload",
    "save_user_theme",
    "user_theme_ids",
    "user_themes_dir",
]
