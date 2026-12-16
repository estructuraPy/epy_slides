"""Suite diagram blocks inside a deck: found, validated and drawn by the owner.

The diagram vocabulary (kinds, syntax, names, theme, drawing) has one owner,
``epy_docs``, reached through ``epy_export.epy_suite_connect``. A deck holds a
fenced block per diagram (a flowchart, a timeline, a Gantt ...); the HTML
route replaces it with the owner's static HTML and the PowerPoint route with
the owner's PNG. This module carries no renderer and no vocabulary.
"""

from __future__ import annotations

import re
from pathlib import Path

from epy_export.epy_suite_connect import (
    DiagramError,
    expand_diagram_blocks,
    find_diagram_blocks,
    identity_ids,
)

from epy_slides._core import _i18n as i18n
from epy_slides.epy_suite_connect._adapters import docs_bridge

__all__ = [
    "document_language",
    "drawing_identity",
    "expand_for_html",
    "expand_for_pptx",
    "route_legacy_fences",
]

MERMAID = "mermaid"
"""The fence language of the old browser-side route."""
NOMNOML = "nomnoml"
"""The fence language of a notation the owner does not draw."""

_FENCE_OPEN_RE = re.compile(r"^[ \t]*`{3,}", re.MULTILINE)


def document_language(metadata: dict[str, str]) -> str:
    """Return the language the deck's diagrams are labelled in.

    The deck's ``lang:`` front-matter key when it is ``es`` or ``en``,
    otherwise the language of the interface.
    """
    declared = (metadata.get("lang") or "").strip().lower()
    return declared if declared in {"es", "en"} else i18n.current_language()


def drawing_identity(theme_id: str | None) -> str:
    """Return the identity a theme's diagrams are drawn with.

    A theme the owner publishes is its own identity; a user-made theme, or
    none, has no identity of its own and is drawn with the default one.
    """
    from epy_slides._core._themes import (
        DEFAULT_THEME_ID,  # noqa: PLC0415 - loads Qt
    )

    if theme_id is not None and theme_id in identity_ids():
        return theme_id
    return DEFAULT_THEME_ID


def route_legacy_fences(source: str) -> str:
    """Rewrite the old ``mermaid`` fences as the owner's kinds.

    The language of a ``mermaid`` fence is not a kind: the owner decides
    the kind from the source (``diagram_kind_of``) and the fence is
    rewritten with that kind, so the owner draws it. There is no second
    vocabulary and no browser-side engine.

    Raises:
        DiagramError: Naming the line of a ``nomnoml`` fence (write it as a
            ``class`` diagram), or of a ``mermaid`` fence the owner cannot
            place (the message of the owner says why).
    """
    from epy_export.epy_suite_connect import diagram_owner  # noqa: PLC0415

    owner = diagram_owner()
    blocks = find_diagram_blocks(source, (MERMAID, NOMNOML))
    out: list[str] = []
    cursor = 0
    for block in blocks:
        if block.kind == NOMNOML:
            raise DiagramError(
                f"line {block.line}: a nomnoml diagram is not drawn; "
                "write it as a class diagram (a ```class fence)"
            )
        try:
            kind = owner.diagram_kind_of(block.source)
        except ValueError as error:
            raise DiagramError(f"line {block.line}: {error}") from error
        out.append(source[cursor : block.start])
        out.append(f"```{kind}\n{block.source}\n```")
        cursor = block.end
    out.append(source[cursor:])
    return "".join(out)


def _has_fence(source: str) -> bool:
    """Return whether ``source`` holds any fenced block at all."""
    return _FENCE_OPEN_RE.search(source) is not None


def expand_for_html(source: str, theme_id: str | None, language: str) -> str:
    """Replace every suite diagram block by the owner's static HTML.

    A deck with no fenced block, or a machine without the owner installed,
    is returned unchanged: with no owner there is no vocabulary, so no fence
    can be told apart from ordinary code.

    Raises:
        DiagramError: Naming the line and kind of a block the owner rejects.
    """
    if not _has_fence(source) or not docs_bridge.epy_docs_available():
        return source
    from epy_export.epy_suite_connect import diagram_owner  # noqa: PLC0415

    return expand_diagram_blocks(
        route_legacy_fences(source),
        diagram_owner(),
        drawing_identity(theme_id),
        language,
    )


def expand_for_pptx(
    source: str, theme_id: str | None, language: str, folder: Path
) -> str:
    """Replace every suite diagram block by a PNG drawn in ``folder``.

    Same availability rule as :func:`expand_for_html`.

    Raises:
        DiagramError: When the owner rejects a block.
    """
    if not _has_fence(source) or not docs_bridge.epy_docs_available():
        return source
    from epy_export.epy_suite_connect import diagram_owner  # noqa: PLC0415

    source = route_legacy_fences(source)
    blocks = find_diagram_blocks(source, diagram_owner().diagram_kinds())
    out: list[str] = []
    cursor = 0
    for number, block in enumerate(blocks, start=1):
        png = folder / f"diagram_{number}.png"
        docs_bridge.write_diagram_png(
            block.kind, block.source, drawing_identity(theme_id), language, png
        )
        out.append(source[cursor : block.start])
        out.append(f"![]({png.as_posix()})")
        cursor = block.end
    out.append(source[cursor:])
    return "".join(out)
