from __future__ import annotations

import unittest

import numpy as np
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from app.dsp import PrecisionSpectrumProcessor, hz_to_note_name
from app.palettes import sample_palette
from app.state import AppState
from visualizers.analyzer import AudioFrame
from visualizers.presets import get_preset


class TestSpanLabPrecisionAnalyzer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_hz_to_note_name(self) -> None:
        self.assertEqual(hz_to_note_name(440.0), "A4")
        self.assertEqual(hz_to_note_name(261.63), "C4")

    def test_precision_processor_modes_and_reset(self) -> None:
        proc = PrecisionSpectrumProcessor()
        sr = 48000
        t = np.linspace(0.0, 16384 / sr, 16384, endpoint=False, dtype=np.float32)
        left = (0.5 * np.sin(2.0 * np.pi * 1000.0 * t)).astype(np.float32)
        right = (0.25 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)

        for fft_sz in (1024, 2048, 4096, 8192, 16384):
            for win in ("hann", "blackman_harris"):
                res = proc.process(
                    left, sr, 1.0 / 60.0,
                    fft_size=fft_sz, window_kind=win, slope_db=4.5,
                    channel_mode="M/S", smoothing=0.5, avg_window="2s",
                    right_ch=right,
                )
                self.assertEqual(len(res["primary_db"]), 256)
                self.assertIsNotNone(res["secondary_db"])
                self.assertGreater(res["peak_hz"], 20.0)

        proc.reset_peak_hold()
        self.assertTrue(np.all(proc.peak_hold_db <= -89.9))

    def test_span_lab_render_with_hover_crosshair(self) -> None:
        proc = PrecisionSpectrumProcessor()
        sr = 48000
        t = np.linspace(0.0, 4096 / sr, 4096, endpoint=False, dtype=np.float32)
        sig = (0.4 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
        span_data = proc.process(sig, sr, 1.0 / 60.0, fft_size=4096, slope_db=4.5, channel_mode="Sum")

        frame = AudioFrame(
            spectrum=np.full(64, 0.4, dtype=np.float32),
            peaks=np.full(64, 0.5, dtype=np.float32),
            waveform=np.zeros(256, dtype=np.float32),
            raw_waveform=np.zeros(256, dtype=np.float32),
            smooth_waveform=np.zeros(256, dtype=np.float32),
            span_data=span_data,
        )
        state = AppState()
        state.mode = "SPAN / Lab"
        setattr(state, "_span_hover_norm", (0.5, 0.3))

        def _pal(pos: float, alpha: float = 1.0) -> QColor:
            return sample_palette("Neon Cyan -> Magenta", pos, dimmer=1.0, alpha=alpha)

        canvas = QImage(320, 180, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        p = QPainter(canvas)
        get_preset("SPAN / Lab").render(p, frame, 320.0, 180.0, _pal, state)
        p.end()


if __name__ == "__main__":
    unittest.main()
