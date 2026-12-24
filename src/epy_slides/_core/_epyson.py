"""Build :class:`Theme` objects from the layout identities.

The visual identities (palette, fonts, type scale, callout colours) are
owned by ePy Docs and read through
:mod:`epy_slides.epy_suite_connect._adapters.docs_bridge`; no copy of a
layout lives in this library. Each identity becomes one ``Theme`` here,
so the GUI offers the *same* identities the document pipeline uses. User
themes saved from the theme editor live in a writable directory and are
built from their own, smaller payload.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from epy_export.epy_suite_connect import (
    ThemeError,
    UserTheme,
    chrome_is_dark,
    identity_colours,
    identity_theme_vars,
    list_user_theme_files,
    read_theme_file,
    themed_qss,
    write_user_theme_json,
)
from epy_export.epy_suite_connect import (
    chrome_contrast_text as _contrast_text,
)
from epy_export.epy_suite_connect import (
    chrome_rgb_to_hex as _rgb_to_hex,
)

from epy_slides._core import _treatments
from epy_slides._core._themes_base import FontFace, Theme
from epy_slides.epy_suite_connect._adapters import docs_bridge

# Font roles whose files a deck needs embedded: the rest of an identity's
# roles (math, missing-glyph companion) are not drawn on a slide.
_EMBEDDED_ROLES = ("heading", "body", "table", "code")


# ---------------------------------------------------------------- utils


def _coerce_hex(value: str | list[int] | tuple[int, int, int]) -> str:
    """Return ``#RRGGBB`` from a hex string or an ``[r, g, b]`` triplet."""
    if isinstance(value, str):
        return value if value.startswith("#") else f"#{value}"
    return _rgb_to_hex(value)


def is_dark(color: str | list[int] | tuple[int, int, int] | None) -> bool:
    """Return True when ``color`` reads as a dark background.

    Public, defensive wrapper over :func:`chrome_is_dark`. Accepts a
    ``#RRGGBB`` string or an ``[r, g, b]`` triplet; an unparseable or
    missing value is treated as light (returns False) so callers can pass
    raw theme values without guarding.
    """
    if not color:
        return False
    try:
        return chrome_is_dark(_coerce_hex(color))
    except (ValueError, IndexError, TypeError):
        return False


# ---------------------------------------------------------------- load


_TEXT_FALLBACK = "Arial, sans-serif"
_CODE_FALLBACK = "monospace"
"""The CSS fallback stacks of a stored theme that names none."""


def _font_stack(fonts: dict[str, Any], role: str) -> str:
    """Build a CSS ``font-family`` value for ``role`` (``text``/``code``)."""
    fallback = _CODE_FALLBACK if role == "code" else _TEXT_FALLBACK
    return f'"{fonts[role]}", {fonts.get(f"{role}_fallback", fallback)}'


def _pt(scales: dict[str, Any], role: str) -> tuple[str, str]:
    """Return ``("Npt", "weight")`` from a typography ``scales`` entry."""
    entry = scales[role]
    return f"{float(entry['size']):g}pt", str(entry["weight"])


def _callout_vars(callouts: dict[str, Any]) -> dict[str, str]:
    """Resolve a stored theme's per-callout colours into css variables."""
    out: dict[str, str] = {}
    for kind in _CALLOUT_KINDS:
        out[f"callout-{kind}-bg"] = callouts[kind]["bg"]
        out[f"callout-{kind}-border"] = callouts[kind]["border"]
    return out


_CALLOUT_KINDS = ("note", "tip", "warning", "important", "caution")


def _embedded_faces(identity: docs_bridge.LayoutIdentity) -> tuple[
    FontFace, ...
]:
    """Return the font faces the identity's slide roles need embedded."""
    styles = _treatments.face_styles()
    roles: dict[tuple[str, str], list[str]] = {}
    paths: dict[tuple[str, str], Path] = {}
    for role in _EMBEDDED_ROLES:
        font = identity.fonts[role]
        for name, path in font.faces.items():
            key = (font.family, name)
            roles.setdefault(key, []).append(role)
            paths.setdefault(key, path)
    return tuple(
        FontFace(key[0], *styles[key[1]], Path(paths[key]), tuple(found))
        for key, found in roles.items()
    )


def _slide_roles(layout: Any) -> dict[str, str]:
    """Return the colour roles slide shapes are painted from."""
    c = identity_colours(layout)
    return {
        "page": c["page"],
        "ink": c["ink"],
        "muted": c["ink_muted"],
        "primary": c["h1"],
        "secondary": c["h2"],
        "accent": c["accent"],
        "soft": c["code_fill"],
        "rule": c["rule"],
    }


