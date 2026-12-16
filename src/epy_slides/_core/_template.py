"""HTML shell builders for the reveal.js preview and exports.

Pandoc converts the slide Markdown into bare ``<section>`` elements
(``-t revealjs`` *without* ``--standalone``); this module wraps them in a
self-contained reveal.js deck whose CSS, the reveal engine and the
MathJax bundle are all inlined, so the preview, the PDF export and the
standalone HTML export render identically and offline. We control the
reveal version and initialisation rather than relying on Pandoc's
template, which targets older reveal releases.
"""

from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from importlib import resources
from pathlib import Path

# Front-matter semantics, which is epy_export's charter. The two
# copies differed only in how much of the rule their docstring
# wrote down; the accepted spellings were already the same.
from epy_export import is_truthy

from epy_slides._core import _slide_types, _treatments
from epy_slides._core._epyson import is_dark

_VENDOR_PKG = "epy_slides._config._vendor"

# Aspect ratio → reveal presentation size (px). reveal scales the deck to
# fit the viewport; these only fix the design proportions and the PDF page.
ASPECT_SIZES: dict[str, tuple[int, int]] = {
    "16:9": (960, 540),
    "4:3": (960, 720),
}
DEFAULT_ASPECT = "16:9"

_TRUTHY_VALUES = {"true", "yes", "1", "on"}
_MATHJAX_CONFIG = """
<script>
window.MathJax = {
  tex: {
    inlineMath: [['$', '$'], ['\\\\(', '\\\\)']],
    displayMath: [['$$', '$$'], ['\\\\[', '\\\\]']],
    processEscapes: true,
    tags: 'none'
  },
  svg: { fontCache: 'global' },
  startup: {
    ready() {
      MathJax.startup.defaultReady();
      MathJax.startup.promise.then(() => {
        // Typesetting can change content height, so re-fit any slide whose
        // content now overflows before the export poll reads _mathjax_done.
        if (window._epyAutofit) { window._epyAutofit(); }
        window._mathjax_done = true;
      });
    }
  }
};
</script>
"""


@lru_cache(maxsize=1)
def _load_mathjax_script() -> str:
    """Return the inline MathJax v3 bundle (tex-svg-full, ~2 MB), cached."""
    js = (
        resources.files("epy_slides._config._vendor")
        .joinpath("tex-svg-full.js")
        .read_text(encoding="utf-8")
    )
    return f"<script>{js}</script>"


@lru_cache(maxsize=16)
def _reveal_text(name: str) -> str:
    """Read a bundled reveal.js asset (cached) as text.

    The reveal.js folder tree is flattened into ``_config/_vendor``: the
    asset ``dist/theme/white.css`` is the file ``revealjs_theme_white.css``.
    """
    return (
        resources.files(_VENDOR_PKG)
        .joinpath(f"revealjs_{name}")
        .read_text(encoding="utf-8")
    )


def _base_href(base_dir: Path | None) -> str:
    """Build a ``<base>`` tag so relative images and links resolve."""
    if base_dir is None:
        return ""
    uri = base_dir.resolve().as_uri()
    if not uri.endswith("/"):
        uri += "/"
    return f'<base href="{uri}">'


def normalize_aspect(value: str | None) -> str:
    """Return a valid aspect-ratio key, defaulting to 16:9."""
    key = (value or "").strip()
    return key if key in ASPECT_SIZES else DEFAULT_ASPECT


def slide_dimensions(metadata: dict[str, str]) -> tuple[int, int]:
    """Return the ``(width, height)`` for a deck's aspect ratio."""
    return ASPECT_SIZES[normalize_aspect(metadata.get("aspect-ratio"))]


def _title_slide(metadata: dict[str, str]) -> str:
    """Build a reveal title ``<section>`` from front matter, if any."""
    title = metadata.get("title")
    subtitle = metadata.get("subtitle")
    author = metadata.get("author")
    date = metadata.get("date")
    if not (title or subtitle or author or date):
        return ""
    parts = ['<section class="title-slide slide-title center">']
    if title:
        parts.append(f'<h1 class="deck-title">{html.escape(title)}</h1>')
    if subtitle:
        parts.append(
            f'<h3 class="deck-subtitle">{html.escape(subtitle)}</h3>'
        )
    if author:
        parts.append(f'<p class="deck-author">{html.escape(author)}</p>')
    if date:
        parts.append(f'<p class="deck-date">{html.escape(date)}</p>')
    parts.append("</section>")
    return "\n".join(parts)


