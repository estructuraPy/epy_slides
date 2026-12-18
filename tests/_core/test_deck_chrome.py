"""The identity's header and footer stamped on every printed slide."""

from __future__ import annotations

import json

import pytest

from epy_slides._core import _deck_chrome

FRONT = {
    "title": "Deck",
    "lang": "en",
    "brand": "ACME",
    "project-code": "PRJ-001",
    "short-title": "Short",
}


def test_the_aspect_ratio_picks_the_document_profile():
    assert _deck_chrome.document_format({}) == "slides"
    assert _deck_chrome.document_format({"aspect-ratio": "16:9"}) == "slides"
    assert _deck_chrome.document_format({"aspect-ratio": "4:3"}) == "slides_43"


def test_front_matter_keys_become_the_slot_tokens():
    assert _deck_chrome._fields({"project-code": "P", "brand": "B"}) == {
        "project_code": "P",
        "brand": "B",
    }


def test_the_script_carries_the_folio_template_and_the_silent_first_page():
    script = _deck_chrome.chrome_script(FRONT, "corporate", "en")
    payload = json.loads(
        script.split("var d = ", 1)[1].split(";\n", 1)[0]
    )
    assert payload["first"] == "none"
    assert payload["footer"] == ["Short", "", "{page} of {pages}"]
    assert "window._epyChrome" in script


def test_the_css_draws_the_two_bars_in_the_identity_ink():
    css = _deck_chrome.chrome_css(FRONT, "corporate", "en", 540)
    assert ".epy-chrome-header" in css and ".epy-chrome-footer" in css
    assert "#636466" in css  # the corporate ink
    assert "border-bottom" in css  # the corporate header rule


def test_an_identity_without_rules_draws_none():
    css = _deck_chrome.chrome_css(FRONT, "minimal", "en", 540)
    assert "border-" not in css


def test_a_missing_token_field_is_refused_by_the_owner_by_name():
    with pytest.raises(Exception, match="short_title"):
        _deck_chrome.chrome_script({"lang": "en"}, "corporate", "en")


def test_the_hook_runs_the_stamp_when_reveal_builds_the_pages():
    assert "pdf-ready" in _deck_chrome.chrome_hook()
    assert "_epyChrome" in _deck_chrome.chrome_hook()