def theme_from_identity(identity: docs_bridge.LayoutIdentity) -> Theme:
    """Build a :class:`Theme` from one identity read from its owner."""
    built = identity_theme_vars(
        identity.layout, identity.fonts, _treatments.weight_names()
    )
    return Theme(
        id=identity.layout_id,
        display_name=identity.layout_id.replace("-", " ").title(),
        qt_palette=built.qt_palette,
        css_vars=built.css_vars,
        roles=_slide_roles(identity.layout),
        treatment=identity.layout_id,
        faces=_embedded_faces(identity),
    )


def _theme_from_user(user: UserTheme) -> Theme:
    """Build a :class:`Theme` from a stored suite theme.

    A deck theme needs the optional blocks of the suite's shape: the
    ``typography`` block (with its ``heading_color`` and ``mark_color``)
    and the ``callouts`` block. ``document_layout`` names the identity
    whose slide treatment the theme is presented with.

    Raises:
        UserThemeError: Naming the theme and the part, when the stored
            theme leaves one out.
    """
    layout_id = user.id
    display_name = user.name
    typography, callouts = user.typography, user.callouts
    if typography is None or callouts is None:
        raise UserThemeError(
            f"user theme {layout_id} needs a typography and a callouts "
            "block; save it again from the theme editor"
        )
    for key in ("heading_color", "mark_color"):
        if key not in typography:
            raise UserThemeError(
                f"user theme {layout_id}: typography declares no {key!r}"
            )

    # ---- fonts ------------------------------------------------------
    fam_text = _font_stack(typography["fonts"], "text")
    fam_code = _font_stack(typography["fonts"], "code")

    # ---- typography -------------------------------------------------
    scales = typography["scales"]
    h1s, h1w = _pt(scales, "h1")
    h2s, h2w = _pt(scales, "h2")
    h3s, h3w = _pt(scales, "h3")
    h4s, h4w = _pt(scales, "h4")
    h5s, h5w = _pt(scales, "h5")
    h6s, h6w = _pt(scales, "h6")
    body_size, body_weight = _pt(scales, "text")
    caption_size, _ = _pt(scales, "caption")

    # ---- palette ----------------------------------------------------
    pal = user.palette
    bg = pal["surface"]
    fg = pal["text"]
    header_color = typography["heading_color"]
    border = pal["border"]
    caption_color = pal["muted"]
    code_bg = pal["surface_alt"]
    code_fg = fg
    accent_strong = pal["primary"]
    accent_link = pal["accent"]
    accent_yellow = typography["mark_color"]

    css_vars: dict[str, str] = {
        "fg": fg,
        "fg-muted": caption_color,
        "bg": bg,
        "bg-soft": code_bg,
        "bg-stripe": code_bg,
        "bg-quote": code_bg,
        "border": border,
        "border-soft": border,
        "link": accent_link,
        "link-hover": accent_strong,
        "mark-bg": accent_yellow,
        "kbd-bg": code_bg,
        "heading-color": header_color,
        "heading-rule": accent_link,
        "quote-rule": accent_link,
        "table-header-bg": code_bg,
        "table-header-text": fg,
        "code-bg": code_bg,
        "code-fg": code_fg,
        "font-family-text": fam_text,
        "font-family-headings": fam_text,
        "font-family-table": fam_text,
        "font-family-code": fam_code,
        "body-size": body_size,
        "body-weight": body_weight,
        "h1-size": h1s, "h1-weight": h1w,
        "h2-size": h2s, "h2-weight": h2w,
        "h3-size": h3s, "h3-weight": h3w,
        "h4-size": h4s, "h4-weight": h4w,
        "h5-size": h5s, "h5-weight": h5w,
        "h6-size": h6s, "h6-weight": h6w,
        "caption-size": caption_size,
    }
    css_vars.update(_callout_vars(callouts))

    qt_palette: dict[str, str] = {
        "Window": bg,
        "WindowText": fg,
        "Base": bg,
        "AlternateBase": code_bg,
        "Text": fg,
        "PlaceholderText": caption_color,
        "Button": code_bg,
        "ButtonText": fg,
        "Highlight": accent_link,
        "HighlightedText": _contrast_text(accent_link),
        "ToolTipBase": fg,
        "ToolTipText": bg,
        "Link": accent_link,
        "LinkVisited": accent_strong,
    }
    roles = {
        "page": bg,
        "ink": fg,
        "muted": caption_color,
        "primary": accent_strong,
        "secondary": accent_link,
        "accent": accent_yellow,
        "soft": code_bg,
        "rule": border,
    }
    return Theme(
        id=layout_id,
        display_name=display_name,
        qt_palette=qt_palette,
        css_vars=css_vars,
        roles=roles,
        treatment=user.document_layout,
    )