def _overlays(metadata: dict[str, str]) -> str:
    """Build the fixed footer / logo overlays from front matter."""
    out: list[str] = []
    footer = metadata.get("footer")
    if footer:
        out.append(
            f'<div class="slide-footer">{html.escape(footer)}</div>'
        )
    logo = metadata.get("logo")
    if logo:
        out.append(
            f'<img class="slide-logo" src="{html.escape(logo, quote=True)}"'
            ' alt="">'
        )
    return "\n".join(out)


# Default watermark size (fraction of slide width) and opacity. The screen
# opacity is higher than the print stamp because the on-screen mark relies
# on a blend mode for contrast rather than a flat alpha wash.
_WATERMARK_SIZE = "32%"
_WATERMARK_OPACITY = "0.12"
_THEME_BG_RE = re.compile(r"--r-background-color:\s*([^;]+);")
_THEME_TRANSITION_RE = re.compile(r"--epy-transition:\s*([a-z]+);")
DEFAULT_TRANSITION = "slide"


def _theme_background(theme_css: str) -> str:
    """Extract the deck background colour from the compiled theme CSS."""
    match = _THEME_BG_RE.search(theme_css or "")
    return match.group(1).strip() if match else "#ffffff"


def _theme_transition(theme_css: str) -> str:
    """Return the transition the identity's treatment declares.

    A deck rendered with no theme CSS has no identity to ask, so it keeps
    reveal's own ``slide`` transition.
    """
    match = _THEME_TRANSITION_RE.search(theme_css or "")
    return match.group(1) if match else DEFAULT_TRANSITION


def _watermark_css(metadata: dict[str, str], theme_css: str = "") -> str:
    """Return CSS painting a faint watermark behind every slide.

    The mark adapts to the deck background luminance so it stays legible on
    light and dark themes alike, and uses ``mix-blend-mode: difference`` on
    full-bleed image slides so it never washes out over a photo. Screen
    media only: the PDF export stamps its own watermark via ``epy_export``.
    """
    watermark = (metadata.get("watermark") or "").strip()
    if not watermark:
        return ""
    src = html.escape(watermark, quote=True)
    # Size (fraction of slide width) and opacity are tunable from the front
    # matter so a busy or oversized mark can be dialled back.
    size = (metadata.get("watermark-size") or _WATERMARK_SIZE).strip()
    opacity = (
        metadata.get("watermark-opacity") or _WATERMARK_OPACITY
    ).strip()
    # On a light deck ``multiply`` sinks the mark into the page; on a dark
    # deck ``screen`` + ``invert`` lifts it. Either reads as a faint ghost
    # instead of vanishing at low alpha the way flat grayscale did.
    if is_dark(_theme_background(theme_css)):
        blend, extra_filter = "screen", " filter: invert(1);"
    else:
        blend, extra_filter = "multiply", ""
    return (
        "@media screen {\n"
        ".reveal .slides section::after {\n"
        '  content: ""; position: absolute; inset: 0;\n'
        f'  background: url("{src}") center / {size} no-repeat;\n'
        f"  opacity: {opacity}; mix-blend-mode: {blend};{extra_filter}\n"
        "  pointer-events: none; z-index: -1;\n"
        "}\n"
        # Over an arbitrary full-bleed photo neither multiply nor screen is
        # guaranteed to show; ``difference`` always yields contrast.
        ".reveal .slides section.slide-image-fullbleed::after {\n"
        "  mix-blend-mode: difference; opacity: 0.16;\n"
        "}\n}\n"
    )


def watermark_pdf_params(metadata: dict[str, str]) -> tuple[float, float]:
    """Return ``(width_ratio, opacity)`` for the PDF watermark stamp.

    Reads the same ``watermark-size`` (a percentage of the page width) and
    ``watermark-opacity`` front-matter keys as the on-screen watermark, so a
    deck's watermark looks the same in the preview and the printed PDF.
    """
    raw = (metadata.get("watermark-size") or "32%").strip().rstrip("%")
    try:
        ratio = float(raw) / 100.0
    except ValueError:
        ratio = 0.32
    ratio = max(0.05, min(1.0, ratio))
    try:
        opacity = float((metadata.get("watermark-opacity") or "0.10").strip())
    except ValueError:
        opacity = 0.10
    return ratio, max(0.02, min(1.0, opacity))


# Fraction of the viewport reveal keeps clear around slide content. The
# default gives more breathing room than reveal's own 0.04.
DEFAULT_MARGIN = 0.06
_MAX_MARGIN = 0.3


