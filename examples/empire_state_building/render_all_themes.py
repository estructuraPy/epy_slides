"""Render ``empire_state_building.md`` once per epy_slides identity.

From the single Markdown deck, each identity is exported to three formats
through the public API only (:class:`epy_slides.deck.SlideDeck`):

  * **HTML** - a standalone reveal.js slideshow (arrow-key navigation,
    F for full screen, S for speaker notes).
  * **PPTX** - PowerPoint written in process, carrying the identity's colours and
    fonts.
  * **PDF**  - reveal.js print mode, one slide per landscape page, with the
    document metadata and the grayscale watermark stamped in.

Run it from this directory::

    python render_all_themes.py            # every identity
    python render_all_themes.py corporate  # a single identity

Output lands in ``_render/themes/`` (git-ignored). The PDF step drives Qt
WebEngine, so it needs a display or an offscreen Qt platform
(``QT_QPA_PLATFORM=offscreen``).
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

import epy_export

from epy_slides.deck import SlideDeck

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "_render" / "themes"

# (output suffix, source file): the base .md is English, _es is Spanish; the
# example ships both languages and every identity is rendered in each one.
LANGS: tuple[tuple[str, Path], ...] = (
    ("", ROOT / "empire_state_building.md"),
    ("_es", ROOT / "empire_state_building_es.md"),
)


def render_all(
    out_dir: Path,
    theme_ids: Iterable[str],
    sources: Sequence[tuple[str, Path]],
    stem: str = "empire_state",
) -> list[Path]:
    """Export every source in every identity to HTML, PPTX and PDF.

    Args:
        out_dir: Folder the files are written to (created when missing).
        theme_ids: Identity ids to render.
        sources: ``(file suffix, Markdown path)`` pairs, one per language.
        stem: File-name prefix of every output.

    Returns:
        The written paths, in render order.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for theme_id in list(theme_ids):
        for suffix, source in sources:
            deck = SlideDeck.from_file(source, theme=theme_id)
            base = out_dir / f"{stem}_{theme_id}{suffix}"
            print(f"=== {theme_id}{suffix or ' (en)'} ===")
            for path in (
                deck.to_html(base.with_suffix(".html")),
                deck.to_pptx(base.with_suffix(".pptx")),
                deck.to_pdf(base.with_suffix(".pdf")),
            ):
                print(f"  {path.name}  ({path.stat().st_size:,} bytes)")
                written.append(path)
    return written


def main(argv: Sequence[str]) -> int:
    """Render the example; ``argv`` may name one identity."""
    theme_ids = [argv[0]] if argv else list(epy_export.appearances())
    render_all(OUT_DIR, theme_ids, LANGS)
    print("\nAll identities rendered.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
