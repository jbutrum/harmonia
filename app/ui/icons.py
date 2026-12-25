"""24x24 classical Harmonia vector iconography and swappable Brand Logo renderer."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap

try:
    from PySide6.QtSvg import QSvgRenderer
except Exception:
    QSvgRenderer = None  # type: ignore[assignment]


ICON_NAMES: tuple[str, ...] = (
    "resonant_clasp",
    "h_monogram",
    "ismenia",
    "sparti",
    "dextrarum",
    "amphisbaena",
    "elysium",
    "brand_slot",
    "strung_lyre",
)


def _scale_pen(color: QColor, size_px: int, base_stroke: float = 1.75) -> QPen:
    pen = QPen(color, max(1.0, base_stroke * (float(size_px) / 24.0)))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def paint_icon(
    painter: QPainter,
    name: str,
    size_px: int,
    primary: QColor,
    secondary: QColor | None = None,
) -> None:
    """Draw a crisp icon on a strict 24x24 logical grid (scaled to size_px)."""
    sec = secondary if secondary is not None else primary
    s = float(max(12, int(size_px))) / 24.0
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(s, s)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    p1 = QPen(primary, 1.75)
    p1.setCapStyle(Qt.PenCapStyle.RoundCap)
    p1.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p2 = QPen(sec, 1.75)
    p2.setCapStyle(Qt.PenCapStyle.RoundCap)
    p2.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

    if name == "resonant_clasp":
        # Vertical tuning-fork / lyre pillar + counter-rotating serpent waves crossing at Phi (y ~ 9.2)
        p_mark = QPen(primary, 2.2)
        p_mark.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(p_mark)
        painter.drawLine(QPointF(12.0, 3.0), QPointF(12.0, 21.0))
        painter.drawLine(QPointF(8.5, 3.5), QPointF(8.5, 9.0))
        painter.drawLine(QPointF(15.5, 3.5), QPointF(15.5, 9.0))
        painter.drawArc(QRectF(8.5, 6.0, 7.0, 6.0), 180 * 16, 180 * 16)
        w1 = QPainterPath()
        w2 = QPainterPath()
        for i in range(25):
            u = i / 24.0
            y = 4.0 + u * 16.0
            dx = 5.2 * math.sin((u - 0.382) * 2.0 * math.pi)
            if i == 0:
                w1.moveTo(12.0 + dx, y)
                w2.moveTo(12.0 - dx, y)
            else:
                w1.lineTo(12.0 + dx, y)
                w2.lineTo(12.0 - dx, y)
        painter.setPen(QPen(primary, 1.8))
        painter.drawPath(w1)
        painter.setPen(QPen(sec, 1.8))
        painter.drawPath(w2)

    elif name == "h_monogram":
        # Two parallel vertical pillars joined by a mortise-and-tenon crossbar
        p_h = QPen(primary, 2.2)
        p_h.setCapStyle(Qt.PenCapStyle.SquareCap)
        painter.setPen(p_h)
        painter.drawLine(QPointF(6.5, 4.0), QPointF(6.5, 20.0))
        painter.drawLine(QPointF(17.5, 4.0), QPointF(17.5, 20.0))
        painter.setPen(QPen(sec, 2.0))
        painter.drawLine(QPointF(4.5, 12.0), QPointF(19.5, 12.0))
        painter.drawRect(QRectF(10.0, 10.0, 4.0, 4.0))

    elif name == "ismenia":
        # Single oscillating sine wave emerging from a circular source dot
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(sec)
        painter.drawEllipse(QPointF(4.5, 12.0), 2.1, 2.1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        for i in range(25):
            u = i / 24.0
            x = 6.5 + u * 14.5
            y = 12.0 - 5.2 * math.sin(u * 2.5 * math.pi)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        painter.setPen(p1)
        painter.drawPath(path)

    elif name == "sparti":
        # Five vertical bars of stepped height anchored to a shared baseline
        painter.setPen(p1)
        painter.drawLine(QPointF(3.5, 19.5), QPointF(20.5, 19.5))
        heights = (6.0, 11.0, 15.0, 10.0, 7.5)
        for idx, bh in enumerate(heights):
            x = 5.0 + idx * 3.5
            painter.setPen(p2 if idx == 2 else p1)
            painter.drawLine(QPointF(x, 19.5), QPointF(x, 19.5 - bh))

    elif name == "dextrarum":
        # Two mirrored brackets/waves interlocking at a central vertical axis
        painter.setPen(QPen(primary, 1.2))
        painter.drawLine(QPointF(12.0, 4.0), QPointF(12.0, 20.0))
        painter.setPen(p1)
        left = QPainterPath()
        left.moveTo(4.0, 7.0)
        left.cubicTo(9.0, 7.0, 9.0, 12.0, 12.0, 12.0)
        left.cubicTo(9.0, 12.0, 9.0, 17.0, 4.0, 17.0)
        painter.drawPath(left)
        painter.setPen(p2)
        right = QPainterPath()
        right.moveTo(20.0, 7.0)
        right.cubicTo(15.0, 7.0, 15.0, 12.0, 12.0, 12.0)
        right.cubicTo(15.0, 12.0, 15.0, 17.0, 20.0, 17.0)
        painter.drawPath(right)

    elif name == "amphisbaena":
        # Split circle with two opposing arrowheads biting at the threshold point
        painter.setPen(p1)
        painter.drawArc(QRectF(4.5, 4.5, 15.0, 15.0), 25 * 16, 130 * 16)
        painter.setPen(p2)
        painter.drawArc(QRectF(4.5, 4.5, 15.0, 15.0), 205 * 16, 130 * 16)
        painter.setPen(p2)
        painter.drawLine(QPointF(17.5, 7.0), QPointF(19.5, 9.5))
        painter.drawLine(QPointF(17.5, 7.0), QPointF(15.0, 8.2))
        painter.setPen(p1)
        painter.drawLine(QPointF(6.5, 17.0), QPointF(4.5, 14.5))
        painter.drawLine(QPointF(6.5, 17.0), QPointF(9.0, 15.8))

    elif name == "elysium":
        # Two parallel, phase-aligned smooth waves flowing horizontally
        for dy, pen in ((-2.6, p1), (2.6, p2)):
            path = QPainterPath()
            for i in range(25):
                u = i / 24.0
                x = 3.5 + u * 17.0
                y = 12.0 + dy + 2.8 * math.sin(u * 2.0 * math.pi)
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            painter.setPen(pen)
            painter.drawPath(path)

    elif name == "brand_slot":
        # Square keystone frame with centered plus/swap chevron badge
        painter.setPen(p1)
        painter.drawRoundedRect(QRectF(4.0, 4.0, 16.0, 16.0), 2.5, 2.5)
        painter.setPen(p2)
        painter.drawLine(QPointF(12.0, 8.5), QPointF(12.0, 15.5))
        painter.drawLine(QPointF(8.5, 12.0), QPointF(15.5, 12.0))

    elif name == "strung_lyre":
        # U-shaped yoke with three vertical strings vibrating outward
        painter.setPen(p1)
        yoke = QPainterPath()
        yoke.moveTo(6.0, 5.0)
        yoke.lineTo(6.0, 13.5)
        yoke.arcTo(QRectF(6.0, 8.0, 12.0, 11.5), 180.0, 180.0)
        yoke.lineTo(18.0, 5.0)
        painter.drawPath(yoke)
        painter.drawLine(QPointF(5.0, 5.5), QPointF(19.0, 5.5))
        painter.setPen(p2)
        for sx in (9.5, 12.0, 14.5):
            painter.drawLine(QPointF(sx, 6.0), QPointF(sx, 18.0))

    painter.restore()


def render_icon(
    name: str,
    size_px: int = 24,
    primary: str | QColor = "#E8EEF5",
    secondary: str | QColor = "#00E5FF",
) -> QIcon:
    px = max(12, int(size_px))
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    paint_icon(painter, name, px, QColor(primary), QColor(secondary))
    painter.end()
    return QIcon(pm)


def render_brand_pixmap(
    size_px: int,
    custom_path: Path | None = None,
    primary: str | QColor = "#00E5FF",
    secondary: str | QColor = "#E0249A",
    wide_aspect: bool = False,
) -> QPixmap:
    """Render user-swappable 1:1 (or 4:1 wide) brand logo with safe-zone contrast framing."""
    w = max(16, int(size_px) * (4 if wide_aspect else 1))
    h = max(16, int(size_px))
    pm = QPixmap(w, h)
    pm.fill(Qt.GlobalColor.transparent)

    if custom_path is not None and custom_path.is_file():
        pad = max(2, int(round(h * 0.08)))
        target_w = max(8, w - 2 * pad)
        target_h = max(8, h - 2 * pad)
        src_img: QImage | None = None
        if custom_path.suffix.lower() == ".svg" and QSvgRenderer is not None:
            ren = QSvgRenderer(str(custom_path))
            if ren.isValid():
                tmp = QImage(target_w, target_h, QImage.Format.Format_ARGB32_Premultiplied)
                tmp.fill(Qt.GlobalColor.transparent)
                sp = QPainter(tmp)
                ren.render(sp, QRectF(0.0, 0.0, float(target_w), float(target_h)))
                sp.end()
                src_img = tmp
        else:
            raw = QImage(str(custom_path))
            if not raw.isNull():
                src_img = raw.scaled(
                    target_w,
                    target_h,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
        if src_img is not None:
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            # Subtle luminance/contrast framing behind dark custom logos
            p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawRoundedRect(QRectF(1.0, 1.0, float(w - 2), float(h - 2)), 6.0, 6.0)
            ox = (w - src_img.width()) // 2
            oy = (h - src_img.height()) // 2
            p.drawImage(ox, oy, src_img)
            p.end()
            return pm

    # Default mark: The Resonant Clasp centered inside safe zone
    painter = QPainter(pm)
    icon_sz = max(12, int(round(min(w, h) * 0.88)))
    painter.translate((w - icon_sz) * 0.5, (h - icon_sz) * 0.5)
    paint_icon(painter, "resonant_clasp", icon_sz, QColor(primary), QColor(secondary))
    painter.end()
    return pm
