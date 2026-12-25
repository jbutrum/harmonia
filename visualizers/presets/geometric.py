"""Geometric, Organic & Wave visualizer presets."""

from __future__ import annotations

import math
import random
from typing import Any

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


@register_preset
class KaleidoscopePreset(VisualizerPreset):
    name = "Kaleidoscope"
    category = "Geometric, Organic & Wave"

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
        max_r = min(width, height) * 0.45
        folds = 8
        spec = frame.spectrum
        n = min(16, max(4, int(spec.size)))
        if spec.size <= 0:
            return

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for f in range(folds):
            base_ang = (f / float(folds)) * 2.0 * math.pi + frame.phase * 0.22
            mirror = 1.0 if f % 2 == 0 else -1.0
            path = QPainterPath()
            for i in range(n):
                u = i / float(max(1, n - 1))
                v = float(spec[min(int(spec.size) - 1, int(u * int(spec.size)))])
                r = max_r * (0.15 + 0.85 * u)
                ang = base_ang + mirror * (0.28 * v + 0.12 * math.sin(frame.phase + u * 4.0))
                pt = QPointF(cx + math.cos(ang) * r, cy + math.sin(ang) * r)
                if i == 0:
                    path.moveTo(pt)
                else:
                    path.lineTo(pt)
            painter.setPen(QPen(palette(f / float(folds), 0.86), max(1.4, max_r * 0.016)))
            painter.drawPath(path)


@register_preset
class LiquidCrystalPreset(VisualizerPreset):
    name = "Liquid Crystal"
    category = "Geometric, Organic & Wave"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        mid = frame.bands.get("mid", 0.0)
        high = frame.bands.get("high", 0.0)
        r = max(14.0, min(width, height) * 0.11)
        dx = r * 1.55
        dy = r * math.sqrt(3.0) * 0.92
        cols = max(3, int(width // dx) + 2)
        rows = max(2, int(height // dy) + 2)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for c in range(cols):
            for row in range(rows):
                cx = c * dx
                cy = row * dy + (dy * 0.5 if c % 2 else 0.0)
                pulse = 0.65 + 0.35 * math.sin(frame.phase * 1.1 + c * 0.6 + row * 0.8)
                e = min(1.0, (mid * 0.6 + high * 0.4) * pulse + 0.2 * frame.beat)
                rad = r * (0.45 + 0.42 * e)
                pts = [
                    QPointF(cx + math.cos(a) * rad, cy + math.sin(a) * rad)
                    for a in (k * math.pi / 3.0 for k in range(6))
                ]
                t = ((c + row) * 0.13 + frame.phase * 0.05) % 1.0
                painter.setPen(QPen(palette(t, 0.35 + 0.60 * e), max(1.0, r * 0.08)))
                painter.setBrush(palette(t, 0.08 + 0.25 * e))
                painter.drawPolygon(QPolygonF(pts))


@register_preset
class MindPulsePreset(VisualizerPreset):
    name = "Mind Pulse"
    category = "Geometric, Organic & Wave"

    def __init__(self) -> None:
        self._ripples: list[float] = []
        self._cd = 0.0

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
        self._cd = max(0.0, self._cd - dt)
        if frame.beat > 0.35 and self._cd <= 0.0:
            self._ripples.append(0.0)
            self._cd = 0.18
        self._ripples = [r + dt * (0.45 + 0.5 * frame.bands.get("sub", 0.0)) for r in self._ripples if r + dt * 0.45 < 1.0][-10:]

        cx, cy = width * 0.5, height * 0.5
        max_r = min(width, height) * 0.46
        wf = frame.smooth_waveform
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        for r_idx, age in enumerate(self._ripples or [0.35, 0.7]):
            rad = max_r * (0.1 + 0.9 * age)
            path = QPainterPath()
            steps = 72
            for i in range(steps + 1):
                ang = (i / float(steps)) * 2.0 * math.pi
                w_idx = min(int(wf.size) - 1, int((i / float(steps)) * int(wf.size))) if wf.size > 0 else 0
                wob = float(wf[w_idx]) * max_r * 0.08 if wf.size > 0 else 0.0
                rr = rad + wob
                pt = QPointF(cx + math.cos(ang) * rr, cy + math.sin(ang) * rr)
                if i == 0:
                    path.moveTo(pt)
                else:
                    path.lineTo(pt)
            painter.setPen(QPen(palette((age + r_idx * 0.15) % 1.0, (1.0 - age) * 0.92), max(1.2, max_r * 0.02)))
            painter.drawPath(path)


@register_preset
class NeuralSynapsePreset(VisualizerPreset):
    name = "Neural Synapse"
    category = "Geometric, Organic & Wave"

    def __init__(self) -> None:
        rng = random.Random(512)
        # [x, y, vx, vy, color_t]
        self._nodes: list[list[float]] = [
            [rng.uniform(0.08, 0.92), rng.uniform(0.08, 0.92), rng.uniform(-0.08, 0.08), rng.uniform(-0.08, 0.08), rng.random()]
            for _ in range(22)
        ]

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
        spd = 1.0 + 1.5 * frame.beat
        for nd in self._nodes:
            nd[0] += nd[2] * dt * spd
            nd[1] += nd[3] * dt * spd
            if nd[0] < 0.05 or nd[0] > 0.95:
                nd[2] *= -1.0
            if nd[1] < 0.05 or nd[1] > 0.95:
                nd[3] *= -1.0

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        thresh = 0.28
        for i, a in enumerate(self._nodes):
            ax, ay = a[0] * width, a[1] * height
            for j in range(i + 1, len(self._nodes)):
                b = self._nodes[j]
                dist = math.hypot(a[0] - b[0], a[1] - b[1])
                if dist < thresh:
                    strength = (1.0 - dist / thresh) * (0.45 + 0.55 * frame.beat)
                    painter.setPen(QPen(palette((a[4] + b[4]) * 0.5, strength), max(1.0, 2.2 * strength)))
                    painter.drawLine(QPointF(ax, ay), QPointF(b[0] * width, b[1] * height))

        r = max(2.5, min(width, height) * (0.011 + 0.008 * frame.beat))
        painter.setPen(Qt.PenStyle.NoPen)
        for nd in self._nodes:
            painter.setBrush(palette(nd[4], 0.94))
            painter.drawEllipse(QPointF(nd[0] * width, nd[1] * height), r, r)


@register_preset
class RainbowWaveformPreset(VisualizerPreset):
    name = "Rainbow Waveform"
    category = "Geometric, Organic & Wave"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        wf = frame.waveform
        if wf.size < 2:
            return
        cy = height * 0.5
        amp = height * 0.42
        pts = min(140, int(wf.size))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        grad = QLinearGradient(0.0, 0.0, width, 0.0)
        for stop in (0.0, 0.25, 0.5, 0.75, 1.0):
            grad.setColorAt(stop, palette((stop + frame.phase * 0.06) % 1.0, 0.96))

        for layer in range(2):
            path = QPainterPath()
            scale = 1.0 if layer == 0 else 0.58
            for i in range(pts):
                u = i / float(pts - 1)
                idx = min(int(wf.size) - 1, int(u * int(wf.size)))
                y = cy - float(wf[idx]) * amp * scale
                if i == 0:
                    path.moveTo(u * width, y)
                else:
                    path.lineTo(u * width, y)
            pen = QPen(grad, max(1.6, height * (0.015 if layer == 0 else 0.008)))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPath(path)
