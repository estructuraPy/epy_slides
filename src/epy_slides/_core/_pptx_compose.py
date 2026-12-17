"""Compose a Pandoc ``.pptx``: place regions, apply the treatment, theme.

Pandoc's PowerPoint writer knows two columns and a single body. A ``grid``
slide type has more regions than that, each at its own rectangle, so the
Markdown expander writes every region as a *scratch slide* that carries a
marker title (see :mod:`epy_slides._core._slide_types`). After Pandoc has
converted the deck, this module

1. moves each scratch slide's shapes onto the slide that precedes it, as
   free shapes placed at the region's rectangle, and deletes the scratch
   slides;
2. paints the identity's background shapes, aligns and scales the titles
   and adds the transition, all from the treatment's data;
3. rewrites the deck's theme part so its colours and fonts are the
   identity's.

Only the standard library is used (``zipfile`` and string/regex edits of
the OOXML parts): python-pptx stays a build-time dependency, and string
edits keep every namespace prefix exactly as Pandoc wrote it.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from epy_export.epy_suite_connect import chrome_blend

from epy_slides._core import _slide_types, _treatments
from epy_slides._core._pptx_polish import ensure_declared_ns
from epy_slides._core._themes_base import Theme

_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_SHAPE_RE = re.compile(
    r"<p:sp>.*?</p:sp>|<p:pic>.*?</p:pic>|"
    r"<p:graphicFrame>.*?</p:graphicFrame>",
    re.DOTALL,
)
_REL_ATTR_RE = re.compile(r'\br:(embed|id|link)="(rId\d+)"')
_ID_RE = re.compile(r'(<p:cNvPr id=")(\d+)(")')
_EMU_PT = 12700
_INSET = 45720
_INSET_PANEL = 137160
_BULLET = '<a:buFont typeface="Arial"/><a:buChar char="&#8226;"/>'


# ----------------------------------------------------------------- package


def _read_rels(xml: bytes) -> list[dict[str, str]]:
    """Parse a ``.rels`` part into attribute dicts."""
    root = ET.fromstring(xml)
    return [
        dict(rel.attrib) for rel in root.iter(f"{{{_REL_NS}}}Relationship")
    ]


def _write_rels(entries: list[dict[str, str]]) -> bytes:
    """Serialise relationship attribute dicts back into a ``.rels`` part."""
    rows = "".join(
        "<Relationship "
        + " ".join(f'{k}="{v}"' for k, v in entry.items())
        + " />"
        for entry in entries
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Relationships xmlns="{_REL_NS}">{rows}</Relationships>'
    ).encode()


def _slide_names(parts: dict[str, bytes]) -> list[str]:
    """Return the slide part names in presentation order."""
    pres = parts["ppt/presentation.xml"].decode("utf-8")
    by_id = {
        e["Id"]: e["Target"]
        for e in _read_rels(parts["ppt/_rels/presentation.xml.rels"])
    }
    ids = re.findall(r'<p:sldId\b[^>]*\br:id="(rId\d+)"', pres)
    return ["ppt/" + by_id[rid] for rid in ids]


def _rels_name(slide: str) -> str:
    """Return the rels part name of a slide part."""
    stem = slide.rsplit("/", 1)[-1]
    return f"ppt/slides/_rels/{stem}.rels"


def _slide_size(parts: dict[str, bytes]) -> tuple[int, int]:
    """Return the slide ``(width, height)`` in EMU."""
    pres = parts["ppt/presentation.xml"].decode("utf-8")
    match = re.search(r'<p:sldSz\b[^>]*\bcx="(\d+)"[^>]*\bcy="(\d+)"', pres)
    if match is None:
        raise ValueError("the deck declares no slide size")
    return int(match.group(1)), int(match.group(2))


def _emu(rect: tuple[float, float, float, float], size: tuple[int, int]):
    """Convert a rectangle in percent of the slide to ``(x, y, w, h)`` EMU."""
    x, y, w, h = rect
    sx, sy = size[0] / 100.0, size[1] / 100.0
    return round(x * sx), round(y * sy), round(w * sx), round(h * sy)


def _srgb(theme: Theme, role: str) -> str:
    """Return a role's colour as ``RRGGBB``."""
    return theme.roles[role].lstrip("#").upper()


