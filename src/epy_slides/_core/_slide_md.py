"""Slide-structured Markdown ↔ Pandoc transforms for epy_slides.

One source format feeds three exporters. Slides are separated by level-2
headings (``##``); a level-1 heading (``#``) is a section divider. Per-slide
layout is declared with an inert HTML comment directly under the heading::

    ## Market overview
    <!-- layout: two-column -->

The comment is invisible to Pandoc, so a deck still renders even if these
transforms are skipped. :func:`expand_for_revealjs` turns selected layouts
into reveal ``<section>`` classes; :func:`expand_for_pptx` strips
reveal-only constructs and rewrites callouts to blockquotes so the
PowerPoint writer produces clean slides.
"""

from __future__ import annotations

import re
from typing import cast

from epy_slides._core import _slide_types
from epy_slides._core._plotly import (
    expand_plotly,
    strip_plotly_for_export,
)

LAYOUTS: tuple[str, ...] = _slide_types.layout_ids()

# Layouts whose slide content reads best vertically centred in reveal.
_CENTERED = _slide_types.centered_types()

_CALLOUT_KINDS = ("note", "tip", "warning", "important", "caution")
_CALLOUT_LABELS = {
    "note": "Note",
    "tip": "Tip",
    "warning": "Warning",
    "important": "Important",
    "caution": "Caution",
}

_LAYOUT_RE = re.compile(
    r"^[ \t]*<!--[ \t]*layout:[ \t]*(?P<name>[a-z][a-z-]*)[ \t]*-->[ \t]*$"
)
_ATX_RE = re.compile(r"^(?P<hashes>#{1,6})[ \t]+(?P<rest>.*?)[ \t]*$")
_FENCE_RE = re.compile(r"^[ \t]*(```|~~~)")
_PAUSE_RE = re.compile(r"^[ \t]*\.[ \t]+\.[ \t]+\.[ \t]*$")
_BG_ATTR_RE = re.compile(r"[ \t]*\{[^}]*background[^}]*\}")
_BG_IMAGE_RE = re.compile(r'background-image\s*=\s*"(?P<src>[^"]+)"')
_CALLOUT_OPEN_RE = re.compile(
    r"^:::+[ \t]*\{\.callout-(?P<kind>" + "|".join(_CALLOUT_KINDS) + r")"
    r"(?:[ \t]+(?P<attrs>[^}]*))?\}[ \t]*$"
)
_DIV_OPEN_RE = re.compile(r"^:::+[ \t]*\{")
_DIV_CLOSE_RE = re.compile(r"^:::+[ \t]*$")
_TITLE_ATTR_RE = re.compile(r'title="([^"]*)"')
_TRAILING_ATTR_RE = re.compile(r"\{(?P<inner>[^}]*)\}[ \t]*$")


def _heading_with_layout(hashes: str, rest: str, layout: str) -> str:
    """Return an ATX heading line carrying the layout's reveal classes."""
    classes = [f"slide-{layout}"]
    if layout in _CENTERED:
        classes.append("center")
    added = " ".join("." + c for c in classes)
    m = _TRAILING_ATTR_RE.search(rest)
    if m:
        inner = m.group("inner").strip()
        merged = "{" + (inner + " " if inner else "") + added + "}"
        return f"{hashes} {rest[: m.start()].rstrip()} {merged}".rstrip()
    return f"{hashes} {rest} {{{added}}}"


