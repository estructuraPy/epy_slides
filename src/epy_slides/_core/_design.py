"""Theme-driven design components shared by slides, documents and papers.

A single :func:`design_css` produces the CSS for a small vocabulary of
composition components — lead text, accents, badges, cards, big stats,
timelines and agendas — all derived from the active theme's ``css_vars`` so
the look stays coordinated with the rest of the deck. The ``scope`` selector
prefix lets the same definitions style a reveal.js deck (``".reveal "``) or a
flowing document (``""`` / ``".doc-content "``).

:func:`design_block` returns the authoring skeleton for each component, so the
three sibling apps (slides, reports, paper) expose exactly the same insert
options from one source of truth — only the output format differs.

Markup vocabulary (Pandoc fenced divs / bracketed spans):

* ``::: {.card} … :::`` — a bordered card; group several in ``::: {.cards}``.
* ``::: {.stat}`` with ``**NUMBER**`` then a label — a big number with a
  caption; group several in ``::: {.stats}``.
* ``[text]{.badge}`` — a pill badge.
* ``::: {.timeline}`` over a bullet list — a vertical timeline.
* ``::: {.agenda}`` over a list — a numbered agenda.
* ``[text]{.lead}`` / ``[text]{.muted}`` — emphasised / dimmed text.
"""

from __future__ import annotations

from epy_export.epy_suite_connect import (
    BASE_DESIGN_BLOCKS,
    DISCLOSURE_KINDS,
    DISCLOSURE_PRESETS,
    DesignBlockError,
    design_block_labels,
    design_document_css,
    disclosure_block,
)
from epy_export.epy_suite_connect import design_block as _design_block
from epy_export.epy_suite_connect import design_css as _design_css

from epy_slides._core import _treatments
from epy_slides._core._themes_base import Theme

__all__ = [
    "DESIGN_BLOCKS",
    "DESIGN_BLOCK_LABELS",
    "DISCLOSURE_PRESETS",
    "DISCLOSURE_KINDS",
    "DesignBlockError",
    "design_block",
    "disclosure_block",
    "design_css",
    "document_css",
]

#: The design blocks this application publishes.
DESIGN_BLOCKS: tuple[str, ...] = BASE_DESIGN_BLOCKS

#: Their labels, in order.
DESIGN_BLOCK_LABELS: dict[str, str] = design_block_labels(DESIGN_BLOCKS)

#: The component CSS sections a deck is styled with.
_SECTIONS = ("components", "disclosure")


def design_block(kind: str) -> tuple[str, str]:
    """Return ``(markdown_skeleton, select_token)`` for a design block.

    Raises:
        DesignBlockError: Naming the blocks, when ``kind`` is not one.
    """
    return _design_block(kind, DESIGN_BLOCKS)


def design_css(theme: Theme, *, scope: str = "") -> str:
    """Return theme-driven component CSS, every selector prefixed by ``scope``.

    The big figures are scaled by the figure scale of the theme's slide
    treatment.

    Raises:
        ThemeDeclarationError: Naming the theme and the variable, when the
            theme does not declare a colour or font the components need.
    """
    return _design_css(
        theme.css_vars,
        theme.id,
        scope=scope,
        sections=_SECTIONS,
        stat_scale=_treatments.treatment(theme.treatment)["figure"]["scale"],
    )


def document_css(theme: Theme) -> str:
    """Theme ``:root`` vars + ``--epy-*`` aliases + component CSS.

    Used as the document's theme stylesheet so flowing documents pick up
    the same design components as the slide decks, and the diagram engines
    (which read ``--epy-*``) inherit the document palette.
    """
    return design_document_css(theme.css_vars, theme.id, sections=_SECTIONS)
