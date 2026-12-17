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

import json
import re
from pathlib import Path
from typing import Any

from epy_export.epy_suite_connect import (
    list_user_theme_files,
    write_user_theme_json,
)

from epy_slides._core import _loader, _treatments
from epy_slides._core._themes_base import FontFace, Theme
from epy_slides.epy_suite_connect._adapters import docs_bridge

# Font roles whose files a deck needs embedded: the rest of an identity's
# roles (math, missing-glyph companion) are not drawn on a slide.
_EMBEDDED_ROLES = ("heading", "body", "table", "code")


# ---------------------------------------------------------------- utils


def _rgb_to_hex(arr: list[int] | tuple[int, int, int]) -> str:
    """Convert an ``[r, g, b]`` triplet (0-255 ints) to ``#RRGGBB``."""
    r, g, b = (int(arr[0]), int(arr[1]), int(arr[2]))
    return f"#{r:02X}{g:02X}{b:02X}"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert ``#RRGGBB`` to an ``(r, g, b)`` int triplet."""
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _coerce_hex(value: str | list[int] | tuple[int, int, int]) -> str:
    """Return ``#RRGGBB`` from a hex string or an ``[r, g, b]`` triplet."""
    if isinstance(value, str):
        return value if value.startswith("#") else f"#{value}"
    return _rgb_to_hex(value)


def _mix(c1: str, c2: str, t: float) -> str:
    """Linear blend: ``t=0`` is ``c1``, ``t=1`` is ``c2``.

    Args:
        c1: Source hex color.
        c2: Target hex color.
        t: Blend weight toward ``c2`` in [0, 1].

    Returns:
        Blended ``#RRGGBB`` hex string.
    """
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02X}{g:02X}{b:02X}"


def _lighten(c: str, t: float) -> str:
    """Mix ``c`` toward white by factor ``t`` in [0, 1]."""
    return _mix(c, "#FFFFFF", t)


def _darken(c: str, t: float) -> str:
    """Mix ``c`` toward black by factor ``t`` in [0, 1]."""
    return _mix(c, "#000000", t)


def _is_dark(c: str) -> bool:
    """Return True if ``c`` has WCAG relative luminance below 0.5."""
    r, g, b = (v / 255 for v in _hex_to_rgb(c))
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) < 0.5


def is_dark(color: str | list[int] | tuple[int, int, int] | None) -> bool:
    """Return True when ``color`` reads as a dark background.

    Public, defensive wrapper over :func:`_is_dark`. Accepts a ``#RRGGBB``
    string or an ``[r, g, b]`` triplet; an unparseable or missing value is
    treated as light (returns False) so callers can pass raw theme values
    without guarding.
    """
    if not color:
        return False
    try:
        return _is_dark(_coerce_hex(color))
    except (ValueError, IndexError, TypeError):
        return False


def _contrast_text(bg_hex: str) -> str:
    """Pick black or white text for ``bg_hex`` using WCAG luminance."""
    return "#000000" if not _is_dark(bg_hex) else "#FFFFFF"


# ---------------------------------------------------------------- load


def _font_stack(family: dict[str, Any]) -> str:
    """Build a CSS ``font-family`` value from a user-theme font family."""
    primary = family.get("primary", "Calibri")
    fallback = family.get("fallback", "Arial, sans-serif")
    return f'"{primary}", {fallback}'


def _pt(scales: dict[str, Any], role: str, default_size: float) -> tuple[
    str, str
]:
    """Return ``("Npt", "weight")`` from a typography ``scales`` entry."""
    entry = scales.get(role, {})
    size = entry.get("size", default_size)
    weight = str(entry.get("weight", "400"))
    return f"{float(size):g}pt", weight


def _callout_vars(callouts: dict[str, Any]) -> dict[str, str]:
    """Resolve a user theme's per-callout colours into background/border."""
    out: dict[str, str] = {}
    types = callouts.get("types", {})
    for kind in _CALLOUT_KINDS:
        if kind not in types:
            continue
        tdef = types[kind]
        out[f"callout-{kind}-bg"] = _coerce_hex(tdef["bg"])
        out[f"callout-{kind}-border"] = _coerce_hex(tdef["border"])
    return out


_CALLOUT_KINDS = ("note", "tip", "warning", "important", "caution")


def _identity_callouts(
    callouts: Any, page: str
) -> dict[str, str]:
    """Derive per-callout colours from an identity's callout block.

    The border is the owner's colour for the kind; the background is that
    colour thinned toward the page by the owner's ``fill_alpha``.
    """
    alpha = float(callouts["fill_alpha"])
    out: dict[str, str] = {}
    for kind in _CALLOUT_KINDS:
        colour = _rgb_to_hex(callouts["colors"][kind])
        out[f"callout-{kind}-border"] = colour
        out[f"callout-{kind}-bg"] = _mix(colour, page, 1.0 - alpha)
    return out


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


