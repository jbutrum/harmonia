"""Spectrum and spectrogram presets (SpectroVizard-inspired clarity + BeatBox style)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset


def _pad(width: float, height: float, state: Any) -> float:
    return float(getattr(state, "padding", 0) or 0)


@register_preset
class CrispLogBarsPreset(VisualizerPreset):
    name = "Crisp Log Bars"
    category = "Spectrum / Spectrogram"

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
        peaks = frame.peaks
        n = int(levels.size)
        if n <= 0:
            return
        pad = _pad(width, height, state)
        uw = max(8.0, width - 2.0 * pad)
        uh = max(8.0, height - 2.0 * pad)
        gap_ratio = float(getattr(state, "bar_gap", 0.18) or 0.18)
        step = uw / float(n)
        bw = max(1.0, step * (1.0 - max(0.0, min(0.65, gap_ratio))))
        show_peaks = bool(getattr(state, "peak_hold", True))
        cap_h = max(1.5, min(4.0, uh * 0.02))

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, bw >= 3.0)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            v = max(0.0, min(1.0, float(levels[i])))
            x = pad + i * step + (step - bw) * 0.5
            t = i / max(1, n - 1)
            bh = v * uh
            if bh >= 0.75:
                c = palette(t, 1.0)
                painter.setBrush(c)
                r = QRectF(x, pad + uh - bh, bw, bh)
                if bw >= 5.0 and bh >= 5.0:
                    rad = min(bw * 0.22, 4.0)
                    painter.drawRoundedRect(r, rad, rad)
                else:
                    painter.drawRect(r)
            if show_peaks and i < peaks.size:
                pv = max(0.0, min(1.0, float(peaks[i])))
                if pv > 0.015:
                    py = pad + uh - pv * uh
                    pc = palette(min(1.0, t + 0.12), 0.95)
                    painter.setBrush(pc)
                    painter.drawRect(QRectF(x, max(pad, py - cap_h), bw, cap_h))


@register_preset
class MirroredCenterBarsPreset(VisualizerPreset):
    name = "Mirrored Center Bars"
    category = "Spectrum / Spectrogram"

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
        pad = _pad(width, height, state)
        uw = max(8.0, width - 2.0 * pad)
        uh = max(8.0, height - 2.0 * pad)
        cy = pad + uh * 0.5
        step = uw / float(n)
        gap_ratio = float(getattr(state, "bar_gap", 0.18) or 0.18)
        bw = max(1.0, step * (1.0 - max(0.0, min(0.65, gap_ratio))))

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, bw >= 3.0)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            v = max(0.0, min(1.0, float(levels[i])))
            half_h = max(1.0, v * uh * 0.48)
            x = pad + i * step + (step - bw) * 0.5
            t = i / max(1, n - 1)
            painter.setBrush(palette(t, 0.95))
            r = QRectF(x, cy - half_h, bw, half_h * 2.0)
            if bw >= 5.0:
                painter.drawRoundedRect(r, min(bw * 0.3, 4.0), min(bw * 0.3, 4.0))
            else:
                painter.drawRect(r)


@register_preset
class LedMatrixBarsPreset(VisualizerPreset):
    name = "LED Matrix Bars"
    category = "Spectrum / Spectrogram"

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
        pad = _pad(width, height, state)
        uw = max(8.0, width - 2.0 * pad)
        uh = max(8.0, height - 2.0 * pad)
        step = uw / float(n)
        bw = max(1.5, step * 0.78)
        rows = max(6, min(28, int(uh // max(4.0, uh * 0.055))))
        seg_step = uh / float(rows)
        seg_h = max(1.5, seg_step * 0.72)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            v = max(0.0, min(1.0, float(levels[i])))
            lit = int(round(v * rows))
            if lit <= 0:
                continue
            x = pad + i * step + (step - bw) * 0.5
            t_col = i / max(1, n - 1)
            for r in range(lit):
                y = pad + uh - (r + 1) * seg_step + (seg_step - seg_h) * 0.5
                t = 0.7 * t_col + 0.3 * (r / max(1, rows - 1))
                painter.setBrush(palette(min(1.0, t), 1.0))
                painter.drawRect(QRectF(x, y, bw, seg_h))


@register_preset
class WaterfallSpectrogramPreset(VisualizerPreset):
    name = "Waterfall Spectrogram"
    category = "Spectrum / Spectrogram"

    def __init__(self) -> None:
        self._lut_key: str = ""
        self._lut: np.ndarray | None = None

    def _get_lut(self, palette: PaletteFn, state: Any) -> np.ndarray:
        pal_name = str(getattr(state, "palette", "default") or "default")
        dim = round(float(getattr(state, "dimmer", 1.0) or 1.0), 2)
        op = round(float(getattr(state, "eq_opacity", 1.0) or 1.0), 2)
        key = f"{pal_name}:{dim}:{op}"
        if self._lut is not None and self._lut_key == key:
            return self._lut
        lut = np.zeros((256, 4), dtype=np.uint8)
        for idx in range(256):
            frac = idx / 255.0
            # Keep silence transparent so background video / desktop shows cleanly
            alpha_scale = 0.0 if frac < 0.03 else min(1.0, (frac - 0.03) / 0.25)
            c: QColor = palette(frac, alpha_scale)
            lut[idx, 0] = c.red()
            lut[idx, 1] = c.green()
            lut[idx, 2] = c.blue()
            lut[idx, 3] = c.alpha()
        self._lut = lut
        self._lut_key = key
        return lut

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
        if ring.ndim != 2 or ring.size == 0:
            return
        rows, cols = ring.shape
        # Flip vertically so newest row sits at the bottom and scrolls upward
        idx_map = np.clip((ring[::-1, :] * 255.0).astype(np.int32), 0, 255)
        lut = self._get_lut(palette, state)
        rgba = lut[idx_map]  # shape: (rows, cols, 4)
        img = QImage(
            rgba.data,
            cols,
            rows,
            cols * 4,
            QImage.Format.Format_RGBA8888,
        )
        pad = _pad(width, height, state)
        target = QRectF(pad, pad, max(8.0, width - 2.0 * pad), max(8.0, height - 2.0 * pad))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(target, img)


@register_preset
class SplitStereoSpectrumPreset(VisualizerPreset):
    name = "Split-Stereo Spectrum"
    category = "Spectrum / Spectrogram"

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
        if n <= 1:
            return
        pad = _pad(width, height, state)
        uw = max(8.0, width - 2.0 * pad)
        uh = max(8.0, height - 2.0 * pad)
        cx = pad + uw * 0.5
        half_w = uw * 0.5
        step = half_w / float(n)
        bw = max(1.0, step * 0.78)
        wf = frame.waveform
        stereo_bias = float(np.mean(wf[: wf.size // 2]) - np.mean(wf[wf.size // 2 :])) if wf.size >= 4 else 0.0
        left_gain = max(0.75, min(1.25, 1.0 + stereo_bias * 0.45))
        right_gain = max(0.75, min(1.25, 1.0 - stereo_bias * 0.45))

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, bw >= 3.0)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            v = max(0.0, min(1.0, float(levels[i])))
            t = i / max(1, n - 1)
            # Left wing (lows at center, highs outward)
            lh = min(1.0, v * left_gain) * uh
            lx = cx - (i + 1) * step + (step - bw) * 0.5
            painter.setBrush(palette(t, 0.94))
            painter.drawRect(QRectF(lx, pad + uh - lh, bw, lh))
            # Right wing
            rh = min(1.0, v * right_gain) * uh
            rx = cx + i * step + (step - bw) * 0.5
            painter.setBrush(palette(min(1.0, 1.0 - t * 0.4), 0.94))
            painter.drawRect(QRectF(rx, pad + uh - rh, bw, rh))
