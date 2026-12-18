"""The shipped examples must keep running: an example that rots is a lie."""

from __future__ import annotations

import ast
import importlib.util
import zipfile
from pathlib import Path
from types import ModuleType

import fitz
import pytest

EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "empire_state_building"
    / "render_all_themes.py"
)

TINY = "---\ntitle: Tiny\n---\n\n## One slide\n\n- a point\n"


@pytest.fixture(scope="module")
def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("esb_example", EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def tiny_source(tmp_path: Path) -> Path:
    source = tmp_path / "tiny.md"
    source.write_text(TINY, encoding="utf-8")
    return source


def test_the_example_reaches_the_library_only_through_public_doors() -> None:
    tree = ast.parse(EXAMPLE.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert imported & {"epy_slides.deck", "epy_export"} == {
        "epy_slides.deck",
        "epy_export",
    }
    private = {
        name
        for name in imported
        if name.startswith("epy_slides")
        and any(part.startswith("_") for part in name.split("."))
    }
    assert not private
    assert "sys.path" not in EXAMPLE.read_text(encoding="utf-8").replace(
        "sys.argv", ""
    )


def test_render_all_writes_html_pptx_and_pdf(
    example: ModuleType, tiny_source: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    written = example.render_all(out, ["minimal"], [("", tiny_source)])
    assert [p.suffix for p in written] == [".html", ".pptx", ".pdf"]
    assert all(p.stat().st_size > 0 for p in written)
    html, pptx, pdf = written
    assert "One slide" in html.read_text(encoding="utf-8")
    with zipfile.ZipFile(pptx) as archive:
        names = archive.namelist()
    assert any(n.startswith("ppt/slides/slide") for n in names)
    with fitz.open(str(pdf)) as doc:
        assert doc.page_count >= 1


def test_main_renders_the_named_identity(
    example: ModuleType,
    tiny_source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(example, "OUT_DIR", tmp_path / "themes")
    monkeypatch.setattr(example, "LANGS", (("_es", tiny_source),))
    assert example.main(["minimal"]) == 0
    assert (tmp_path / "themes" / "empire_state_minimal_es.pdf").is_file()


def test_main_without_an_argument_covers_every_identity(
    example: ModuleType,
    tiny_source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import epy_export

    seen: list[str] = []

    def fake_render(out_dir, theme_ids, sources, stem="empire_state"):
        seen.extend(theme_ids)
        return []

    monkeypatch.setattr(example, "render_all", fake_render)
    assert example.main([]) == 0
    assert seen == list(epy_export.appearances())
