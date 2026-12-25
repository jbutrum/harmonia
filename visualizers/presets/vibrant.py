"""Vibrant & Playful visualizer presets."""

from __future__ import annotations

import math
import random
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


@register_preset
class BubblegumBlissPreset(VisualizerPreset):
    name = "Bubblegum Bliss"
    category = "Vibrant & Playful"

    def __init__(self) -> None:
        self._rng = random.Random(77)
        # [x, y, vy, r, color_t]
        self._bubbles: list[list[float]] = [
            [self._rng.uniform(0.05, 0.95), self._rng.uniform(0.05, 0.95), self._rng.uniform(0.08, 0.22), self._rng.uniform(0.025, 0.07), self._rng.random()]
            for _ in range(26)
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
        mid = frame.bands.get("mid", 0.0)
        high = frame.bands.get("high", 0.0)
        m = min(width, height)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for b in self._bubbles:
            b[1] -= dt * b[2] * (1.0 + 0.9 * frame.beat)
            if b[1] < -0.1 or (high > 0.72 and self._rng.random() < 0.04):
                b[1] = 1.08
                b[0] = self._rng.uniform(0.05, 0.95)
            wobble = 0.015 * math.sin(frame.phase * 1.4 + b[4] * 10.0) * (0.4 + mid)
            px = (b[0] + wobble) * width
            py = b[1] * height
            r = max(3.0, b[3] * m * (1.0 + 0.25 * frame.beat))
            painter.setPen(QPen(palette(b[4], 0.85), max(1.2, r * 0.12)))
            painter.setBrush(palette(b[4], 0.30))
            painter.drawEllipse(QPointF(px, py), r, r)


@register_preset
class ChibiMeterPreset(VisualizerPreset):
    name = "Chibi Meter"
    category = "Vibrant & Playful"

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
        n = min(16, max(6, int(spec.size)))
        if spec.size <= 0:
            return
        step = width / float(n)
        bw = max(4.0, step * 0.72)
        squash = 1.0 + 0.14 * frame.beat
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for i in range(n):
            idx = min(int(spec.size) - 1, int((i / float(n)) * int(spec.size)))
            v = max(0.06, min(1.0, float(spec[idx])))
            bh = max(bw, v * height * 0.9)
            w_cur = min(step * 0.9, bw * (1.0 + 0.12 * v * squash))
            x = i * step + (step - w_cur) * 0.5
            y = height - bh
            rad = min(w_cur, bh) * 0.45
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette(i / max(1, n - 1), 0.94))
            painter.drawRoundedRect(QRectF(x, y, w_cur, bh), rad, rad)
            if w_cur >= 14.0 and bh >= 18.0:
                eye_r = max(1.5, w_cur * 0.08)
                painter.setBrush(QColor(255, 255, 255, 220))
                painter.drawEllipse(QPointF(x + w_cur * 0.34, y + w_cur * 0.38), eye_r, eye_r)
                painter.drawEllipse(QPointF(x + w_cur * 0.66, y + w_cur * 0.38), eye_r, eye_r)


@register_preset
class ConfettiBlastPreset(VisualizerPreset):
    name = "Confetti Blast"
    category = "Vibrant & Playful"

    def __init__(self) -> None:
        self._rng = random.Random(314)
        # [x, y, vx, vy, angle, spin, life, color_t]
        self._bits: list[list[float]] = []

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
        if frame.beat > 0.35 and len(self._bits) < 120:
            burst = int(4 + 10 * frame.beat + 6 * frame.bands.get("high", 0.0))
            for _ in range(burst):
                ang = self._rng.uniform(-math.pi * 0.85, -math.pi * 0.15)
                spd = self._rng.uniform(0.35, 1.05)
                self._bits.append([
                    0.5,
                    0.82,
                    math.cos(ang) * spd,
                    math.sin(ang) * spd,
                    self._rng.uniform(0.0, 360.0),
                    self._rng.uniform(-240.0, 240.0),
                    1.6,
                    self._rng.random(),
                ])

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        sz = max(4.0, min(12.0, min(width, height) * 0.02))
        alive: list[list[float]] = []
        for b in self._bits:
            b[6] -= dt
            if b[6] <= 0.0:
                continue
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            b[3] += 0.75 * dt  # gentle gravity
            b[4] += b[5] * dt
            painter.save()
            painter.translate(b[0] * width, b[1] * height)
            painter.rotate(b[4])
            painter.setBrush(palette(b[7], min(1.0, b[6])))
            painter.drawRect(QRectF(-sz * 0.6, -sz * 0.25, sz * 1.2, sz * 0.5))
            painter.restore()
            alive.append(b)
        self._bits = alive


