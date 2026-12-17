from __future__ import annotations

import plotly.graph_objects as go
from epy_export.epy_suite_connect import (
    expand_plotly,
    figure_to_markdown,
    has_plotly,
    simplify_components_for_export,
    strip_plotly_for_export,
    uses_plotly,
)

from epy_slides._core._slide_md import (
    _heading_with_layout,
    expand_for_pptx,
    expand_for_revealjs,
)
from epy_slides._core._template import build_reveal_document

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
    # without raising (the loop-exhaustion branch in collect_fenced_div).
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


def test_expand_pptx_background_image_carries_its_caption_block():
    """A caption block after a background cover becomes the image caption."""
    src = (
        '## Cover {background-image="figs/cover.png"}\n\n'
        "::: {.r-caption}\nA caption\n:::\n\nbody\n"
    )
    out = expand_for_pptx(src)
    assert "![A caption](figs/cover.png)" in out


# ---------------------------------------------------------------------------
# Plotly fences inside a deck (the fence handling itself lives in epy_export)
# ---------------------------------------------------------------------------


class _FakeFig:
    """A minimal duck-typed figure — no plotly install needed."""

    def to_json(self):
        return '{"data": [{"type": "scatter", "y": [1, 2, 3]}], "layout": {}}'


def test_figure_to_markdown_detected_by_uses_plotly():
    """The emitted fence is recognised by the renderer's detector."""
    assert uses_plotly(figure_to_markdown(_FakeFig()))


def test_expand_for_revealjs_makes_interactive_div():
    """A plotly fence becomes a live div + JSON script in a reveal deck."""
    md = figure_to_markdown(
        _FakeFig(), fallback="figs/twin.png", height="360px"
    )
    out = expand_for_revealjs(md)
    assert 'class="epy-plotly"' in out
    assert 'data-plotly-for="epy-plotly-0"' in out
    assert 'style="height: 360px;"' in out
    assert '"type": "scatter"' in out


def test_expand_for_pptx_degrades_to_fallback_image():
    """PowerPoint has no Plotly renderer, so the fence becomes the raster."""
    md = figure_to_markdown(_FakeFig(), fallback="figs/twin.png")
    out = expand_for_pptx(md)
    assert "![](figs/twin.png)" in out
    assert "epy-plotly" not in out


def test_strip_plotly_for_export_uses_fallback():
    """The static export helper substitutes the declared fallback image."""
    md = figure_to_markdown(_FakeFig(), fallback="figs/twin.png")
    assert "![](figs/twin.png)" in strip_plotly_for_export(md)


def test_strip_plotly_for_export_without_fallback_shows_note():
    """Without a declared fallback the export gets a placeholder note.

    The note is italic text instead of a broken image reference.
    """
    md = figure_to_markdown(_FakeFig())
    out = strip_plotly_for_export(md)
    assert "Interactive figure — see the HTML edition." in out
    assert "epy-plotly" not in out


def test_expand_plotly_static_uses_fallback_image():
    """A static export target (print/PPTX) swaps the fence for its raster.

    fallback instead of the interactive div/script pair.
    """
    md = figure_to_markdown(_FakeFig(), fallback="figs/twin.png")
    out = expand_plotly(md, static=True)
    assert out.strip() == "![](figs/twin.png)"
    assert "epy-plotly" not in out


def test_expand_plotly_static_without_fallback_stays_interactive():
    """Counter-example to the guard above: a fence with NO fallback must still.

    degrade gracefully — it is left interactive (best effort) rather than
    dropped, even when ``static=True``.
    """
    md = figure_to_markdown(_FakeFig())
    out = expand_plotly(md, static=True)
    assert 'class="epy-plotly"' in out


def test_has_plotly_true_after_expand():
    """After expansion, a figure's interactive div is detectable."""
    md = figure_to_markdown(_FakeFig(), fallback="figs/twin.png")
    out = expand_plotly(md)
    assert has_plotly(out) is True


def test_has_plotly_false_when_absent():
    """Counter-example: plain markdown with no expanded figure is False."""
    assert has_plotly("plain markdown, no figures here") is False


def test_build_reveal_document_injects_bundle_and_init_when_plotly():
    """With ``plotly=True`` the deck carries the engine, init and resize."""
    doc = build_reveal_document(
        body="<section>x</section>", base_dir=None, title="t", plotly=True,
    )
    assert "window._epy_init_plotly" in doc
    assert "Plotly.newPlot" in doc
    assert "window._epy_resize_plotly" in doc
    assert (
        "deck.on('slidechanged', function () "
        "{ window._epy_resize_plotly(); });"
    ) in doc


def test_build_reveal_document_omits_plotly_when_absent():
    """The ~3.5 MB bundle is inlined only when the deck uses a figure."""
    with_p = build_reveal_document(
        body="<section>x</section>", base_dir=None, title="t", plotly=True,
    )
    without = build_reveal_document(
        body="<section>x</section>", base_dir=None, title="t", plotly=False,
    )
    assert "_epy_init_plotly" not in without
    assert "_epy_resize_plotly" not in without
    assert (len(with_p) - len(without)) > 3_000_000


def test_real_plotly_figure_roundtrips_into_revealjs():
    """A real Plotly figure serializes and expands into a reveal div."""
    fig = go.Figure(go.Scatter(y=[1, 2, 3]))
    out = expand_for_revealjs(figure_to_markdown(fig))
    assert 'class="epy-plotly"' in out
    assert "scatter" in out.lower()
