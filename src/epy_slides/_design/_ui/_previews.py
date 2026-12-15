"""Small QPainter previews for the slide-layout picker and theme gallery.

No web rendering is involved: a *layout* preview is a neutral schematic of the
slide regions (so the user reads the slide TYPE at a glance), and a *theme*
preview is a colour/typography swatch built straight from the :class:`Theme`
palette (so the user reads the visual STYLE). Both are cheap QPainter draws
that need only a running ``QApplication``, so the pickers stay instant and the
previews are unit-testable offscreen.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap

from epy_slides._core import _slide_types as slide_types
from epy_slides._core._themes_base import Theme

# Default thumbnail sizes used by the pickers.
LAYOUT_THUMB = QSize(104, 64)
THEME_THUMB = QSize(176, 108)

# Neutral schematic palette — theme-agnostic on purpose: the layout picker
# chooses a *type*, not a *style*, so the schematic stays calm and legible.
_CARD_BG = QColor("#ffffff")
_CARD_BORDER = QColor("#c8ced6")
_INK = QColor("#c2c8d0")  # generic body-text bars
_INK_STRONG = QColor("#9aa3ad")
_ACCENT = QColor("#4c6ef5")  # title / active region
_PANEL = QColor("#e4e8ee")  # image placeholder
_PANEL_DARK = QColor("#2b3138")  # code block
_MUTED = QColor("#d7dce2")
_CODE_TOKENS = (QColor("#7aa2f7"), QColor("#9ece6a"), QColor("#e0af68"))


# --------------------------------------------------------------------------- #
# Drawing primitives
# --------------------------------------------------------------------------- #
def _rounded(
    p: QPainter, rect: QRectF, color: QColor, radius: float = 3.0
) -> None:
    """Fill a rounded rectangle with ``color`` (no outline)."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(rect, radius, radius)


def _bars(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    *,
    n: int,
    color: QColor,
    h: float = 3.0,
    gap: float = 4.0,
    shrink_last: bool = True,
) -> None:
    """Draw ``n`` stacked text bars; the last one is shorter when asked."""
    for i in range(n):
        bw = w * (0.6 if (shrink_last and i == n - 1) else 1.0)
        _rounded(p, QRectF(x, y + i * (h + gap), bw, h), color, 1.5)