def _read_margin(metadata: dict[str, str]) -> float:
    """Return the slide margin fraction from the front matter.

    Accepts a bare fraction (``0.08``) or a percentage (``8%``). Out-of-range
    or unparseable values fall back to :data:`DEFAULT_MARGIN`; the result is
    clamped to ``[0, 0.3]`` so a deck can never push its content off-canvas.
    """
    raw = (metadata.get("margin") or "").strip()
    if not raw:
        return DEFAULT_MARGIN
    try:
        value = float(raw[:-1]) / 100.0 if raw.endswith("%") else float(raw)
    except ValueError:
        return DEFAULT_MARGIN
    return max(0.0, min(_MAX_MARGIN, value))


def reveal_config(
    metadata: dict[str, str],
    *,
    width: int,
    height: int,
    for_export: bool,
    continuous: bool = False,
    default_transition: str = DEFAULT_TRANSITION,
) -> dict[str, object]:
    """Build the ``Reveal.initialize`` config object for a deck.

    When ``continuous`` is set the deck renders in reveal's scroll view —
    every slide flows top-to-bottom as one scrollable page instead of
    discrete, separately navigated slides. Used for the HTML export so a
    shared deck reads like a continuous web page.
    """
    transition = (
        (metadata.get("transition") or default_transition).strip().lower()
    )
    valid = {"none", "fade", "slide", "convex", "concave", "zoom"}
    if transition not in valid:
        transition = default_transition
    slide_number = is_truthy(metadata.get("slide-number"))
    config: dict[str, object] = {
        "width": width,
        "height": height,
        "margin": _read_margin(metadata),
        "minScale": 0.2,
        "maxScale": 2.0,
        # reveal's JS vertical centering computes per-slide ``top`` offsets
        # that misplace slides across page boundaries in the print-pdf
        # export (slides overlap / bleed onto the wrong page). Centering is
        # done with CSS flexbox instead (see ``reveal_css_for``).
        "center": False,
        "hash": False,
        "controls": not for_export,
        "progress": not for_export,
        "transition": transition,
        "slideNumber": "c/t" if slide_number else False,
        "pdfMaxPagesPerSlide": 1,
        "pdfSeparateFragments": False,
    }
    if continuous:
        config["view"] = "scroll"
        config["scrollSnap"] = False
        config["controls"] = False
        config["progress"] = False
    return config


_DIAGRAM_PKG = {
    "mermaid": [("epy_slides._config._vendor", "mermaid.min.js")],
    # nomnoml needs its layout dependency (graphre) loaded first.
    "nomnoml": [
        ("epy_slides._config._vendor", "graphre.js"),
        ("epy_slides._config._vendor", "nomnoml.js"),
    ],
}


@lru_cache(maxsize=4)
def _load_diagram_script(engine: str) -> str:
    """Return the bundled engine file(s) wrapped in ``<script>`` (cached)."""
    parts: list[str] = []
    for pkg, name in _DIAGRAM_PKG[engine]:
        js = resources.files(pkg).joinpath(name).read_text(encoding="utf-8")
        parts.append(f"<script>{js}</script>")
    return "".join(parts)


_MERMAID_CONFIG = """
<script>
window._epy_init_mermaid = function () {
  if (!window.mermaid) return Promise.resolve();
  var cs = getComputedStyle(document.documentElement);
  function v(n, d) { return (cs.getPropertyValue(n) || d).trim(); }
  mermaid.initialize({
    startOnLoad: false, securityLevel: 'loose', theme: 'base',
    themeVariables: {
      background: v('--epy-bg', '#ffffff'),
      primaryColor: v('--epy-soft', '#eeeeee'),
      primaryTextColor: v('--epy-fg', '#222222'),
      primaryBorderColor: v('--epy-primary', '#2a76dd'),
      lineColor: v('--epy-primary', '#2a76dd'),
      secondaryColor: v('--epy-bg', '#ffffff'),
      tertiaryColor: v('--epy-bg', '#ffffff'),
      fontFamily: v('--r-main-font', 'sans-serif')
    }
  });
  // reveal hides every slide but the active one, so mermaid.run() (which
  // measures the element in place) would size a hidden diagram to zero.
  // mermaid.render() measures in its own temporary container on <body>
  // instead, so it renders at full size regardless of slide visibility.
  var els = Array.prototype.slice.call(
    document.querySelectorAll('pre.mermaid, .mermaid')
  );
  return Promise.all(els.map(function (el, i) {
    var src = el.textContent;
    return mermaid.render('epy-mermaid-' + i, src).then(function (out) {
      var div = document.createElement('div');
      div.className = 'mermaid';
      div.innerHTML = out.svg;
      var svg = div.querySelector('svg');
      if (svg) {
        // mermaid emits width="100%" + max-width:<natural>; inside a
        // shrink-to-fit centred slide "100%" collapses to ~0. Pin the SVG
        // to its natural size (from the viewBox) and let it scale down.
        var vb = (svg.getAttribute('viewBox') || '').split(/\\s+/);
        var w = parseFloat(vb[2]) || 0, h = parseFloat(vb[3]) || 0;
        svg.removeAttribute('width');
        svg.removeAttribute('height');
        svg.style.maxWidth = '100%';
        svg.style.height = 'auto';
        if (w) { svg.style.width = w + 'px'; }
        if (w && h) { svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h); }
      }
      el.replaceWith(div);
    }).catch(function (e) {
      el.textContent = 'mermaid: ' + ((e && e.message) || e);
    });
  }));
};
</script>
"""

