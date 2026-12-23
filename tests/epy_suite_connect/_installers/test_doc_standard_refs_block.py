"""No tracked text of the library names a withdrawn standard family.

The owner's rule: a withdrawn standard family appears NOWHERE in the suite.
The ONLY places that may name it are the withdrawn-series guard data and the
block that reads it, because that list is what detects a return. The family
names are read from that data (the leading token of each series id), so this
test carries no name of its own.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_PACKAGING = (  # central suite campaign scripts
    _ROOT.parent
    / "_coordination"
    / "01_coordinacion-general"
    / "tools"
    / "suite_campaigns"
)
_GUARD_FILES = {
    _PACKAGING / "withdrawn_standard_series.txt",
    _PACKAGING / "doc_standard_refs_block.py",
}
_SCANNED_SUFFIXES = {
    ".md",
    ".ipynb",
    ".py",
    ".epyson",
    ".json",
    ".txt",
    ".toml",
    ".yml",
    ".yaml",
    ".cfg",
}
_SKIPPED_DIRS = {"__pycache__", "_archive", "build", "dist", "node_modules"}


def _withdrawn_family_tokens() -> set[str]:
    """Return the leading token of every series id in the guard data."""
    tokens = set()
    for line in (
        (_PACKAGING / "withdrawn_standard_series.txt")
        .read_text(encoding="utf-8")
        .splitlines()
    ):
        entry = line.split("#", 1)[0].strip()
        if entry:
            tokens.add(entry.split("_", 1)[0])
    return tokens


def _scanned_files() -> list[Path]:
    """Return every text file outside hidden, cache and build folders."""
    files = []
    for path in _ROOT.rglob("*"):
        relative = path.relative_to(_ROOT).parts
        if any(
            part.startswith(".")
            or part in _SKIPPED_DIRS
            or part.endswith(".egg-info")
            for part in relative
        ):
            continue
        if (
            path.is_file()
            and path.suffix in _SCANNED_SUFFIXES
            and path not in _GUARD_FILES
        ):
            files.append(path)
    return files


def test_the_guard_data_declares_at_least_one_family():
    assert _withdrawn_family_tokens()


def test_no_tracked_text_names_a_withdrawn_family():
    tokens = _withdrawn_family_tokens()
    pattern = re.compile(
        r"(?<![A-Za-z0-9])(?:"
        + "|".join(sorted(tokens))
        + r")(?![A-Za-z0-9])",
        re.IGNORECASE,
    )
    offenders = []
    for path in _scanned_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                offenders.append(f"{path.relative_to(_ROOT)}:{number}")
    assert not offenders, offenders


def test_the_scan_catches_a_planted_name():
    token = sorted(_withdrawn_family_tokens())[0]
    pattern = re.compile(
        r"(?<![A-Za-z0-9])(?:" + re.escape(token) + r")(?![A-Za-z0-9])",
        re.IGNORECASE,
    )
    assert pattern.search(f"multi-standard (AISC / {token.upper()} / EN)")
    assert pattern.search(f"{token}_s16_2019")
    assert not pattern.search("iVBORw0K" + token.upper() + "A0fl30")