def theme_from_identity(identity: docs_bridge.LayoutIdentity) -> Theme:
    """Build a :class:`Theme` from one identity read from its owner."""
    layout = identity.layout
    pal = layout["palette"]
    c = {
        name: _rgb_to_hex(value)
        for name, value in pal.items()
        if name != "series"
    }
    page = c["page"]
    ink = c["ink"]
    scale = layout["type_scale"]
    heads = layout["headings"]
    fonts = identity.fonts
    weights = _treatments.weight_names()

    def stack(role: str) -> str:
        return f'"{fonts[role].family}"'

    css_vars: dict[str, str] = {
        "fg": ink,
        "fg-muted": c["ink_muted"],
        "bg": page,
        "bg-soft": c["code_fill"],
        "bg-stripe": c["table_stripe"],
        "bg-quote": c["code_fill"],
        "border": c["table_rule"],
        "border-soft": c["rule"],
        "link": c["link"],
        "link-hover": c["h2"],
        "mark-bg": c["accent"],
        "kbd-bg": c["code_fill"],
        "heading-color": c["h1"],
        "heading-rule": c["accent"],
        "quote-rule": c["link"],
        "table-header-bg": c["table_head_fill"],
        "table-header-text": c["table_head_ink"],
        "code-bg": c["code_fill"],
        "code-fg": c["code_ink"],
        "font-family-text": stack("body"),
        "font-family-headings": stack("heading"),
        "font-family-table": stack("table"),
        "font-family-code": stack("code"),
        "body-size": f"{float(scale['body']['size_pt']):g}pt",
        "body-weight": weights["regular"],
        "caption-size": f"{float(scale['caption']['size_pt']):g}pt",
    }
    for level in ("h1", "h2", "h3", "h4"):
        css_vars[f"{level}-size"] = (
            f"{float(scale[level]['size_pt']):g}pt"
        )
        css_vars[f"{level}-weight"] = weights[heads[level]["weight"]]
    css_vars.update(_identity_callouts(layout["callouts"], page))

    qt_palette: dict[str, str] = {
        "Window": page,
        "WindowText": ink,
        "Base": page,
        "AlternateBase": c["code_fill"],
        "Text": ink,
        "PlaceholderText": c["ink_muted"],
        "Button": c["code_fill"],
        "ButtonText": ink,
        "Highlight": c["link"],
        "HighlightedText": _contrast_text(c["link"]),
        "ToolTipBase": ink,
        "ToolTipText": page,
        "Link": c["link"],
        "LinkVisited": c["h2"],
    }
    roles = {
        "page": page,
        "ink": ink,
        "muted": c["ink_muted"],
        "primary": c["h1"],
        "secondary": c["h2"],
        "accent": c["accent"],
        "soft": c["code_fill"],
        "rule": c["rule"],
    }
    return Theme(
        id=identity.layout_id,
        display_name=identity.layout_id.replace("-", " ").title(),
        qt_palette=qt_palette,
        css_vars=css_vars,
        roles=roles,
        treatment=identity.layout_id,
        faces=_embedded_faces(identity),
    )


def _theme_from_raw(raw: dict[str, Any], default_id: str) -> Theme:
    """Build a :class:`Theme` from a user theme's ``.epyson`` mapping.

    An explicit ``display_name`` in the file is honoured (so editor-made
    themes keep their exact name); otherwise it is derived from the id.
    The ``treatment`` names which identity's slide treatment the theme is
    presented with.
    """
    layout_id = raw.get("layout_name") or default_id
    display_name = (
        raw.get("display_name")
        or layout_id.replace("-", " ").replace("_", " ").title()
    )

    # ---- fonts ------------------------------------------------------
    families = raw["font_families"]
    fam_text = _font_stack(families[raw["font_family_ref"]])
    fam_code = _font_stack(families["mono_code"])

    # ---- typography -------------------------------------------------
    scales = raw["typography"]["scales"]
    h1s, h1w = _pt(scales, "h1", 24)
    h2s, h2w = _pt(scales, "h2", 20)
    h3s, h3w = _pt(scales, "h3", 18)
    h4s, h4w = _pt(scales, "h4", 16)
    h5s, h5w = _pt(scales, "h5", 14)
    h6s, h6w = _pt(scales, "h6", 12)
    body_size, body_weight = _pt(scales, "text", 12)
    caption_size, _ = _pt(scales, "caption", 10)

    # ---- palette ----------------------------------------------------
    pal = raw["palette"]
    page = pal["page"]
    code_pal = pal["code"]
    colors = pal["colors"]

    bg = _rgb_to_hex(page["background"])
    fg = _rgb_to_hex(page["text"])
    header_color = _rgb_to_hex(page["header_color"])
    border = _rgb_to_hex(pal["border_color"])
    caption_color = _rgb_to_hex(pal["caption_color"])
    code_bg = _rgb_to_hex(code_pal["background"])
    code_fg = _rgb_to_hex(code_pal["text"])
    accent_strong = _rgb_to_hex(colors["primary"])
    accent_link = _rgb_to_hex(colors["secondary"])
    accent_yellow = _rgb_to_hex(colors["quaternary"])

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
    css_vars.update(_callout_vars(raw["callouts"]))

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
        treatment=raw["treatment"],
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