_NOMNOML_CONFIG = """
<script>
window._epy_init_nomnoml = function () {
  if (!window.nomnoml) return Promise.resolve();
  var cs = getComputedStyle(document.documentElement);
  function v(n, d) { return (cs.getPropertyValue(n) || d).trim(); }
  var head = '#stroke: ' + v('--epy-primary', '#2a76dd') + '\\n' +
             '#fill: ' + v('--epy-soft', '#eeeeee') + '\\n';
  document.querySelectorAll('pre.nomnoml').forEach(function (el) {
    try {
      var wrap = document.createElement('div');
      wrap.className = 'nomnoml';
      wrap.innerHTML = nomnoml.renderSvg(head + el.textContent);
      el.replaceWith(wrap);
    } catch (e) { el.textContent = 'nomnoml: ' + e.message; }
  });
  return Promise.resolve();
};
</script>
"""


@lru_cache(maxsize=1)
def _load_plotly_script() -> str:
    """Return the bundled Plotly.js engine wrapped in ``<script>`` (cached).

    Inlined (like MathJax and the diagram engines) so the preview, PDF and
    standalone HTML export all render the interactive figures offline.
    """
    js = (
        resources.files("epy_slides._config._vendor")
        .joinpath("plotly.min.js")
        .read_text(encoding="utf-8")
    )
    return f"<script>{js}</script>"


_PLOTLY_CONFIG = """
<script>
window._epy_init_plotly = function () {
  if (!window.Plotly) return Promise.resolve();
  var cs = getComputedStyle(document.documentElement);
  function v(n, d) { return (cs.getPropertyValue(n) || d).trim(); }
  var themeLayout = {
    paper_bgcolor: v('--epy-bg', '#ffffff'),
    plot_bgcolor: v('--epy-bg', '#ffffff'),
    font: {
      color: v('--epy-fg', '#222222'),
      family: v('--r-main-font', 'sans-serif')
    },
    colorway: [ v('--epy-primary', '#2a76dd'), v('--epy-soft', '#eeeeee') ]
  };
  function isPlainObject(x) {
    return x !== null && typeof x === 'object' && !Array.isArray(x);
  }
  // Deep-merge with the AUTHOR's spec winning on every conflicting key; the
  // theme only fills in what the author left unset.
  function deepMerge(base, override) {
    if (!isPlainObject(base)) { return override; }
    if (!isPlainObject(override)) {
      return override === undefined ? base : override;
    }
    var out = {};
    Object.keys(base).forEach(function (k) { out[k] = base[k]; });
    Object.keys(override).forEach(function (k) {
      out[k] = deepMerge(base[k], override[k]);
    });
    return out;
  }
  var els = Array.prototype.slice.call(
    document.querySelectorAll('.epy-plotly')
  );
  var tasks = els.map(function (el) {
    var script = document.querySelector(
      'script[data-plotly-for="' + el.id + '"]'
    );
    if (!script) { return Promise.resolve(); }
    var spec;
    try {
      spec = JSON.parse(script.textContent);
    } catch (e) {
      el.textContent = 'plotly: invalid JSON (' + e.message + ')';
      return Promise.resolve();
    }
    var layout = deepMerge(themeLayout, spec.layout || {});
    var config = Object.assign(
      { responsive: true, displaylogo: false }, spec.config || {}
    );
    return Plotly.newPlot(el, spec.data || [], layout, config);
  });
  return Promise.all(tasks);
};
// reveal keeps every non-active slide hidden (zero-size), so a figure drawn
// before its slide is shown sizes to 0. Re-fit every plotly div to its (now
// visible, reveal-scaled) container on slide change / resize.
window._epy_resize_plotly = function () {
  if (!window.Plotly) return;
  document.querySelectorAll('.epy-plotly').forEach(function (el) {
    try { Plotly.Plots.resize(el); } catch (e) {}
  });
};
</script>
"""


