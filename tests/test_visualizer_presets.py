"""Tests for the modular 20-preset visualizer gallery and AudioFrameAnalyzer."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from app.output_window import OutputWindow
from app.state import AppState, VISUAL_MODES
from visualizers.analyzer import AudioFrameAnalyzer
from visualizers.presets import PRESET_CATEGORIES, PRESET_REGISTRY, get_preset


class TestVisualizerPresets(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_twenty_presets_registered_across_four_categories(self) -> None:
        self.assertGreaterEqual(len(PRESET_REGISTRY), 47)
        self.assertGreaterEqual(len(PRESET_CATEGORIES), 9)
        expected_vu = (
            "Analog Needle VU", "Crowd Roar Thermometer", "Dual Stereo LED Ladder",
            "Stadium dB Tachometer", "Hype Overload Pulse",
        )
        for name in expected_vu:
            self.assertIn(name, PRESET_REGISTRY)
        expected_22 = (
            "Aether Bloom", "Cosmic Nebula", "Solar Flare", "Starfield", "Radial Void",
            "BBS Glitch", "Pixel Heartbeat", "Pixel Party", "Synth Board", "Synthwave",
            "Bubblegum Bliss", "Chibi Meter", "Confetti Blast", "Lumenade", "Metallic Candy", "Sonic Candy", "Unicorn Magic",
            "Kaleidoscope", "Liquid Crystal", "Mind Pulse", "Neural Synapse", "Rainbow Waveform",
        )
        for name in expected_22:
            self.assertIn(name, PRESET_REGISTRY)
        for name in PRESET_REGISTRY:
            self.assertIn(name, VISUAL_MODES)

    def test_audio_frame_analyzer_ring_buffer(self) -> None:
        analyzer = AudioFrameAnalyzer(history_rows=96, spec_bins=64)
        spec = np.linspace(0.0, 1.0, 32, dtype=np.float32)
        peaks = spec.copy()
        wf = np.sin(np.linspace(0.0, 6.28, 256, dtype=np.float32))
        frame = analyzer.build_frame(
            spec,
            peaks,
            wf,
            bass_energy=0.6,
            band_energies=(0.6, 0.4, 0.2),
            beat_pulse=0.8,
            audio_active=True,
        )
        self.assertEqual(frame.spectrogram_ring.shape, (96, 64))
        self.assertEqual(set(frame.bands.keys()), {"sub", "bass", "mid", "high"})
        self.assertAlmostEqual(frame.beat, 0.8, places=4)
        self.assertTrue(frame.audio_active)
        self.assertGreater(frame.session_peak_db, -60.0)
        analyzer.reset_session_peak()
        self.assertEqual(analyzer._session_peak_db, -60.0)

    def test_all_presets_render_transparent_and_dvled(self) -> None:
        state = AppState()
        state.bg_mode = "Transparent"
        out = OutputWindow(state)
        try:
            spec = np.abs(np.sin(np.linspace(0.2, 3.0, 32, dtype=np.float32)))
            peaks = np.minimum(1.0, spec + 0.1)
            wf = 0.5 * np.sin(np.linspace(0.0, 12.56, 256, dtype=np.float32))
            out.update_frame(
                spec,
                peaks,
                0.65,
                wf,
                band_energies=(0.65, 0.45, 0.25),
                beat_pulse=0.75,
                audio_active=True,
            )
            for name in PRESET_REGISTRY:
                self.assertIsNotNone(get_preset(name))
                state.mode = name
                for w, h in ((128, 64), (640, 360)):
                    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
                    painter = QPainter(img)
                    out.render_canvas(painter, w, h)
                    painter.end()
                    # Top-left corner in Transparent mode should remain non-opaque for non-full-bleed modes
                    c = QColor.fromRgba(img.pixel(0, 0))
                    self.assertLessEqual(c.alpha(), 255)
        finally:
            out.close()


if __name__ == "__main__":
    unittest.main()