def _read_user_theme(path: Path) -> dict[str, Any]:
    """Read a user theme file, naming the file when it cannot be read."""
    try:
        return _loader.read_user_theme_json(path)
    except (json.JSONDecodeError, OSError) as err:
        raise UserThemeError(
            f"user theme {path} cannot be read ({err}); repair the file "
            "or delete it from the themes folder"
        ) from err


def load_user_theme(path: Path) -> Theme:
    """Build a :class:`Theme` from a user ``.epyson`` file on disk.

    Raises:
        UserThemeError: Naming the file and the fix, when it is not valid
            JSON or lacks a declaration the theme needs (a theme saved
            before the identities existed has no ``treatment``; see
            :func:`migrate_user_theme`).
    """
    raw = _read_user_theme(path)
    try:
        return _theme_from_raw(raw, path.stem)
    except KeyError as err:
        raise UserThemeError(
            f"user theme {path} declares no {err.args[0]!r}; add it, or "
            "for a missing 'treatment' call "
            f"migrate_user_theme({str(path)!r}, treatment_id) with the id "
            "of the identity whose slide treatment it should use"
        ) from err


def migrate_user_theme(path: Path, treatment_id: str) -> None:
    """Declare the slide treatment of an older user theme file.

    User themes saved before the identities existed carry no
    ``treatment``. This writes ``treatment_id`` into the file so it loads.

    Args:
        path: The user theme ``.epyson`` file, rewritten in place.
        treatment_id: One of the identities ePy Docs publishes.

    Raises:
        UserThemeError: When the file cannot be read, or ``treatment_id``
            is not an identity (the message lists the identities).
    """
    offered = docs_bridge.list_layouts()
    if treatment_id not in offered:
        raise UserThemeError(
            f"{treatment_id!r} is not an identity; choose one of: "
            + ", ".join(offered)
        )
    raw = _read_user_theme(path)
    raw["treatment"] = treatment_id
    write_user_theme_json(path, raw)


def user_theme_ids() -> set[str]:
    """Return the ids of themes that live in the user directory."""
    ids: set[str] = set()
    for path in list_user_theme_files(user_themes_dir()):
        raw = _read_user_theme(path)
        ids.add(raw.get("layout_name") or path.stem)
    return ids


def save_user_theme(payload: dict[str, Any]) -> str:
    """Persist an ``.epyson`` ``payload`` as a user theme; return its id.

    The file stem and the ``layout_name`` are both set from the slugified
    name so the saved id is stable and matches the filename.
    """
    layout_id = payload.get("layout_name") or _safe_stem(
        payload.get("display_name", "custom-theme")
    )
    layout_id = _safe_stem(layout_id)
    payload = {**payload, "layout_name": layout_id}
    directory = user_themes_dir()
    directory.mkdir(parents=True, exist_ok=True)
    write_user_theme_json(
        directory / f"{layout_id}.epyson", payload
    )
    return layout_id


def delete_user_theme(theme_id: str) -> None:
    """Delete a user theme by id (no-op if it does not exist)."""
    (user_themes_dir() / f"{theme_id}.epyson").unlink(missing_ok=True)