# ----------------------------------------------- user (custom) themes

_SAFE_STEM_RE = re.compile(r"[^A-Za-z0-9_-]+")


def user_themes_dir() -> Path:
    """Return the writable directory holding user-generated themes.

    Lives under ``QStandardPaths.AppConfigLocation`` so custom themes
    persist across sessions and are writable even from the frozen build
    (the identities themselves belong to their owner and are read-only).
    """
    from PySide6.QtCore import QStandardPaths  # noqa: PLC0415

    root = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppConfigLocation
    )
    return Path(root) / "epy_slides" / "themes"


def _safe_stem(name: str) -> str:
    """Slugify a theme name into a safe ``.epyson`` file stem."""
    slug = _SAFE_STEM_RE.sub("-", name.strip().lower()).strip("-")
    return slug or "custom-theme"


class UserThemeError(ValueError):
    """A user theme file cannot be used; the message names file and fix."""


def load_user_theme(path: Path) -> Theme:
    """Build a :class:`Theme` from a user ``.epyson`` file on disk.

    The file is read through the export door in the suite's theme shape.

    Raises:
        UserThemeError: Naming the file and the key, when it is in no
            shape the door reads or lacks a part a deck theme needs.
    """
    try:
        user = read_theme_file(path)
    except ThemeError as err:
        raise UserThemeError(str(err)) from err
    return _theme_from_user(user)


def user_theme_ids() -> set[str]:
    """Return the ids of themes that live in the user directory."""
    return {path.stem for path in list_user_theme_files(user_themes_dir())}


def save_user_theme(payload: dict[str, Any]) -> str:
    """Persist an ``.epyson`` ``payload`` as a user theme; return its id.

    The file stem and the ``id`` are both set from the slugified name so
    the saved id is stable and matches the filename.
    """
    layout_id = _safe_stem(payload.get("id") or payload["display_name"])
    payload = {**payload, "id": layout_id}
    directory = user_themes_dir()
    directory.mkdir(parents=True, exist_ok=True)
    write_user_theme_json(directory / f"{layout_id}.epyson", payload)
    return layout_id


def delete_user_theme(theme_id: str) -> None:
    """Delete a user theme by id (no-op if it does not exist)."""
    (user_themes_dir() / f"{theme_id}.epyson").unlink(missing_ok=True)


def build_epyson(values: dict[str, Any]) -> dict[str, Any]:
    """Assemble a theme payload in the suite's shape.

    ``values`` keys: ``display_name``; ``colors`` (the eight palette
    colours); ``document_layout`` (the identity whose slide treatment the
    theme is presented with); ``typography`` (``fonts``, ``scales``,
    ``heading_color``, ``mark_color``); and ``callouts``
    (``kind -> {"bg": hex, "border": hex}``). ``id`` (optional) names the
    stored theme.
    """
    payload = {
        "display_name": values["display_name"],
        "palette": values["colors"],
        "document_layout": values["document_layout"],
        "typography": values["typography"],
        "callouts": values["callouts"],
    }
    if "id" in values:
        payload["id"] = values["id"]
    return payload


# ------------------------------------------------------- catalogue


def load_all_themes() -> dict[str, Theme]:
    """Return every theme, keyed by id (the identities + user themes)."""
    discovered: dict[str, Theme] = {}
    for layout_id in docs_bridge.list_layouts():
        theme = theme_from_identity(docs_bridge.load_identity(layout_id))
        discovered[theme.id] = theme

    # User-generated themes (override bundled ids of the same name).
    directory = user_themes_dir()
    for path in list_user_theme_files(directory):
        theme = load_user_theme(path)
        discovered[theme.id] = theme
    return discovered


# ----------------------------------------------------- application

def apply_palette(app: Any, theme: Theme) -> None:
    """Apply ``theme.qt_palette`` to the running Qt application."""
    # Qt-backed door export: imported here so ``_core`` loads without PySide6.
    from epy_export.epy_suite_connect import apply_qt_palette  # noqa: PLC0415

    apply_qt_palette(app, theme.qt_palette)


def qss_for(theme: Theme) -> str:
    """Build a Qt stylesheet that covers widgets beyond ``QPalette``.

    Derives subtle tonal variants from the theme palette so each zone
    (toolbar, statusbar, menus, tabs, scrollbars) has a visibly distinct
    but harmonious tone.

    Raises:
        ThemeDeclarationError: Naming the theme and the palette role or
            variable, when the theme leaves one out.
    """
    return themed_qss(theme.id, theme.qt_palette, theme.css_vars)
