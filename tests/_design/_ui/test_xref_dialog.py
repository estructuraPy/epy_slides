from __future__ import annotations

import pytest
from epy_export.epy_suite_connect import Label, bibtex
from PySide6.QtWidgets import QApplication

from epy_slides._design._ui.xref_dialog import CrossRefDialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_crossref_dialog_shows_citations(qapp):
    entries = [
        bibtex.BibEntry(
            key="navarro2020",
            type="article",
            author="Navarro, Angel",
            year="2020",
            title="Seismic assessment",
        )
    ]
    labels = [Label(kind="cite", name=e.key) for e in entries]
    bib_lookup = {e.key: e for e in entries}
    dlg = CrossRefDialog(labels, bib_lookup=bib_lookup)
    assert dlg.list_widget.count() == 1
    item_text = dlg.list_widget.item(0).text()
    assert "navarro2020" in item_text


def test_crossref_dialog_filter(qapp):
    entries = [
        bibtex.BibEntry(
            key="navarro2020", type="article",
            author="Navarro, Angel", year="2020", title="X",
        ),
        bibtex.BibEntry(
            key="doe2021", type="book",
            author="Doe, John", year="2021", title="Y",
        ),
    ]
    labels = [Label(kind="cite", name=e.key) for e in entries]
    bib_lookup = {e.key: e for e in entries}
    dlg = CrossRefDialog(labels, bib_lookup=bib_lookup)
    dlg.filter_edit.setText("navarro")
    assert dlg.list_widget.count() == 1
    assert "navarro2020" in dlg.list_widget.item(0).text()


def test_crossref_dialog_selected_label(qapp):
    entries = [
        bibtex.BibEntry(
            key="navarro2020", type="article",
            author="Navarro, Angel", year="2020", title="X",
        ),
    ]
    labels = [Label(kind="cite", name=e.key) for e in entries]
    bib_lookup = {e.key: e for e in entries}
    dlg = CrossRefDialog(labels, bib_lookup=bib_lookup)
    dlg.list_widget.setCurrentRow(0)
    label = dlg.selected_label()
    assert label is not None
    assert label.name == "navarro2020"
    assert label.kind == "cite"


def test_crossref_non_citation_label_shows_kind(qapp):
    labels = [Label(kind="fig", name="fig-1")]
    dlg = CrossRefDialog(labels)
    assert dlg.list_widget.count() == 1
    text = dlg.list_widget.item(0).text()
    assert "fig-1" in text


def test_crossref_selected_label_none_when_empty(qapp):
    dlg = CrossRefDialog([])
    dlg.list_widget.setCurrentRow(-1)
    assert dlg.selected_label() is None


def test_crossref_cite_without_bib_entry_uses_key(qapp):
    # A cite label with no matching bib entry shows the @key fallback.
    labels = [Label(kind="cite", name="ghost2020")]
    dlg = CrossRefDialog(labels, bib_lookup={})
    text = dlg.list_widget.item(0).text()
    assert "@ghost2020" in text


def test_crossref_dialog_filter_with_no_match_empties_the_list(qapp):
    labels = [Label(kind="cite", name="navarro2020")]
    dlg = CrossRefDialog(labels)
    dlg.filter_edit.setText("zzz-no-such-label")
    assert dlg.list_widget.count() == 0


def test_crossref_dialog_empty_filter_shows_every_label(qapp):
    labels = [Label(kind="fig", name="fig-1"), Label(kind="fig", name="fig-2")]
    dlg = CrossRefDialog(labels)
    dlg.filter_edit.setText("fig-1")
    assert dlg.list_widget.count() == 1
    dlg.filter_edit.setText("  ")
    assert dlg.list_widget.count() == 2
