"""Theme dataclass shared between the theme catalogue and its loader."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class FontFace:
    """One font file of a theme, declared as a CSS ``@font-face``.

    Attributes:
        family: CSS family name the face is declared under.
        weight: CSS ``font-weight`` (400 regular, 700 bold).
        style: CSS ``font-style`` (``normal`` or ``italic``).
        path: Font file on disk.
        roles: The slide roles (``heading``, ``body``, ``table``, ``code``)
            that set text in this face; a deck embeds the face only when
            one of them is on its slides.
    """

    family: str
    weight: int
    style: str
    path: Path
    roles: tuple[str, ...]


@dataclass(frozen=True)
class Theme:
    """A named visual theme covering both the Qt chrome and the HTML.

    Attributes:
        id: Stable identifier persisted in ``QSettings``.
        display_name: Label shown in the Theme menu.
        qt_palette: ``QPalette.ColorRole`` name → hex color.
        css_vars: ``--name`` (without dashes) → CSS value.
        roles: Colour role name (``page``, ``ink``, ``primary``,
            ``secondary``, ``accent``, ``soft``, ``rule``, ``muted``) →
            hex colour, the vocabulary slide shapes are painted from.
        treatment: Id of the slide treatment (title slide, headings,
            background, glyphs, frames) this theme is presented with.
        faces: Font files the theme's families need embedded.
    """

    id: str
    display_name: str
    qt_palette: dict[str, str]
    css_vars: dict[str, str]
    roles: dict[str, str] = field(default_factory=dict)
    treatment: str = ""
    faces: tuple[FontFace, ...] = ()

    def to_css(self) -> str:
        """Serialise ``css_vars`` as a ``:root { … }`` block."""
        if not self.css_vars:
            return ""
        lines = [":root {"]
        for name, value in self.css_vars.items():
            lines.append(f"    --{name}: {value};")
        lines.append("}")
        return "\n".join(lines)