def _diagram_assets(
    diagrams: frozenset[str], *, plotly: bool = False
) -> tuple[str, list[str]]:
    """Return ``(head_html, init_calls)`` for the engines in use.

    Covers the text-diagram engines (mermaid / nomnoml) and, when
    ``plotly`` is set, the interactive Plotly.js bundle and its init.
    """
    head = ""
    inits: list[str] = []
    if "mermaid" in diagrams:
        head += _load_diagram_script("mermaid") + _MERMAID_CONFIG
        inits.append("window._epy_init_mermaid()")
    if "nomnoml" in diagrams:
        head += _load_diagram_script("nomnoml") + _NOMNOML_CONFIG
        inits.append("window._epy_init_nomnoml()")
    if plotly:
        head += _load_plotly_script() + _PLOTLY_CONFIG
        inits.append("window._epy_init_plotly()")
    return head, inits


# Restores the slide the preview was showing before a re-render. The live
# preview reloads the whole deck on every edit, which would otherwise reset
# reveal to slide 0; the editor appends ``#epypos=v:<h>.<v>`` to the preview
# URL and this hook navigates there once reveal is ready. Export URLs carry
# no such hash, so it is a no-op there.
_RESTORE_FN = (
    "window._epyRestore = function () {\n"
    "  try {\n"
    "    var m = (location.hash || '').match(/epypos=([^&]+)/);\n"
    "    if (!m) return;\n"
    "    var val = decodeURIComponent(m[1]);\n"
    "    var d = window._epyDeck;\n"
    "    if (val.charAt(0) === 'v' && d && d.slide) {\n"
    "      var p = val.slice(2).split('.');\n"
    "      d.slide(parseInt(p[0], 10) || 0, parseInt(p[1], 10) || 0);\n"
    "    }\n"
    "  } catch (e) {}\n"
    "};\n"
)


# Shrink-to-fit: reveal slides are a fixed size and clip overflow (the print
# CSS pins each page with ``overflow: hidden``), so a content-dense slide is
# silently cut off at the bottom. This wraps each leaf slide's content in an
# ``.epy-fit`` box and, when that content is taller than the slide, scales it
# down to fit. It runs after reveal lays out (and again after MathJax typesets,
# which changes heights) so both the live preview and the PDF export fit.
# Grid slide types place each region absolutely, so a region's text never
# reaches the slide's own height and the whole-slide fit below cannot see it
# overflow. Each text region is fitted on its own first: its font size steps
# down until the content fits the region box (the HTML/PDF counterpart of the
# PowerPoint "shrink text on overflow" autofit). Regions holding a picture, a
# chart or a diagram size their media by CSS and are left alone.
_REGION_FIT_FN = (
    "window._epyFitRegions = function () {\n"
    "  var regs = document.querySelectorAll("
    "'.reveal .slides section .comp .region');\n"
    "  Array.prototype.forEach.call(regs, function (r) {\n"
    "    if (r.querySelector('img, .epy-plotly, .mermaid, .nomnoml')) return;\n"
    "    // MathJax typesets to inline SVG: that is text, not a picture.\n"
    "    var pics = r.querySelectorAll('svg');\n"
    "    for (var i = 0; i < pics.length; i++) {\n"
    "      if (!pics[i].closest('mjx-container')) return;\n"
    "    }\n"
    "    r.style.fontSize = '';\n"
    "    if (!r.clientHeight || !r.clientWidth) return;\n"
    "    var jc = r.style.justifyContent;\n"
    "    r.style.justifyContent = 'flex-start';\n"
    "    var base = parseFloat(getComputedStyle(r).fontSize) || 0, s = 1;\n"
    "    // Height only: decorations such as the process-step connectors\n"
    "    // reach past the region's side on purpose.\n"
    "    function over() { return r.scrollHeight > r.clientHeight + 1; }\n"
    "    while (base && over() && s > 0.45) {\n"
    "      s -= 0.05; r.style.fontSize = (base * s) + 'px';\n"
    "    }\n"
    "    r.style.justifyContent = jc;\n"
    "  });\n"
    "};\n"
)

