"""Where epy_slides keeps its themes, as the shared theme menu asks it.

``epy_export``'s ``ThemeController`` and ``ThemeEditorDialog`` read and
write themes only through a ``ThemeStore``. This one is the mapping layer
between the shared model and the payload a deck theme is stored as (the
``.epyson`` of :func:`epy_slides._core._epyson.build_epyson`), so the shared
menu, gallery and editor replace the editor this library used to carry.

The mapping, field by field:

========================  ==========================================
shared model              slides payload
========================  ==========================================
``surface``               ``palette.page.background``
``text``                  ``palette.page.text``
``primary``               ``palette.colors.primary``
``accent``                ``palette.colors.secondary`` (link colour)
``surface_alt``           ``palette.code.background``
``muted``                 ``palette.caption_color``
``border``                ``palette.border_color``
``on_primary``            derived by contrast, never stored
``document_layout``       ``treatment`` (the identity whose slide
                          treatment the theme is presented with)
``typography.fonts``      ``font_families``
``typography.scales``     ``typography.scales``
``typography.heading``    ``palette.page.header_color``
``typography.mark``       ``palette.colors.quaternary``
``callouts``              ``callouts.types``
========================  ==========================================

Every field of the slides payload has a place in the shared model, so no
extension of the shared editor is needed. A theme saved with its typography
or callouts section off follows its identity: the store writes the values
the identity itself sets, because a deck theme always carries them.

It imports no Qt.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from epy_export.epy_suite_connect import (
    UserTheme,
    read_theme_file,
    theme_palette,
)

from epy_slides._core import _epyson
from epy_slides._core import _i18n as i18n
from epy_slides._core import _themes as themes
from epy_slides._core._epyson import UserThemeError
from epy_slides.epy_suite_connect._adapters import docs_bridge

__all__ = ["SlidesThemeStore"]

SCALE_ROLES = ("h1", "h2", "h3", "h4", "h5", "h6", "text", "caption")
"""The type-scale roles of the shared typography block."""

FOLLOWS = {"h5": "h4", "h6": "h4"}
"""An identity declares h1 to h4; h5 and h6 start at h4, as in the editor."""

CALLOUT_KINDS = ("note", "tip", "warning", "important", "caution")
"""The callout kinds of the shared callouts block."""


def _css_pt(value: str) -> float:
    """Return the size of a ``"12pt"`` css variable."""
    return float(value.removesuffix("pt"))


def _primary_family(stack: str) -> str:
    """Return the first family of a css ``font-family`` stack."""
    return stack.split(",")[0].strip().strip("\"'")


def _identity_blocks(
    layout: str,
) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """Return the typography and callouts the identity ``layout`` sets.

    Raises:
        UserThemeError: Naming the identity, when the slides catalogue has
            no theme for it.
    """
    theme = themes.THEMES.get(layout)
    if theme is None:
        raise UserThemeError(
            f"{layout!r} is not a document style of the slides catalogue; "
            f"the styles are {', '.join(docs_bridge.list_layouts())}"
        )
    css = theme.css_vars
    scales: dict[str, dict[str, Any]] = {}
    for role in SCALE_ROLES:
        stem = "body" if role == "text" else FOLLOWS.get(role, role)
        weight = css.get(f"{stem}-weight", css["body-weight"])
        scales[role] = {
            "size": _css_pt(css[f"{stem}-size"]),
            "weight": int(weight),
        }
    typography = {
        "fonts": {
            "text": _primary_family(css["font-family-text"]),
            "code": _primary_family(css["font-family-code"]),
        },
        "scales": scales,
        "heading_color": css["heading-color"],
        "mark_color": css["mark-bg"],
    }
    callouts = {
        kind: {
            "bg": css[f"callout-{kind}-bg"],
            "border": css[f"callout-{kind}-border"],
        }
        for kind in CALLOUT_KINDS
    }
    return typography, callouts


def _values(
    name: str,
    colors: dict[str, str],
    layout: str,
    typography: dict[str, Any],
    callouts: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Return the form values ``build_epyson`` reads, from the shared model."""
    fonts = typography["fonts"]
    return {
        "display_name": name,
        "treatment": layout,
        "page_bg": colors["surface"],
        "text": colors["text"],
        "muted": colors["muted"],
        "heading": typography["heading_color"],
        "primary": colors["primary"],
        "secondary": colors["accent"],
        "border": colors["border"],
        "code_bg": colors["surface_alt"],
        "mark": typography["mark_color"],
        "text_font": fonts["text"],
        "code_font": fonts["code"],
        "scales": {
            role: {
                "size": typography["scales"][role]["size"],
                "weight": str(typography["scales"][role]["weight"]),
            }
            for role in SCALE_ROLES
        },
        "callouts": callouts,
    }


