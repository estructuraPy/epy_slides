from __future__ import annotations

import importlib

import pytest

import epy_slides
from epy_slides.epy_suite_connect import get_suite_info


def test_get_suite_info_reports_package_identity():
    info = get_suite_info()
    assert info["pkg"] == "epy_slides"
    assert info["version"] == epy_slides.__version__


def test_get_suite_info_carries_the_author_through():
    """This test recorded a defect and now records its fix.

    ``epy_slides`` declared ``__version__`` but never ``__author__``, so the
    contract fell to its own ``getattr(_pkg, "__author__", "")`` default and
    this library was an entry in the cross-suite registry with NO author --
    while epy_steel, epy_concrete, epy_masonry and epy_units all declare one.
    An unattributed entry sends a reader of a signed report to nobody.

    Read from the package rather than restated here: a literal would agree
    with itself forever and drift from the build silently.
    """
    info = get_suite_info()
    assert info["author"] == epy_slides.__author__
    assert info["author"].strip(), "an empty author is an unattributed entry"


def test_get_suite_info_returns_plain_dict_with_expected_keys():
    info = get_suite_info()
    assert isinstance(info, dict)
    assert set(info) == {"pkg", "version", "author"}


def test_door_versions_round_trip_a_kepy_store(tmp_path):
    """The shared ``kepy_*`` names version one document end to end."""
    from epy_export.epy_suite_connect import (
        kepy_content,
        kepy_diff,
        kepy_restore,
        kepy_version_diff,
        kepy_versions,
    )
    from epy_kepygit import KepyGit

    db = tmp_path / "p.kepy"
    with KepyGit(db) as git:
        git.commit("doc", "A\n\nB", author="Ana")
        git.commit("doc", "A\n\nC", author="Ana")
    assert [v["version"] for v in kepy_versions(db, "doc")] == [1, 2]
    assert kepy_content(db, "doc", 1) == "A\n\nB"
    assert "+C" in kepy_diff(db, "doc", 1, 2)
    assert "-B" in kepy_version_diff(db, "doc", 2)
    assert kepy_restore(db, "doc", 1, author="Ana") == 3


def test_door_templates_are_namespaced_by_this_app(tmp_path):
    """The shared template store takes this app's name, not a local copy."""
    from epy_export.epy_suite_connect import (
        delete_template,
        list_templates,
        load_template,
        save_template,
    )

    save_template("epy_slides", "House", {"theme": "minimal"}, tmp_path)
    assert list_templates("epy_slides", tmp_path) == ["House"]
    assert load_template("epy_slides", "House", tmp_path) == {
        "theme": "minimal"
    }
    delete_template("epy_slides", "House", tmp_path)
    assert list_templates("epy_slides", tmp_path) == []


@pytest.mark.parametrize(
    ("name", "module"),
    [
        ("SlideDeck", "epy_slides.deck"),
    ],
)
def test_door_publishes_the_entry_point_the_library_defines(name, module):
    door = importlib.import_module("epy_slides.epy_suite_connect")
    defined = getattr(importlib.import_module(module), name)
    assert getattr(door, name) is defined


def test_door_rejects_an_unknown_name():
    door = importlib.import_module("epy_slides.epy_suite_connect")
    missing = "not_a_published_name"
    with pytest.raises(AttributeError):
        getattr(door, missing)


def test_the_version_history_is_the_one_epy_export_publishes():
    import epy_export.epy_suite_connect as export_door

    from epy_slides import epy_suite_connect as connect

    assert connect.versions is export_door.kepy_versions
    assert connect.content is export_door.kepy_content
    assert connect.diff is export_door.kepy_diff
    assert connect.restore is export_door.kepy_restore
    assert connect.version_diff is export_door.kepy_version_diff


def test_shipped_fixes_name_a_literal_present_in_their_module() -> None:
    from pathlib import Path

    import epy_slides
    from epy_slides.epy_suite_connect import SHIPPED_FIXES

    assert SHIPPED_FIXES
    root = Path(epy_slides.__file__).parent
    for fix in SHIPPED_FIXES:
        files = root.rglob(f"{fix['module']}.py")
        sources = [p.read_text(encoding="utf-8") for p in files]
        assert any(fix["literal"] in text for text in sources), fix