_AUTOFIT_FN = _REGION_FIT_FN + (
    "window._epyAutofit = function () {\n"
    "  window._epyFitRegions();\n"
    "  var deck = window._epyDeck, H = 0;\n"
    "  try { H = (deck && deck.getConfig && deck.getConfig().height) || 0; }\n"
    "  catch (e) { H = 0; }\n"
    "  var secs = document.querySelectorAll('.reveal .slides section');\n"
    "  Array.prototype.forEach.call(secs, function (sec) {\n"
    "    if (sec.querySelector(':scope > section')) return;\n"
    "    var fit = sec.querySelector(':scope > .epy-fit');\n"
    "    if (!fit) {\n"
    "      fit = document.createElement('div');\n"
    "      fit.className = 'epy-fit';\n"
    "      while (sec.firstChild) { fit.appendChild(sec.firstChild); }\n"
    "      sec.appendChild(fit);\n"
    "    }\n"
    "    fit.style.transform = '';\n"
    "    var cs = getComputedStyle(sec);\n"
    "    var pad = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);\n"
    "    // Measure against the fixed slide-frame height (the reveal config\n"
    "    // height), not the section's clientHeight: on screen the section\n"
    "    // grows to its content (no print-mode pin) so clientHeight would\n"
    "    // never report an overflow and dense slides would clip.\n"
    "    var box = H || sec.clientHeight;\n"
    "    var avail = box - pad;\n"
    "    var need = fit.scrollHeight;\n"
    "    if (avail > 4 && need > avail + 1) {\n"
    "      var f = Math.max(0.4, (avail / need) * 0.98);\n"
    "      fit.style.transformOrigin = 'top center';\n"
    "      fit.style.transform = 'scale(' + f + ')';\n"
    "    }\n"
    "  });\n"
    "};\n"
)


def _print_css(width: int, height: int, margin: float) -> str:
    """Pin reveal's print-pdf pages to the exact slide height, no drift.

    reveal's own print layout left a top offset and slightly over-tall pages
    (~560 px for a 540 px slide), so each printed page captured parts of two
    slides. Forcing the page boxes to exactly ``height`` px, anchored at the
    top with overflow clipped, makes every PDF page hold exactly one slide.

    Pinning the pages also dropped reveal's on-screen ``margin`` (it lives in
    the scale transform we override away), which let content run to the very
    page edge. The same ``margin`` fraction is reapplied here as padding on
    the printed section, scaled to the slide size, so the PDF keeps the
    breathing room the preview shows. Full-bleed image slides are exempt so
    their artwork still reaches the edge.
    """
    pad_x = round(width * margin)
    pad_y = round(height * margin)
    # A grid slide type places its regions in percent of the slide, so its
    # printed section must be the whole page and the box they are placed in.
    grid_ids = [
        t.id for t in _slide_types.types().values() if t.placement == "grid"
    ]
    grid_pages = ",\n".join(
        f"html.print-pdf .reveal .slides .pdf-page > section.slide-{i}"
        for i in grid_ids
    )
    # reveal puts the ``print-pdf`` class on <html>, so the override must be
    # anchored there (``.reveal.print-pdf`` never matches). Only the
    # ``.pdf-page`` wrappers are pinned — forcing a height on the inner
    # sections inflated reveal's leftover stack and pushed a blank page in.
    return f"""\
html.print-pdf, html.print-pdf body {{ margin: 0 !important; padding: 0 !important; }}
html.print-pdf .reveal .slides {{
  left: 0 !important; top: 0 !important; transform: none !important;
}}
html.print-pdf .pdf-page {{
  height: {height}px !important; min-height: {height}px !important;
  max-height: {height}px !important; overflow: hidden !important;
  margin: 0 !important; padding: 0 !important;
  page-break-after: always !important;
}}
/* The forced always-break above is !important, so it would clobber reveal's
   own (non-!important) ``.pdf-page:last-of-type {{ page-break-after: avoid }}``
   and make the printer emit one extra blank page after the last slide. Drop
   the break on the final page so the PDF ends on the last real slide. */
html.print-pdf .pdf-page:last-of-type {{ page-break-after: avoid !important; }}
/* reveal's print stylesheet zeroes the section box with
   ``html.reveal-print .reveal .slides section {{ padding: 0 !important }}`` —
   specificity (0,3,2). To reintroduce the slide margin (reveal's on-screen
   ``margin`` lives in the scale transform we override away) we must outrank
   it, hence the longer ``.reveal .slides .pdf-page > section`` chain (0,4,2).
   Full-bleed image slides are exempt so their artwork still reaches the edge. */
html.print-pdf .reveal .slides .pdf-page > section {{
  overflow: hidden !important; top: 0 !important;
  box-sizing: border-box !important; max-height: {height}px !important;
  padding: {pad_y}px {pad_x}px !important;
}}
html.print-pdf .reveal .slides .pdf-page > section.slide-image-fullbleed {{
  padding: 0 !important;
}}
{grid_pages} {{
  position: relative !important; height: {height}px !important;
}}
/* Center the title / section / quote layouts on their page (reveal's JS
   centering is off, and the flex rules in reveal_css_for only match the
   preview's ``.slides > section``, not the print wrappers). The same chain
   also outranks reveal's ``display: block !important`` on print sections. */
html.print-pdf .reveal .slides .pdf-page > section.slide-title,
html.print-pdf .reveal .slides .pdf-page > section.slide-section,
html.print-pdf .reveal .slides .pdf-page > section.slide-quote,
html.print-pdf .reveal .slides .pdf-page > section.center {{
  display: flex !important; flex-direction: column;
  justify-content: center !important; align-items: center;
  box-sizing: border-box !important; padding: {pad_y}px {pad_x}px !important;
  height: {height}px !important;
}}
"""


