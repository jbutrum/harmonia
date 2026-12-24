"""Radial and geometric visualizer presets."""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QPolygonF

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


@register_preset
class CircularSunburstPreset(VisualizerPreset):
    name = "Circular Sunburst"
    category = "Radial / Geometric"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        levels = frame.spectrum
        n = int(levels.size)
        if n <= 0:
            return
        cx, cy = width * 0.5, height * 0.5
        m = min(width, height)
        r_in = m * (0.16 + 0.05 * frame.bands.get("bass", 0.0))
        r_span = m * 0.31
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        sw = max(1.5, min(6.0, (2.0 * math.pi * r_in) / max(1, n) * 0.55))

        for i in range(n):
            ang = (i / float(n)) * 2.0 * math.pi + frame.phase * 0.15
            v = max(0.0, min(1.0, float(levels[i])))
            r_out = r_in + max(2.0, v * r_span)
            p0 = QPointF(cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in)
            p1 = QPointF(cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out)
            pen = QPen(palette(i / max(1, n - 1), 0.95), sw)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(p0, p1)


@register_preset
class ConcentricBeatRingsPreset(VisualizerPreset):
    name = "Concentric Beat Rings"
    category = "Radial / Geometric"

    def __init__(self) -> None:
        self._rings: list[tuple[float, float]] = []  # (age_0_to_1, color_t)
        self._cooldown: float = 0.0

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        dt = max(0.001, min(0.1, frame.dt))
        self._cooldown = max(0.0, self._cooldown - dt)
        if frame.beat > 0.38 and self._cooldown <= 0.0:
            self._rings.append((0.0, (frame.phase * 0.25) % 1.0))
            self._cooldown = 0.14

        next_rings: list[tuple[float, float]] = []
        speed = 0.55 + 0.65 * frame.bands.get("bass", 0.0)
        for age, ct in self._rings:
            na = age + dt * speed
            if na < 1.0:
                next_rings.append((na, ct))
        self._rings = next_rings[-12:]

        cx, cy = width * 0.5, height * 0.5
        max_r = min(width, height) * 0.48
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # Base breathing core ring
        core_r = max_r * (0.14 + 0.12 * frame.bands.get("sub", 0.0))
        painter.setPen(QPen(palette(0.15, 0.85), max(1.5, max_r * 0.025)))
        painter.drawEllipse(QPointF(cx, cy), core_r, core_r)

        for age, ct in self._rings:
            r = core_r + age * (max_r - core_r)
            alpha = (1.0 - age) ** 1.3
            painter.setPen(QPen(palette(ct, alpha), max(1.2, max_r * 0.02 * (1.0 - 0.5 * age))))
            painter.drawEllipse(QPointF(cx, cy), r, r)


@register_preset
class HarmonicRosePreset(VisualizerPreset):
    name = "Harmonic Rose"
    category = "Radial / Geometric"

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
        max_r = min(width, height) * 0.44
        sub = frame.bands.get("sub", 0.0)
        mid = frame.bands.get("mid", 0.0)
        high = frame.bands.get("high", 0.0)
        petals = 5.0 + round(mid * 4.0)
        steps = 180

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        for i in range(steps + 1):
            theta = (i / float(steps)) * 2.0 * math.pi
            mod = 0.55 + 0.30 * math.cos(petals * theta + frame.phase * 0.8) + 0.15 * high * math.sin(theta * 11.0 - frame.phase)
            r = max_r * (0.35 + 0.65 * sub) * mod
            x = cx + math.cos(theta) * r
            y = cy + math.sin(theta) * r
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)

        pen = QPen(palette((0.3 + frame.beat * 0.4) % 1.0, 0.92), max(1.5, max_r * 0.022))
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)


@register_preset
class FrequencyRadarPreset(VisualizerPreset):
    name = "Frequency Radar"
    category = "Radial / Geometric"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        spec = frame.spectrum
        n = int(spec.size)
        if n < 3:
            return
        spokes = min(24, max(6, n))
        cx, cy = width * 0.5, height * 0.5
        max_r = min(width, height) * 0.45
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Subtle radar rings
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(palette(0.5, 0.18), 1.0))
        for frac in (0.33, 0.66, 1.0):
            rr = max_r * frac
            painter.drawEllipse(QPointF(cx, cy), rr, rr)

        pts: list[QPointF] = []
        for i in range(spokes):
            idx = min(n - 1, int((i / float(spokes)) * n))
            v = max(0.08, min(1.0, float(spec[idx])))
            ang = (i / float(spokes)) * 2.0 * math.pi - math.pi * 0.5 + frame.phase * 0.12
            r = max_r * v
            pts.append(QPointF(cx + math.cos(ang) * r, cy + math.sin(ang) * r))

        poly = QPolygonF(pts)
        painter.setPen(QPen(palette(0.8, 0.95), max(1.5, max_r * 0.02)))
        painter.setBrush(palette(0.35, 0.35))
        painter.drawPolygon(poly)


@register_preset
class TunnelGridPreset(VisualizerPreset):
    name = "Tunnel Grid"
    category = "Radial / Geometric"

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
        max_r = math.hypot(cx, cy)
        bass = frame.bands.get("bass", 0.0)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # Radial perspective spokes
        spoke_count = 12
        for i in range(spoke_count):
            ang = (i / float(spoke_count)) * 2.0 * math.pi + frame.phase * 0.18
            painter.setPen(QPen(palette(i / float(spoke_count), 0.35), 1.2))
            painter.drawLine(
                QPointF(cx + math.cos(ang) * max_r * 0.08, cy + math.sin(ang) * max_r * 0.08),
                QPointF(cx + math.cos(ang) * max_r, cy + math.sin(ang) * max_r),
            )

        # Moving perspective rings
        ring_count = 8
        scroll = (frame.phase * 0.45) % 1.0
        for r_i in range(ring_count):
            t = (r_i + scroll) / float(ring_count)
            persp = t * t
            r = max_r * (0.06 + 0.94 * persp) * (1.0 + 0.08 * bass)
            painter.setPen(QPen(palette(t, 0.25 + 0.70 * t), max(1.0, 3.0 * persp)))
            painter.drawEllipse(QPointF(cx, cy), r, r * (height / max(1.0, width)))