@register_preset
class LumenadePreset(VisualizerPreset):
    name = "Lumenade"
    category = "Vibrant & Playful"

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
        n = max(16, int(spec.size)) if spec.size > 0 else 16
        mid = frame.bands.get("mid", 0.0)
        high = frame.bands.get("high", 0.0)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for layer in range(3):
            base_y = height * (0.62 + layer * 0.12)
            path = QPainterPath()
            path.moveTo(0.0, height)
            for i in range(n):
                x = (i / max(1, n - 1)) * width
                sv = float(spec[min(int(spec.size) - 1, i)]) if spec.size > 0 else 0.1
                wave = math.sin(frame.phase * (1.2 + layer * 0.3) + i * 0.35) * height * 0.06 * (0.5 + mid)
                y = base_y - sv * height * (0.28 - layer * 0.06) + wave
                path.lineTo(x, y)
            path.lineTo(width, height)
            path.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette(0.15 + layer * 0.22, 0.52 - layer * 0.10))
            painter.drawPath(path)

        # Effervescent micro-droplets on high energy
        count = int(6 + 16 * high)
        painter.setPen(Qt.PenStyle.NoPen)
        for d in range(count):
            px = ((d * 0.173 + frame.phase * 0.05) % 1.0) * width
            py = (1.0 - ((d * 0.271 + frame.phase * 0.22) % 1.0)) * height
            r = max(1.5, min(width, height) * 0.008)
            painter.setBrush(palette(0.9, 0.78))
            painter.drawEllipse(QPointF(px, py), r, r)


@register_preset
class MetallicCandyPreset(VisualizerPreset):
    name = "Metallic Candy"
    category = "Vibrant & Playful"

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
        if n <= 0:
            return
        step = width / float(n)
        bw = max(2.0, step * 0.78)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, bw >= 4.0)
        painter.setPen(Qt.PenStyle.NoPen)

        for i in range(n):
            v = max(0.0, min(1.0, float(spec[i])))
            bh = v * height * 0.94
            if bh < 1.5:
                continue
            x = i * step + (step - bw) * 0.5
            y = height - bh
            t = i / max(1, n - 1)
            grad = QLinearGradient(x, y, x + bw, y)
            grad.setColorAt(0.0, palette(t, 0.85))
            grad.setColorAt(0.35, QColor(255, 255, 255, int(210 * palette(t, 1.0).alphaF())))
            grad.setColorAt(0.7, palette(min(1.0, t + 0.15), 0.95))
            grad.setColorAt(1.0, palette(t, 0.75))
            painter.setBrush(grad)
            rad = min(bw * 0.35, 5.0)
            painter.drawRoundedRect(QRectF(x, y, bw, bh), rad, rad)


@register_preset
class SonicCandyPreset(VisualizerPreset):
    name = "Sonic Candy"
    category = "Vibrant & Playful"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        wf = frame.smooth_waveform
        if wf.size < 2:
            return
        cy = height * 0.5
        amp = height * (0.28 + 0.15 * frame.bands.get("bass", 0.0))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        for ribbon in range(4):
            path = QPainterPath()
            pts = 80
            for i in range(pts):
                u = i / float(pts - 1)
                idx = min(int(wf.size) - 1, int(u * int(wf.size)))
                twist = math.sin(u * 8.0 + frame.phase * (0.9 + ribbon * 0.2) + ribbon * 1.57)
                y = cy + (float(wf[idx]) * 0.7 + twist * 0.3) * amp
                x = u * width
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            pen = QPen(palette(ribbon / 3.0, 0.88), max(2.0, height * 0.014))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPath(path)


@register_preset
class UnicornMagicPreset(VisualizerPreset):
    name = "Unicorn Magic"
    category = "Vibrant & Playful"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        wf = frame.smooth_waveform
        cy = height * 0.5
        amp = height * 0.32
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        pts = 72
        for band in range(3):
            path = QPainterPath()
            offset_y = (band - 1) * height * 0.045
            for i in range(pts):
                u = i / float(pts - 1)
                idx = min(int(wf.size) - 1, int(u * int(wf.size))) if wf.size > 0 else 0
                w_val = float(wf[idx]) if wf.size > 0 else 0.0
                y = cy + offset_y + w_val * amp + math.sin(u * 6.28 + frame.phase + band) * height * 0.05
                if i == 0:
                    path.moveTo(u * width, y)
                else:
                    path.lineTo(u * width, y)
            painter.setPen(QPen(palette((band * 0.33 + frame.phase * 0.08) % 1.0, 0.82), max(2.0, height * 0.016)))
            painter.drawPath(path)

        # Twinkling four-point star sparkles
        sparkles = int(5 + 10 * frame.bands.get("high", 0.0) + 8 * frame.beat)
        m = min(width, height)
        for s in range(sparkles):
            sx = ((s * 0.193 + frame.phase * 0.07) % 1.0) * width
            sy = (0.15 + ((s * 0.317 + math.sin(frame.phase + s) * 0.1) % 0.7)) * height
            sr = m * (0.015 + 0.02 * frame.beat)
            c = palette((s / max(1, sparkles)) % 1.0, 0.92)
            painter.setPen(QPen(c, max(1.2, sr * 0.25)))
            painter.drawLine(QPointF(sx - sr, sy), QPointF(sx + sr, sy))
            painter.drawLine(QPointF(sx, sy - sr), QPointF(sx, sy + sr))