# ------------------------------------------------------------------ shapes


def _xfrm(x: int, y: int, w: int, h: int, rot: float = 0.0) -> str:
    """Return an ``<a:xfrm>`` element."""
    turn = f' rot="{round(rot * 60000)}"' if rot else ""
    return (
        f'<a:xfrm{turn}><a:off x="{x}" y="{y}"/>'
        f'<a:ext cx="{w}" cy="{h}"/></a:xfrm>'
    )


def _decoration(
    shape: dict, theme: Theme, size: tuple[int, int], shape_id: int
) -> str:
    """Draw one background shape descriptor as ``<p:sp>`` markup."""
    x, y, w, h = _emu(tuple(shape["rect"]), size)
    geom = shape["geom"]
    prst = "ellipse" if geom == "ellipse" else "rect"
    if geom in ("hlines", "vlines"):
        pieces = []
        step = float(shape["step"])
        thick = max(
            1, round(float(shape.get("stroke_w", 0.1)) * size[0] / 100)
        )
        span_y, span_x = size[1] / 100.0, size[0] / 100.0
        count = (
            int(
                (shape["rect"][3] if geom == "hlines" else shape["rect"][2])
                // step
            )
            + 1
        )
        for i in range(count):
            if geom == "hlines":
                pieces.append((x, y + round(i * step * span_y), w, thick))
            else:
                pieces.append((x + round(i * step * span_x), y, thick, h))
        return "".join(
            _one_shape(
                px,
                py,
                pw,
                ph,
                "rect",
                shape["stroke"],
                None,
                shape,
                theme,
                shape_id + n,
            )
            for n, (px, py, pw, ph) in enumerate(pieces)
        )
    return _one_shape(
        x,
        y,
        w,
        h,
        prst,
        shape.get("fill"),
        shape.get("stroke"),
        shape,
        theme,
        shape_id,
    )


def _one_shape(
    x: int,
    y: int,
    w: int,
    h: int,
    prst: str,
    fill: str | None,
    stroke: str | None,
    shape: dict,
    theme: Theme,
    shape_id: int,
) -> str:
    """Return one filled/outlined ``<p:sp>`` autoshape."""
    alpha = round(float(shape.get("alpha", 1.0)) * 100000)
    fill_xml = (
        f'<a:solidFill><a:srgbClr val="{_srgb(theme, fill)}">'
        f'<a:alpha val="{alpha}"/></a:srgbClr></a:solidFill>'
        if fill
        else "<a:noFill/>"
    )
    line_w = round(float(shape.get("stroke_w", 0.0)) * 12700 * 4)
    line_xml = (
        f'<a:ln w="{line_w}"><a:solidFill>'
        f'<a:srgbClr val="{_srgb(theme, stroke)}"/></a:solidFill></a:ln>'
        if stroke and shape["geom"] in ("rect", "ellipse")
        else "<a:ln><a:noFill/></a:ln>"
    )
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="decor {shape_id}"/>'
        "<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>"
        f"{_xfrm(x, y, w, h, float(shape.get('rotate', 0.0)))}"
        f'<a:prstGeom prst="{prst}"><a:avLst/></a:prstGeom>'
        f"{fill_xml}{line_xml}</p:spPr></p:sp>"
    )


def _next_id(xml: str) -> int:
    """Return an unused shape id for a slide."""
    ids = [int(m.group(2)) for m in _ID_RE.finditer(xml)]
    return max(ids, default=1) + 1


def _is_title(shape_xml: str) -> bool:
    """Whether a shape is the slide's title placeholder."""
    return bool(re.search(r'<p:ph\b[^>]*type="(title|ctrTitle)"', shape_xml))


