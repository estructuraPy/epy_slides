"""Suite diagram blocks in a deck: expanded by the owner, no renderer here."""

from __future__ import annotations

from pathlib import Path

import pytest
from epy_export.epy_suite_connect import DiagramError, diagram_owner

from epy_slides._core import _diagram_blocks as blocks
from epy_slides._core import _themes as themes
from epy_slides.epy_suite_connect._adapters import docs_bridge

KIND = diagram_owner().diagram_kinds()[0]


def _deck(kind: str = KIND) -> str:
    sample = diagram_owner().diagram_sample(kind, "en")
    return f"## One\n\n```{kind}\n{sample}\n```\n"


def test_document_language_prefers_the_front_matter_key() -> None:
    assert blocks.document_language({"lang": "es"}) == "es"


def test_document_language_ignores_an_unknown_code(monkeypatch) -> None:
    monkeypatch.setattr(blocks.i18n, "current_language", lambda: "en")
    assert blocks.document_language({"lang": "fr"}) == "en"


def test_a_published_identity_draws_itself() -> None:
    assert blocks.drawing_identity("classic") == "classic"


def test_a_user_theme_is_drawn_with_the_default_identity() -> None:
    assert blocks.drawing_identity("my own") == themes.DEFAULT_THEME_ID


def test_html_route_replaces_the_fence_by_the_owners_figure() -> None:
    out = blocks.expand_for_html(_deck(), "corporate", "en")
    assert "```" + KIND not in out
    assert "epy-diagram" in out


def test_html_route_names_the_line_of_a_rejected_block() -> None:
    with pytest.raises(DiagramError, match="line 3"):
        blocks.expand_for_html(
            f"## One\n\n```{KIND}\n\n```\n", "corporate", "en"
        )


def test_a_deck_without_a_fence_is_returned_unchanged() -> None:
    assert blocks.expand_for_html("## One\n\ntext", "corporate", "en") == (
        "## One\n\ntext"
    )


def test_ordinary_code_is_left_alone() -> None:
    code = "## One\n\n```python\nx = 1\n```\n"
    assert blocks.expand_for_html(code, "corporate", "en") == code


def test_without_the_owner_the_source_is_unchanged(monkeypatch) -> None:
    monkeypatch.setattr(docs_bridge, "epy_docs_available", lambda: False)
    assert blocks.expand_for_html(_deck(), "corporate", "en") == _deck()
    assert blocks.expand_for_pptx(_deck(), "corporate", "en", Path(".")) == (
        _deck()
    )


def test_pptx_route_swaps_the_fence_for_the_owners_png(tmp_path: Path) -> None:
    out = blocks.expand_for_pptx(_deck(), "corporate", "en", tmp_path)
    picture = tmp_path / "diagram_1.png"
    assert picture.is_file()
    assert picture.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert f"![]({picture.as_posix()})" in out
    assert "```" + KIND not in out


MERMAID_FLOW = "flowchart LR\n  A[Start] --> B[End]"


@pytest.mark.parametrize("form", ["mermaid", "nomnoml"])
def test_an_unknown_fence_is_refused_by_name_never_rewritten(
    form: str, tmp_path: Path
) -> None:
    deck = f"## One\n\n```{form}\n{MERMAID_FLOW}\n```\n"
    with pytest.raises(DiagramError, match=f"line 3.*unknown.*{form}"):
        blocks.refuse_unknown_fences(deck)
    with pytest.raises(DiagramError, match=form):
        blocks.expand_for_html(deck, "corporate", "en")
    with pytest.raises(DiagramError, match=form):
        blocks.expand_for_pptx(deck, "corporate", "en", tmp_path)


def test_the_catalogue_of_kinds_is_the_owners_with_class_er_and_pie() -> None:
    kinds = diagram_owner().diagram_kinds()
    assert {"class", "er", "pie"} <= set(kinds)
    deck = _deck("pie")
    assert "epy-diagram" in blocks.expand_for_html(deck, "corporate", "en")