def build_epyson(values: dict[str, Any]) -> dict[str, Any]:
    """Assemble an ``.epyson`` payload from theme-editor form values.

    ``values`` keys: ``display_name``; the hex colors ``page_bg``,
    ``text``, ``heading``, ``primary``, ``secondary``, ``border``,
    ``code_bg``, ``mark``; the font family names ``text_font`` and
    ``code_font``; ``scales`` (``role -> {"size": float, "weight": str}``
    for h1..h6, text, caption); and ``callouts``
    (``kind -> {"bg": hex, "border": hex}``); ``treatment`` is the id of
    the slide treatment the theme is presented with. ``muted`` (optional) is
    the caption colour; a theme that names none captions in its text colour.
    """
    def rgb(hex_color: str) -> list[int]:
        return list(_hex_to_rgb(hex_color))

    return {
        "display_name": values["display_name"],
        "treatment": values["treatment"],
        "font_family_ref": "default",
        "font_families": {
            "default": {"primary": values["text_font"],
                        "fallback": "Arial, sans-serif"},
            "mono_code": {"primary": values["code_font"],
                          "fallback": "monospace"},
        },
        "typography": {"scales": {
            role: {"size": spec["size"], "weight": spec["weight"]}
            for role, spec in values["scales"].items()
        }},
        "palette": {
            "page": {"background": rgb(values["page_bg"]),
                     "text": rgb(values["text"]),
                     "header_color": rgb(values["heading"])},
            "code": {"background": rgb(values["code_bg"]),
                     "text": rgb(values["text"])},
            "border_color": rgb(values["border"]),
            "caption_color": rgb(values.get("muted", values["text"])),
            "colors": {"primary": rgb(values["primary"]),
                       "secondary": rgb(values["secondary"]),
                       "quaternary": rgb(values["mark"])},
        },
        "callouts": {"types": {
            kind: {"bg": spec["bg"], "border": spec["border"]}
            for kind, spec in values["callouts"].items()
        }},
    }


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
    from PySide6.QtGui import QColor, QFont, QPalette  # noqa: PLC0415

    app.setStyle("Fusion")
    # Fluent-style typography: a clean system sans for the chrome. The
    # editor keeps its own monospace font (set explicitly per widget).
    chrome_font = QFont("Segoe UI Variable Text")
    if "segoe ui variable" not in chrome_font.family().lower():
        chrome_font = QFont("Segoe UI")
    chrome_font.setPointSize(10)
    app.setFont(chrome_font)
    palette = QPalette()
    for role_name, hex_color in theme.qt_palette.items():
        role = getattr(QPalette.ColorRole, role_name, None)
        if role is None:
            continue
        palette.setColor(role, QColor(hex_color))
    app.setPalette(palette)


def _tonal_variants(
    bg: str, accent: str, is_dark_theme: bool
) -> dict[str, str]:
    """Derive subtle tonal variants from ``bg`` and ``accent``.

    Args:
        bg: Window background hex color.
        accent: Primary accent (link/highlight) hex color.
        is_dark_theme: True when the palette background is dark.

    Returns:
        Dict with keys: bg_toolbar, bg_statusbar, bg_panel,
        bg_menu, accent_soft, accent_strong, scrollbar_handle.
    """
    if is_dark_theme:
        bg_toolbar = _lighten(bg, 0.08)
        bg_statusbar = _darken(bg, 0.06)
        bg_panel = _lighten(bg, 0.05)
        bg_menu = _lighten(bg, 0.06)
    else:
        bg_toolbar = _darken(bg, 0.06)
        bg_statusbar = _darken(bg, 0.04)
        bg_panel = _darken(bg, 0.03)
        bg_menu = _darken(bg, 0.02)

    accent_soft = _mix(accent, bg, 0.82)
    accent_strong = _mix(accent, bg, 0.55)
    # Scrollbar handle: mid-tone between fg and bg
    scrollbar_handle = _mix(accent, bg, 0.70)
    return {
        "bg_toolbar": bg_toolbar,
        "bg_statusbar": bg_statusbar,
        "bg_panel": bg_panel,
        "bg_menu": bg_menu,
        "accent_soft": accent_soft,
        "accent_strong": accent_strong,
        "scrollbar_handle": scrollbar_handle,
    }