def _title_text(xml: str) -> str:
    """Return the text of a slide's title shape."""
    for shape in _SHAPE_RE.findall(xml):
        if _is_title(shape):
            return "".join(re.findall(r"<a:t>([^<]*)</a:t>", shape))
    return ""


def _set_xfrm(shape_xml: str, new: str) -> str:
    """Replace (or add) a shape's transform with ``new`` (an ``<a:xfrm>``)."""
    if "<p:graphicFrame>" in shape_xml:
        inner = new.replace("a:xfrm", "p:xfrm")
        return re.sub(
            r"<p:xfrm>.*?</p:xfrm>", inner, shape_xml, flags=re.DOTALL
        )
    if re.search(r"<p:spPr\s*/>", shape_xml):
        return re.sub(
            r"<p:spPr\s*/>", f"<p:spPr>{new}</p:spPr>", shape_xml, count=1
        )
    if "<a:xfrm" in shape_xml:
        return re.sub(
            r"<a:xfrm\b.*?</a:xfrm>", new, shape_xml, count=1, flags=re.DOTALL
        )
    return shape_xml.replace("<p:spPr>", f"<p:spPr>{new}", 1)


# --------------------------------------------------------------- regions


def _paragraphs(shape_xml: str, align: str, size_pt: float) -> str:
    """Give every paragraph an explicit alignment, bullet and run size."""
    sz = round(size_pt * 100)

    def explicit_ppr(match: re.Match[str]) -> str:
        attrs = match.group(1)
        lvl = re.search(r'lvl="(\d+)"', attrs)
        indent = 285750 * (1 + (int(lvl.group(1)) if lvl else 0))
        return (
            f'<a:pPr{attrs} marL="{indent}" indent="-285750" algn="{align}">'
            f"{_BULLET}</a:pPr>"
        )

    # A list item is the paragraph that carries no ``<a:buNone/>`` child:
    # it used to take its bullet from the placeholder's master style.
    shape_xml = re.sub(
        r"<a:pPr((?:\s+\w+=\"[^\"]*\")*)\s*/>", explicit_ppr, shape_xml
    )
    shape_xml = re.sub(
        r"<a:pPr((?:\s+(?!algn)\w+=\"[^\"]*\")*)>(?=<a:buNone)",
        lambda m: f'<a:pPr{m.group(1)} algn="{align}">',
        shape_xml,
    )
    shape_xml = re.sub(r"<a:rPr(?![^>]*\bsz=)", f'<a:rPr sz="{sz}"', shape_xml)
    return re.sub(
        r"<a:endParaRPr(?![^>]*\bsz=)", f'<a:endParaRPr sz="{sz}"', shape_xml
    )


def _place_text(
    shape_xml: str,
    rect_emu: tuple[int, int, int, int],
    region: _slide_types.Region,
    base_pt: float,
    theme: Theme,
) -> str:
    """Turn a placeholder's text shape into a free box at ``rect_emu``."""
    shape_xml = re.sub(
        r"<p:nvPr>\s*<p:ph[^>]*/>\s*</p:nvPr>", "<p:nvPr />", shape_xml
    )
    shape_xml = re.sub(
        r"<p:cNvSpPr>.*?</p:cNvSpPr>",
        '<p:cNvSpPr txBox="1"/>',
        shape_xml,
        count=1,
        flags=re.DOTALL,
    )
    anchor = _treatments.metric("pptx_anchor")[region.valign or "top"]
    inset = _INSET_PANEL if region.panel else _INSET
    body = (
        f'<a:bodyPr wrap="square" lIns="{inset}" tIns="{inset}" '
        f'rIns="{inset}" bIns="{inset}" anchor="{anchor}">'
        "<a:normAutofit/></a:bodyPr>"
    )
    shape_xml = re.sub(
        r"<a:bodyPr\b[^>]*?(/>|>.*?</a:bodyPr>)",
        body,
        shape_xml,
        count=1,
        flags=re.DOTALL,
    )
    geom = "rect"
    paint = _panel_paint(theme) if region.panel else "<a:noFill/>"
    sp_pr = (
        f"<p:spPr>{_xfrm(*rect_emu)}"
        f'<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom>{paint}</p:spPr>'
    )
    shape_xml = re.sub(
        r"<p:spPr\s*/>|<p:spPr>.*?</p:spPr>",
        sp_pr,
        shape_xml,
        count=1,
        flags=re.DOTALL,
    )
    align = {"left": "l", "center": "ctr", "right": "r"}[
        region.align or "left"
    ]
    return _paragraphs(shape_xml, align, base_pt * (region.scale or 1.0))


