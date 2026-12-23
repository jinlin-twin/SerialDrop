"""High-DPI crisp vector icons and hero illustrations rendered via QPainter.

All icons are drawn cleanly on a 24x24 logical coordinate grid with 2x
devicePixelRatio for razor-sharp rendering on Windows 100%-200% DPI displays,
without external SVG/PNG runtime dependencies.
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)


def _new_canvas(size: int, dpr: float = 2.0) -> tuple[QPixmap, QPainter]:
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    return pm, p


def _stroke_pen(color: str | QColor, width: float = 1.9) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def render_icon_pixmap(name: str, size: int = 18, color: str = "#334155", stroke: float = 1.85) -> QPixmap:
    """Render a named Lucide-style vector icon on a 24x24 logical viewBox."""
    pm, p = _new_canvas(size, dpr=2.0)
    scale = size / 24.0
    p.scale(scale, scale)
    pen = _stroke_pen(color, stroke)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "transfer":
        # Two crisp opposite horizontal transfer arrows
        p.drawLine(QPointF(4.5, 8.5), QPointF(19.5, 8.5))
        p.drawLine(QPointF(15.0, 4.2), QPointF(19.5, 8.5))
        p.drawLine(QPointF(15.0, 12.8), QPointF(19.5, 8.5))
        p.drawLine(QPointF(19.5, 16.0), QPointF(4.5, 16.0))
        p.drawLine(QPointF(9.0, 11.7), QPointF(4.5, 16.0))
        p.drawLine(QPointF(9.0, 20.3), QPointF(4.5, 16.0))

    elif name == "board":
        # Clean rounded speech bubble (continuous outer path, no seam)
        path = QPainterPath()
        path.moveTo(6.5, 4.2)
        path.lineTo(17.5, 4.2)
        path.quadTo(20.5, 4.2, 20.5, 7.2)
        path.lineTo(20.5, 13.8)
        path.quadTo(20.5, 16.8, 17.5, 16.8)
        path.lineTo(10.5, 16.8)
        path.lineTo(6.2, 20.2)
        path.lineTo(6.8, 16.8)
        path.lineTo(6.5, 16.8)
        path.quadTo(3.5, 16.8, 3.5, 13.8)
        path.lineTo(3.5, 7.2)
        path.quadTo(3.5, 4.2, 6.5, 4.2)
        p.drawPath(path)
        p.drawLine(QPointF(7.8, 8.8), QPointF(16.2, 8.8))
        p.drawLine(QPointF(7.8, 12.2), QPointF(13.4, 12.2))

    elif name == "history":
        # Clock / transfer record icon
        p.drawEllipse(QRectF(3.5, 3.5, 17.0, 17.0))
        p.drawLine(QPointF(12.0, 7.2), QPointF(12.0, 12.2))
        p.drawLine(QPointF(12.0, 12.2), QPointF(15.6, 14.3))

    elif name == "terminal":
        # Rounded terminal console icon
        p.drawRoundedRect(QRectF(3.0, 4.5, 18.0, 15.0), 3.0, 3.0)
        p.drawLine(QPointF(7.2, 9.2), QPointF(10.5, 12.0))
        p.drawLine(QPointF(10.5, 12.0), QPointF(7.2, 14.8))
        p.drawLine(QPointF(12.8, 14.8), QPointF(16.8, 14.8))

    elif name == "refresh":
        # Circular refresh arrow
        p.drawArc(QRectF(4.5, 4.5, 15.0, 15.0), 40 * 16, 285 * 16)
        p.drawLine(QPointF(18.5, 4.5), QPointF(19.2, 8.8))
        p.drawLine(QPointF(19.2, 8.8), QPointF(14.8, 8.5))

    elif name == "file_plus":
        path = QPainterPath()
        path.moveTo(6.0, 3.5)
        path.lineTo(13.8, 3.5)
        path.lineTo(18.5, 8.2)
        path.lineTo(18.5, 20.5)
        path.lineTo(6.0, 20.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(13.5, 3.7), QPointF(13.5, 8.5))
        p.drawLine(QPointF(13.5, 8.5), QPointF(18.3, 8.5))
        p.drawLine(QPointF(12.2, 11.8), QPointF(12.2, 17.2))
        p.drawLine(QPointF(9.5, 14.5), QPointF(14.9, 14.5))

    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3.5, 6.8)
        path.lineTo(9.2, 6.8)
        path.lineTo(11.2, 9.0)
        path.lineTo(20.5, 9.0)
        path.lineTo(20.5, 18.8)
        path.lineTo(3.5, 18.8)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "folder_plus":
        path = QPainterPath()
        path.moveTo(3.5, 6.8)
        path.lineTo(9.2, 6.8)
        path.lineTo(11.2, 9.0)
        path.lineTo(20.5, 9.0)
        path.lineTo(20.5, 18.8)
        path.lineTo(3.5, 18.8)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(12.0, 11.6), QPointF(12.0, 16.4))
        p.drawLine(QPointF(9.6, 14.0), QPointF(14.4, 14.0))

    elif name == "file":
        path = QPainterPath()
        path.moveTo(6.0, 3.5)
        path.lineTo(13.8, 3.5)
        path.lineTo(18.5, 8.2)
        path.lineTo(18.5, 20.5)
        path.lineTo(6.0, 20.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(13.5, 3.7), QPointF(13.5, 8.5))
        p.drawLine(QPointF(13.5, 8.5), QPointF(18.3, 8.5))
        p.drawLine(QPointF(9.0, 13.0), QPointF(15.5, 13.0))
        p.drawLine(QPointF(9.0, 16.5), QPointF(13.5, 16.5))

    elif name == "send":
        # Paper-plane send vector
        path = QPainterPath()
        path.moveTo(20.2, 4.0)
        path.lineTo(10.8, 13.4)
        p.drawPath(path)
        plane = QPainterPath()
        plane.moveTo(20.2, 4.0)
        plane.lineTo(14.2, 20.2)
        plane.lineTo(10.6, 13.4)
        plane.lineTo(3.8, 9.8)
        plane.closeSubpath()
        p.drawPath(plane)

    elif name == "trash":
        p.drawLine(QPointF(4.5, 6.5), QPointF(19.5, 6.5))
        p.drawLine(QPointF(9.2, 6.5), QPointF(9.2, 4.2))
        p.drawLine(QPointF(9.2, 4.2), QPointF(14.8, 4.2))
        p.drawLine(QPointF(14.8, 4.2), QPointF(14.8, 6.5))
        p.drawRoundedRect(QRectF(6.2, 6.5, 11.6, 13.5), 2.0, 2.0)
        p.drawLine(QPointF(10.0, 10.2), QPointF(10.0, 16.2))
        p.drawLine(QPointF(14.0, 10.2), QPointF(14.0, 16.2))

    elif name == "copy":
        p.drawRoundedRect(QRectF(8.5, 8.5, 11.5, 11.5), 2.2, 2.2)
        path = QPainterPath()
        path.moveTo(6.5, 15.5)
        path.lineTo(5.2, 15.5)
        path.quadTo(4.0, 15.5, 4.0, 14.3)
        path.lineTo(4.0, 5.2)
        path.quadTo(4.0, 4.0, 5.2, 4.0)
        path.lineTo(14.3, 4.0)
        path.quadTo(15.5, 4.0, 15.5, 5.2)
        path.lineTo(15.5, 6.5)
        p.drawPath(path)

    elif name == "check":
        p.drawLine(QPointF(5.2, 12.6), QPointF(9.8, 17.2))
        p.drawLine(QPointF(9.8, 17.2), QPointF(18.8, 7.2))

    elif name == "close":
        p.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5))
        p.drawLine(QPointF(17.5, 6.5), QPointF(6.5, 17.5))

    elif name == "plug":
        # Serial / cable plug icon
        p.drawLine(QPointF(8.5, 4.0), QPointF(8.5, 8.0))
        p.drawLine(QPointF(15.5, 4.0), QPointF(15.5, 8.0))
        p.drawRoundedRect(QRectF(6.0, 8.0, 12.0, 6.2), 2.8, 2.8)
        p.drawLine(QPointF(12.0, 14.2), QPointF(12.0, 20.2))

    elif name == "link":
        # Chain link
        p.drawRoundedRect(QRectF(3.5, 8.5, 10.0, 7.0), 3.5, 3.5)
        p.drawRoundedRect(QRectF(10.5, 8.5, 10.0, 7.0), 3.5, 3.5)

    elif name == "update":
        # Upward arrow inside circular arc (update check)
        p.drawArc(QRectF(4.0, 4.0, 16.0, 16.0), 115 * 16, 310 * 16)
        p.drawLine(QPointF(12.0, 16.0), QPointF(12.0, 8.2))
        p.drawLine(QPointF(8.8, 11.4), QPointF(12.0, 8.2))
        p.drawLine(QPointF(15.2, 11.4), QPointF(12.0, 8.2))

    elif name == "download":
        p.drawLine(QPointF(12.0, 4.5), QPointF(12.0, 15.2))
        p.drawLine(QPointF(8.0, 11.4), QPointF(12.0, 15.4))
        p.drawLine(QPointF(16.0, 11.4), QPointF(12.0, 15.4))
        p.drawLine(QPointF(5.0, 19.2), QPointF(19.0, 19.2))

    elif name == "computer":
        p.drawRoundedRect(QRectF(3.5, 4.8, 17.0, 11.6), 2.2, 2.2)
        p.drawLine(QPointF(9.0, 19.4), QPointF(15.0, 19.4))
        p.drawLine(QPointF(12.0, 16.4), QPointF(12.0, 19.4))

    elif name == "alert":
        p.drawEllipse(QRectF(3.5, 3.5, 17.0, 17.0))
        p.drawLine(QPointF(12.0, 8.0), QPointF(12.0, 13.0))
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12.0, 16.4), 0.9, 0.9)

    elif name == "info":
        p.drawEllipse(QRectF(3.5, 3.5, 17.0, 17.0))
        p.drawLine(QPointF(12.0, 11.2), QPointF(12.0, 16.4))
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12.0, 7.9), 0.9, 0.9)

    elif name == "folder_open":
        path = QPainterPath()
        path.moveTo(3.5, 7.0)
        path.lineTo(9.0, 7.0)
        path.lineTo(10.8, 9.2)
        path.lineTo(19.2, 9.2)
        path.lineTo(19.2, 12.0)
        p.drawPath(path)
        front = QPainterPath()
        front.moveTo(3.5, 7.0)
        front.lineTo(3.5, 18.6)
        front.lineTo(18.5, 18.6)
        front.lineTo(21.0, 12.0)
        front.lineTo(6.2, 12.0)
        front.lineTo(3.5, 18.6)
        p.drawPath(front)

    p.end()
    return pm


def make_icon(name: str, size: int = 16, color: str = "#334155", stroke: float = 1.9) -> QIcon:
    return QIcon(render_icon_pixmap(name, size=size, color=color, stroke=stroke))


def render_dialog_badge(kind: str, size: int = 46) -> QPixmap:
    """Render a soft double-ring semantic badge with a crisp centered vector icon."""
    palettes = {
        "pair": ("#DBEAFE", "#EFF6FF", "#2563EB", "transfer"),
        "receive": ("#D1FAE5", "#ECFDF5", "#059669", "download"),
        "update": ("#DBEAFE", "#EFF6FF", "#2563EB", "update"),
        "ok": ("#D1FAE5", "#ECFDF5", "#059669", "check"),
        "info": ("#E0E7FF", "#EEF2FF", "#4F46E5", "info"),
        "warn": ("#FEF3C7", "#FFFBEB", "#D97706", "alert"),
    }
    inner_bg, outer_bg, fg, icon_name = palettes.get(kind, palettes["pair"])

    pm, p = _new_canvas(size, dpr=2.0)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(outer_bg))
    p.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    p.setBrush(QColor(inner_bg))
    inset = size * 0.13
    p.drawEllipse(QRectF(inset, inset, size - 2 * inset, size - 2 * inset))

    glyph_size = int(round(size * 0.48))
    glyph = render_icon_pixmap(icon_name, size=glyph_size, color=fg, stroke=2.1)
    offset = (size - glyph_size) / 2.0
    p.drawPixmap(QPointF(offset, offset), glyph)
    p.end()
    return pm


def render_drop_hero(active: bool = True, size: int = 72) -> QPixmap:
    """Render a refined geometric empty-state illustration for the file drop zone."""
    pm, p = _new_canvas(size, dpr=2.0)
    scale = size / 72.0
    p.scale(scale, scale)

    # Soft radial ambient glow
    grad = QRadialGradient(36, 36, 34)
    if active:
        grad.setColorAt(0.0, QColor(37, 99, 235, 34))
        grad.setColorAt(0.65, QColor(59, 130, 246, 12))
        grad.setColorAt(1.0, QColor(37, 99, 235, 0))
    else:
        grad.setColorAt(0.0, QColor(148, 163, 184, 28))
        grad.setColorAt(1.0, QColor(148, 163, 184, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(grad))
    p.drawEllipse(QRectF(2, 2, 68, 68))

    # Back tilted card
    p.save()
    p.translate(36, 36)
    p.rotate(-10)
    p.setBrush(QColor("#EFF6FF" if active else "#F1F5F9"))
    p.setPen(QPen(QColor("#BFDBFE" if active else "#CBD5E1"), 1.4))
    p.drawRoundedRect(QRectF(-20, -18, 28, 34), 6, 6)
    p.restore()

    # Front card
    p.save()
    p.translate(36, 36)
    p.rotate(7)
    p.setBrush(QColor("#FFFFFF"))
    p.setPen(QPen(QColor("#93C5FD" if active else "#CBD5E1"), 1.5))
    p.drawRoundedRect(QRectF(-8, -18, 28, 34), 6, 6)
    # Subtle content lines on front card
    line_pen = _stroke_pen("#DBEAFE" if active else "#E2E8F0", 2.0)
    p.setPen(line_pen)
    p.drawLine(QPointF(-2, -8), QPointF(13, -8))
    p.drawLine(QPointF(-2, -2), QPointF(10, -2))
    p.restore()

    # Center cobalt upload badge circle
    circle_grad = QLinearGradient(24, 24, 48, 48)
    if active:
        circle_grad.setColorAt(0.0, QColor("#3B82F6"))
        circle_grad.setColorAt(1.0, QColor("#1D4ED8"))
    else:
        circle_grad.setColorAt(0.0, QColor("#94A3B8"))
        circle_grad.setColorAt(1.0, QColor("#64748B"))
    p.setBrush(QBrush(circle_grad))
    p.setPen(QPen(QColor("#FFFFFF"), 2.5))
    p.drawEllipse(QRectF(22, 24, 28, 28))

    # Crisp white upward transfer arrow inside circle
    p.setPen(_stroke_pen("#FFFFFF", 2.2))
    p.drawLine(QPointF(36, 43), QPointF(36, 32.5))
    p.drawLine(QPointF(31.8, 36.5), QPointF(36, 32.3))
    p.drawLine(QPointF(40.2, 36.5), QPointF(36, 32.3))

    p.end()
    return pm


def render_empty_state_art(kind: str = "board", size: int = 64) -> QPixmap:
    """Render minimal empty-state art for the message board or transfer history."""
    pm, p = _new_canvas(size, dpr=2.0)
    scale = size / 64.0
    p.scale(scale, scale)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#EFF6FF"))
    p.drawEllipse(QRectF(4, 4, 56, 56))
    p.setBrush(QColor("#DBEAFE"))
    p.drawEllipse(QRectF(12, 12, 40, 40))

    icon_name = "board" if kind == "board" else "history"
    glyph = render_icon_pixmap(icon_name, size=24, color="#2563EB", stroke=2.0)
    p.drawPixmap(QPointF(20, 20), glyph)
    p.end()
    return pm


def render_file_type_badge(is_dir: bool, size: int = 34) -> QPixmap:
    """Render a rounded square icon badge for queue items (file vs folder)."""
    pm, p = _new_canvas(size, dpr=2.0)
    bg = "#FEF3C7" if is_dir else "#EFF6FF"
    border = "#FDE68A" if is_dir else "#DBEAFE"
    fg = "#D97706" if is_dir else "#2563EB"

    p.setBrush(QColor(bg))
    p.setPen(QPen(QColor(border), 1.0))
    p.drawRoundedRect(QRectF(0.5, 0.5, size - 1.0, size - 1.0), 8.5, 8.5)

    glyph_sz = int(round(size * 0.54))
    glyph = render_icon_pixmap("folder" if is_dir else "file", size=glyph_sz, color=fg, stroke=1.9)
    off = (size - glyph_sz) / 2.0
    p.drawPixmap(QPointF(off, off), glyph)
    p.end()
    return pm
