"""Slide treatments: how an identity presents a slide beyond its colours.

An identity (palette, fonts, logos) is owned elsewhere and read as a
:class:`~epy_slides._core._themes_base.Theme`. What this module adds is
the part that belongs to slides: the title-slide composition, heading
placement and scale, background shapes, bullet and divider glyphs, frames,
tables and the transition. All of it is data in
``_config/_treatments/slide_treatments.epyson``, keyed by identity id:
CSS rule templates, shape sets and per-identity parameters. This module
only substitutes the identity's colours, fonts and parameters into the
templates, so a new look is a data change, never a code change.
"""

from __future__ import annotations

import base64
import re
from functools import lru_cache
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import quote

from epy_slides._core import _loader
from epy_slides._core._themes_base import FontFace, Theme

__all__ = [
    "UnknownTreatmentError",
    "background_shapes",
    "face_styles",
    "font_face_css",
    "prune_font_faces",
    "metric",
    "svg_background",
    "transition_xml",
    "treatment",
    "treatment_css",
    "treatment_ids",
    "weight_names",
]


class UnknownTreatmentError(ValueError):
    """A slide treatment that the catalogue does not offer was requested."""


@lru_cache(maxsize=1)
def _data() -> dict[str, Any]:
    """Read the treatments file once."""
    return _loader.read_slide_treatments()


def metric(name: str) -> Any:
    """Return one named metric of the treatments file."""
    return _data()["metrics"][name]


def weight_names() -> dict[str, str]:
    """Return the CSS weight of each weight name an identity uses."""
    return dict(metric("weights"))


def face_styles() -> dict[str, tuple[int, str]]:
    """Return ``style name -> (CSS weight, CSS font-style)``."""
    return {
        name: (int(weight), style)
        for name, (weight, style) in metric("face_styles").items()
    }


def treatment_ids() -> tuple[str, ...]:
    """Return the ids that have a treatment, in the file's order."""
    return tuple(_data()["treatments"])


def treatment(treatment_id: str) -> dict[str, Any]:
    """Return the treatment ``treatment_id``.

    Raises:
        UnknownTreatmentError: Naming every treatment on offer.
    """
    found = _data()["treatments"].get(treatment_id)
    if found is None:
        raise UnknownTreatmentError(
            f"no slide treatment named {treatment_id!r}; the treatments "
            "offered are: " + ", ".join(treatment_ids())
        )
    return found


def _expand(selector: str) -> list[str]:
    """Expand a rule's selector key (kept with whatever follows it)."""
    table = _data()["selectors"]
    key = re.split(r"[ :]", selector, maxsplit=1)[0]
    if key in table:
        rest = selector[len(key):]
        return [base + rest for base in table[key]]
    return [selector]


def _rules_css(rules: list[list[str]], tokens: dict[str, str]) -> str:
    """Render ``[selector, declarations]`` rules with tokens substituted."""
    out: list[str] = []
    for selector, decls in rules:
        body = Template(decls).substitute(tokens)
        out.append(f"{', '.join(_expand(selector))} {{ {body} }}")
    return "\n".join(out)


def _hex(theme: Theme, role: str) -> str:
    """Return the colour of ``role`` for ``theme``."""
    return theme.roles[role]


def _shape_xy(rect: list[float], view: list[float]) -> tuple[float, ...]:
    """Convert a rectangle in percent of the slide to SVG units."""
    sx, sy = view[0] / 100.0, view[1] / 100.0
    x, y, w, h = rect
    return x * sx, y * sy, w * sx, h * sy