def build_reveal_document(
    body: str,
    base_dir: Path | None,
    title: str,
    metadata: dict[str, str] | None = None,
    theme_css: str = "",
    *,
    for_export: bool = False,
    continuous: bool = False,
    diagrams: frozenset[str] = frozenset(),
    plotly: bool = False,
) -> str:
    """Assemble a self-contained reveal.js deck around Pandoc's sections.

    Args:
        body: The ``<section>`` markup produced by Pandoc's revealjs
            writer (without ``--standalone``).
        base_dir: Directory used as the HTML ``<base>`` so relative image
            paths resolve in the preview and exports.
        title: Document ``<title>``.
        metadata: YAML front matter (title slide, aspect ratio,
            transition, footer, logo, slide number).
        theme_css: Reveal theme CSS derived from the active visual theme
            (see :func:`epy_slides._core._revealjs_theme.reveal_css_for`).
        for_export: Tweaks the reveal config for a clean export (no
            controls/progress chrome).
        continuous: Render the deck in reveal's scroll view — one
            continuous scrollable page instead of discrete slides. Used
            by the HTML export.
        diagrams: Diagram engines used by the deck (``mermaid`` /
            ``nomnoml``); their bundles and init are injected when present.
        plotly: When ``True``, inject the interactive Plotly.js bundle and
            its load-time init (used when the deck carries plotly figures).

    Returns:
        A complete, self-contained HTML5 reveal.js document.
    """
    meta = metadata or {}
    width, height = slide_dimensions(meta)
    config = reveal_config(
        meta, width=width, height=height,
        for_export=for_export, continuous=continuous,
        default_transition=_theme_transition(theme_css),
    )
    reset_css = _reveal_text("reset.css")
    reveal_css = _reveal_text("reveal.css")
    base_theme = _reveal_text("theme_white.css")
    reveal_js = _reveal_text("reveal.js")
    title_slide = _title_slide(meta)
    overlays = _overlays(meta)
    diagram_head, diagram_inits = _diagram_assets(diagrams, plotly=plotly)
    # When the deck carries interactive Plotly figures, re-fit each one to
    # its (reveal-scaled, now-visible) container whenever a slide is shown —
    # a figure drawn while its slide was hidden sizes to zero otherwise.
    plotly_hook = (
        (
            "    deck.on('ready', function () "
            "{ window._epy_resize_plotly(); });\n"
            "    deck.on('slidechanged', function () "
            "{ window._epy_resize_plotly(); });\n"
            "    deck.on('resize', function () "
            "{ window._epy_resize_plotly(); });\n"
            "    // The print layout makes every slide visible at once: figures\n"
            "    // drawn while their slide was hidden must be re-fitted here.\n"
            "    deck.on('pdf-ready', function () "
            "{ window._epy_resize_plotly(); });\n"
        )
        if plotly
        else ""
    )
    init = (
        "<script>\n"
        + _RESTORE_FN
        + _AUTOFIT_FN
        + "document.addEventListener('DOMContentLoaded', function () {\n"
        "  function initDeck() {\n"
        "    var deck = new Reveal(document.querySelector('.reveal'), "
        + json.dumps(config) + ");\n"
        "    window._epyDeck = deck;\n"
        "    deck.on('ready', function () { window._epyAutofit(); });\n"
        "    deck.on('slidechanged', function () { window._epyAutofit(); });\n"
        "    deck.on('resize', function () { window._epyAutofit(); });\n"
        + plotly_hook
        + "    // reveal builds the fixed-size print pages (and pins their\n"
        "    // height) only when exporting; 'pdf-ready' is the moment those\n"
        "    // boxes exist, so this is where overflowing slides must be fit.\n"
        "    deck.on('pdf-ready', function () { window._epyAutofit(); });\n"
        "    deck.initialize().then(function () {\n"
        "      window._epyAutofit();\n"
        "      window._reveal_done = true; window._epyRestore();\n"
        "      document.querySelectorAll('.reveal a[href]').forEach(function(a){\n"
        "        var h = a.getAttribute('href');\n"
        "        if (h && h.charAt(0) !== '#') {\n"
        "          a.setAttribute('target', '_blank');\n"
        "          a.setAttribute('rel', 'noopener');\n"
        "        }\n"
        "      });\n"
        "    });\n"
        "  }\n"
        "  window._diagrams_done = false;\n"
        "  Promise.all([" + ", ".join(diagram_inits) + "])"
        ".then(function () { window._diagrams_done = true; initDeck(); })\n"
        ".catch(function () { window._diagrams_done = true; initDeck(); });\n"
        "});\n"
        "</script>\n"
    )
    # In-deck anchor navigation under the <base href>: a plain href="#/2"
    # or "#slide-id" resolves AGAINST THE BASE (the deck's directory) and
    # navigates the preview away instead of changing slides. The hook
    # intercepts anchor-only links and drives the reveal deck directly;
    # every jump lands in location.hash, so session history walks slide
    # jumps and Back returns to the slide you left.
    anchor_nav = (
        "<script>\n"
        "(function () {\n"
        "  function goTo(raw) {\n"
        "    var deck = window._epyDeck;\n"
        "    if (!deck) return false;\n"
        "    if (raw.charAt(0) === '/') {\n"
        "      var parts = raw.slice(1).split('/');\n"
        "      deck.slide(parseInt(parts[0], 10) || 0,\n"
        "                 parseInt(parts[1], 10) || 0);\n"
        "      return true;\n"
        "    }\n"
        "    var el = document.getElementById(raw);\n"
        "    if (!el) return false;\n"
        "    var section = el.closest ? el.closest('section') : null;\n"
        "    if (!section) return false;\n"
        "    var idx = deck.getIndices(section);\n"
        "    deck.slide(idx.h, idx.v);\n"
        "    return true;\n"
        "  }\n"
        "  document.addEventListener('click', function (ev) {\n"
        "    var node = ev.target;\n"
        "    while (node && node.nodeType === 1 && node.tagName !== 'A') {\n"
        "      node = node.parentNode;\n"
        "    }\n"
        "    if (!node || node.nodeType !== 1) return;\n"
        "    var href = node.getAttribute('href') || '';\n"
        "    if (href.charAt(0) !== '#') return;\n"
        "    ev.preventDefault();\n"
        "    var raw = decodeURIComponent(href.slice(1));\n"
        "    if (goTo(raw)) {\n"
        "      try { location.hash = href; } catch (e) {}\n"
        "    }\n"
        "  }, true);\n"
        "  window.addEventListener('hashchange', function () {\n"
        "    goTo(decodeURIComponent((location.hash || '#').slice(1)));\n"
        "  });\n"
        "})();\n"
        "</script>\n"
    )
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"{_base_href(base_dir)}\n"
        f"<title>{html.escape(title)}</title>\n"
        "<style>\n"
        f"{reset_css}\n{reveal_css}\n{base_theme}\n"
        ".reveal aside.notes { display: none; }\n"
        ".reveal .slides section > .epy-fit { width: 100%; }\n"
        f"{_treatments.prune_font_faces(theme_css, title_slide + body)}\n"
        f"{_print_css(width, height, _read_margin(meta))}"
        f"{_watermark_css(meta, theme_css)}"
        "</style>\n"
        f"{_MATHJAX_CONFIG}\n"
        f"{_load_mathjax_script()}\n"
        "</head>\n"
        "<body>\n"
        '<div class="reveal">\n'
        '<div class="slides">\n'
        f"{title_slide}\n{body}\n"
        "</div>\n"
        f"{overlays}\n"
        "</div>\n"
        f"<script>{reveal_js}</script>\n"
        f"{diagram_head}"
        f"{init}"
        f"{anchor_nav}"
        "</body>\n"
        "</html>\n"
    )
