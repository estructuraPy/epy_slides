from __future__ import annotations

from epy_slides._core import _snippets as snippets
from epy_slides._core._slide_md import (
    _heading_with_layout,
    _stats_to_table,
    expand_for_pptx,
    expand_for_revealjs,
    simplify_components_for_export,
)

STATS = """\
:::: {.stats}
::: {.stat}
**98%**

[on schedule]{.stat-label}
:::
::: {.stat}
**3**

[open risks]{.stat-label}
:::
::::
"""


CARDS = """\
:::: {.cards}
::: {.card}
#### Strength
Characteristic value.
:::
::: {.card}
#### Stiffness
Within limits.
:::
::::
"""


def test_stats_become_a_pipe_table():
    out = simplify_components_for_export(STATS)
    assert "| **98%** | **3** |" in out
    assert "| on schedule | open risks |" in out
    # The fenced-div wrappers are gone.
    assert "{.stats}" not in out
    assert "{.stat}" not in out


def test_cards_become_bold_titled_blocks():
    out = simplify_components_for_export(CARDS)
    assert "**Strength**" in out
    assert "Characteristic value." in out
    assert "#### Strength" not in out
    assert "{.card}" not in out


def test_timeline_is_unwrapped_to_a_list():
    src = "::: {.timeline}\n- **1929** Excavation\n- **1931** Opening\n:::\n"
    out = simplify_components_for_export(src)
    assert "- **1929** Excavation" in out
    assert "{.timeline}" not in out
    assert ":::" not in out


def test_callouts_and_columns_are_preserved():
    src = (
        "::: {.callout-note title=\"Keep\"}\nBody.\n:::\n\n"
        ":::: {.columns}\n::: {.column width=\"50%\"}\nL\n:::\n"
        "::: {.column width=\"50%\"}\nR\n:::\n::::\n"
    )
    out = simplify_components_for_export(src)
    assert ".callout-note" in out
    assert "{.columns}" in out
    assert '{.column width="50%"}' in out


def test_plain_text_is_unchanged():
    src = "## Title\n\nA paragraph with **bold** and a list:\n\n- one\n- two\n"
    assert simplify_components_for_export(src) == src


def test_image_markdown_includes_width():
    """The formatted snippet carries the chosen width attribute."""
    md = snippets.IMAGE_MARKDOWN.format(
        caption="Beam", path="figures/beam.png", label="3", width="80%"
    )
    assert md == "![Beam](figures/beam.png){#fig-3 width=80%}"
    assert "width=80%" in md


def test_image_markdown_custom_width():
    """A pixel width is passed through unchanged."""
    md = snippets.IMAGE_MARKDOWN.format(
        caption="Plan", path="figures/plan.svg", label="1", width="300px"
    )
    assert "width=300px" in md
    assert md == "![Plan](figures/plan.svg){#fig-1 width=300px}"


def test_layout_directive_adds_class_revealjs():
    out = expand_for_revealjs("## Title\n<!-- layout: two-column -->\n\nx\n")
    assert "<!-- layout:" not in out
    assert ".slide-two-column" in out
    assert out.startswith("## Title {")


def test_centered_layout_adds_center():
    out = expand_for_revealjs("## Q\n<!-- layout: quote -->\n")
    assert ".center" in out
    assert ".slide-quote" in out


def test_orphan_directive_dropped():
    out = expand_for_revealjs("<!-- layout: blank -->\n\ntext\n")
    assert "layout:" not in out
    assert "text" in out


def test_pptx_section_promoted_to_h1():
    out = expand_for_pptx("## Intro\n<!-- layout: section -->\n")
    first = out.splitlines()[0]
    assert first.startswith("# ")
    assert not first.startswith("##")


def test_pptx_callout_to_blockquote():
    src = '::: {.callout-note title="Heads up"}\nBody line\n:::\n'
    out = expand_for_pptx(src)
    assert "> **Heads up**" in out
    assert ".callout-note" not in out


def test_pptx_strips_pause_and_layout():
    src = "## A\n<!-- layout: title-content -->\n\nfoo\n\n. . .\n\nbar\n"
    out = expand_for_pptx(src)
    assert "layout:" not in out
    assert ". . ." not in out
    assert "foo" in out
    assert "bar" in out


def test_front_matter_preserved():
    src = "---\ntitle: T\n---\n\n## A\n"
    assert "title: T" in expand_for_revealjs(src)
    assert "title: T" in expand_for_pptx(src)


def test_columns_pass_through_both_writers():
    src = "## A\n\n:::: {.columns}\n::: {.column}\nx\n:::\n::::\n"
    assert ".columns" in expand_for_revealjs(src)
    assert ".columns" in expand_for_pptx(src)


def test_fenced_code_not_touched():
    src = "## A\n\n```\n<!-- layout: x -->\n. . .\n```\n"
    out = expand_for_pptx(src)
    assert "<!-- layout: x -->" in out
    assert ". . ." in out


def test_heading_with_layout_merges_existing_attr_block():
    # A heading that already carries a {...} attribute block has the layout
    # classes merged in rather than appended as a second block.
    out = _heading_with_layout("##", "Title {#sec-1}", "two-column")
    assert out.count("{") == 1
    assert ".slide-two-column" in out
    assert "#sec-1" in out


def test_expand_pptx_strips_background_heading_attr():
    src = '## Cover {background-color="#000"}\n\nbody\n'
    out = expand_for_pptx(src)
    first = out.splitlines()[0]
    assert "background-color" not in first
    assert first.startswith("## Cover")