def _panel_paint(theme: Theme) -> str:
    """Return the fill and outline of a framed panel, from the treatments."""
    frame = _treatments.metric("pptx_frame")
    width = round(float(frame["line_pt"]) * _EMU_PT)
    return (
        f'<a:solidFill><a:srgbClr val="{_srgb(theme, frame["fill"])}"/>'
        f'</a:solidFill><a:ln w="{width}"><a:solidFill>'
        f'<a:srgbClr val="{_srgb(theme, frame["line"])}"/>'
        "</a:solidFill></a:ln>"
    )


def _place_table(
    shape_xml: str,
    rect_emu: tuple[int, int, int, int],
    region: _slide_types.Region,
    base_pt: float,
    size: tuple[int, int],
) -> str:
    """Fit a table frame to the region: columns, text size and row height."""
    x, y, w, h = rect_emu
    cols = [int(c) for c in re.findall(r'<a:gridCol w="(\d+)"', shape_xml)]
    total = sum(cols) or 1
    scaled = iter(max(1, round(c * w / total)) for c in cols)
    shape_xml = re.sub(
        r'<a:gridCol w="\d+"',
        lambda m: f'<a:gridCol w="{next(scaled)}"',
        shape_xml,
    )
    shape_xml = re.sub(
        r"<p:nvPr>\s*<p:ph[^>]*/>\s*</p:nvPr>", "<p:nvPr />", shape_xml
    )
    sz = round(base_pt * (region.scale or 1.0) * 100)
    shape_xml = re.sub(r"<a:rPr(?![^>]*\bsz=)", f'<a:rPr sz="{sz}"', shape_xml)
    shape_xml = re.sub(
        r"<a:endParaRPr(?![^>]*\bsz=)", f'<a:endParaRPr sz="{sz}"', shape_xml
    )
    rows = len(re.findall(r"<a:tr\b", shape_xml))
    if region.rows == "fit" and rows:
        cap = round(
            float(_slide_types.metric("pptx_table_row_max_pct"))
            * size[1]
            / 100.0
        )
        height = min(h // rows, cap)
        shape_xml = re.sub(r'<a:tr h="\d+"', f'<a:tr h="{height}"', shape_xml)
        y += (h - height * rows) // 2
        h = height * rows
    return _set_xfrm(shape_xml, _xfrm(x, y, w, h))


def _place_picture(
    shape_xml: str, rect_emu: tuple[int, int, int, int], fit: str | None
) -> str:
    """Fit a picture to the region: crop to fill it (cover) or keep it whole.

    ``cover`` crops the picture to the region's aspect ratio (a ``srcRect``)
    and fills the region; anything else keeps the whole picture inside the
    region, centred, at its own aspect ratio.
    """
    x, y, w, h = rect_emu
    ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"', shape_xml)
    assert ext is not None  # Pandoc sizes every picture it writes
    cx, cy = int(ext.group(1)), int(ext.group(2))
    if fit == "cover":
        scale = max(w / cx, h / cy)
        crop_x = (1.0 - w / (cx * scale)) / 2.0
        crop_y = (1.0 - h / (cy * scale)) / 2.0
        crop = (
            f'<a:srcRect l="{round(crop_x * 100000)}" '
            f't="{round(crop_y * 100000)}" r="{round(crop_x * 100000)}" '
            f'b="{round(crop_y * 100000)}"/>'
        )
        shape_xml = re.sub(
            r"(<a:blip\b[^>]*/>|<a:blip\b[^>]*>.*?</a:blip>)",
            lambda m: m.group(1) + crop,
            shape_xml,
            count=1,
            flags=re.DOTALL,
        )
    else:
        scale = min(w / cx, h / cy)
        nw, nh = round(cx * scale), round(cy * scale)
        x, y = x + (w - nw) // 2, y + (h - nh) // 2
        w, h = nw, nh
    shape_xml = re.sub(
        r"<p:nvPr>\s*<p:ph[^>]*/>\s*</p:nvPr>", "<p:nvPr />", shape_xml
    )
    return _set_xfrm(shape_xml, _xfrm(x, y, w, h))


def _carry_over(
    parts: dict[str, bytes],
    host: str,
    scratch: str,
    region: _slide_types.Region,
    size: tuple[int, int],
    theme: Theme,
) -> str:
    """Return the scratch slide's shapes, placed for the host slide.

    The relationships the shapes use (pictures, links) are copied from the
    scratch slide's rels to the host's under fresh ids.
    """
    xml = parts[scratch].decode("utf-8")
    rect = _emu(region.rect, size)
    base_pt = float(_slide_types.metric("pptx_base_pt"))
    host_rels = _read_rels(parts[_rels_name(host)])
    scratch_rels = {e["Id"]: e for e in _read_rels(parts[_rels_name(scratch)])}
    host_xml = parts[host].decode("utf-8")
    next_id = _next_id(host_xml)
    taken = {e["Id"] for e in host_rels}
    out: list[str] = []
    for shape in _SHAPE_RE.findall(xml):
        if _is_title(shape):
            continue
        if shape.startswith("<p:pic>"):
            shape = _place_picture(shape, rect, region.fit)
        elif shape.startswith("<p:graphicFrame>"):
            shape = _place_table(shape, rect, region, base_pt, size)
        else:
            shape = _place_text(shape, rect, region, base_pt, theme)

        def remap(match: re.Match[str]) -> str:
            old = match.group(2)
            entry = dict(scratch_rels[old])
            n = 1
            while f"rId{n}" in taken:
                n += 1
            entry["Id"] = f"rId{n}"
            taken.add(entry["Id"])
            host_rels.append(entry)
            return f'r:{match.group(1)}="{entry["Id"]}"'

        shape = _REL_ATTR_RE.sub(remap, shape)
        shape = _ID_RE.sub(rf"\g<1>{next_id}\g<3>", shape, count=1)
        next_id += 1
        out.append(shape)
    parts[_rels_name(host)] = _write_rels(host_rels)
    return "".join(out)


def _remove_slide(parts: dict[str, bytes], slide: str) -> None:
    """Delete a slide part and every reference to it."""
    stem = slide.rsplit("/", 1)[-1]
    rels = _read_rels(parts["ppt/_rels/presentation.xml.rels"])
    gone = next(e for e in rels if e["Target"] == f"slides/{stem}")
    parts["ppt/_rels/presentation.xml.rels"] = _write_rels(
        [e for e in rels if e is not gone]
    )
    pres = parts["ppt/presentation.xml"].decode("utf-8")
    parts["ppt/presentation.xml"] = re.sub(
        r'<p:sldId\b[^>]*\br:id="' + gone["Id"] + r'"[^>]*/>', "", pres
    ).encode("utf-8")
    ctypes = parts["[Content_Types].xml"].decode("utf-8")
    parts["[Content_Types].xml"] = re.sub(
        r'<Override\b[^>]*PartName="/' + re.escape(slide) + r'"[^>]*/>',
        "",
        ctypes,
    ).encode("utf-8")
    del parts[slide]
    del parts[_rels_name(slide)]


def _place_regions(parts: dict[str, bytes], theme: Theme) -> None:
    """Move every scratch slide's shapes onto its host slide."""
    size = _slide_size(parts)
    host: str | None = None
    batches: list[tuple[str, str, _slide_types.Region, str]] = []
    scratch_slides: list[str] = []
    slide_type: dict[str, _slide_types.SlideType] = {}
    for name in _slide_names(parts):
        marker = _slide_types.parse_region_marker(
            _title_text(parts[name].decode("utf-8"))
        )
        if marker is None:
            host = name
            continue
        assert host is not None  # a scratch slide always follows its host
        kind = _slide_types.get(marker[0])
        slide_type[host] = kind
        batches.append((host, name, kind.region(marker[1]), name))
        scratch_slides.append(name)
    for host_name, scratch, region, _ in batches:
        placed = _carry_over(parts, host_name, scratch, region, size, theme)
        xml = parts[host_name].decode("utf-8")
        if region.layer == "back":
            at = _back_of(xml)
            xml = xml[:at] + placed + xml[at:]
        else:
            xml = xml.replace("</p:spTree>", placed + "</p:spTree>", 1)
        parts[host_name] = xml.encode("utf-8")
    for host_name, kind in slide_type.items():
        title = kind.region("title")
        xml = parts[host_name].decode("utf-8")
        xml = _retarget_title(xml, _emu(title.rect, size), title.valign)
        if kind.overlay:
            xml = _overlay(xml, kind.overlay, size)
        parts[host_name] = xml.encode("utf-8")
    for scratch in scratch_slides:
        _remove_slide(parts, scratch)


def _back_of(xml: str) -> int:
    """Return where the back of a slide's shape tree starts."""
    anchor = re.search(r"</p:grpSpPr>|<p:grpSpPr\s*/>", xml)
    assert anchor is not None  # every slide declares its group
    return anchor.end()


def _retarget_title(
    xml: str, rect_emu: tuple[int, int, int, int], valign: str | None
) -> str:
    """Place a slide's title at the title region and anchor its text."""
    anchor = _treatments.metric("pptx_anchor")[valign or "top"]

    def fix(match: re.Match[str]) -> str:
        shape = match.group(0)
        if not _is_title(shape):
            return shape
        shape = _set_xfrm(shape, _xfrm(*rect_emu))
        return re.sub(
            r"<a:bodyPr\b[^>]*?(/>|>.*?</a:bodyPr>)",
            f'<a:bodyPr anchor="{anchor}"><a:normAutofit/></a:bodyPr>',
            shape,
            count=1,
            flags=re.DOTALL,
        )

    return re.sub(r"<p:sp>.*?</p:sp>", fix, xml, flags=re.DOTALL)


def _tint(shape_xml: str, colour: str) -> str:
    """Give every text run of a shape the colour ``colour`` (``RRGGBB``)."""
    fill = f'<a:solidFill><a:srgbClr val="{colour}"/></a:solidFill>'

    def tint(match: re.Match[str]) -> str:
        attrs, closed = match.group(1), match.group(2)
        tail = "</a:rPr>" if closed else ""
        return f"<a:rPr{attrs}>{fill}{tail}"

    return re.sub(r"<a:rPr\b([^>/]*)(/?)>", tint, shape_xml)


def _overlay(xml: str, overlay: dict, size: tuple[int, int]) -> str:
    """Put a translucent scrim behind a slide's text and tint the text.

    The scrim sits just above the slide's back layer (its picture) and
    below the title, which is how a caption stays legible on any photo.
    """
    x, y, w, h = _emu(tuple(overlay["rect"]), size)
    colour = overlay["fill"].lstrip("#").upper()
    scrim = (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{_next_id(xml)}" name="scrim"/>'
        "<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>"
        f'{_xfrm(x, y, w, h)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        f'<a:solidFill><a:srgbClr val="{colour}">'
        f'<a:alpha val="{round(float(overlay["alpha"]) * 100000)}"/>'
        "</a:srgbClr></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr></p:sp>"
    )
    text = overlay["text"].lstrip("#").upper()
    body = re.sub(
        r"<p:sp>.*?</p:sp>",
        lambda m: _tint(m.group(0), text),
        xml,
        flags=re.DOTALL,
    )
    pics = list(re.finditer(r"<p:pic>.*?</p:pic>", body, flags=re.DOTALL))
    at = pics[-1].end() if pics else _back_of(body)
    return body[:at] + scrim + body[at:]


# ------------------------------------------------------------- treatment


def _mark_colour(theme: Theme, role: str, params: dict[str, Any]) -> str:
    """Return the title highlight's ``RRGGBB``, lightened toward the page.

    PowerPoint can only highlight the full height of a line, where the
    web deck paints a band over its lower third; blending the colour
    toward the page by the treatment's ``highlight_mix`` keeps the visual
    weight of the two close.
    """
    blended = chrome_blend(
        theme.roles[role], theme.roles["page"], float(params["highlight_mix"])
    )
    return blended.lstrip("#").upper()


def _style_titles(xml: str, theme: Theme, is_first: bool) -> str:
    """Align and scale the title text as the treatment declares."""
    spec = _treatments.treatment(theme.treatment)
    family = "title_slide" if is_first else "heading"
    params = spec[family]
    algn = _treatments.metric("pptx_align")[params["align"]]
    sz = round(
        float(_treatments.metric("pptx_title_pt"))
        * float(params.get("scale", 1.0))
        * 100
    )

    role = params.get("highlight")
    mark = (
        ""
        if role is None
        else (
            "<a:highlight>"
            f'<a:srgbClr val="{_mark_colour(theme, role, params)}"/>'
            "</a:highlight>"
        )
    )
    # The deck's own heading colour: the token the web deck paints its
    # titles with, so the PowerPoint title is not the page ink.
    ink = theme.css_vars["heading-color"].lstrip("#").upper()
    fill = f'<a:solidFill><a:srgbClr val="{ink}"/></a:solidFill>'

    def fix(match: re.Match[str]) -> str:
        shape = match.group(0)
        if not _is_title(shape):
            return shape
        shape = re.sub(
            r"<a:pPr\b((?:\s+(?!algn)\w+=\"[^\"]*\")*)\s*(/?)>",
            lambda m: f'<a:pPr{m.group(1)} algn="{algn}"{m.group(2)}>',
            shape,
        )
        shape = re.sub(r"<a:rPr(?![^>]*\bsz=)", f'<a:rPr sz="{sz}"', shape)
        shape = re.sub(
            r"<a:rPr\b([^>]*?)\s*/>",
            lambda m: f"<a:rPr{m.group(1)}>{fill}{mark}</a:rPr>",
            shape,
        )
        return re.sub(
            r"<a:rPr\b([^>/]*)>(?!<a:solidFill>)",
            lambda m: f"<a:rPr{m.group(1)}>{fill}{mark}",
            shape,
        )

    return re.sub(r"<p:sp>.*?</p:sp>", fix, xml, flags=re.DOTALL)


def _compose_title_slide(xml: str, size: tuple[int, int], theme: Theme) -> str:
    """Place the title slide's placeholders from the ``title`` type's regions.

    The title takes its own rectangle; the subtitle placeholder (which
    Pandoc fills with the subtitle and the author) spans the subtitle and
    author rectangles; the date placeholder takes the date rectangle.
    """
    kind = _slide_types.get("title")
    title, sub, author, date = (
        kind.region(r) for r in ("title", "subtitle", "author", "date")
    )
    base_pt = float(_slide_types.metric("pptx_base_pt"))
    algn = _treatments.metric("pptx_align")[
        _treatments.treatment(theme.treatment)["title_slide"]["align"]
    ]
    top = min(sub.rect[1], author.rect[1])
    bottom = max(sub.rect[1] + sub.rect[3], author.rect[1] + author.rect[3])
    boxes = {
        "ctrTitle": (title.rect, title.valign),
        "subTitle": (
            (sub.rect[0], top, sub.rect[2], bottom - top),
            sub.valign,
        ),
        "dt": (date.rect, date.valign),
    }

    def fix(match: re.Match[str]) -> str:
        shape = match.group(0)
        kind_ph = re.search(r'<p:ph\b[^>]*type="(\w+)"', shape)
        if kind_ph is None or kind_ph.group(1) not in boxes:
            return shape
        rect, valign = boxes[kind_ph.group(1)]
        anchor = _treatments.metric("pptx_anchor")[valign or "top"]
        shape = _set_xfrm(shape, _xfrm(*_emu(rect, size)))
        shape = re.sub(
            r"<a:bodyPr\b[^>]*?(/>|>.*?</a:bodyPr>)",
            f'<a:bodyPr anchor="{anchor}"><a:normAutofit/></a:bodyPr>',
            shape,
            count=1,
            flags=re.DOTALL,
        )
        if kind_ph.group(1) == "ctrTitle":
            return shape
        return _paragraphs(shape, algn, base_pt * (sub.scale or 1.0))

    return re.sub(r"<p:sp>.*?</p:sp>", fix, xml, flags=re.DOTALL)


def _apply_treatment(
    parts: dict[str, bytes], theme: Theme, transition: str | None
) -> None:
    """Paint backgrounds, style titles and add transitions on every slide."""
    size = _slide_size(parts)
    move = _treatments.transition_xml(theme.treatment, transition)
    for name in _slide_names(parts):
        xml = parts[name].decode("utf-8")
        first = "ctrTitle" in xml
        which = "title" if first else "slide"
        shapes = _treatments.background_shapes(theme.treatment, which, "pptx")
        next_id = _next_id(xml)
        decor = ""
        for shape in shapes:
            decor += _decoration(shape, theme, size, next_id)
            next_id += 1000
        if decor:
            anchor = re.search(r"</p:grpSpPr>|<p:grpSpPr\s*/>", xml)
            assert anchor is not None  # every slide declares its group
            xml = xml[: anchor.end()] + decor + xml[anchor.end() :]
        if first:
            xml = _compose_title_slide(xml, size, theme)
        xml = _style_titles(xml, theme, first)
        if move:
            xml = xml.replace("</p:sld>", move + "</p:sld>", 1)
        # Pandoc uses ``a14:`` for math in a table cell without declaring
        # it on the slide root; a deck is valid XML only when it does, so
        # the declaration is made here, not left to the fitting step.
        parts[name], _ = ensure_declared_ns(xml.encode("utf-8"))


def _first_family(stack: str) -> str:
    """Return the first family of a CSS ``font-family`` value."""
    return stack.split(",")[0].strip().strip('"')


def _retheme(parts: dict[str, bytes], theme: Theme) -> None:
    """Rewrite the theme parts so colours and fonts are the identity's."""
    slots = _treatments.metric("pptx_theme_colors")
    major = _first_family(theme.css_vars["font-family-headings"])
    minor = _first_family(theme.css_vars["font-family-text"])
    for name in [
        n for n in parts if re.fullmatch(r"ppt/theme/theme\d+\.xml", n)
    ]:
        xml = parts[name].decode("utf-8")
        for slot, role in slots.items():
            xml = re.sub(
                rf"<a:{slot}>.*?</a:{slot}>",
                f"<a:{slot}>"
                f'<a:srgbClr val="{_srgb(theme, role)}"/></a:{slot}>',
                xml,
                count=1,
                flags=re.DOTALL,
            )
        for tag, face in (("majorFont", major), ("minorFont", minor)):
            xml = re.sub(
                rf'(<a:{tag}>\s*<a:latin typeface=")[^"]*(")',
                lambda m, f=face: f"{m.group(1)}{f}{m.group(2)}",
                xml,
                count=1,
            )
        parts[name] = xml.encode("utf-8")


def compose_pptx(path: Path, theme: Theme, transition: str | None) -> None:
    """Finish a Pandoc ``.pptx`` in place: regions, treatment and theme.

    Args:
        path: The deck Pandoc wrote.
        theme: The identity the deck is exported with.
        transition: The deck's own ``transition:`` front matter, if any.
    """
    with zipfile.ZipFile(path) as archive:
        order = archive.namelist()
        parts = {name: archive.read(name) for name in order}
    _place_regions(parts, theme)
    _apply_treatment(parts, theme, transition)
    _retheme(parts, theme)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for name in order:
            if name in parts:
                out.writestr(name, parts[name])
