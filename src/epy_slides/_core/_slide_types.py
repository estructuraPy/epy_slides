"""The slide-type catalogue: the one source of every slide type.

A slide type is a *composition*: named regions with geometry (percent of
the slide), the kind of content each region takes and a Markdown skeleton
that writes the regions. The catalogue lives in
``_config/_catalogs/slide_types.epyson``; the New-Slide dialog, the
Markdown expanders, the previews and the three renderers (reveal.js, PDF
and PowerPoint) all read it through this module, so there is no second
list of types anywhere.

Two placements exist. ``grid`` types place every region at its rectangle
(absolutely in reveal, as a positioned shape in PowerPoint). ``flow``
types keep the document flow of the classic layouts (columns, stat rows,
lists); their rectangles are the nominal geometry the previews draw and
the PowerPoint writer honours through the layouts of the reference deck.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

from epy_slides._core import _loader

__all__ = [
    "Region",
    "SlideType",
    "UnknownSlideTypeError",
    "background_region",
    "centered_types",
    "get",
    "kind_takes",
    "layout_ids",
    "materialize_placeholder_figures",
    "metric",
    "parse_region_marker",
    "region_marker",
    "skeleton",
    "type_css",
    "types",
]


class UnknownSlideTypeError(ValueError):
    """A slide type that the catalogue does not offer was requested."""


@dataclass(frozen=True)
class Region:
    """One region of a slide type.

    Attributes:
        id: Region id, unique within its type.
        kind: What the region takes (a key of the catalogue's ``kinds``).
        rect: ``(x, y, width, height)`` in percent of the slide.
        placeholder: Placeholder content by language code.
        match: Selector that finds the region in the rendered HTML: a
            tag name, a ``.class``, or ``@background`` for a slide
            background image. Defaults to the region's own ``r-`` class.
        align: Horizontal text alignment (``grid`` placement only).
        valign: Vertical alignment (``grid`` placement only).
        scale: Font-size multiplier (``grid`` placement only).
        fit: How an image fills its region: ``cover`` crops the image to
            fill it, ``contain`` shows the whole image inside it.
        panel: Whether the region is drawn as a framed panel.
        layer: ``back`` puts the region behind the slide's other shapes.
        rows: ``fit`` stretches a table's rows to the region's height.
    """

    id: str
    kind: str
    rect: tuple[float, float, float, float]
    placeholder: dict[str, str]
    match: str
    align: str | None
    valign: str | None
    scale: float | None
    fit: str | None
    panel: bool
    layer: str | None
    rows: str | None


@dataclass(frozen=True)
class SlideType:
    """One slide type: a named composition of regions."""

    id: str
    label: dict[str, str]
    description: dict[str, str]
    placement: str
    centered: bool
    generated: bool
    regions: tuple[Region, ...]
    skeleton: str
    css: tuple[tuple[str, str], ...]
    overlay: dict[str, Any] | None

    def region(self, region_id: str) -> Region:
        """Return the region named ``region_id`` of this type."""
        for region in self.regions:
            if region.id == region_id:
                return region
        offered = ", ".join(r.id for r in self.regions)
        raise KeyError(
            f"slide type {self.id!r} has no region {region_id!r}; "
            f"its regions are: {offered}"
        )


@lru_cache(maxsize=1)
def _catalogue() -> dict[str, Any]:
    """Read the catalogue once."""
    return _loader.read_slide_types()


def metric(name: str) -> Any:
    """Return one named metric of the catalogue (tolerance, prefixes...)."""
    return _catalogue()["metrics"][name]


def _region(region_id: str, raw: dict[str, Any]) -> Region:
    """Build a :class:`Region` from its catalogue entry."""
    prefix = metric("region_class_prefix")
    x, y, w, h = raw["rect"]
    return Region(
        id=region_id,
        kind=raw["kind"],
        rect=(float(x), float(y), float(w), float(h)),
        placeholder={
            "en": raw["placeholder"],
            "es": raw["placeholder_es"],
        },
        match=raw.get("match") or f".{prefix}{region_id}",
        align=raw.get("align"),
        valign=raw.get("valign"),
        scale=raw.get("scale"),
        fit=raw.get("fit"),
        panel=bool(raw.get("panel", False)),
        layer=raw.get("layer"),
        rows=raw.get("rows"),
    )


@lru_cache(maxsize=1)
def types() -> dict[str, SlideType]:
    """Return every slide type, keyed by id, in the catalogue's order."""
    out: dict[str, SlideType] = {}
    for type_id, raw in _catalogue()["types"].items():
        out[type_id] = SlideType(
            id=type_id,
            label={"en": raw["label"], "es": raw["label_es"]},
            description={
                "en": raw["description"],
                "es": raw["description_es"],
            },
            placement=raw["placement"],
            centered=bool(raw["centered"]),
            generated=bool(raw.get("generated", False)),
            regions=tuple(
                _region(rid, rr) for rid, rr in raw["regions"].items()
            ),
            skeleton=raw["skeleton"],
            css=tuple((sel, decl) for sel, decl in raw.get("css", [])),
            overlay=raw.get("overlay"),
        )
    return out


def background_region(type_id: str) -> Region | None:
    """Return the region of ``type_id`` that is the slide's background image.

    The region whose ``match`` starts with the marker token is painted by
    reveal behind the slide; PowerPoint has no such thing, so the composer
    places it as a picture at the back. ``None`` when the type has none.
    """
    mark = metric("marker_token")
    return next(
        (r for r in get(type_id).regions if r.match.startswith(mark)), None
    )


def layout_ids() -> tuple[str, ...]:
    """Return the ids a ``<!-- layout: id -->`` directive may name."""
    return tuple(types())


def centered_types() -> frozenset[str]:
    """Return the types whose content is centred vertically in reveal."""
    return frozenset(t.id for t in types().values() if t.centered)


def get(type_id: str) -> SlideType:
    """Return the slide type ``type_id``.

    Raises:
        UnknownSlideTypeError: Naming every type the catalogue offers.
    """
    found = types().get(type_id)
    if found is None:
        raise UnknownSlideTypeError(
            f"unknown slide type {type_id!r}; the types offered are: "
            + ", ".join(layout_ids())
        )
    return found


def kind_takes(kind: str, language: str = "en") -> str:
    """Return what content a region ``kind`` takes, in ``language``."""
    entry = _catalogue()["kinds"][kind]
    return entry["takes_es"] if language == "es" else entry["takes"]


def _token_re() -> re.Pattern[str]:
    """Return the pattern of a skeleton token such as ``@title@``."""
    mark = re.escape(metric("marker_token"))
    return re.compile(mark + r"(?P<id>[a-z0-9]+)" + mark)


def skeleton(
    type_id: str,
    values: dict[str, str] | None = None,
    language: str = "en",
) -> str:
    """Write the Markdown skeleton of a slide type.

    Args:
        type_id: A type offered by the catalogue.
        values: Content by region id; a region with no value takes its
            placeholder in ``language``.
        language: ``"en"`` or ``"es"``; picks the placeholders.

    Returns:
        The slide Markdown, ready to drop into a deck.

    Raises:
        UnknownSlideTypeError: When ``type_id`` is not offered.
        KeyError: When ``values`` names a region the type does not have.
    """
    slide = get(type_id)
    given = dict(values or {})
    for region_id in given:
        slide.region(region_id)
    by_id = {r.id: r for r in slide.regions}

    def fill(match: re.Match[str]) -> str:
        region_id = match.group("id")
        if region_id in given:
            return given[region_id]
        return by_id[region_id].placeholder[language]

    return _token_re().sub(fill, slide.skeleton)


def region_marker(type_id: str, region_id: str) -> str:
    """Return the title that marks a PowerPoint scratch slide for a region."""
    return f"{metric('region_slide_prefix')}{type_id}:{region_id}"


def parse_region_marker(title: str) -> tuple[str, str] | None:
    """Return ``(type_id, region_id)`` of a scratch title, or ``None``."""
    prefix = metric("region_slide_prefix")
    if not title.startswith(prefix):
        return None
    type_id, region_id = title[len(prefix):].split(":", 1)
    return type_id, region_id


def _pct(value: float) -> str:
    """Format a percentage for CSS."""
    return f"{value:g}%"


def _region_rules(
    slide: SlideType, region: Region
) -> list[tuple[str, str]]:
    """Return the placement rules of one region of a ``grid`` type.

    A region that marks a slide background (its ``match`` starts with the
    marker token) has no box to place: reveal paints it behind the slide.
    """
    if region.match.startswith(metric("marker_token")):
        return []
    valign = metric("valign_css")
    x, y, w, h = region.rect
    decls = [
        "position:absolute",
        "box-sizing:border-box",
        "margin:0",
        f"left:{_pct(x)}",
        f"top:{_pct(y)}",
        f"width:{_pct(w)}",
        f"height:{_pct(h)}",
        "display:flex",
        "flex-direction:column",
    ]
    if region.align:
        decls.append(f"text-align:{region.align}")
    if region.valign:
        decls.append(f"justify-content:{valign[region.valign]}")
    if region.scale:
        decls.append(f"font-size:calc(1em * {region.scale:g})")
    if region.panel:
        decls.append(metric("panel_css"))
    selector = f".reveal .slides section.slide-{slide.id} {region.match}"
    rules = [(selector, "; ".join(decls) + ";")]
    if region.fit:
        rules.append((f"{selector} img", metric("fit_css")[region.fit]))
    return rules


def type_css() -> str:
    """Return the CSS that places every ``grid`` type's regions.

    The geometry is the catalogue's, so the HTML, the PDF (printed from
    the same HTML) and the PowerPoint writer agree on where a region is.
    The colours are not here: they come through ``var(--epy-*)`` from the
    identity and its treatment.
    """
    rules: list[tuple[str, str]] = [
        (sel, decl) for sel, decl in _catalogue()["grid_css"]
    ]
    for slide in types().values():
        if slide.placement == "grid":
            for region in slide.regions:
                rules.extend(_region_rules(slide, region))
        rules.extend(slide.css)
    return "\n".join(f"{sel} {{ {decl} }}" for sel, decl in rules) + "\n"


#: The committed neutral figure that stands for every image placeholder.
PLACEHOLDER_FIGURE = "figure_placeholder.png"


def materialize_placeholder_figures(
    markdown: str, base_dir: Path, language: str
) -> list[Path]:
    """Write the committed placeholder figure where a skeleton names one.

    A slide skeleton points its image regions at ``figures/image.png`` (or
    its Spanish twin). Those files exist nowhere, so the slide would show a
    broken-image icon; this puts the bundled neutral figure there, once,
    and never overwrites a figure the author already has.

    Args:
        markdown: The deck Markdown that may carry placeholder images.
        base_dir: The folder the deck's relative paths resolve from.
        language: ``"en"`` or ``"es"``; picks the placeholder names.

    Returns:
        The files written.
    """
    names = {
        region.placeholder[language]
        for slide in types().values()
        for region in slide.regions
        if region.kind == "image"
    }
    figure = (
        resources.files("epy_slides._config._media")
        .joinpath(PLACEHOLDER_FIGURE)
        .read_bytes()
    )
    written: list[Path] = []
    for name in sorted(names):
        target = base_dir / name
        if f"]({name})" in markdown and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(figure)
            written.append(target)
    return written
