"""Crowd & Event VU Meter presets for sports, pep rallies, and live events."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


def _dvled_color(hex_str: str, state: Any, alpha_mult: float = 1.0) -> QColor:
    c = QColor(hex_str)
    dim = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) or 1.0)))
    op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) or 1.0)))
    return QColor(
        int(round(c.red() * dim)),
        int(round(c.green() * dim)),
        int(round(c.blue() * dim)),
        int(round(255.0 * op * max(0.0, min(1.0, alpha_mult)))),
    )


def _zone_color(frac: float, state: Any, alpha_mult: float = 1.0) -> QColor:
    if frac >= 0.84:
        return _dvled_color("#FF2A3C", state, alpha_mult)
    if frac >= 0.62:
        return _dvled_color("#FFB020", state, alpha_mult)
    return _dvled_color("#18E06F", state, alpha_mult)


@register_preset
class AnalogNeedleVuPreset(VisualizerPreset):
    name = "Analog Needle VU"
    category = "Crowd / VU Meters"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        m = min(width, height)
        cx = width * 0.5
        cy = height * 0.84
        r = min(width * 0.44, height * 0.72)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Sweeping arc (-150 deg to -30 deg in math radians; 0..1 -> -150..-30)
        arc_rect = QRectF(cx - r, cy - r, r * 2.0, r * 2.0)
        # Green/Amber normal arc (-20 to 0 dB) + Red zone (0 to +3 dB)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_dvled_color("#18E06F", state, 0.85), max(3.0, m * 0.025)))
        painter.drawArc(arc_rect, 150 * 16, -75 * 16)
        painter.setPen(QPen(_dvled_color("#FFB020", state, 0.9), max(3.0, m * 0.025)))
        painter.drawArc(arc_rect, 75 * 16, -24 * 16)
        painter.setPen(QPen(_dvled_color("#FF2A3C", state, 0.95), max(4.0, m * 0.032)))
        painter.drawArc(arc_rect, 51 * 16, -21 * 16)

        # Scale ticks (-20, -10, -5, -3, 0, +3)
        for frac in (0.0, 0.25, 0.5, 0.70, 0.85, 1.0):
            ang = math.radians(150.0 - frac * 120.0)
            p0 = QPointF(cx + math.cos(ang) * (r * 0.86), cy - math.sin(ang) * (r * 0.86))
            p1 = QPointF(cx + math.cos(ang) * (r * 1.04), cy - math.sin(ang) * (r * 1.04))
            painter.setPen(QPen(_zone_color(frac, state, 0.9), max(1.5, m * 0.01)))
            painter.drawLine(p0, p1)

        # Sweeping needle
        n_ang = math.radians(150.0 - frame.vu_norm * 120.0)
        tip = QPointF(cx + math.cos(n_ang) * (r * 0.96), cy - math.sin(n_ang) * (r * 0.96))
        painter.setPen(QPen(_dvled_color("#F8FAFC", state, 0.98), max(2.0, m * 0.02)))
        painter.drawLine(QPointF(cx, cy), tip)

        # Pivot cap + Peak/Clip lamp
        piv_r = max(4.0, m * 0.04)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_dvled_color("#CBD5E1", state, 0.95))
        painter.drawEllipse(QPointF(cx, cy), piv_r, piv_r)

        clip_lit = frame.vu_peak_norm >= 0.84
        lamp_r = max(4.0, m * 0.045)
        lamp_pt = QPointF(cx + r * 0.72, cy - r * 0.16)
        painter.setBrush(_dvled_color("#FF2A3C" if clip_lit else "#3F1D24", state, 0.98 if clip_lit else 0.45))
        painter.drawEllipse(lamp_pt, lamp_r, lamp_r)


@register_preset
class CrowdRoarThermometerPreset(VisualizerPreset):
    name = "Crowd Roar Thermometer"
    category = "Crowd / VU Meters"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        horiz = width > height * 1.65
        segs = 24
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)

        lit = int(round(frame.vu_norm * segs))
        pk_seg = int(round(frame.vu_session_norm * (segs - 1)))

        if horiz:
            pad_x = width * 0.04
            pad_y = height * 0.16
            uw = width - 2.0 * pad_x
            uh = height - 2.0 * pad_y
            step = uw / float(segs)
            sw = max(2.0, step * 0.78)
            for i in range(segs):
                frac = i / float(max(1, segs - 1))
                x = pad_x + i * step + (step - sw) * 0.5
                c = _zone_color(frac, state, 0.96 if i < lit else 0.14)
                painter.setBrush(c)
                painter.drawRect(QRectF(x, pad_y, sw, uh))
            # High-score session peak marker
            sx = pad_x + pk_seg * step + step * 0.5
            painter.setBrush(_dvled_color("#FFFFFF", state, 0.98))
            painter.drawRect(QRectF(sx - 2.0, pad_y * 0.4, 4.0, height - pad_y * 0.8))
        else:
            pad_x = width * 0.28
            pad_y = height * 0.06
            uw = max(12.0, width - 2.0 * pad_x)
            uh = max(16.0, height - 2.0 * pad_y)
            step = uh / float(segs)
            sh = max(2.0, step * 0.74)
            for i in range(segs):
                frac = i / float(max(1, segs - 1))
                y = pad_y + uh - (i + 1) * step + (step - sh) * 0.5
                c = _zone_color(frac, state, 0.96 if i < lit else 0.14)
                painter.setBrush(c)
                painter.drawRect(QRectF(pad_x, y, uw, sh))
            sy = pad_y + uh - (pk_seg + 0.5) * step
            painter.setBrush(_dvled_color("#FFFFFF", state, 0.98))
            painter.drawRect(QRectF(pad_x * 0.75, sy - 2.0, width - pad_x * 1.5, 4.0))


@register_preset
class DualStereoLedLadderPreset(VisualizerPreset):
    name = "Dual Stereo LED Ladder"
    category = "Crowd / VU Meters"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        wf = frame.raw_waveform
        bias = float(np.mean(np.abs(wf[: wf.size // 2])) - np.mean(np.abs(wf[wf.size // 2 :]))) if wf.size >= 4 else 0.0
        l_norm = max(0.0, min(1.0, frame.vu_norm + bias * 0.35))
        r_norm = max(0.0, min(1.0, frame.vu_norm - bias * 0.35))
        segs = 20
        pad_y = height * 0.08
        uh = max(12.0, height - 2.0 * pad_y)
        step = uh / float(segs)
        sh = max(2.0, step * 0.74)
        col_w = min(width * 0.24, max(16.0, width * 0.18))
        lx = width * 0.36 - col_w * 0.5
        rx = width * 0.64 - col_w * 0.5
        pk_row = int(round(frame.vu_peak_norm * (segs - 1)))

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        for ch_x, ch_v in ((lx, l_norm), (rx, r_norm)):
            lit = int(round(ch_v * segs))
            for i in range(segs):
                frac = i / float(max(1, segs - 1))
                y = pad_y + uh - (i + 1) * step + (step - sh) * 0.5
                is_lit = (i < lit) or (i == pk_row and pk_row > 0)
                painter.setBrush(_zone_color(frac, state, 0.96 if is_lit else 0.14))
                painter.drawRect(QRectF(ch_x, y, col_w, sh))

        # Crisp center scale ticks
        painter.setPen(QPen(_dvled_color("#94A3B8", state, 0.65), 1.5))
        for i in range(0, segs, 4):
            y = pad_y + uh - (i + 0.5) * step
            painter.drawLine(QPointF(width * 0.47, y), QPointF(width * 0.53, y))


@register_preset
class StadiumDbTachometerPreset(VisualizerPreset):
    name = "Stadium dB Tachometer"
    category = "Crowd / VU Meters"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        cx, cy = width * 0.5, height * 0.62
        r = min(width * 0.42, height * 0.52)
        arc_rect = QRectF(cx - r, cy - r, r * 2.0, r * 2.0)
        pen_w = max(5.0, r * 0.16)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Background track
        painter.setPen(QPen(_dvled_color("#1E293B", state, 0.35), pen_w))
        painter.drawArc(arc_rect, 210 * 16, -240 * 16)

        # Active tachometer sweep
        span_deg = -int(round(frame.vu_norm * 240.0))
        painter.setPen(QPen(_zone_color(frame.vu_norm, state, 0.95), pen_w))
        painter.drawArc(arc_rect, 210 * 16, span_deg * 16)

        # Session peak tick on outer rim
        pk_ang = math.radians(210.0 - frame.vu_session_norm * 240.0)
        p0 = QPointF(cx + math.cos(pk_ang) * (r * 0.85), cy - math.sin(pk_ang) * (r * 0.85))
        p1 = QPointF(cx + math.cos(pk_ang) * (r * 1.15), cy - math.sin(pk_ang) * (r * 1.15))
        painter.setPen(QPen(_dvled_color("#FFFFFF", state, 0.95), max(2.0, r * 0.04)))
        painter.drawLine(p0, p1)

        # Large numeric dB readout (if tall enough)
        if height >= 48.0:
            font = QFont("Consolas", max(10, int(round(r * 0.28))))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(_zone_color(frame.vu_norm, state, 0.98))
            txt = f"{frame.rms_db:+.0f} dB"
            painter.drawText(QRectF(cx - r, cy - r * 0.2, r * 2.0, r * 0.6), Qt.AlignmentFlag.AlignCenter, txt)


@register_preset
class HypeOverloadPulsePreset(VisualizerPreset):
    name = "Hype Overload Pulse"
    category = "Crowd / VU Meters"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        cx, cy = width * 0.5, height * 0.5
        max_r = min(width, height) * 0.46
        norm = frame.vu_norm
        redline = norm >= 0.84 or frame.vu_peak_norm >= 0.88
        rings = 6

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(rings):
            thresh = (i + 1) / float(rings)
            active = norm >= thresh * 0.85
            r = max_r * thresh * (1.0 + (0.06 * frame.beat if redline else 0.0))
            alpha = 0.95 if active else 0.14
            col = _zone_color(thresh, state, alpha)
            sw = max(2.0, max_r * (0.065 if active else 0.03))
            painter.setPen(QPen(col, sw))
            painter.drawEllipse(QPointF(cx, cy), r, r)