def qss_for(theme: Theme) -> str:
    """Build a Qt stylesheet that covers widgets beyond ``QPalette``.

    Derives subtle tonal variants from the theme palette so each zone
    (toolbar, statusbar, menus, tabs, scrollbars) has a visibly distinct
    but harmonious tone.
    """
    p = theme.qt_palette
    window = p.get("Window", "#ffffff")
    text = p.get("WindowText", "#000000")
    base = p.get("Base", window)
    highlight = p.get("Highlight", "#0969da")
    highlight_text = p.get("HighlightedText", "#ffffff")
    border = theme.css_vars.get("border", "#cccccc")

    # Fluent-style tones: flat surfaces, subtle neutral hover fills, with
    # the accent reserved for the active tab, focus and default button.
    subtle = _mix(text, window, 0.94)
    subtle_strong = _mix(text, window, 0.88)
    accent_tint = _mix(highlight, window, 0.86)
    accent_tint_text = _contrast_text(accent_tint)
    accent_hover = _darken(highlight, 0.12)
    hairline = _mix(border, window, 0.55)
    muted_text = _mix(text, window, 0.40)

    return f"""
    QMainWindow, QDialog {{ background: {window}; color: {text}; }}

    QToolBar {{
        background: {window}; color: {text};
        border: 0; border-bottom: 1px solid {hairline};
        spacing: 2px; padding: 6px 8px;
    }}
    QToolBar::separator {{
        background: {hairline}; width: 1px; margin: 7px 6px;
    }}
    QToolButton {{
        background: transparent; color: {text};
        padding: 6px 12px; border-radius: 6px; border: none;
    }}
    QToolButton:hover {{ background: {subtle}; }}
    QToolButton:pressed {{ background: {subtle_strong}; }}
    QToolButton:checked {{
        background: {accent_tint}; color: {accent_tint_text};
    }}
    QToolButton::menu-indicator {{ image: none; width: 0; }}

    QMenuBar {{ background: {window}; color: {text}; border: 0; }}
    QMenuBar::item {{
        padding: 6px 10px; border-radius: 6px; background: transparent;
    }}
    QMenuBar::item:selected {{ background: {subtle}; }}

    QMenu {{
        background: {window}; color: {text};
        border: 1px solid {hairline}; border-radius: 8px; padding: 6px;
    }}
    QMenu::item {{ padding: 6px 28px 6px 14px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {subtle}; }}
    QMenu::separator {{
        height: 1px; background: {hairline}; margin: 6px 10px;
    }}

    QTabWidget::pane {{
        background: {base}; border: 1px solid {hairline};
        border-radius: 8px;
    }}
    QTabBar {{ qproperty-drawBase: 0; }}
    QTabBar::tab {{
        background: transparent; color: {muted_text};
        padding: 8px 16px; border: 0; margin-right: 2px;
        border-top-left-radius: 8px; border-top-right-radius: 8px;
    }}
    QTabBar::tab:hover:!selected {{ background: {subtle}; color: {text}; }}
    QTabBar::tab:selected {{
        background: {base}; color: {text};
        border-bottom: 2px solid {highlight};
    }}

    QPlainTextEdit, QTextEdit, QLineEdit, QListWidget,
    QComboBox, QSpinBox, QDoubleSpinBox {{
        background: {base}; color: {text};
        border: 1px solid {hairline}; border-radius: 8px; padding: 6px 8px;
        selection-background-color: {accent_tint}; selection-color: {text};
    }}
    QPlainTextEdit:focus, QTextEdit:focus, QLineEdit:focus,
    QListWidget:focus, QComboBox:focus, QSpinBox:focus,
    QDoubleSpinBox:focus {{ border: 1px solid {highlight}; }}
    QComboBox::drop-down {{ border: 0; width: 22px; }}

    QGroupBox {{
        border: 1px solid {hairline}; border-radius: 8px;
        margin-top: 10px; padding: 10px 8px 8px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin; left: 10px; padding: 0 4px;
        color: {muted_text};
    }}
    QCheckBox, QRadioButton, QLabel {{
        color: {text}; background: transparent;
    }}

    QStatusBar {{
        background: {window}; color: {muted_text};
        border-top: 1px solid {hairline};
    }}
    QStatusBar::item {{ border: 0; }}

    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:hover {{ background: {subtle}; }}

    QScrollBar:vertical {{
        background: transparent; border: 0; width: 12px; margin: 0;
    }}
    QScrollBar:horizontal {{
        background: transparent; border: 0; height: 12px; margin: 0;
    }}
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
        background: {subtle_strong}; border-radius: 5px; margin: 3px;
        min-height: 32px; min-width: 32px;
    }}
    QScrollBar::handle:hover {{ background: {muted_text}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        background: transparent; border: 0; width: 0; height: 0;
    }}
    QScrollBar::add-page, QScrollBar::sub-page {{
        background: transparent;
    }}

    QPushButton {{
        background: {subtle}; color: {text};
        border: 1px solid {hairline}; border-radius: 6px;
        padding: 6px 16px;
    }}
    QPushButton:hover {{ background: {subtle_strong}; }}
    QPushButton:pressed {{ background: {subtle_strong}; }}
    QPushButton:default {{
        background: {highlight}; color: {highlight_text};
        border-color: {highlight};
    }}
    QPushButton:default:hover {{
        background: {accent_hover}; border-color: {accent_hover};
    }}

    QToolTip {{
        background: {window}; color: {text};
        border: 1px solid {hairline}; border-radius: 6px; padding: 4px 8px;
    }}
    """
