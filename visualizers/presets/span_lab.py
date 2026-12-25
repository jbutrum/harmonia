"""Precision Spectrum Analyzer (Voxengo SPAN-style metering mode)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen

from app.dsp import hz_to_note_name
from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset

_GRID_FREQS: tuple[tuple[float, str], ...] = (
    (20.0, "20"),
    (30.0, "30"),
    (50.0, "50"),
    (100.0, "100"),
    (200.0, "200"),
    (500.0, "500"),
    (1000.0, "1k"),
    (2000.0, "2k"),
    (5000.0, "5k"),
    (10000.0, "10k"),
    (20000.0, "20k"),
)

_GRID_DBS: tuple[float, ...] = (0.0, -12.0, -24.0, -36.0, -48.0, -60.0, -72.0, -84.0)


def _freq_to_x(hz: float, left: float, plot_w: float) -> float:
    t = math.log10(max(20.0, min(20000.0, hz)) / 20.0) / 3.0  # log10(20000/20) = 3.0
    return left + t * plot_w


def _db_to_y(db: float, top: float, plot_h: float) -> float:
    clamped = max(-90.0, min(0.0, float(db)))
    return top + (-clamped / 90.0) * plot_h


def _build_trace_path(freqs: np.ndarray, dbs: np.ndarray, left: float, top: float, pw: float, ph: float) -> QPainterPath:
    path = QPainterPath()
    if len(freqs) == 0 or len(dbs) == 0:
        return path
    xs = left + (np.log10(np.clip(freqs, 20.0, 20000.0) / 20.0) / 3.0) * pw
    ys = top + (-np.clip(dbs, -90.0, 0.0) / 90.0) * ph
    path.moveTo(float(xs[0]), float(ys[0]))
    for i in range(1, len(xs)):
        path.lineTo(float(xs[i]), float(ys[i]))
    return path


@register_preset
class SpanLabPreset(VisualizerPreset):
    name = "SPAN / Lab"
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
        w = float(width)
        h = float(height)
        backdrop = bool(getattr(state, "span_backdrop", True) if state is not None else True)
        show_peak = bool(getattr(state, "span_show_peak_hold", True) if state is not None else True)
        show_avg = bool(getattr(state, "span_show_avg", True) if state is not None else True)

        if backdrop:
            painter.fillRect(QRectF(0.0, 0.0, w, h), QColor(8, 12, 20, 215))

        pad_l = max(36.0, w * 0.045)
        pad_r = max(14.0, w * 0.018)
        pad_t = max(26.0, h * 0.055)
        pad_b = max(24.0, h * 0.065)
        pw = max(20.0, w - pad_l - pad_r)
        ph = max(20.0, h - pad_t - pad_b)

        # Log-frequency & dBFS grid
        grid_pen = QPen(QColor(148, 163, 184, 48), 1.0)
        lbl_pen = QPen(QColor(148, 163, 184, 195))
        painter.setFont(QFont("Consolas", max(8, int(round(min(w, h) * 0.018)))))

        for hz, label in _GRID_FREQS:
            x = _freq_to_x(hz, pad_l, pw)
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(x, pad_t), QPointF(x, pad_t + ph))
            painter.setPen(lbl_pen)
            painter.drawText(QRectF(x - 18, pad_t + ph + 2, 36, 18), Qt.AlignmentFlag.AlignCenter, label)

        for db in _GRID_DBS:
            y = _db_to_y(db, pad_t, ph)
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(pad_l, y), QPointF(pad_l + pw, y))
            painter.setPen(lbl_pen)
            painter.drawText(QRectF(2, y - 9, pad_l - 6, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{int(db)}")

        painter.setPen(QPen(QColor(148, 163, 184, 90), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(pad_l, pad_t, pw, ph))

        span = getattr(frame, "span_data", None)
        if span is None:
            # Fallback to standard spectrum when span_data wasn't attached
            freqs = np.geomspace(20.0, 20000.0, max(16, len(frame.spectrum)), dtype=np.float32)
            primary_db = -90.0 + np.clip(frame.spectrum, 0.0, 1.0) * 86.0
            secondary_db = None
            peak_db_arr = -90.0 + np.clip(frame.peaks, 0.0, 1.0) * 86.0
            avg_db_arr = primary_db
            pk_idx = int(np.argmax(primary_db)) if len(primary_db) > 0 else 0
            pk_hz = float(freqs[pk_idx]) if len(freqs) > 0 else 0.0
            pk_note = hz_to_note_name(pk_hz)
            pk_val = float(primary_db[pk_idx]) if len(primary_db) > 0 else -90.0
            ch_mode = "Sum"
        else:
            freqs = span["freqs_hz"]
            primary_db = span["primary_db"]
            secondary_db = span.get("secondary_db")
            peak_db_arr = span["peak_hold_db"]
            avg_db_arr = span["avg_ref_db"]
            pk_hz = float(span.get("peak_hz", 0.0))
            pk_note = str(span.get("peak_note", "--"))
            pk_val = float(span.get("peak_db", -90.0))
            ch_mode = str(span.get("channel_mode", "Sum"))

        painter.save()
        painter.setClipRect(QRectF(pad_l, pad_t, pw, ph))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Primary RMS filled area + stroke
        p_path = _build_trace_path(freqs, primary_db, pad_l, pad_t, pw, ph)
        fill_path = QPainterPath(p_path)
        fill_path.lineTo(pad_l + pw, pad_t + ph)
        fill_path.lineTo(pad_l, pad_t + ph)
        fill_path.closeSubpath()

        c_top = palette(0.25, 0.48)
        c_bot = palette(0.75, 0.06)
        grad = QLinearGradient(pad_l, pad_t, pad_l, pad_t + ph)
        grad.setColorAt(0.0, c_top)
        grad.setColorAt(1.0, c_bot)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawPath(fill_path)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(palette(0.2, 0.96), 2.0))
        painter.drawPath(p_path)

        # Secondary L/R or M/S trace
        if secondary_db is not None:
            s_path = _build_trace_path(freqs, secondary_db, pad_l, pad_t, pw, ph)
            painter.setPen(QPen(QColor(224, 36, 154, 210), 1.6))
            painter.drawPath(s_path)

        # Slow-averaged reference curve
        if show_avg and avg_db_arr is not None:
            avg_path = _build_trace_path(freqs, avg_db_arr, pad_l, pad_t, pw, ph)
            avg_pen = QPen(QColor(242, 185, 75, 200), 1.4, Qt.PenStyle.DashLine)
            painter.setPen(avg_pen)
            painter.drawPath(avg_path)

        # Max / Peak Hold trace
        if show_peak and peak_db_arr is not None:
            pk_path = _build_trace_path(freqs, peak_db_arr, pad_l, pad_t, pw, ph)
            painter.setPen(QPen(QColor(248, 113, 113, 215), 1.3))
            painter.drawPath(pk_path)

        painter.restore()

        # Top telemetry pill (Peak tracker + Mode)
        slope_db = float(getattr(state, "span_slope_db", 4.5) if state is not None else 4.5)
        fft_sz = int(getattr(state, "span_fft_size", 4096) if state is not None else 4096)
        hdr = f"SPAN / Lab · {ch_mode} · FFT {fft_sz} · +{slope_db:.1f} dB/oct   |   Peak: {pk_hz:.0f} Hz ({pk_note}) {pk_val:.1f} dBFS"
        painter.setPen(QColor("#e8eef5"))
        painter.setFont(QFont("Consolas", max(8, int(round(min(w, h) * 0.019))), QFont.Weight.DemiBold))
        painter.drawText(QRectF(pad_l, 4, pw, pad_t - 6), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hdr)

        # Interactive Hover Crosshair
        hover = getattr(state, "_span_hover_norm", None) if state is not None else None
        if isinstance(hover, (tuple, list)) and len(hover) == 2:
            nx = max(0.0, min(1.0, float(hover[0])))
            ny = max(0.0, min(1.0, float(hover[1])))
            hx = pad_l + nx * pw
            hy = pad_t + ny * ph
            ch_hz = 20.0 * (1000.0 ** nx)
            ch_db = -90.0 * ny
            ch_note = hz_to_note_name(ch_hz)

            cross_pen = QPen(QColor(0, 229, 255, 160), 1.0, Qt.PenStyle.DotLine)
            painter.setPen(cross_pen)
            painter.drawLine(QPointF(hx, pad_t), QPointF(hx, pad_t + ph))
            painter.drawLine(QPointF(pad_l, hy), QPointF(pad_l + pw, hy))

            txt = f"{ch_hz:.1f} Hz ({ch_note}) · {ch_db:.1f} dBFS"
            bx = min(pad_l + pw - 230.0, max(pad_l + 6.0, hx + 8.0))
            by = min(pad_t + ph - 26.0, max(pad_t + 6.0, hy - 26.0))
            painter.setPen(QPen(QColor(0, 229, 255, 180), 1.0))
            painter.setBrush(QColor(8, 12, 20, 225))
            painter.drawRoundedRect(QRectF(bx, by, 224.0, 22.0), 5, 5)
            painter.setPen(QColor("#00e5ff"))
            painter.drawText(QRectF(bx + 6, by, 212.0, 22.0), Qt.AlignmentFlag.AlignVCenter, txt)