def test_expand_pptx_reinserts_background_image_as_inline():
    """The pptx writer drops reveal background attrs entirely, so a full-bleed.

    cover's picture would vanish; it is re-added as a plain inline image
    directly under the heading instead.
    """
    src = '## Cover {background-image="figs/cover.png"}\n\nbody\n'
    out = expand_for_pptx(src)
    lines = out.splitlines()
    assert lines[0].startswith("## Cover")
    assert "background-image" not in lines[0]
    assert "![](figs/cover.png)" in out


def test_simplify_stats_to_table():
    src = (
        "::: {.stats}\n"
        "::: {.stat}\n**42**\n[Projects]{.stat-label}\n:::\n"
        "::: {.stat}\n**7**\n[Years]{.stat-label}\n:::\n"
        ":::\n"
    )
    out = simplify_components_for_export(src)
    assert "**42**" in out
    assert "Projects" in out
    # The big stats render as a 2-row pipe table.
    assert "|" in out
    assert ":--:" in out


def test_simplify_stats_label_from_plain_line():
    # A stat whose label is a plain (non-bold) line, not a [..]{.stat-label}.
    src = (
        "::: {.stats}\n"
        "::: {.stat}\n**12**\nUnits\n:::\n"
        ":::\n"
    )
    out = simplify_components_for_export(src)
    assert "**12**" in out
    assert "Units" in out


def test_simplify_cards_to_blocks_with_heading():
    src = (
        "::: {.cards}\n"
        "::: {.card}\n#### First\nbody one\n:::\n"
        "::: {.card}\n#### Second\nbody two\n:::\n"
        ":::\n"
    )
    out = simplify_components_for_export(src)
    assert "**First**" in out
    assert "**Second**" in out
    assert "body one" in out


def test_simplify_unwraps_timeline_block():
    # A non-stats/cards component (timeline) is unwrapped, keeping its inner
    # list while dropping the fenced wrapper.
    src = "::: {.timeline}\n- step 1\n- step 2\n:::\n"
    out = simplify_components_for_export(src)
    assert "step 1" in out
    assert ".timeline" not in out


def test_expand_pptx_callout_with_nested_div():
    # A callout containing a nested fenced div drives the depth-tracking
    # branches in _callout_to_blockquote (nested open + non-final close).
    src = (
        '::: {.callout-tip title="Deep"}\n'
        "intro line\n"
        "::: {.inner}\n"
        "nested body\n"
        ":::\n"
        "after nested\n"
        ":::\n"
    )
    out = expand_for_pptx(src)
    assert "> **Deep**" in out
    assert "nested body" in out
    assert "after nested" in out


def test_stats_to_table_empty_returns_empty_list():
    # A stats block with no inner .stat divs yields no table at all.
    assert _stats_to_table(["plain text", "no stats here"]) == []


def test_simplify_stats_block_ignores_non_stat_lines():
    # Lines inside a .stats block that are not .stat divs are skipped, and a
    # block with no stats produces no table (the empty-numbers branch).
    src = "::: {.stats}\njust a note\n:::\n"
    out = simplify_components_for_export(src)
    # No pipe table is emitted; the stray content is dropped with the wrapper.
    assert ":--:" not in out


def test_simplify_cards_block_ignores_non_card_lines():
    # Non-.card lines inside a .cards block are skipped (the else branch).
    src = "::: {.cards}\nloose note\n:::\n"
    out = simplify_components_for_export(src)
    assert ".cards" not in out


def test_simplify_handles_unterminated_div():
    # A component fence that never closes is collected to end-of-input
    # without raising (the loop-exhaustion branch in _collect_div).
    src = "::: {.cards}\n::: {.card}\n#### Solo\nbody\n"
    out = simplify_components_for_export(src)
    assert "Solo" in out


def test_an_unterminated_callout_takes_the_rest_of_the_deck_as_its_body():
    out = expand_for_pptx("## S\n\n::: {.callout-note}\nstill open\n")
    assert "still open" in out


def test_unknown_layout_raises_naming_the_types_offered():
    import pytest

    from epy_slides._core import _slide_types

    with pytest.raises(_slide_types.UnknownSlideTypeError) as caught:
        expand_for_revealjs("## T\n<!-- layout: no-such -->\n")
    for type_id in _slide_types.layout_ids():
        assert type_id in str(caught.value)
    with pytest.raises(_slide_types.UnknownSlideTypeError):
        expand_for_pptx("## T\n<!-- layout: no-such -->\n")


def test_layouts_come_from_the_catalogue():
    from epy_slides._core import _slide_md, _slide_types

    assert _slide_types.layout_ids() == _slide_md.LAYOUTS
    assert _slide_types.centered_types() == _slide_md._CENTERED


def test_a_grid_slide_becomes_one_scratch_slide_per_region_for_pptx():
    from epy_slides._core import _slide_types

    out = expand_for_pptx(_slide_types.skeleton("three-column"))
    markers = [ln for ln in out.splitlines() if "epy:" in ln]
    assert markers == [
        f"## {_slide_types.region_marker('three-column', r)}"
        for r in ("first", "second", "third")
    ]
    assert out.startswith("## ")
    assert ":::" not in out


def test_a_flow_slide_is_not_split_for_pptx():
    from epy_slides._core import _slide_types

    out = expand_for_pptx(_slide_types.skeleton("section"))
    assert "epy:" not in out
    assert "Section title" in out


def test_a_grid_slide_is_split_into_one_scratch_slide_per_region():
    from epy_slides._core import _slide_types

    out = expand_for_pptx(_slide_types.skeleton("two-column"))
    assert out.count("epy:two-column:") == 2