def _draw_type(p: QPainter, c: QRectF, slide: slide_types.SlideType) -> None:
    """Draw a slide type's regions from the catalogue's geometry."""
    for region in slide.regions:
        rx, ry, rw, rh = region.rect
        rect = QRectF(
            c.x() + c.width() * rx / 100.0,
            c.y() + c.height() * ry / 100.0,
            c.width() * rw / 100.0,
            c.height() * rh / 100.0,
        )
        kind = region.kind
        if kind == "heading":
            _rounded(
                p, QRectF(rect.x(), rect.y(), rect.width() * 0.8, 4.0),
                _ACCENT, 2.0,
            )
        elif kind == "image":
            _rounded(p, rect, _PANEL, 3.0)
        elif kind == "code":
            _rounded(p, rect, _PANEL_DARK, 3.0)
        elif kind in ("card", "number", "equation", "table", "quote"):
            _rounded(p, rect, _MUTED, 3.0)
            _bars(
                p, rect.x() + 3, rect.y() + 3, rect.width() - 6,
                n=2, color=_INK_STRONG, h=2.5, gap=3.5,
            )
        else:
            _bars(
                p, rect.x(), rect.y(), rect.width(),
                n=max(1, min(3, int(rect.height() // 6.5))),
                color=_INK, h=2.5, gap=4.0,
            )


def _draw_layout_body(p: QPainter, c: QRectF, layout_id: str) -> None:
    """Draw the schematic body for ``layout_id`` inside content rect ``c``."""
    x, y, w, h = c.x(), c.y(), c.width(), c.height()
    body_top = y + 11.0
    body_h = h - (body_top - y) - 2.0

    def title(frac: float = 0.62) -> None:
        _rounded(p, QRectF(x, y, w * frac, 5.0), _ACCENT, 2.0)

    if layout_id in slide_types.layout_ids():
        _draw_type(p, c, slide_types.get(layout_id))
    elif layout_id == "stats":
        title(0.45)
        bw = (w - 12.0) / 3.0
        for i in range(3):
            bx = x + i * (bw + 6.0)
            _rounded(
                p,
                QRectF(bx, body_top + 2, bw, 9.0),
                _ACCENT if i == 1 else _INK_STRONG,
                2.0,
            )
            _rounded(
                p,
                QRectF(bx + bw * 0.15, body_top + 14, bw * 0.7, 3.0),
                _INK,
                1.5,
            )
    elif layout_id == "stat":
        title(0.45)
        bw = w * 0.5
        _rounded(
            p, QRectF(x + (w - bw) / 2, body_top + 2, bw, 11.0), _ACCENT, 2.0
        )
        _rounded(
            p, QRectF(x + w * 0.30, body_top + 16, w * 0.40, 3.0), _INK, 1.5
        )
    elif layout_id == "lead":
        _rounded(
            p, QRectF(x, y + h * 0.24, w * 0.92, 6.0), _INK_STRONG, 2.5
        )
        _rounded(p, QRectF(x, y + h * 0.46, w * 0.80, 4.0), _INK, 2.0)
        _rounded(p, QRectF(x, y + h * 0.62, w * 0.55, 4.0), _INK, 2.0)
    elif layout_id == "badge":
        title(0.55)
        _rounded(p, QRectF(x, body_top + 4, w * 0.28, 7.0), _ACCENT, 3.5)
        _rounded(
            p, QRectF(x + w * 0.32, body_top + 5, w * 0.50, 5.0), _INK, 2.0
        )
    elif layout_id == "card":
        _rounded(p, QRectF(x, body_top - 4, w, body_h + 4), _MUTED, 3.0)
        _rounded(p, QRectF(x + 4, body_top, w * 0.55, 4.0), _ACCENT, 2.0)
        _bars(p, x + 4, body_top + 8, w - 8, n=2, color=_INK, h=2.5, gap=3.5)
    else:  # any unknown id -> title + bullets
        title()
        _bars(p, x, body_top, w * 0.85, n=3, color=_INK)


def layout_preview(layout_id: str, size: QSize = LAYOUT_THUMB) -> QPixmap:
    """Return a neutral schematic thumbnail of ``layout_id`` (slide type)."""
    pix = QPixmap(size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(size.width()), float(size.height())
        m = 3.0
        card = QRectF(m, m, w - 2 * m, h - 2 * m)
        _rounded(p, card, _CARD_BG, 5.0)
        _draw_layout_body(p, card.adjusted(7, 6, -7, -6), layout_id)
        pen = QPen(_CARD_BORDER)
        pen.setWidthF(1.0)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(card, 5.0, 5.0)
    finally:
        p.end()
    return pix


# --------------------------------------------------------------------------- #
# Theme swatch
# --------------------------------------------------------------------------- #
def _color(value: str | None, fallback: str | QColor) -> QColor:
    """Return a valid ``QColor`` from ``value`` (hex) or ``fallback``."""
    if value:
        c = QColor(value)
        if c.isValid():
            return c
    return fallback if isinstance(fallback, QColor) else QColor(fallback)


def _primary_family(stack: str | None) -> str:
    """Return the first family from a CSS ``font-family`` stack string."""
    if not stack:
        return ""
    return stack.split(",")[0].strip().strip('"').strip("'")


def theme_preview(theme: Theme, size: QSize = THEME_THUMB) -> QPixmap:
    """Return a colour/typography swatch thumbnail for ``theme``."""
    cv = theme.css_vars
    qp = theme.qt_palette
    bg = _color(cv.get("bg") or qp.get("Window"), "#ffffff")
    fg = _color(cv.get("fg") or qp.get("WindowText"), "#222222")
    muted = _color(cv.get("fg-muted"), fg)
    heading = _color(cv.get("heading-color") or qp.get("WindowText"), fg)
    accent = _color(cv.get("link") or qp.get("Highlight"), "#4c6ef5")
    border = _color(cv.get("border"), "#cccccc")
    code_bg = _color(cv.get("bg-soft") or cv.get("code-bg"), "#f0f0f0")
    head_family = _primary_family(
        cv.get("font-family-headings") or cv.get("font-family-text")
    )

    pix = QPixmap(size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(size.width()), float(size.height())
        m = 3.0
        card = QRectF(m, m, w - 2 * m, h - 2 * m)
        _rounded(p, card, bg, 7.0)

        inner = card.adjusted(11, 14, -11, -10)
        x, y, iw, ih = inner.x(), inner.y(), inner.width(), inner.height()

        font = QFont(head_family) if head_family else QFont()
        font.setPixelSize(max(12, int(ih * 0.42)))
        font.setBold(True)
        p.setFont(font)
        p.setPen(heading)
        p.drawText(
            QRectF(x, y, iw, ih * 0.5),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop),
            "Aa",
        )
        _rounded(p, QRectF(x, y + ih * 0.50, iw * 0.42, 3.0), accent, 1.5)
        _rounded(p, QRectF(x, y + ih * 0.64, iw * 0.90, 3.5), muted, 1.5)
        _rounded(p, QRectF(x, y + ih * 0.76, iw * 0.72, 3.5), muted, 1.5)
        _rounded(p, QRectF(x, y + ih * 0.88, iw * 0.30, 6.0), code_bg, 2.0)

        dots = [accent, heading, _color(cv.get("table-header-bg"), accent)]
        for i, col in enumerate(dots):
            _rounded(
                p,
                QRectF(card.right() - 13 - i * 9, card.y() + 9, 6.0, 6.0),
                col,
                3.0,
            )

        pen = QPen(border)
        pen.setWidthF(1.0)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(card, 7.0, 7.0)
    finally:
        p.end()
    return pix
