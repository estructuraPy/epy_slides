"""Bridge module between epy_slides and the optional epy_docs package.

Independence contract
---------------------
This is the **only** module in epy_slides that may reference
``epy_docs``, and it does not reach it directly: ``epy_export`` owns the
engine catalogue, the availability route and the render, and this module
is the thin layer that speaks this application's vocabulary to it.

What it produces, and why that is not a deck. ePy Docs builds reports,
papers, books and notebooks -- it does not build slides. Rendering a
deck through it yields the deck's CONTENT as a document, which is the
handout, not the presentation. That is the second rendering option this
editor offers, and the reason it is offered beside the deck exports
rather than among them.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from epy_export.epy_suite_connect import (
    DOCUMENT_TYPES,
    BackendUnavailableError,
    EngineUnavailableError,
    RenderOptions,
    appearances,
    load_backend,
    read_identity,
    render,
)
from epy_export.epy_suite_connect import docs_asset as _shared_docs_asset
from epy_export.epy_suite_connect import (
    engine_available as available,
)

ENGINE_ID = "docs"
"""The engine this bridge speaks for, as the shared catalogue names it."""

IDENTITY_DOOR = "epy_docs.epy_suite_connect"
"""The door through which ePy Docs publishes the layout identities."""

# One condition, one name, matching the rest of the family: a caller
# cannot know which of two unrelated exception types to catch, so it
# catches one and the other escapes into a dialog unhandled.
BridgeUnavailableError = EngineUnavailableError


def epy_docs_available() -> bool:
    """Return whether this machine can render through epy_docs.

    Asks the shared route, which answers about the MACHINE rather than
    about this process's import path: inside the frozen bundle the
    engine can never be imported, and ePy Studio publishes the
    interpreter that carries it.

    Returns:
        Whether the engine can be reached. Nothing is imported and no
        subprocess is started, so this stays cheap enough to build a
        menu with.
    """
    return available(ENGINE_ID)


def list_layouts() -> list[str]:
    """Return the layout names this family publishes.

    Returns:
        The nine names, in the family's own order.
    """
    return list(appearances())


@dataclass(frozen=True)
class FontFiles:
    """The files of one font role, as the identity door resolved them.

    Attributes:
        family: CSS family name of the role's font.
        faces: Catalogue style (``regular``, ``bold``, ``italic``,
            ``bold_italic``) to the verified font file.
    """

    family: str
    faces: Mapping[str, Path]


@dataclass(frozen=True)
class LayoutIdentity:
    """One identity as its owner publishes it: layout and resolved fonts.

    Attributes:
        layout_id: The identity id.
        layout: The validated, frozen layout mapping (palette, fonts,
            type scale, headings, callouts, cover...).
        fonts: Font role (``heading``, ``body``, ``table``, ``code``...)
            to its resolved files.
    """

    layout_id: str
    layout: Mapping[str, Any]
    fonts: Mapping[str, FontFiles]


def _identity_door(layout_id: str) -> Any:
    """Load the identity door of ePy Docs, naming the identity wanted.

    Raises:
        BridgeUnavailableError: Naming what is missing, when ePy Docs
            cannot be reached.
    """
    try:
        return load_backend(
            IDENTITY_DOOR, why="read the slide identity (layout and fonts)"
        )
    except BackendUnavailableError as err:
        raise BridgeUnavailableError(
            f"ePy Docs is required: it is the only owner of the slide "
            f"identities and {layout_id!r} cannot be read without it "
            f"({err}). Install epy_docs, or run inside ePy Studio."
        ) from err


def docs_asset(asset_id: str) -> Path:
    """Return one bundled asset of ePy Docs, resolved by id and hash-verified.

    ePy Docs owns the citation styles (``csl_*``); this package carries none.

    Args:
        asset_id: An id of the owner's asset catalogue, e.g. ``csl_ieee``.

    Returns:
        The absolute path of the file.

    Raises:
        BridgeUnavailableError: Naming what is missing, when ePy Docs
            cannot be reached.
    """
    door = load_backend(IDENTITY_DOOR, why=f"resolve the asset {asset_id!r}")
    return _shared_docs_asset(door, asset_id)


def load_identity(layout_id: str) -> LayoutIdentity:
    """Read one identity from ePy Docs, the only owner of the layouts.

    Args:
        layout_id: An id from :func:`list_layouts`.

    Returns:
        The identity, with every font role resolved to catalogue files.

    Raises:
        BridgeUnavailableError: Naming what is missing, when ePy Docs
            cannot be reached.
    """
    return read_identity(
        _identity_door(layout_id), layout_id, LayoutIdentity, FontFiles
    )


def list_document_types() -> list[str]:
    """Return the document kinds the generic writer can build.

    Returns:
        The kinds, in the family's own order.
    """
    return list(DOCUMENT_TYPES)


def render_document(
    source_path: Path,
    layout: str,
    document_type: str,
    output_dir: Path,
    pdf: bool,
    html: bool,
    docx: bool = False,
) -> list[Path]:
    """Render ``source_path`` through epy_docs and return what it made.

    Args:
        source_path: Absolute path to the deck source.
        layout: Layout name as returned by :func:`list_layouts`.
        document_type: Document kind as returned by
            :func:`list_document_types`.
        output_dir: Directory for the output; created when absent.
        pdf: When ``True``, request PDF output.
        html: When ``True``, request HTML output.
        docx: When ``True``, request Word (.docx) output.

    Returns:
        One path per format produced. Each is checked to exist before
        this returns: the engine reports success and writes nothing when
        Quarto is missing, so its own answer is not evidence.

    Raises:
        BridgeUnavailableError: When the engine cannot be reached.
        RenderFailedError: When it ran and produced nothing sound.
        ValueError: When no format was asked for, or the layout or the
            document kind is not one the family publishes.

    Note:
        ``source_kind`` is ``"markdown"``: a deck is Markdown with slide
        syntax, not a Quarto document with executable cells. Declared
        rather than guessed from the suffix, because the two entry
        points are different methods on the writer and guessing gives
        one of them the wrong reader.
    """
    if not epy_docs_available():
        # Said here rather than left to the dispatcher. Its message is
        # right for a caller ("install it, or choose another engine")
        # and wrong for a reader: this engine is not something you
        # install, it is something you buy.
        raise BridgeUnavailableError(
            "ePy Docs is not available on this machine. It is a "
            "commercial add-on by ANM Ingenieria "
            "(https://www.anmingenieria.com/)"
        )
    formats = [
        name
        for name, wanted in (("pdf", pdf), ("html", html), ("docx", docx))
        if wanted
    ]
    return render(
        source_path,
        output_dir,
        engine_id=ENGINE_ID,
        formats=formats,
        options=RenderOptions(
            appearance=layout,
            document_type=document_type,
            source_kind="markdown",
        ),
    )


def latex_symbol_categories(language: str) -> tuple[Any, ...]:
    """Return the LaTeX symbol palette, owned and named by ePy Docs.

    Args:
        language: ``"es"`` or ``"en"``.

    Returns:
        The owner's ``SymbolCategory`` entries (id, name, symbols).

    Raises:
        BridgeUnavailableError: When ePy Docs cannot be reached.
    """
    try:
        door = load_backend(IDENTITY_DOOR, why="read the LaTeX symbol palette")
    except BackendUnavailableError as err:
        raise BridgeUnavailableError(
            f"ePy Docs is required: it owns the LaTeX symbol palette ({err})."
        ) from err
    return tuple(door.latex_symbol_categories(language))


def write_diagram_png(
    kind: str, source: str, identity_id: str, language: str, path: Path
) -> Path:
    """Draw one suite diagram to a PNG file through the ePy Docs door.

    PowerPoint has no diagram engine, so the deck export places the
    owner's drawing as a picture. The owner draws it; nothing here
    renders.

    Args:
        kind: A diagram kind the owner publishes.
        source: The diagram source.
        identity_id: The identity the drawing is themed with.
        language: ``"es"`` or ``"en"``.
        path: The ``.png`` file to write.

    Returns:
        ``path``.

    Raises:
        BridgeUnavailableError: When ePy Docs cannot be reached.
    """
    try:
        door = load_backend(IDENTITY_DOOR, why="draw a diagram as a picture")
    except BackendUnavailableError as err:
        raise BridgeUnavailableError(
            f"ePy Docs is required to draw {kind!r} diagrams ({err})."
        ) from err
    return door.diagram_write(kind, source, identity_id, language, path)
