"""Ambient, particle, dot-matrix, starfield, and lyric-friendly halo presets."""

from __future__ import annotations

import math
import random
from typing import Any

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPen, QRadialGradient

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


@register_preset
class BeatEmbersPreset(VisualizerPreset):
    name = "Beat Embers"
    category = "Ambient / Particles"

    def __init__(self) -> None:
        self._rng = random.Random(42)
        # [x_norm, y_norm, vx, vy, size, life, max_life, color_t]
        self._particles: list[list[float]] = []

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
        bass = frame.bands.get("bass", 0.0)
        spawn = int(round(1 + 5 * frame.beat + 3 * bass)) if frame.audio_active else 0
        for _ in range(spawn):
            if len(self._particles) >= 90:
                break
            self._particles.append(
                [
                    self._rng.uniform(0.05, 0.95),
                    self._rng.uniform(0.88, 1.0),
                    self._rng.uniform(-0.08, 0.08),
                    -self._rng.uniform(0.18, 0.55) * (1.0 + 0.8 * bass),
                    self._rng.uniform(2.0, 6.0),
                    0.0,
                    self._rng.uniform(1.1, 2.6),
                    self._rng.random(),
                ]
            )

        alive: list[list[float]] = []
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        scale = max(0.6, min(2.2, min(width, height) / 420.0))

        for p in self._particles:
            p[5] += dt
            if p[5] >= p[6]:
                continue
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            life_frac = p[5] / p[6]
            alpha = (1.0 - life_frac) * 0.9
            r = p[4] * scale * (1.0 - 0.35 * life_frac)
            painter.setBrush(palette(p[7], alpha))
            painter.drawEllipse(QPointF(p[0] * width, p[1] * height), r, r)
            alive.append(p)
        self._particles = alive


@register_preset
class FloatingOrbsPreset(VisualizerPreset):
    name = "Floating Orbs"
    category = "Ambient / Particles"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        sub = frame.bands.get("sub", 0.0)
        mid = frame.bands.get("mid", 0.0)
        high = frame.bands.get("high", 0.0)
        energies = (sub, frame.bands.get("bass", 0.0), mid, high, (sub + mid) * 0.5, (mid + high) * 0.5)
        min_dim = min(width, height)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        for idx, e in enumerate(energies):
            ang = frame.phase * (0.22 + idx * 0.06) + idx * 1.15
            px = width * (0.5 + 0.32 * math.cos(ang))
            py = height * (0.5 + 0.28 * math.sin(ang * 1.3))
            rad = min_dim * (0.08 + 0.16 * max(0.05, float(e)))
            c0 = palette(idx / max(1, len(energies) - 1), 0.78)
            c1 = palette(idx / max(1, len(energies) - 1), 0.0)
            grad = QRadialGradient(QPointF(px, py), rad)
            grad.setColorAt(0.0, c0)
            grad.setColorAt(1.0, c1)
            painter.setBrush(grad)
            painter.drawEllipse(QPointF(px, py), rad, rad)


@register_preset
class DotMatrixGridPreset(VisualizerPreset):
    name = "Dot Matrix Grid"
    category = "Ambient / Particles"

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
        cols = min(n, max(8, int(width // 12)))
        rows = max(4, min(20, int(height // 12)))
        cw = width / float(cols)
        rh = height / float(rows)
        r_max = min(cw, rh) * 0.38

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, r_max >= 2.0)
        painter.setPen(Qt.PenStyle.NoPen)
        for c in range(cols):
            idx = min(n - 1, int((c / float(cols)) * n))
            v = max(0.0, min(1.0, float(levels[idx])))
            lit = int(round(v * rows))
            for r in range(lit):
                cx = (c + 0.5) * cw
                cy = height - (r + 0.5) * rh
                t = 0.65 * (c / max(1, cols - 1)) + 0.35 * (r / max(1, rows - 1))
                painter.setBrush(palette(min(1.0, t), 0.95))
                painter.drawEllipse(QPointF(cx, cy), r_max, r_max)


@register_preset
class ReactiveStarfieldPreset(VisualizerPreset):
    name = "Reactive Starfield"
    category = "Ambient / Particles"

    def __init__(self) -> None:
        rng = random.Random(99)
        self._stars: list[list[float]] = [
            [rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0), rng.uniform(0.05, 1.0), rng.random()]
            for _ in range(96)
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
        speed = 0.25 + 1.15 * frame.bands.get("bass", 0.0) + 1.4 * frame.beat
        cx, cy = width * 0.5, height * 0.5
        fov = min(width, height) * 0.6
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        for s in self._stars:
            s[2] -= dt * speed
            if s[2] <= 0.04:
                s[2] = 1.0
            px = cx + (s[0] / s[2]) * fov
            py = cy + (s[1] / s[2]) * fov
            if 0.0 <= px <= width and 0.0 <= py <= height:
                depth = 1.0 - s[2]
                r = max(1.0, 3.6 * depth)
                painter.setBrush(palette(s[3], 0.25 + 0.75 * depth))
                painter.drawEllipse(QPointF(px, py), r, r)


@register_preset
class MinimalHaloPreset(VisualizerPreset):
    name = "Minimal Halo"
    category = "Ambient / Particles"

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
        m = min(width, height)
        sub = frame.bands.get("sub", 0.0)
        mid = frame.bands.get("mid", 0.0)
        r = m * (0.30 + 0.09 * sub + 0.06 * frame.beat)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # Soft outer aura + crisp inner ring, leaving center open for synced .lrc lyrics
        painter.setPen(QPen(palette(0.25, 0.24 + 0.25 * mid), max(4.0, m * 0.032)))
        painter.drawEllipse(QPointF(cx, cy), r, r)
        painter.setPen(QPen(palette(0.75, 0.92), max(1.5, m * 0.01)))
        painter.drawEllipse(QPointF(cx, cy), r, r)