_MERMAID_FENCE_RE = re.compile(
    r"^[ \t]*`{3,}[ \t]*\{?\.?mermaid[^\n}]*\}?[ \t]*\n(?P<body>.*?)\n"
    r"[ \t]*`{3,}[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
_NOMNOML_FENCE_RE = re.compile(
    r"^[ \t]*`{3,}[ \t]*\{?\.?nomnoml[^\n}]*\}?[ \t]*\n(?P<body>.*?)\n"
    r"[ \t]*`{3,}[ \t]*$",
    re.MULTILINE | re.DOTALL,
)


def _diagram_pre(body: str, cls: str) -> str:
    """Wrap a diagram definition in a raw-HTML ``<pre>`` of class *cls*.

    The text is HTML-escaped so characters like ``<`` (UML, DOT edges)
    survive; the browser decodes ``textContent`` before the diagram engine
    reads it.
    """
    esc = (
        body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    return f'\n```{{=html}}\n<pre class="{cls}">\n{esc}\n</pre>\n```\n'


def expand_diagrams(source: str) -> str:
    """Convert ```mermaid / ```dot fences to raw-HTML diagram placeholders.

    The browser-side engines (Mermaid, nomnoml) render these ``<pre>``
    elements at load time.
    """
    source = _MERMAID_FENCE_RE.sub(
        lambda m: _diagram_pre(m.group("body"), "mermaid"), source
    )
    return _NOMNOML_FENCE_RE.sub(
        lambda m: _diagram_pre(m.group("body"), "nomnoml"), source
    )


def diagram_engines(source: str) -> set[str]:
    """Return the diagram engines used in *source* (mermaid / nomnoml)."""
    engines: set[str] = set()
    if _MERMAID_FENCE_RE.search(source):
        engines.add("mermaid")
    if _NOMNOML_FENCE_RE.search(source):
        engines.add("nomnoml")
    return engines


def _heading_match(line: str) -> re.Match[str]:
    """Return the ATX match of a line that was recorded as a heading.

    Callers only index lines they have already matched with ``_ATX_RE``.
    """
    return cast("re.Match[str]", _ATX_RE.match(line))


def expand_for_revealjs(source: str) -> str:
    """Rewrite layout directives into reveal section classes.

    A ``<!-- layout: X -->`` comment that follows an ATX heading attaches
    ``.slide-X`` (and ``.center`` for centred layouts) to that heading so
    Pandoc emits the class on the reveal ``<section>``. Orphan directives
    are dropped. Everything else passes through untouched.
    """
    source = expand_diagrams(source)
    source = expand_plotly(source)
    out: list[str] = []
    in_fence = False
    last_heading_idx = -1
    for line in source.splitlines():
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue
        m_layout = _LAYOUT_RE.match(line)
        if m_layout:
            _slide_types.get(m_layout.group("name"))
            if last_heading_idx >= 0:
                hm = _heading_match(out[last_heading_idx])
                out[last_heading_idx] = _heading_with_layout(
                    hm.group("hashes"), hm.group("rest"),
                    m_layout.group("name"),
                )
                last_heading_idx = -1
            continue  # drop the directive line
        if _ATX_RE.match(line):
            last_heading_idx = len(out)
        out.append(line)
    return "\n".join(out) + ("\n" if source.endswith("\n") else "")


_CAPTION_OPEN_RE = re.compile(
    r"^:::+[ \t]*\{\.r-caption\}[ \t]*$"
)
_COMP_OPEN_RE = re.compile(r"^:::+[ \t]*\{\.comp\}[ \t]*$")
_REGION_OPEN_RE = re.compile(
    r"^:::[ \t]*\{\.region[ \t]+\.r-(?P<id>[a-z0-9]+)[ \t]*\}[ \t]*$"
)


def _grid_to_region_slides(type_id: str, inner: list[str]) -> list[str]:
    """Rewrite a grid slide's regions as PowerPoint scratch slides.

    Pandoc's PowerPoint writer places two columns at most, so each region
    becomes a slide of its own whose title is a marker; the composer moves
    its shapes onto the slide before it (see ``_pptx_compose``).
    """
    out: list[str] = []
    i = 0
    while i < len(inner):
        match = _REGION_OPEN_RE.match(inner[i])
        if match is None:
            i += 1
            continue
        body, i = _collect_div(inner, i)
        marker = _slide_types.region_marker(type_id, match.group("id"))
        out.extend(["", f"## {marker}", "", *body])
    return out


def _callout_to_blockquote(
    lines: list[str], start: int, match: re.Match[str]
) -> tuple[list[str], int]:
    """Convert a callout fenced div to a bold-titled blockquote.

    Returns the replacement lines and the number of source lines consumed.
    """
    kind = match.group("kind")
    attrs = match.group("attrs") or ""
    title_m = _TITLE_ATTR_RE.search(attrs)
    label = (
        title_m.group(1).strip()
        if title_m
        else _CALLOUT_LABELS.get(kind, kind.title())
    )
    body: list[str] = []
    depth = 1
    j = start + 1
    while j < len(lines):
        line = lines[j]
        if _DIV_OPEN_RE.match(line):
            depth += 1
            body.append(line)
        elif _DIV_CLOSE_RE.match(line):
            depth -= 1
            if depth == 0:
                j += 1
                break
            body.append(line)
        else:
            body.append(line)
        j += 1
    out = [f"> **{label}**", ">"]
    out.extend(("> " + b) if b.strip() else ">" for b in body)
    return out, j - start


# Design-component fenced divs that have no native PowerPoint/Word
# equivalent. ``stats`` and ``cards`` are rewritten to native structures
# below; the rest are simply unwrapped so their inner list/text survives.
_COMPONENT_OPEN_RE = re.compile(
    r"^[ \t]*:::+[ \t]*\{[^}]*\.(?P<cls>"
    r"stats|stat|cards|card|timeline|agenda|lead|muted|accent)\b[^}]*\}"
    r"[ \t]*$"
)
_BOLD_RE = re.compile(r"\*\*(?P<text>.+?)\*\*")
_STAT_LABEL_RE = re.compile(r"\[(?P<text>[^\]]+)\]\{\.stat-label\}")
_CARD_HEAD_RE = re.compile(r"^[ \t]*#{1,6}[ \t]+(?P<text>.+?)[ \t]*$")


def _collect_div(lines: list[str], start: int) -> tuple[list[str], int]:
    """Return the inner lines of the fenced div opened at ``start``.

    ``start`` indexes the opening ``::: {...}`` line. Nested divs are kept
    in the returned body. The second value is the index just past the
    matching close fence.
    """
    body: list[str] = []
    depth = 1
    j = start + 1
    while j < len(lines):
        line = lines[j]
        if _DIV_OPEN_RE.match(line):
            depth += 1
            body.append(line)
        elif _DIV_CLOSE_RE.match(line):
            depth -= 1
            if depth == 0:
                return body, j + 1
            body.append(line)
        else:
            body.append(line)
        j += 1
    return body, j


def _stats_to_table(inner: list[str]) -> list[str]:
    """Render a ``.stats`` block as a 2-row pipe table (numbers / labels)."""
    numbers: list[str] = []
    labels: list[str] = []
    i = 0
    while i < len(inner):
        if _COMPONENT_OPEN_RE.match(inner[i]) and ".stat" in inner[i]:
            body, i = _collect_div(inner, i)
            num = next(
                (m.group("text") for m in map(_BOLD_RE.search, body) if m),
                "",
            )
            label = ""
            for line in body:
                lm = _STAT_LABEL_RE.search(line)
                if lm:
                    label = lm.group("text")
                    break
                stripped = line.strip()
                if stripped and not _BOLD_RE.fullmatch(stripped):
                    label = stripped
            numbers.append(f"**{num}**" if num else "")
            labels.append(label)
        else:
            i += 1
    if not numbers:
        return []
    header = "| " + " | ".join(numbers) + " |"
    sep = "|" + "|".join([":--:"] * len(numbers)) + "|"
    label_row = "| " + " | ".join(labels) + " |"
    return ["", header, sep, label_row, ""]


def _cards_to_blocks(inner: list[str]) -> list[str]:
    """Render a ``.cards`` block as bold-titled paragraphs, one per card."""
    out: list[str] = []
    i = 0
    while i < len(inner):
        if _COMPONENT_OPEN_RE.match(inner[i]) and ".card" in inner[i]:
            body, i = _collect_div(inner, i)
            out.append("")
            for line in body:
                hm = _CARD_HEAD_RE.match(line)
                if hm:
                    out.append(f"**{hm.group('text')}**")
                    out.append("")
                else:
                    out.append(line)
            out.append("")
        else:
            i += 1
    return out


def simplify_components_for_export(source: str) -> str:
    """Rewrite design components into PowerPoint/Word-friendly structures.

    The theme-driven components (``.stats``, ``.cards``, ``.timeline`` …)
    are styled with CSS that the pptx/docx writers ignore, so a raw export
    would flatten them to anonymous text. This keeps their meaning: big
    stats become a numbers-over-labels table, cards become bold-titled
    blocks, and the remaining wrappers are unwrapped so their list or text
    survives intact. Columns are left untouched (the pptx writer maps them
    to Two-Content layouts).
    """
    lines = source.splitlines()
    out: list[str] = []
    in_fence = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            out.append(line)
            i += 1
            continue
        if in_fence:
            out.append(line)
            i += 1
            continue
        m = _COMPONENT_OPEN_RE.match(line)
        if m:
            cls = m.group("cls")
            inner, i = _collect_div(lines, i)
            if cls == "stats":
                out.extend(_stats_to_table(inner))
            elif cls == "cards":
                out.extend(_cards_to_blocks(inner))
            else:
                # timeline / agenda / stray .stat|.card / lead block — unwrap:
                # keep the inner list/text, drop only this matching wrapper.
                out.extend(inner)
            continue
        out.append(line)
        i += 1
    return "\n".join(out) + ("\n" if source.endswith("\n") else "")


def _background_region_ahead(
    lines: list[str], start: int
) -> tuple[str, _slide_types.Region] | None:
    """Return the type and background region the next layout directive names.

    Looks at the first non-blank line from ``start``: when it is a layout
    directive of a type that has a background-image region, that pair.
    """
    nxt = next((ln for ln in lines[start:] if ln.strip()), "")
    match = _LAYOUT_RE.match(nxt)
    if match is None:
        return None
    region = _slide_types.background_region(match.group("name"))
    return None if region is None else (match.group("name"), region)


def expand_for_pptx(source: str) -> str:
    """Prepare slide Markdown for Pandoc's PowerPoint writer.

    Drops reveal-only constructs (layout hints, ``. . .`` pauses,
    ``background-*`` heading attributes), rewrites callouts to bold-titled
    blockquotes and design components to native tables/blocks, which the
    pptx writer renders cleanly.
    """
    source = strip_plotly_for_export(source)
    source = simplify_components_for_export(source)
    lines = source.splitlines()
    out: list[str] = []
    in_fence = False
    last_heading_idx = -1
    grid_type = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            out.append(line)
            i += 1
            continue
        if in_fence:
            out.append(line)
            i += 1
            continue
        if grid_type and _COMP_OPEN_RE.match(line):
            inner, i = _collect_div(lines, i)
            out.extend(_grid_to_region_slides(grid_type, inner))
            grid_type = ""
            continue
        layout_m = _LAYOUT_RE.match(line)
        if layout_m:
            slide_type = _slide_types.get(layout_m.group("name"))
            grid_type = slide_type.id if slide_type.placement == "grid" else ""
            # A "section" divider is a ``##`` slide in the source (so reveal
            # stays linear); promote it to ``#`` here so Pandoc's pptx writer
            # picks the native "Section Header" layout.
            if layout_m.group("name") == "section" and last_heading_idx >= 0:
                hm = _heading_match(out[last_heading_idx])
                rest = _TRAILING_ATTR_RE.sub("", hm.group("rest")).rstrip()
                out[last_heading_idx] = f"# {rest}"
                last_heading_idx = -1
            i += 1
            continue
        if _PAUSE_RE.match(line):
            i += 1
            continue
        cm = _CALLOUT_OPEN_RE.match(line)
        if cm:
            block, consumed = _callout_to_blockquote(lines, i, cm)
            out.extend(block)
            i += consumed
            continue
        if _ATX_RE.match(line):
            bg_src = None
            if "background" in line:
                m_bg = _BG_IMAGE_RE.search(line)
                bg_src = m_bg.group("src") if m_bg else None
                line = _BG_ATTR_RE.sub("", line)
            last_heading_idx = len(out)
            out.append(line)
            i += 1
            if bg_src and (ahead := _background_region_ahead(lines, i)):
                # A grid type names its background region: the picture is
                # written as that region's scratch slide, which the composer
                # places at the back of the slide, behind the title.
                bg_type, bg_region = ahead
                marker = _slide_types.region_marker(bg_type, bg_region.id)
                out.extend(["", f"## {marker}", "", f"![]({bg_src})"])
            elif bg_src:
                # The pptx writer drops reveal background images, so a
                # cover on any other slide would lose its picture entirely.
                # Re-add it as an inline image so the PowerPoint slide still
                # shows it. A caption written after it would start a slide of
                # its own, so it travels as the image's own caption instead.
                caption = ""
                nxt = next(
                    (
                        j
                        for j in range(i, len(lines))
                        if lines[j].strip()
                        and not _LAYOUT_RE.match(lines[j])
                    ),
                    None,
                )
                if nxt is not None and _CAPTION_OPEN_RE.match(lines[nxt]):
                    body, i = _collect_div(lines, nxt)
                    caption = " ".join(b.strip() for b in body if b.strip())
                out.append("")
                out.append(f"![{caption}]({bg_src})")
            continue
        out.append(line)
        i += 1
    return "\n".join(out) + ("\n" if source.endswith("\n") else "")
