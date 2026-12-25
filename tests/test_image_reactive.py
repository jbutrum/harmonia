from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from app.palettes import sample_palette
from app.state import AppState
from visualizers.analyzer import AudioFrame
from visualizers.presets import PRESET_CATEGORIES, get_preset
from visualizers.presets.image_reactive import sample_image_palette_stops


class TestImageReactivePresets(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_image_reactive_category_and_rendering(self) -> None:
        names = PRESET_CATEGORIES.get("Image-Reactive", [])
        self.assertEqual(len(names), 9)
        for expected in (
            "Beat-Pump Backdrop",
            "Image-Masked Spectrum",
            "Chromatic Glitch / Slice",
            "Audio-Displacement Ripple",
            "Kaleidoscope Audio Mirror",
            "Color-Split Duotone",
            "LED Dot-Matrix Photo",
            "Parallax Depth Drift",
            "Scanline Wave Displacement",
        ):
            self.assertIn(expected, names)

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "test_art.png"
            src = QImage(64, 64, QImage.Format.Format_RGBA8888)
            src.fill(QColor(220, 60, 140, 255))
            src.save(str(img_path))

            stops = sample_image_palette_stops(src)
            self.assertEqual(len(stops), 4)

            state = AppState()
            state.bg_image_path = str(img_path)
            state.img_auto_palette = True
            state.img_beat_zoom = 0.8
            state.img_glitch_amount = 0.9

            frame = AudioFrame(
                spectrum=np.full(64, 0.7, dtype=np.float32),
                peaks=np.full(64, 0.8, dtype=np.float32),
                waveform=np.zeros(256, dtype=np.float32),
                raw_waveform=np.zeros(256, dtype=np.float32),
                smooth_waveform=np.zeros(256, dtype=np.float32),
                bands={"sub": 0.8, "bass": 0.7, "mid": 0.5, "high": 0.8},
                beat=0.9,
                overload=0.7,
                phase=1.2,
            )

            def _pal(pos: float, alpha: float = 1.0) -> QColor:
                return sample_palette("Rainbow Spectrum", pos, dimmer=1.0, alpha=alpha)

            canvas = QImage(160, 90, QImage.Format.Format_ARGB32_Premultiplied)
            for pname in names:
                for mask_mode in ("Bars", "Sunburst", "Rings"):
                    state.img_mask_mode = mask_mode
                    canvas.fill(0)
                    p = QPainter(canvas)
                    get_preset(pname).render(p, frame, 160.0, 90.0, _pal, state)
                    p.end()
                    if pname != "Image-Masked Spectrum":
                        break


if __name__ == "__main__":
    unittest.main()
