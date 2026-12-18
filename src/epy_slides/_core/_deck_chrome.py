"""The identity's running header and footer, drawn on every printed slide.

One identity, several engines: ``epy_export`` owns the data (the slot
tokens, the folio template, the rules, the ink) and every engine renders it
in its own medium. A reveal deck prints each slide as one ``.pdf-page``
box, so the header and the footer are two bars placed inside that box
(``@page`` margin boxes would sit outside the slide and shrink it). The
data is read through the ``epy_export`` door; nothing is declared here.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from epy_export.epy_suite_connect import page_chrome_data

__all__ = ["chrome_hook", "chrome_script", "chrome_css", "document_format"]

_PX_PER_MM = 96 / 25.4
_PX_PER_PT = 96 / 72
SLOTS = ("left", "center", "right")


def document_format(metadata: Mapping[str, str]) -> str:
    """Return the document profile id of a deck: 16:9 or 4:3."""
    aspect = (metadata.get("aspect-ratio") or "16:9").strip()
    return "slides_43" if aspect == "4:3" else "slides"


def _fields(metadata: Mapping[str, str]) -> dict[str, str]:
    """Return the front matter as the slot tokens spell its keys."""
    return {key.replace("-", "_"): value for key, value in metadata.items()}


def _rgb(colour: Any) -> str:
    return "#{:02X}{:02X}{:02X}".format(*colour)


def _data(
    metadata: Mapping[str, str], identity_id: str, language: str
) -> dict[str, Any]:
    return page_chrome_data(
        identity_id,
        document_format(metadata),
        language=language,
        fields=_fields(metadata),
    )


def chrome_css(
    metadata: Mapping[str, str], identity_id: str, language: str, height: int
) -> str:
    """Return the CSS of the two bars, in the identity's ink and rules."""
    data = _data(metadata, identity_id, language)
    ink = _rgb(data["ink_rgb"])
    rule = _rgb(data["rule_rgb"])
    size = round(data["font_pt"] * _PX_PER_PT, 2)
    gap = round(height * 0.025)
    bars = []
    for name, edge, rule_mm in (
        ("header", "top", data["header_rule_mm"]),
        ("footer", "bottom", data["footer_rule_mm"]),
    ):
        line = (
            f"border-{'bottom' if name == 'header' else 'top'}: "
            f"{round(rule_mm * _PX_PER_MM, 2)}px solid {rule};"
            if rule_mm
            else ""
        )
        bars.append(
            f"html.print-pdf .epy-chrome-{name} {{ position: absolute; "
            f"left: {gap}px; right: {gap}px; {edge}: {gap // 2}px; "
            f"display: flex; justify-content: space-between; "
            f"font-size: {size}px; color: {ink}; {line} "
            "z-index: 5; pointer-events: none; }\n"
        )
    return (
        "html.print-pdf .pdf-page { position: relative !important; }\n"
        + "".join(bars)
    )


def chrome_script(
    metadata: Mapping[str, str], identity_id: str, language: str
) -> str:
    """Return the script that stamps the bars on every printed slide."""
    data = _data(metadata, identity_id, language)
    payload = {
        "first": data["first_page"],
        "header": [data["header"][slot] for slot in SLOTS],
        "footer": [data["footer"][slot] for slot in SLOTS],
    }
    return (
        "window._epyChrome = function () {\n"
        f"  var d = {json.dumps(payload)};\n"
        "  var pages = document.querySelectorAll('.pdf-page');\n"
        "  pages.forEach(function (page, i) {\n"
        "    if (i === 0 && d.first === 'none') return;\n"
        "    ['header', 'footer'].forEach(function (name) {\n"
        "      var bar = document.createElement('div');\n"
        "      bar.className = 'epy-chrome-' + name;\n"
        "      d[name].forEach(function (text) {\n"
        "        var span = document.createElement('span');\n"
        "        span.textContent = text.split('{page}').join(i + 1)\n"
        "          .split('{pages}').join(pages.length);\n"
        "        bar.appendChild(span);\n"
        "      });\n"
        "      page.appendChild(bar);\n"
        "    });\n"
        "  });\n"
        "};\n"
    )


def chrome_hook() -> str:
    """Return the line that runs the stamp when reveal builds the pages."""
    return "    deck.on('pdf-ready', function () { window._epyChrome(); });\n"
