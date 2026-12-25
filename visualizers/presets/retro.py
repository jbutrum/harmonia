"""Retro, Pixel & Glitch visualizer presets."""

from __future__ import annotations

import math
import random
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


@register_preset
class BbsGlitchPreset(VisualizerPreset):
    name = "BBS Glitch"
    category = "Retro, Pixel & Glitch"

    def __init__(self) -> None:
        self._rng = random.Random(1989)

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
        n = min(32, max(8, int(spec.size)))
        if spec.size <= 0:
            return
        step = width / float(n)
        bw = max(2.0, step * 0.72)
        rows = max(6, min(20, int(height // 10)))
        cell_h = height / float(rows)
        jitter_amt = width * 0.04 * frame.beat if frame.beat > 0.32 else 0.0

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        for c in range(n):
            idx = min(int(spec.size) - 1, int((c / float(n)) * int(spec.size)))
            v = max(0.0, min(1.0, float(spec[idx])))
            lit = int(round(v * rows))
            x = c * step + (step - bw) * 0.5
            for r in range(lit):
                y = height - (r + 1) * cell_h
                jx = self._rng.uniform(-jitter_amt, jitter_amt) if (jitter_amt > 0.5 and (r % 3 == 0)) else 0.0
                if jitter_amt > 0.5:
                    painter.setBrush(palette(0.85, 0.45))
                    painter.drawRect(QRectF(x + jx + 2.0, y, bw, max(1.5, cell_h * 0.75)))
                painter.setBrush(palette(c / max(1, n - 1), 0.94))
                painter.drawRect(QRectF(x + jx, y, bw, max(1.5, cell_h * 0.75)))


@register_preset
class PixelHeartbeatPreset(VisualizerPreset):
    name = "Pixel Heartbeat"
    category = "Retro, Pixel & Glitch"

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
        cy = height * 0.5
        amp = height * 0.32
        px = max(3.0, min(10.0, min(width, height) * 0.025))
        cols = max(16, int(width // px))

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        if wf.size > 0:
            for i in range(cols):
                idx = min(int(wf.size) - 1, int((i / float(cols)) * int(wf.size)))
                y_raw = cy - float(wf[idx]) * amp
                y_snap = round(y_raw / px) * px
                painter.setBrush(palette(i / max(1, cols - 1), 0.92))
                painter.drawRect(QRectF(i * px, y_snap, px * 0.85, px * 0.85))

        # Pixel heart emblem pulsing in center on beat/sub
        heart = (
            "01100110",
            "11111111",
            "11111111",
            "11111111",
            "01111110",
            "00111100",
            "00011000",
        )
        scale = px * (1.0 + 0.55 * frame.beat + 0.25 * frame.bands.get("sub", 0.0))
        hw = len(heart[0]) * scale
        hh = len(heart) * scale
        ox = width * 0.5 - hw * 0.5
        oy = cy - hh * 0.5
        painter.setBrush(palette(0.08 + 0.2 * frame.beat, 0.95))
        for r_i, row_s in enumerate(heart):
            for c_i, ch in enumerate(row_s):
                if ch == "1":
                    painter.drawRect(QRectF(ox + c_i * scale, oy + r_i * scale, scale * 0.92, scale * 0.92))


@register_preset
class PixelPartyPreset(VisualizerPreset):
    name = "Pixel Party"
    category = "Retro, Pixel & Glitch"

    def __init__(self) -> None:
        self._sparks: list[list[float]] = []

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
        peaks = frame.peaks
        n = min(32, max(8, int(spec.size)))
        if spec.size <= 0:
            return
        dt = max(0.001, min(0.1, frame.dt))
        step = width / float(n)
        bw = max(2.0, step * 0.78)
        rows = max(6, min(24, int(height // 10)))
        rh = height / float(rows)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            idx = min(int(spec.size) - 1, int((i / float(n)) * int(spec.size)))
            v = max(0.0, min(1.0, float(spec[idx])))
            lit = int(round(v * rows))
            x = i * step + (step - bw) * 0.5
            for r in range(lit):
                y = height - (r + 1) * rh
                painter.setBrush(palette(i / max(1, n - 1), 0.95))
                painter.drawRect(QRectF(x, y, bw, max(1.5, rh * 0.72)))
            if idx < peaks.size and float(peaks[idx]) > 0.65 and frame.beat > 0.45 and len(self._sparks) < 40:
                self._sparks.append([x + bw * 0.5, height * (1.0 - float(peaks[idx])), (i % 3 - 1) * 40.0, -90.0, 0.5, i / float(n)])

        alive: list[list[float]] = []
        psize = max(2.5, min(6.0, bw * 0.45))
        for sp in self._sparks:
            sp[4] -= dt
            if sp[4] <= 0.0:
                continue
            sp[0] += sp[2] * dt
            sp[1] += sp[3] * dt
            sp[3] += 220.0 * dt
            painter.setBrush(palette(sp[5], min(1.0, sp[4] * 2.0)))
            painter.drawRect(QRectF(sp[0], sp[1], psize, psize))
            alive.append(sp)
        self._sparks = alive


@register_preset
class SynthBoardPreset(VisualizerPreset):
    name = "Synth Board"
    category = "Retro, Pixel & Glitch"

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
        peaks = frame.peaks
        cols = min(24, max(8, int(spec.size)))
        rows = max(6, min(18, int(height // 12)))
        if spec.size <= 0:
            return
        cw = width / float(cols)
        rh = height / float(rows)
        bw = max(2.0, cw * 0.72)
        bh = max(1.5, rh * 0.68)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        for c in range(cols):
            idx = min(int(spec.size) - 1, int((c / float(cols)) * int(spec.size)))
            v = max(0.0, min(1.0, float(spec[idx])))
            lit = int(round(v * rows))
            pk_row = int(round(max(0.0, min(1.0, float(peaks[idx]))) * (rows - 1))) if idx < peaks.size else -1
            x = c * cw + (cw - bw) * 0.5
            for r in range(rows):
                y = height - (r + 1) * rh + (rh - bh) * 0.5
                t = r / max(1, rows - 1)
                if r < lit:
                    painter.setBrush(palette(t, 0.96))
                elif r == pk_row and pk_row > 0:
                    painter.setBrush(palette(0.95, 0.92))
                else:
                    painter.setBrush(palette(t, 0.10))
                painter.drawRect(QRectF(x, y, bw, bh))


@register_preset
class SynthwavePreset(VisualizerPreset):
    name = "Synthwave"
    category = "Retro, Pixel & Glitch"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        horizon = height * 0.54
        cx = width * 0.5
        sun_r = min(width, height) * (0.22 + 0.04 * frame.bands.get("bass", 0.0))

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Segmented retro sun above horizon
        painter.save()
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, horizon - sun_r * 0.32), sun_r, sun_r)
        clip_rect = QPainterPath()
        clip_rect.addRect(0.0, 0.0, width, horizon)
        painter.setClipPath(clip.intersected(clip_rect))
        stripes = 7
        top_y = horizon - sun_r * 1.32
        bot_y = horizon
        sh = (bot_y - top_y) / float(stripes)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(stripes):
            gap = (i / float(stripes)) * sh * 0.42
            painter.setBrush(palette(i / max(1, stripes - 1), 0.92))
            painter.drawRect(QRectF(cx - sun_r, top_y + i * sh, sun_r * 2.0, max(1.0, sh - gap)))
        painter.restore()

        # Perspective outrun grid below horizon
        painter.setPen(QPen(palette(0.75, 0.85), max(1.0, height * 0.005)))
        painter.drawLine(QPointF(0.0, horizon), QPointF(width, horizon))
        spokes = 11
        for i in range(-spokes, spokes + 1):
            x_bot = cx + i * (width / float(spokes)) * 1.4
            painter.setPen(QPen(palette(0.65, 0.55), 1.1))
            painter.drawLine(QPointF(cx + i * (width * 0.025), horizon), QPointF(x_bot, height))

        scroll = (frame.phase * 0.7) % 1.0
        for r_i in range(8):
            t = (r_i + scroll) / 8.0
            y = horizon + (t * t) * (height - horizon)
            painter.setPen(QPen(palette(0.85, 0.3 + 0.6 * t), max(1.0, 1.0 + 1.2 * t)))
            painter.drawLine(QPointF(0.0, y), QPointF(width, y))