def _fmt(value: float) -> str:
    """Format an SVG number compactly."""
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _shape_svg(shape: dict[str, Any], theme: Theme, view: list[float]) -> str:
    """Draw one shape descriptor as SVG markup."""
    x, y, w, h = _shape_xy(shape["rect"], view)
    geom = shape["geom"]
    alpha = float(shape.get("alpha", 1.0))
    fill = _hex(theme, shape["fill"]) if shape.get("fill") else "none"
    stroke = (
        _hex(theme, shape["stroke"]) if shape.get("stroke") else "none"
    )
    stroke_w = float(shape.get("stroke_w", 0.0)) * view[0] / 100.0
    paint = (
        f'fill="{fill}" stroke="{stroke}" stroke-width="{_fmt(stroke_w)}" '
        f'opacity="{alpha:g}"'
    )
    rotate = float(shape.get("rotate", 0.0))
    turn = (
        f' transform="rotate({rotate:g} {_fmt(x + w / 2)} {_fmt(y + h / 2)})"'
        if rotate
        else ""
    )
    box = f'x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(w)}" height="{_fmt(h)}"'
    if geom == "rect":
        return f"<rect {box} {paint}{turn}/>"
    if geom == "ellipse":
        return (
            f'<ellipse cx="{_fmt(x + w / 2)}" cy="{_fmt(y + h / 2)}" '
            f'rx="{_fmt(w / 2)}" ry="{_fmt(h / 2)}" {paint}{turn}/>'
        )
    step = float(shape["step"])
    if geom == "hlines":
        gap = step * view[1] / 100.0
        count = int(h // gap) + 1
        lines = [
            f'<line x1="{_fmt(x)}" x2="{_fmt(x + w)}" '
            f'y1="{_fmt(y + i * gap)}" y2="{_fmt(y + i * gap)}"/>'
            for i in range(count)
        ]
    elif geom == "vlines":
        gap = step * view[0] / 100.0
        count = int(w // gap) + 1
        lines = [
            f'<line y1="{_fmt(y)}" y2="{_fmt(y + h)}" '
            f'x1="{_fmt(x + i * gap)}" x2="{_fmt(x + i * gap)}"/>'
            for i in range(count)
        ]
    else:  # dots
        gap = step * view[0] / 100.0
        radius = gap * 0.16
        cols, rows = int(w // gap) + 1, int(h // gap) + 1
        lines = [
            f'<circle cx="{_fmt(x + c * gap)}" cy="{_fmt(y + r * gap)}" '
            f'r="{_fmt(radius)}"/>'
            for r in range(rows)
            for c in range(cols)
        ]
    return f"<g {paint}>" + "".join(lines) + "</g>"


def background_shapes(
    treatment_id: str, which: str, target: str
) -> list[dict[str, Any]]:
    """Return the background shape set of a treatment for one target.

    Args:
        treatment_id: The treatment.
        which: ``"slide"`` or ``"title"``.
        target: ``"reveal"`` or ``"pptx"``; shapes that name their
            ``targets`` are kept only when ``target`` is among them.
    """
    name = treatment(treatment_id)["background"][which]
    return [
        s
        for s in _data()["shapes"][name]
        if target in s.get("targets", ("reveal", "pptx"))
    ]


def svg_background(theme: Theme, which: str) -> str:
    """Return a ``url(data:...)`` SVG of the background shapes, or ``""``."""
    shapes = background_shapes(theme.treatment, which, "reveal")
    if not shapes:
        return ""
    view = metric("svg_view")
    body = "".join(_shape_svg(s, theme, view) for s in shapes)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {_fmt(view[0])} {_fmt(view[1])}" '
        f'preserveAspectRatio="none">{body}</svg>'
    )
    return f'url("data:image/svg+xml,{quote(svg, safe="")}")'


def transition_xml(treatment_id: str, name: str | None = None) -> str:
    """Return the PowerPoint ``<p:transition>`` of a transition name.

    Args:
        treatment_id: The treatment whose own transition is used.
        name: A transition the deck declares; overrides the treatment's.

    Raises:
        UnknownTreatmentError: When the name has no PowerPoint form.
    """
    chosen = name or treatment(treatment_id)["transition"]
    table = metric("pptx_transitions")
    if chosen not in table:
        raise UnknownTreatmentError(
            f"no PowerPoint transition for {chosen!r}; those offered are: "
            + ", ".join(table)
        )
    return str(table[chosen])


@lru_cache(maxsize=32)
def _font_data_uri(path: Path) -> str:
    """Return a font file as a ``data:`` URI (cached by path)."""
    _, mime = metric("font_formats")[path.suffix.lower()]
    raw = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{raw}"


def font_face_css(faces: tuple[FontFace, ...]) -> str:
    """Return ``@font-face`` rules embedding a theme's font files.

    A file that serves several styles (a handwriting font with no bold or
    italic of its own) is declared once, over the weight range its styles
    ask for, so the data is not embedded twice.
    """
    by_path: dict[Path, list[FontFace]] = {}
    for face in faces:
        by_path.setdefault(face.path, []).append(face)
    rules: list[str] = []
    for path, group in by_path.items():
        uses = " ".join(
            f"{role}/{_style_name(f)}" for f in group for role in f.roles
        )
        weights = [f.weight for f in group]
        style = (
            "normal" if any(f.style == "normal" for f in group) else "italic"
        )
        low, high = min(weights), max(weights)
        span = f"{low}" if low == high else f"{low} {high}"
        kind, _ = metric("font_formats")[path.suffix.lower()]
        rules.append(
            f"{_FACE_OPEN}{uses}{_FACE_CLOSE}"
            "@font-face { "
            f'font-family: "{group[0].family}"; font-weight: {span}; '
            f"font-style: {style}; "
            f'src: url("{_font_data_uri(path)}") format("{kind}"); }}'
        )
    return "\n".join(rules)


_FACE_OPEN = "/*epy-face "
_FACE_CLOSE = "*/"
_RULE_END = '"); }'


def _style_name(face: FontFace) -> str:
    """Return the catalogue style name (``regular``... ``bold_italic``)."""
    for name, (weight, style) in face_styles().items():
        if (face.weight, face.style) == (weight, style):
            return name
    raise UnknownTreatmentError(
        f"no face style for weight {face.weight} {face.style!r}"
    )


def prune_font_faces(css: str, markup: str) -> str:
    """Drop the ``@font-face`` rules whose text the deck never sets.

    :func:`font_face_css` tags every rule with the ``role/style`` pairs that
    use its file. A rule stays when one of its pairs is needed: its role has
    text on the slides (code only with code on them, a table face only with a
    table, italics only with emphasis) per the ``face_use`` table of the
    treatments file. The rest of the stylesheet is returned untouched.

    Args:
        css: The theme stylesheet, with its tagged ``@font-face`` rules.
        markup: The deck's slide markup, searched for the ``face_markers``.
    """
    head, *parts = css.split(_FACE_OPEN)
    found: list[tuple[str, str, str]] = []
    for part in parts:
        uses, _, rest = part.partition(_FACE_CLOSE)
        end = rest.index(_RULE_END) + len(_RULE_END)
        found.append((uses, rest[:end], rest[end:]))
    outside = head + "".join(tail for _, _, tail in found)
    haystack = markup + outside
    present = {
        name
        for name, needles in metric("face_markers").items()
        if any(needle in haystack for needle in needles)
    }
    table = metric("face_use")

    def needed(uses: str) -> bool:
        return any(
            set(table[role][style]) <= present
            for role, style in (use.split("/") for use in uses.split())
        )

    return head + "".join(
        (f"{_FACE_OPEN}{uses}{_FACE_CLOSE}{rule}" if needed(uses) else "")
        + tail
        for uses, rule, tail in found
    )


def _tokens(theme: Theme) -> dict[str, str]:
    """Collect every ``$token`` a treatment template may use."""
    spec = treatment(theme.treatment)
    tokens = dict(theme.roles)
    tokens["font_head"] = theme.css_vars["font-family-headings"]
    tokens["font_text"] = theme.css_vars["font-family-text"]
    tokens["font_table"] = theme.css_vars["font-family-table"]
    tokens["base_px"] = metric("base_px")
    for family, value in spec.items():
        if family in ("background", "transition"):
            continue
        for key, val in value.items():
            if key != "variant":
                tokens[f"{family}_{key}"] = str(val)
    tokens["bg_slide"] = svg_background(theme, "slide")
    tokens["bg_title"] = svg_background(theme, "title")
    return tokens


def treatment_css(theme: Theme) -> str:
    """Return the CSS that presents a deck with ``theme``'s treatment.

    Raises:
        UnknownTreatmentError: When the theme names no known treatment.
        KeyError: When the treatment lacks a parameter its chosen
            variant's template needs (a data defect, never defaulted).
    """
    spec = treatment(theme.treatment)
    tokens = _tokens(theme)
    data = _data()
    parts = data["parts"]
    chunks = [Template(data["root_vars"]).substitute(tokens)]
    for family, variants in parts.items():
        variant = spec[family]["variant"]
        entry = variants[variant]
        if family == "frames":
            chunks.append(
                Template(f":root {{ {entry['vars']} }}").substitute(tokens)
            )
            if entry["adopt"]:
                chunks.append(_rules_css(data["frame_adopt"], tokens))
        else:
            chunks.append(_rules_css(entry, tokens))
    bg = data["background_rules"]
    if tokens["bg_slide"]:
        chunks.append(_rules_css(bg["slide"], tokens))
    if tokens["bg_title"]:
        chunks.append(_rules_css(bg["title"], tokens))
    elif tokens["bg_slide"]:
        chunks.append(_rules_css(bg["title_none"], tokens))
    if tokens["bg_slide"] or tokens["bg_title"]:
        chunks.append(_rules_css(bg["any"], tokens))
    chunks.append(_rules_css(data["fullbleed_rules"], tokens))
    chunks.append(f":root {{ --epy-transition: {spec['transition']}; }}")
    return "\n".join(c for c in chunks if c) + "\n"