class SlidesThemeStore:
    """The ``ThemeStore`` of this application."""

    def ids(self) -> list[str]:
        """Return the identities, then the custom themes."""
        return list(themes.THEMES)

    def fallback_id(self) -> str:
        """Return the default theme, or the first one offered."""
        return themes.get(None).id

    def display_name(self, theme_id: str) -> str:
        """Return the visible name of ``theme_id`` in the interface."""
        return themes.label(themes.THEMES[theme_id], i18n.current_language())

    def palette(self, theme_id: str) -> dict[str, str]:
        """Return the eight colours of ``theme_id``."""
        stored = self.stored(theme_id)
        if stored is not None:
            return dict(stored.palette)
        return dict(theme_palette(theme_id))

    def document_layout(self, theme_id: str) -> str:
        """Return the identity whose treatment ``theme_id`` carries."""
        return themes.THEMES[theme_id].treatment

    def is_custom(self, theme_id: str) -> bool:
        """Return whether ``theme_id`` is a custom theme."""
        return theme_id in themes.user_theme_ids()

    def custom_ids(self) -> list[str]:
        """Return the custom theme ids, sorted."""
        return sorted(themes.user_theme_ids() & set(themes.THEMES))

    def stored(self, theme_id: str) -> UserTheme | None:
        """Return the stored custom theme, or ``None`` for an identity.

        Raises:
            ThemeError: Naming the file, when it cannot be read as a theme.
        """
        path = _epyson.user_themes_dir() / f"{theme_id}.epyson"
        if not path.is_file():
            return None
        user = read_theme_file(path)
        return dataclasses.replace(
            user, document_layout=themes.THEMES[theme_id].treatment
        )

    def save(
        self,
        name: str,
        colors: dict[str, str],
        *,
        theme_id: str | None,
        document_layout: str,
        typography: dict[str, Any] | None,
        callouts: dict[str, dict[str, str]] | None,
    ) -> str:
        """Persist one custom theme, reload the catalogue, return its id.

        Raises:
            UserThemeError: Naming what is wrong, when the name is empty,
                the id is an identity of ePy Docs or the style is unknown.
            OSError: When the folder cannot be written.
        """
        clean = name.strip()
        if not clean:
            raise UserThemeError("a theme needs a display name")
        if theme_id is not None and theme_id in docs_bridge.list_layouts():
            raise UserThemeError(f"{theme_id!r} is an identity of ePy Docs")
        inherited_typography, inherited_callouts = _identity_blocks(
            document_layout
        )
        payload = themes.build_epyson(
            _values(
                clean,
                colors,
                document_layout,
                inherited_typography if typography is None else typography,
                inherited_callouts if callouts is None else callouts,
            )
        )
        if theme_id is not None:
            payload["layout_name"] = theme_id
        saved = themes.save_user_theme(payload)
        themes.reload()
        return saved

    def delete(self, theme_id: str) -> None:
        """Delete one custom theme and reload the catalogue."""
        themes.delete_user_theme(theme_id)
        themes.reload()
