"""Daedalus poster artwork renderer, time formatter, and scaled QSS theme builder."""

from __future__ import annotations

import math
import re

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

from app.ui_skins import DEFAULT_UI_SKIN, UI_SKIN_COLORS


def _format_time(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _paint_poster_art(painter: QPainter, w: float, h: float, kind: str) -> None:
    """Shared vector canvas renderer for Daedalus Art Poster preset and pillar illustrations."""
    CYAN = QColor("#00E5FF")
    MAGENTA = QColor("#E0249A")
    GOLD = QColor("#F2B94B")
    WELL = QColor("#080B12")

    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.fillRect(QRectF(0.0, 0.0, w, h), WELL)

    mid_y = h * 0.5
    cx = w * 0.5

    if kind == "slot_1":
        # Clean Stage Bars: log-spaced symmetric bars with gold peak caps
        n = 21
        pad_x = w * 0.06
        usable_w = w - 2.0 * pad_x
        step = usable_w / n
        bar_w = max(1.5, step * 0.44)
        max_ext = h * 0.37
        center_i = (n - 1) * 0.5
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            dist = abs(i - center_i) / center_i
            envelope = (1.0 - dist) ** 1.75
            ext = max(1.5, max_ext * (0.10 + 0.90 * envelope))
            x = pad_x + i * step + (step - bar_w) * 0.5
            u = i / max(1, n - 1)
            r = int(round(0 + 235 * u))
            g = int(round(229 + 15 * u))
            b = int(round(255))
            c = QColor(min(255, r), min(255, g), b)
            painter.fillRect(QRectF(x, mid_y - ext, bar_w, ext * 2.0), c)
            painter.fillRect(QRectF(x, mid_y - ext - 3.0, bar_w, 1.8), GOLD)

    elif kind == "slot_2":
        # Smooth Ambient Waves: mirrored cyan & magenta waves pulled taut between two gold end ticks
        pad_x = w * 0.09
        usable_w = w - 2.0 * pad_x
        amp = h * 0.24
        samples = 80
        for color, sign in ((CYAN, -1.0), (MAGENTA, 1.0)):
            path = QPainterPath()
            for i in range(samples):
                u = i / (samples - 1)
                x = pad_x + u * usable_w
                env = math.sin(math.pi * u) ** 0.55
                y = mid_y + sign * math.sin(u * 3.0 * math.pi) * amp * env
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            painter.setPen(QPen(color, 1.7))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        tick_h = h * 0.20
        painter.setPen(QPen(GOLD, 1.6))
        painter.drawLine(QPointF(pad_x, mid_y - tick_h), QPointF(pad_x, mid_y + tick_h))
        painter.drawLine(QPointF(w - pad_x, mid_y - tick_h), QPointF(w - pad_x, mid_y + tick_h))

    elif kind == "slot_3":
        # Elements: three translucent diamond planes over a faint dotted grid
        painter.setPen(QPen(QColor(154, 168, 188, 38), 1.0, Qt.PenStyle.DotLine))
        for gx in range(1, 9):
            px = w * (gx / 9.0)
            painter.drawLine(QPointF(px, h * 0.14), QPointF(px, h * 0.86))
        for gy in range(1, 6):
            py = h * (0.14 + gy * 0.12)
            painter.drawLine(QPointF(w * 0.10, py), QPointF(w * 0.90, py))

        dx = w * 0.23
        dy = h * 0.17
        layers = (
            (h * 0.66, QColor(224, 36, 154, 145), QColor(224, 36, 154, 190)),
            (h * 0.50, QColor(122, 92, 255, 130), QColor(154, 140, 255, 175)),
            (h * 0.34, QColor(0, 229, 255, 135), QColor(110, 240, 255, 195)),
        )
        for cy_l, fill_c, edge_c in layers:
            poly = QPolygonF(
                [
                    QPointF(cx, cy_l - dy),
                    QPointF(cx + dx, cy_l),
                    QPointF(cx, cy_l + dy),
                    QPointF(cx - dx, cy_l),
                ]
            )
            painter.setBrush(fill_c)
            painter.setPen(QPen(edge_c, 0.9))
            painter.drawPolygon(poly)

    elif kind == "slot_4":
        # Ares & Aphrodite: colliding cyan & magenta arcs meeting at a single gold node
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for side, color in ((-1.0, CYAN), (1.0, MAGENTA)):
            edge_x = 0.0 if side < 0 else w
            for k in range(1, 7):
                spread = h * (0.085 * k)
                ctrl_x = cx + side * w * 0.18
                ctrl_y = mid_y + (spread * 0.95)
                for sign in (-1.0, 1.0):
                    path = QPainterPath(QPointF(edge_x, mid_y + sign * spread))
                    path.quadTo(QPointF(ctrl_x, mid_y + sign * ctrl_y - sign * mid_y), QPointF(cx, mid_y))
                    painter.setPen(QPen(color, 1.5))
                    painter.drawPath(path)
        # Single glowing gold center node
        painter.setPen(QPen(QColor(255, 232, 160, 200), 1.0))
        painter.setBrush(GOLD)
        painter.drawEllipse(QPointF(cx, mid_y), 4.2, 4.2)

    elif kind == "apeiron":
        # Continuous cyan/magenta dotted square-pixel sine wave entering from the left
        painter.setPen(QPen(QColor(154, 168, 188, 70), 1.0))
        painter.drawLine(QPointF(w * 0.06, mid_y), QPointF(w * 0.94, mid_y))
        n = 22
        pad_x = w * 0.08
        usable_w = w - 2.0 * pad_x
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            u = i / (n - 1)
            x = pad_x + u * usable_w
            amp = h * (0.14 + 0.18 * u)
            y = mid_y - math.sin(u * 3.1 * math.pi) * amp
            c = CYAN if (i // 2) % 2 == 0 else MAGENTA
            painter.fillRect(QRectF(x - 2.0, y - 2.0, 4.0, 4.0), c)

    elif kind == "perainonta":
        # Sharp cyan corner brackets + top ruler ticks + center crosshair
        px = w * 0.14
        py = h * 0.18
        tk = min(w, h) * 0.16
        painter.setPen(QPen(CYAN, 1.8))
        for bx, dx in ((px, tk), (w - px, -tk)):
            for by, dy in ((py, tk), (h - py, -tk)):
                painter.drawLine(QPointF(bx, by), QPointF(bx + dx, by))
                painter.drawLine(QPointF(bx, by), QPointF(bx, by + dy))
        painter.setPen(QPen(QColor(154, 168, 188, 95), 1.0))
        for i in range(1, 6):
            rx = px + (w - 2.0 * px) * (i / 6.0)
            painter.drawLine(QPointF(rx, py), QPointF(rx, py + 5.0))
        painter.setPen(QPen(QColor(154, 168, 188, 150), 1.1))
        painter.drawLine(QPointF(cx - 5.0, mid_y), QPointF(cx + 5.0, mid_y))
        painter.drawLine(QPointF(cx, mid_y - 5.0), QPointF(cx, mid_y + 5.0))

    elif kind == "arithmos":
        # Crisp mirrored cyan spectrum bars with detached gold peak caps
        heights = [0.42, 0.56, 0.68, 0.60, 0.48, 0.38, 0.62, 0.84, 0.72, 0.54, 0.40, 0.58, 0.64, 0.46]
        n = len(heights)
        pad_x = w * 0.09
        usable_w = w - 2.0 * pad_x
        step = usable_w / n
        bw = max(2.0, step * 0.62)
        max_h = h * 0.34
        painter.setPen(Qt.PenStyle.NoPen)
        for i, hv in enumerate(heights):
            bh = hv * max_h
            x = pad_x + i * step + (step - bw) * 0.5
            painter.fillRect(QRectF(x, mid_y - bh, bw, bh), CYAN)
            painter.fillRect(QRectF(x, mid_y + 1.0, bw, bh * 0.85), QColor(0, 229, 255, 78))
            painter.fillRect(QRectF(x, mid_y - bh - 4.0, bw, 2.2), GOLD)

    elif kind == "aphanes":
        # Three overlapping translucent panes showing depth without obscuring what lies beneath
        painter.setPen(Qt.PenStyle.NoPen)
        painter.fillRect(QRectF(w * 0.16, h * 0.18, w * 0.40, h * 0.42), QColor(154, 168, 188, 38))
        painter.fillRect(QRectF(w * 0.28, h * 0.30, w * 0.40, h * 0.42), QColor(0, 229, 255, 108))
        painter.fillRect(QRectF(w * 0.40, h * 0.42, w * 0.40, h * 0.42), QColor(224, 36, 154, 128))


def _ui_metrics(scale: float) -> dict[str, int]:
    """Compute scaled ControlWindow-only pixel metrics (OutputWindow always stays 1:1)."""
    s = max(1.0, min(1.75, float(scale)))

    def px(v: float) -> int:
        return max(1, int(round(v * s)))

    handle = px(18)
    groove = px(8)
    return {
        "scale_pct": int(round(s * 100)),
        "font_base": px(13),
        "font_section": px(14),
        "font_wordmark": px(20),
        "font_eyebrow": px(11),
        "font_sub": px(12),
        "font_mono": px(12),
        "font_footer": px(11),
        "font_card_title": px(14),
        "font_card_desc": px(11),
        "ctrl_h": px(32),
        "ctrl_pad_x": px(12),
        "compact_h": px(28),
        "compact_pad_x": px(10),
        "slider_groove": groove,
        "slider_handle": handle,
        "slider_handle_r": handle // 2,
        "slider_handle_margin": -max(4, (handle - groove) // 2),
        "meter_h": px(15),
        "meter_w": px(126),
        "group_pad": px(8),
        "group_top": px(10),
        "row_space": px(6),
        "slider_lbl_w": px(132),
        "slider_val_w": px(80),
        "spin_arrow_w": px(22),
        "chk_box": px(16),
        "table_row_h": px(32),
        "preview_min_h": px(96),
        "preview_max_h": px(116),
        "logo_box": px(44),
        "logo_img": px(38),
        "preset_art_h": px(48),
        "preset_card_min_h": px(142),
        "preset_desc_h": px(34),
        "pillar_art_h": px(82),
        "queue_h": px(112),
        "scrollbar_w": px(12),
        "band_btn_w": px(40),
        "band_btn_h": px(28),
        "gate_sld_w": px(112),
        "vol_sld_w": px(104),
        "col_artist_w": px(160),
        "col_album_w": px(160),
        "col_time_w": px(66),
        "col_fmt_w": px(64),
        "col_status_w": px(92),
        "time_lbl_w": px(116),
        "db_lbl_w": px(72),
        "vol_lbl_w": px(46),
        "gate_lbl_w": px(62),
        "diag_btn_w": px(58),
        "about_btn_w": px(36),
        "combo_hdr_w": px(116),
        "scale_hdr_w": px(86),
        "save_btn_w": px(58),
    }


def _build_scaled_qss(m: dict[str, int], skin: str = DEFAULT_UI_SKIN) -> str:
    """Build scaled ControlWindow QSS, retaining the original Daedalus theme by default."""
    colors = UI_SKIN_COLORS[skin]
    qss = f"""
        QWidget {{
            background-color: #0B0F17;
            color: #E8EEF5;
            font-family: "Segoe UI", sans-serif;
            font-size: {m['font_base']}px;
        }}
        QScrollArea {{
            background-color: #141B27;
            border: none;
        }}
        QScrollArea > QWidget > QWidget {{
            background-color: #141B27;
        }}
        QScrollBar:vertical {{
            background: #080B12;
            width: {m['scrollbar_w']}px;
            margin: 0px;
            border-radius: {m['scrollbar_w'] // 2}px;
        }}
        QScrollBar::handle:vertical {{
            background: #253042;
            min-height: {m['ctrl_h']}px;
            border-radius: {m['scrollbar_w'] // 2}px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: #00E5FF;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QScrollBar:horizontal {{
            background: #080B12;
            height: {m['scrollbar_w']}px;
            margin: 0px;
            border-radius: {m['scrollbar_w'] // 2}px;
        }}
        QScrollBar::handle:horizontal {{
            background: #253042;
            min-width: {m['ctrl_h']}px;
            border-radius: {m['scrollbar_w'] // 2}px;
        }}
        QScrollBar::handle:horizontal:hover {{
            background: #00E5FF;
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            width: 0px;
        }}
        QGroupBox {{
            background-color: #141B27;
            border: 1px solid #253042;
            border-radius: 6px;
            margin-top: {m['group_top']}px;
            padding: {m['group_pad']}px;
            padding-top: {m['group_pad'] + 3}px;
            font-size: {m['font_section']}px;
            font-weight: 600;
            color: #00E5FF;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 12px;
            padding: 0 6px;
            background-color: #0B0F17;
        }}
        QGroupBox QLabel {{
            background-color: transparent;
        }}
        QLabel#headerEyebrow {{
            color: #00E5FF;
            font-family: "Consolas", monospace;
            font-size: {m['font_eyebrow']}px;
            font-weight: 700;
            letter-spacing: 1px;
            background-color: transparent;
        }}
        QLabel#headerWordmark {{
            color: #E8EEF5;
            font-size: {m['font_wordmark']}px;
            font-weight: 800;
            letter-spacing: 2px;
            background-color: transparent;
        }}
        QLabel#headerSub {{
            color: #9AA8BC;
            font-size: {m['font_sub']}px;
            background-color: transparent;
        }}
        QLabel#sectionTitle {{
            color: #00E5FF;
            font-size: {m['font_section']}px;
            font-weight: 700;
            background-color: transparent;
        }}
        QLabel#sectionSub {{
            color: #9AA8BC;
            font-size: {m['font_sub']}px;
            font-weight: normal;
            background-color: transparent;
        }}
        QLabel#mutedLabel {{
            color: #9AA8BC;
            font-size: {m['font_sub']}px;
            background-color: transparent;
        }}
        QLabel#nowPlayingTitle {{
            color: #E8EEF5;
            font-size: {m['font_base']}px;
            font-weight: 600;
            background-color: transparent;
        }}
        QLabel#footerLegend {{
            color: #9AA8BC;
            font-family: "Consolas", monospace;
            font-size: {m['font_footer']}px;
            background-color: transparent;
        }}
        QLabel#diagBanner {{
            color: #9AA8BC;
            font-family: "Consolas", monospace;
            font-size: {m['font_mono']}px;
            background-color: #080B12;
            border: 1px solid #253042;
            border-radius: 4px;
            padding: 5px 8px;
        }}
        QLabel#valReadout {{
            color: #9AA8BC;
            font-family: "Consolas", monospace;
            font-size: {m['font_mono']}px;
            background-color: transparent;
        }}
        QLabel#statusBadge {{
            color: #00E5FF;
            font-size: {m['font_base']}px;
            font-weight: 600;
            background-color: transparent;
        }}
        QLabel#logoWell {{
            background-color: #080B12;
            border: 1px solid #253042;
            border-radius: 6px;
        }}
        QLabel#cardEyebrowCyan {{
            color: #00E5FF;
            font-family: "Consolas", monospace;
            font-size: {m['font_eyebrow']}px;
            font-weight: 700;
            letter-spacing: 1px;
            background-color: transparent;
        }}
        QLabel#cardEyebrowMagenta {{
            color: #E0249A;
            font-family: "Consolas", monospace;
            font-size: {m['font_eyebrow']}px;
            font-weight: 700;
            letter-spacing: 1px;
            background-color: transparent;
        }}
        QLabel#cardTitle {{
            color: #E8EEF5;
            font-size: {m['font_card_title']}px;
            font-weight: 700;
            background-color: transparent;
        }}
        QLabel#cardDesc {{
            color: #9AA8BC;
            font-size: {m['font_card_desc']}px;
            background-color: transparent;
        }}
        QLabel#dialogTitle {{
            color: #E8EEF5;
            font-size: {m['font_wordmark']}px;
            font-weight: 800;
            background-color: transparent;
        }}
        QLabel#dialogItalic {{
            color: #9AA8BC;
            font-size: {m['font_sub']}px;
            font-style: italic;
            background-color: transparent;
        }}
        QLabel#dialogFooter {{
            color: #9AA8BC;
            font-family: "Consolas", monospace;
            font-size: {m['font_footer']}px;
            background-color: transparent;
        }}
        QFrame#nowPlayingBar {{
            background-color: #141B27;
            border: 1px solid #253042;
            border-radius: 6px;
        }}
        QFrame#nowPlayingBar QLabel, QFrame#nowPlayingBar QCheckBox {{
            background-color: transparent;
            border: none;
        }}
        QFrame#presetCard, QFrame#pillarCard {{
            background-color: #141B27;
            border: 1px solid #253042;
            border-radius: 6px;
        }}
        QFrame#presetCard[activeSlot="true"] {{
            border: 2px solid #00E5FF;
        }}
        QFrame#presetCard:hover {{
            border: 1px solid #3C5373;
        }}
        QFrame#presetCard[activeSlot="true"]:hover {{
            border: 2px solid #00E5FF;
        }}
        QFrame#presetCard QLabel, QFrame#pillarCard QLabel {{
            background-color: transparent;
            border: none;
        }}
        QFrame#hairline {{
            background-color: #253042;
            max-height: 1px;
            border: none;
        }}
        QTabWidget::pane {{
            border: 1px solid #253042;
            border-radius: 6px;
            background-color: #141B27;
            padding: 6px;
        }}
        QTabWidget QWidget {{
            background-color: #141B27;
        }}
        QTabBar::tab {{
            background-color: transparent;
            color: #9AA8BC;
            border: none;
            border-bottom: 2px solid transparent;
            padding: 6px 14px;
            margin-right: 6px;
            font-size: {m['font_section']}px;
            font-weight: 600;
        }}
        QTabBar::tab:hover {{
            color: #E8EEF5;
        }}
        QTabBar::tab:selected {{
            background-color: transparent;
            color: #E8EEF5;
            border-bottom: 2px solid #00E5FF;
        }}
        QPushButton {{
            background-color: #1A2332;
            border: 1px solid #253042;
            border-radius: 5px;
            min-height: {m['ctrl_h'] - 2}px;
            padding: 1px {m['ctrl_pad_x']}px;
            color: #E8EEF5;
            font-size: {m['font_base']}px;
        }}
        QPushButton:hover {{
            background-color: #222F44;
            border-color: #00E5FF;
        }}
        QPushButton:checked {{
            background-color: #0D3347;
            border-color: #00E5FF;
            color: #FFFFFF;
            font-weight: 600;
        }}
        QPushButton#compactBtn {{
            min-height: {m['compact_h']}px;
            padding: 2px {m['compact_pad_x']}px;
            font-size: {m['font_sub']}px;
        }}
        QPushButton#bandQuickBtn {{
            min-height: {m['band_btn_h']}px;
            padding: 0px 4px;
            font-size: {m['font_mono']}px;
            font-family: "Consolas", monospace;
        }}
        QPushButton#presetRecallTitle {{
            background-color: transparent;
            border: none;
            min-height: {m['compact_h'] - 2}px;
            padding: 2px 0px;
            text-align: left;
            color: #E8EEF5;
            font-size: {m['font_card_title']}px;
            font-weight: 700;
        }}
        QPushButton#presetRecallTitle:hover {{
            color: #00E5FF;
        }}
        QPushButton#presetSaveBtn {{
            background-color: #0B0F17;
            border: 1px solid #253042;
            border-radius: 4px;
            min-height: {m['compact_h'] - 4}px;
            padding: 1px 6px;
            font-size: {m['font_eyebrow']}px;
            color: #9AA8BC;
        }}
        QPushButton#presetSaveBtn:hover {{
            border-color: #F2B94B;
            color: #F2B94B;
        }}
        QPushButton#blackoutBtn {{
            background-color: #141B27;
            border: 2px solid #EF4444;
            border-radius: 7px;
            color: #FCA5A5;
            font-weight: 800;
            letter-spacing: 0.6px;
            padding: 6px 14px;
            min-height: {max(34, m['ctrl_h'] + 2)}px;
        }}
        QPushButton#blackoutBtn:hover {{
            background-color: #2A1215;
            border-color: #FF6B6B;
            color: #FFFFFF;
        }}
        QPushButton#blackoutBtn:checked {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #DC2626, stop:1 #991B1B);
            border: 2px solid #FECACA;
            color: #FFFFFF;
        }}
        QPushButton:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTabBar::tab:focus {{
            border: 2px solid #00E5FF;
            outline: none;
        }}
        QCheckBox:focus {{
            color: #00E5FF;
            outline: none;
        }}
        QSlider:focus {{
            border: 1px solid #00E5FF;
            border-radius: 4px;
            background-color: #101826;
        }}
        QPushButton#freezeBtn:checked {{
            background-color: #12483E;
            border-color: #00E5FF;
        }}
        QPushButton#flashBtn {{
            background-color: #3B2E12;
            border-color: #F2B94B;
            color: #F2B94B;
        }}
        QPushButton#flashBtn:pressed {{
            background-color: #F2B94B;
            color: #0B0F17;
        }}
        QPushButton#alignBtn:checked {{
            background-color: #0C4B48;
            border-color: #00E5FF;
        }}
        QPushButton#testBtn:checked {{
            background-color: #541B4C;
            border-color: #E0249A;
        }}
        QCheckBox {{
            color: #E8EEF5;
            spacing: 8px;
            font-size: {m['font_base']}px;
            background-color: transparent;
        }}
        QCheckBox::indicator {{
            width: {m['chk_box']}px;
            height: {m['chk_box']}px;
            border: 1px solid #3C5373;
            border-radius: 3px;
            background-color: #080B12;
        }}
        QCheckBox::indicator:checked {{
            background-color: #00E5FF;
            border: 3px solid #080B12;
            outline: 1px solid #00E5FF;
        }}
        QComboBox, QSpinBox, QLineEdit {{
            background-color: #080B12;
            border: 1px solid #253042;
            border-radius: 5px;
            min-height: {m['ctrl_h'] - 2}px;
            padding: 1px {m['ctrl_pad_x'] - 2}px;
            color: #E8EEF5;
            font-size: {m['font_base']}px;
        }}
        QComboBox:hover, QSpinBox:hover, QLineEdit:hover, QLineEdit:focus {{
            border-color: #00E5FF;
        }}
        QSpinBox::up-button, QSpinBox::down-button {{
            background-color: #1A2332;
            border-left: 1px solid #253042;
            width: {m['spin_arrow_w']}px;
        }}
        QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
            background-color: #222F44;
        }}
        QTableWidget {{
            background-color: #080B12;
            alternate-background-color: #0E1420;
            border: 1px solid #253042;
            gridline-color: #1E2838;
            color: #E8EEF5;
            font-size: {m['font_base']}px;
        }}
        QTableWidget::item:selected {{
            background-color: #0D3A52;
            color: #FFFFFF;
        }}
        QHeaderView::section {{
            background-color: #141B27;
            color: #9AA8BC;
            border: none;
            border-right: 1px solid #253042;
            border-bottom: 1px solid #253042;
            padding: 6px 8px;
            font-size: {m['font_sub']}px;
            font-weight: 600;
        }}
        QListWidget {{
            background-color: #080B12;
            border: 1px solid #253042;
            border-radius: 4px;
            color: #E8EEF5;
            font-size: {m['font_sub']}px;
        }}
        QListWidget::item {{
            padding: 4px 8px;
        }}
        QListWidget::item:selected {{
            background-color: #0D3A52;
            color: #FFFFFF;
        }}
        QSlider::groove:horizontal {{
            height: {m['slider_groove']}px;
            background: #080B12;
            border: 1px solid #253042;
            border-radius: {m['slider_groove'] // 2}px;
        }}
        QSlider::handle:horizontal {{
            background: #E8EEF5;
            border: 2px solid #00E5FF;
            width: {m['slider_handle']}px;
            height: {m['slider_handle']}px;
            margin: {m['slider_handle_margin']}px 0;
            border-radius: {m['slider_handle_r']}px;
        }}
        QSlider::sub-page:horizontal {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00E5FF, stop:1 #E0249A);
            border-radius: {m['slider_groove'] // 2}px;
        }}
        QSlider::groove:vertical {{
            width: {m['slider_groove']}px;
            background: #080B12;
            border: 1px solid #253042;
            border-radius: {m['slider_groove'] // 2}px;
        }}
        QSlider::handle:vertical {{
            background: qlineargradient(
                x1:0, y1:0, x2:0, y2:1,
                stop:0.0 #F3F7FC,
                stop:0.42 #C2D0E0,
                stop:0.48 #080B12,
                stop:0.52 #080B12,
                stop:0.58 #C2D0E0,
                stop:1.0 #E8EEF5
            );
            border: 2px solid #00E5FF;
            height: {max(12, int(round(m['slider_handle'] * 0.72)))}px;
            margin: 0 -{max(8, int(round(m['slider_handle'] * 0.55)))}px;
            border-radius: 4px;
        }}
        QSlider::add-page:vertical {{
            background: qlineargradient(x1:0, y1:1, x2:0, y2:0, stop:0 #00E5FF, stop:1 #E0249A);
            border-radius: {m['slider_groove'] // 2}px;
        }}
        QSlider::handle:vertical:disabled {{
            background: #3C5373;
            border-color: #253042;
        }}
        QSlider::add-page:vertical:disabled {{
            background: #253042;
        }}
        QDial {{
            background-color: #141B27;
            color: #00E5FF;
        }}
        QDial:disabled {{
            background-color: #080B12;
            color: #3C5373;
        }}
        QProgressBar#signalMeter {{
            background-color: #080B12;
            border: 1px solid #253042;
            border-radius: 4px;
            min-height: {m['meter_h']}px;
            max-height: {m['meter_h']}px;
            text-align: center;
            color: transparent;
        }}
        QProgressBar#signalMeter::chunk {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00E5FF, stop:1 #E0249A);
            border-radius: 3px;
        }}
    """
    return re.sub(
        r"#[0-9A-Fa-f]{6}\b",
        lambda match: colors.get(match.group().upper(), match.group()),
        qss,
    )


class _DoubleClickResetFilter(QObject):
    def __init__(self, target, default_value: int) -> None:
        super().__init__(target)
        self._target = target
        self._default_value = int(default_value)

    def eventFilter(self, obj, event) -> bool:
        if obj is self._target and event.type() == QEvent.Type.MouseButtonDblClick:
            if self._target.isEnabled():
                self._target.setValue(self._default_value)
                return True
        return super().eventFilter(obj, event)


def install_double_click_reset(widget, default_value: int) -> None:
    """Install double-click-to-default reset on any QSlider or QDial."""
    if widget is None:
        return
    widget.setProperty("harmonia_default", int(default_value))
    flt = _DoubleClickResetFilter(widget, int(default_value))
    widget._dbl_reset_filter = flt
    widget.installEventFilter(flt)
