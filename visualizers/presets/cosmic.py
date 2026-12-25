"""Ambient & Cosmic visualizer presets."""

from __future__ import annotations

import math
import random
from typing import Any

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


@register_preset
class AetherBloomPreset(VisualizerPreset):
    name = "Aether Bloom"
    category = "Ambient & Cosmic"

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
        petals = 8
        base_r = m * (0.14 + 0.14 * sub + 0.08 * frame.beat)
        petal_len = m * (0.16 + 0.18 * mid + 0.08 * frame.beat)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for layer in range(3):
            rot = frame.phase * (0.18 if layer % 2 == 0 else -0.14) + layer * 0.35
            scale = 1.0 - layer * 0.22
            alpha = 0.42 - layer * 0.08
            c = palette(layer / 2.0, alpha)
            painter.setPen(QPen(palette(layer / 2.0, alpha + 0.25), max(1.0, m * 0.007)))
            painter.setBrush(c)
            for p in range(petals):
                ang = rot + (p / float(petals)) * 2.0 * math.pi
                tip_r = (base_r + petal_len) * scale
                left_a = ang - 0.28
                right_a = ang + 0.28
                ctrl_r = (base_r + petal_len * 0.65) * scale
                path = QPainterPath()
                path.moveTo(cx + math.cos(ang) * base_r * 0.4, cy + math.sin(ang) * base_r * 0.4)
                path.quadTo(
                    cx + math.cos(left_a) * ctrl_r,
                    cy + math.sin(left_a) * ctrl_r,
                    cx + math.cos(ang) * tip_r,
                    cy + math.sin(ang) * tip_r,
                )
                path.quadTo(
                    cx + math.cos(right_a) * ctrl_r,
                    cy + math.sin(right_a) * ctrl_r,
                    cx + math.cos(ang) * base_r * 0.4,
                    cy + math.sin(ang) * base_r * 0.4,
                )
                painter.drawPath(path)


@register_preset
class CosmicNebulaPreset(VisualizerPreset):
    name = "Cosmic Nebula"
    category = "Ambient & Cosmic"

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
        clouds = (
            (0.28, 0.38, 0.15, frame.bands.get("sub", 0.0), 0.10),
            (0.72, 0.42, 0.22, frame.bands.get("bass", 0.0), 0.38),
            (0.45, 0.65, 0.18, frame.bands.get("mid", 0.0), 0.68),
            (0.60, 0.30, 0.27, frame.bands.get("high", 0.0), 0.90),
        )
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        for idx, (bx, by, spd, e, ct) in enumerate(clouds):
            px = width * (bx + 0.12 * math.cos(frame.phase * spd + idx))
            py = height * (by + 0.12 * math.sin(frame.phase * spd * 1.2 + idx * 1.5))
            rad = m * (0.26 + 0.26 * max(0.08, e) + 0.06 * frame.beat)
            grad = QRadialGradient(QPointF(px, py), rad)
            grad.setColorAt(0.0, palette((ct + frame.phase * 0.03) % 1.0, 0.55 + 0.30 * e))
            grad.setColorAt(0.55, palette((ct + 0.15) % 1.0, 0.22 + 0.15 * e))
            grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(grad)
            painter.drawEllipse(QPointF(px, py), rad, rad)


@register_preset
class SolarFlarePreset(VisualizerPreset):
    name = "Solar Flare"
    category = "Ambient & Cosmic"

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
        high = frame.bands.get("high", 0.0)
        core_r = m * (0.17 + 0.07 * sub + 0.05 * frame.beat)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # Coronal arcs erupting on high/beat spikes
        arcs = 16
        spec = frame.spectrum
        n = int(spec.size)
        for i in range(arcs):
            ang = (i / float(arcs)) * 2.0 * math.pi + frame.phase * 0.25
            s_val = float(spec[min(n - 1, (i * n) // arcs)]) if n > 0 else 0.2
            flare = m * (0.06 + 0.22 * s_val * (0.6 + 0.8 * high + 0.6 * frame.beat))
            a1 = ang - 0.18
            a2 = ang + 0.18
            path = QPainterPath()
            path.moveTo(cx + math.cos(a1) * core_r, cy + math.sin(a1) * core_r)
            path.quadTo(
                cx + math.cos(ang) * (core_r + flare),
                cy + math.sin(ang) * (core_r + flare),
                cx + math.cos(a2) * core_r,
                cy + math.sin(a2) * core_r,
            )
            painter.setPen(QPen(palette(i / float(arcs), 0.72), max(1.2, m * 0.012)))
            painter.drawPath(path)

        painter.setPen(QPen(palette(0.15, 0.95), max(2.0, m * 0.022)))
        painter.drawEllipse(QPointF(cx, cy), core_r, core_r)


@register_preset
class StarfieldPreset(VisualizerPreset):
    name = "Starfield"
    category = "Ambient & Cosmic"

    def __init__(self) -> None:
        rng = random.Random(2026)
        self._stars: list[list[float]] = [
            [rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0), rng.uniform(0.05, 1.0), rng.random()]
            for _ in range(110)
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
        sub = frame.bands.get("sub", 0.0)
        speed = 0.22 + 1.35 * sub + 1.2 * frame.beat
        cx, cy = width * 0.5, height * 0.5
        fov = min(width, height) * 0.58

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for s in self._stars:
            prev_z = s[2]
            s[2] -= dt * speed
            if s[2] <= 0.04:
                s[2] = 1.0
                prev_z = 1.0
            px = cx + (s[0] / s[2]) * fov
            py = cy + (s[1] / s[2]) * fov
            ox = cx + (s[0] / prev_z) * fov
            oy = cy + (s[1] / prev_z) * fov
            if 0.0 <= px <= width and 0.0 <= py <= height:
                depth = 1.0 - s[2]
                alpha = min(1.0, 0.30 + 0.70 * depth + 0.2 * frame.beat)
                c = palette(s[3], alpha)
                painter.setPen(QPen(c, max(1.0, 2.4 * depth)))
                painter.drawLine(QPointF(ox, oy), QPointF(px, py))


@register_preset
class RadialVoidPreset(VisualizerPreset):
    name = "Radial Void"
    category = "Ambient & Cosmic"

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
        cx, cy = width * 0.5, height * 0.5
        m = min(width, height)
        rim_r = m * 0.26
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(palette(0.1, 0.55), max(1.5, m * 0.012)))
        painter.drawEllipse(QPointF(cx, cy), rim_r, rim_r)

        sw = max(1.2, (2.0 * math.pi * rim_r) / max(1, n) * 0.5)
        for i in range(n):
            ang = (i / float(n)) * 2.0 * math.pi - frame.phase * 0.12
            v = max(0.0, min(1.0, float(spec[i])))
            out_r = rim_r + v * m * 0.20
            in_r = max(4.0, rim_r - v * m * 0.12)
            p0 = QPointF(cx + math.cos(ang) * in_r, cy + math.sin(ang) * in_r)
            p1 = QPointF(cx + math.cos(ang) * out_r, cy + math.sin(ang) * out_r)
            painter.setPen(QPen(palette(1.0 - (i / max(1, n - 1)), 0.92), sw))
            painter.drawLine(p0, p1)
