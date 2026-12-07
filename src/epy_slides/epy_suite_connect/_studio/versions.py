"""Versioning and line diffs for the app's kepy store.

The studio-facing surface of ``epy_kepygit``: any SQLite store -- a
``.kepy`` or a ``.db`` -- is versioned the same way, so every viewer
reads the same contract.
"""

from __future__ import annotations

from pathlib import Path

from epy_kepygit import KepyGit

__all__ = [
    "content",
    "diff",
    "restore",
    "version_diff",
    "versions",
]


def versions(db_path: str | Path, path: str) -> list[dict[str, object]]:
    """Return the version history of one document."""
    with KepyGit(db_path) as git:
        return [
            {
                "version": item.version,
                "sha256": item.sha256,
                "created_at": item.created_at,
                "changed": item.changed,
            }
            for item in git.versions(path)
        ]


def content(db_path: str | Path, path: str, version: int) -> str:
    """Return the full text of one version."""
    with KepyGit(db_path) as git:
        return git.content(path, version)


def diff(db_path: str | Path, path: str, before: int, after: int) -> str:
    """Return the git-style line diff between two versions."""
    with KepyGit(db_path) as git:
        return git.diff(path, before, after)


def restore(db_path: str | Path, path: str, version: int) -> int:
    """Append a version with an older version's text; return its number."""
    with KepyGit(db_path) as git:
        return git.restore(path, version).version


def version_diff(db_path: str | Path, path: str, version: int) -> str:
    """Return the stored diff of one version against its parent."""
    with KepyGit(db_path) as git:
        return git.version_diff(path, version)
