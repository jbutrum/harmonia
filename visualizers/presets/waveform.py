"""Waveform and oscilloscope presets."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPen

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


def _sample_wave(wf: np.ndarray, count: int) -> np.ndarray:
    if wf.size == 0:
        return np.zeros(count, dtype=np.float32)
    if wf.size == count:
        return wf
    sx = np.linspace(0.0, 1.0, wf.size, dtype=np.float32)
    dx = np.linspace(0.0, 1.0, count, dtype=np.float32)
    return np.interp(dx, sx, wf).astype(np.float32)


@register_preset
class SmoothRibbonWavePreset(VisualizerPreset):
    name = "Smooth Ribbon Wave"
    category = "Waveform"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        wf = _sample_wave(frame.smooth_waveform, 96)
        cy = height * 0.5
        amp = height * (0.28 + 0.16 * frame.bands.get("bass", 0.0))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        for layer in range(3):
            path = QPainterPath()
            phase_off = frame.phase * (0.7 + layer * 0.25) + layer * 0.9
            scale = 1.0 - layer * 0.22
            for i, s in enumerate(wf):
                x = (i / max(1, wf.size - 1)) * width
                y = cy + (float(s) * scale + 0.12 * math.sin(phase_off + i * 0.18)) * amp
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            c = palette(layer / 2.0, 0.85 - layer * 0.22)
            pen = QPen(c, max(1.5, min(5.0, height * 0.014) * (1.2 - layer * 0.25)))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(path)


@register_preset
class NeonOscilloscopePreset(VisualizerPreset):
    name = "Neon Oscilloscope"
    category = "Waveform"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        wf = _sample_wave(frame.raw_waveform, 160)
        cy = height * 0.5
        amp = height * 0.42
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Subtle reference centerline
        painter.setPen(QPen(palette(0.5, 0.20), 1.0))
        painter.drawLine(QPointF(0.0, cy), QPointF(width, cy))

        path = QPainterPath()
        for i, s in enumerate(wf):
            x = (i / max(1, wf.size - 1)) * width
            y = cy - max(-1.0, min(1.0, float(s))) * amp
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)

        base_w = max(1.5, min(4.5, height * 0.012))
        glow_pen = QPen(palette(0.25 + 0.5 * frame.beat, 0.30), base_w * 3.0)
        glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(glow_pen)
        painter.drawPath(path)

        core_pen = QPen(palette(0.75, 1.0), base_w)
        core_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(core_pen)
        painter.drawPath(path)


@register_preset
class RidgeLineHorizonPreset(VisualizerPreset):
    name = "Ridge-Line Horizon"
    category = "Waveform"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        ring = frame.spectrogram_ring
        if ring.ndim != 2 or ring.shape[0] < 4:
            return
        slices = min(14, max(5, int(height // 24)))
        row_indices = np.linspace(0, ring.shape[0] - 1, slices, dtype=np.int32)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        top_y = height * 0.16
        bot_y = height * 0.92
        cols = ring.shape[1]
        for s_idx, r_idx in enumerate(row_indices):
            depth = s_idx / max(1, slices - 1)  # 0=back, 1=front
            base_y = top_y + depth * (bot_y - top_y)
            span_w = width * (0.58 + 0.40 * depth)
            x0 = (width - span_w) * 0.5
            ridge_h = height * (0.10 + 0.14 * depth)
            row = ring[int(r_idx)]
            path = QPainterPath()
            for c_i in range(cols):
                x = x0 + (c_i / max(1, cols - 1)) * span_w
                y = base_y - float(row[c_i]) * ridge_h
                if c_i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            col = palette(0.2 + 0.8 * depth, 0.30 + 0.70 * depth)
            painter.setPen(QPen(col, max(1.0, 1.0 + depth * 1.4)))
            painter.drawPath(path)


@register_preset
class DualMirrorWavePreset(VisualizerPreset):
    name = "Dual Mirror Wave"
    category = "Waveform"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        wf = _sample_wave(frame.smooth_waveform, 128)
        cy = height * 0.5
        amp = height * 0.40
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        p_top = QPainterPath()
        p_bot = QPainterPath()
        for i, s in enumerate(wf):
            x = (i / max(1, wf.size - 1)) * width
            mag = abs(float(s)) * amp
            if i == 0:
                p_top.moveTo(x, cy - mag)
                p_bot.moveTo(x, cy + mag)
            else:
                p_top.lineTo(x, cy - mag)
                p_bot.lineTo(x, cy + mag)

        sw = max(1.5, min(4.0, height * 0.012))
        painter.setPen(QPen(palette(0.18, 0.95), sw))
        painter.drawPath(p_top)
        painter.setPen(QPen(palette(0.82, 0.95), sw))
        painter.drawPath(p_bot)


@register_preset
class EnergyEnvelopePreset(VisualizerPreset):
    name = "Energy Envelope"
    category = "Waveform"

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
        if n < 2:
            return
        cy = height * 0.5
        amp = height * 0.44
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        poly = QPainterPath()
        poly.moveTo(0.0, cy)
        for i in range(n):
            x = (i / max(1, n - 1)) * width
            poly.lineTo(x, cy - float(spec[i]) * amp)
        for i in range(n - 1, -1, -1):
            x = (i / max(1, n - 1)) * width
            poly.lineTo(x, cy + float(spec[i]) * amp)
        poly.closeSubpath()

        grad = QLinearGradient(0.0, 0.0, width, 0.0)
        grad.setColorAt(0.0, palette(0.0, 0.65))
        grad.setColorAt(0.5, palette(0.5, 0.80))
        grad.setColorAt(1.0, palette(1.0, 0.65))
        painter.setPen(QPen(palette(0.5 + 0.3 * frame.beat, 0.95), max(1.2, height * 0.008)))
        painter.setBrush(grad)
        painter.drawPath(poly)
