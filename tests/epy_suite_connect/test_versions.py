"""Tests for the studio-facing versioning surface."""

from pathlib import Path

from epy_kepygit import KepyGit

from epy_slides.epy_suite_connect import (
    content,
    diff,
    restore,
    version_diff,
    versions,
)


def test_versions_content_diff_and_restore(tmp_path: Path) -> None:
    """Version, content, diff and restore agree on one document."""
    db = tmp_path / "p.kepy"
    with KepyGit(db) as git:
        git.commit("doc", "A\n\nB")
        git.commit("doc", "A\n\nC")
    history = versions(db, "doc")
    assert [item["version"] for item in history] == [1, 2]
    assert content(db, "doc", 1) == "A\n\nB"
    assert "+C" in diff(db, "doc", 1, 2)
    assert "-B" in version_diff(db, "doc", 2)
    assert restore(db, "doc", 1) == 3
    assert content(db, "doc", 3) == "A\n\nB"
