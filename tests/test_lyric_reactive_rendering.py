import unittest

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from app.lyrics import LyricSnapshot
from app.output_window import OutputWindow
from app.state import AppState


class ReactiveLyricsRenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.state = AppState()
        lyrics = self.state.lyrics
        lyrics.display_mode = "active_only"
        lyrics.font_size_mode = "px"
        lyrics.font_size_px = 68
        lyrics.transition = "cut"
        lyrics.karaoke_highlight = False
        lyrics.vocal_glow = False
        lyrics.reactive.auto_downgrade_low_res = False
        self.window = OutputWindow(self.state)
        self.window._lyric_snapshot = LyricSnapshot(
            has_lyrics=True, timed=True, active_index=0, prev_text="",
            active_text="Harmonia test line", next_text="", line_progress=0.5,
        )

    def tearDown(self):
        self.window.close()

    def advance(self, energy=0.9, beat=0.0, active=True, dt=0.02):
        levels = np.full(32, energy, dtype=np.float32)
        self.window.update_frame(
            levels, levels, energy, levels, band_energies=(energy, energy, energy),
            beat_pulse=beat, audio_active=active, now=self.window._last_phase_t + dt,
        )

    def render(self, width=900, height=400):
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        self.window._render_lyrics(painter, width, height, height)
        painter.end()
        return image

    def test_each_style_changes_the_active_line(self):
        self.advance()
        baseline = self.render()
        for style in (
            "bass_breath", "vocal_halo", "spectrum_fill", "pill_eq",
            "karaoke_sweep", "tracking_breathe", "transient_split",
        ):
            with self.subTest(style=style):
                self.state.lyrics.reactive.style = style
                self.window._lyric_previous_attack = 0.0
                self.advance()
                self.assertNotEqual(self.render(), baseline)

    def test_off_does_not_change_with_audio(self):
        before = self.render()
        self.advance(1.0, beat=1.0)
        self.assertEqual(self.render(), before)

    def test_silence_settles_without_motion(self):
        self.state.lyrics.reactive.style = "bass_breath"
        self.advance()
        for _ in range(80):
            self.advance(0.0, active=False, dt=0.1)
        self.assertLess(self.window._lyric_reactive_level, 0.001)
        silent = self.render()
        self.state.lyrics.reactive.style = "off"
        self.assertEqual(self.render(), silent)

    def test_hit_warmth_is_explicitly_opt_in(self):
        self.state.lyrics.reactive.style = "karaoke_sweep"
        self.advance(0.9, beat=1.0)
        without = self.render()
        self.state.lyrics.reactive.hit_flash_enabled = True
        self.assertNotEqual(self.render(), without)

    def test_rotation_and_low_resolution_render(self):
        self.state.lyrics.reactive.style = "spectrum_fill"
        self.advance()
        for rotation in (0, 90, -90, 180):
            with self.subTest(rotation=rotation):
                self.state.lyrics.rotation = rotation
                self.assertFalse(self.render().isNull())
        self.state.lyrics.reactive.auto_downgrade_low_res = True
        self.assertFalse(self.render(128, 64).isNull())

    def test_spectrum_fill_tracks_driver_without_background_holes(self):
        reactive = self.state.lyrics.reactive
        reactive.style = "spectrum_fill"
        reactive.driver = "bass"
        reactive.intensity_pct = 100
        reactive.deadzone = 0.0
        bins = np.full(32, 0.8, dtype=np.float32)
        images = []
        for level in (0.0, 0.25, 0.90):
            self.window._lyric_reactive_level = 0.0
            self.window.update_frame(
                bins, bins, level, bins, band_energies=(level, 0.8, 0.8),
                audio_active=True, now=self.window._last_phase_t + 0.02,
            )
            self.assertAlmostEqual(self.window._lyric_reactive_level, level)
            image = QImage(900, 400, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.red)
            painter = QPainter(image)
            self.window._render_lyrics(painter, 900, 400, 400)
            painter.end()
            pixels = np.frombuffer(image.constBits(), dtype=np.uint8).copy().reshape(400, 900, 4)
            self.assertTrue(np.all(pixels[:, :, 3] == 255))
            images.append(pixels)
        for first, second in ((0, 1), (0, 2), (1, 2)):
            different = np.count_nonzero(np.any(images[first] != images[second], axis=2))
            self.assertGreater(different, 100, (first, second, different))

    def test_spectrum_low_resolution_cutoff(self):
        reactive = self.state.lyrics.reactive
        reactive.style = "spectrum_fill"
        reactive.auto_downgrade_low_res = True
        self.advance()
        for height, downgraded in ((179, True), (180, False)):
            reactive.style = "spectrum_fill"
            spectrum = self.render(400, height)
            reactive.style = "pill_eq"
            pill = self.render(400, height)
            self.assertEqual(spectrum == pill, downgraded)

    def test_transient_returns_quickly(self):
        self.state.lyrics.reactive.style = "transient_split"
        self.state.lyrics.reactive.driver = "bass"
        self.advance()
        self.assertGreater(self.window._lyric_reactive_level, 0.1)
        for _ in range(6):
            self.advance()
        self.assertLess(self.window._lyric_reactive_level, 0.04)

    def test_canvas_clears_previous_frame_and_blackout_hides_lyrics(self):
        self.state.bg_mode = "Transparent"
        self.state.lyrics.lyrics_only = True
        self.state.lyrics.reactive.style = "vocal_halo"
        self.window.update_lyric_frame(self.window._lyric_snapshot, True)
        self.advance()
        image = QImage(900, 400, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.red)
        painter = QPainter(image)
        self.window.render_canvas(painter, 900, 400)
        painter.end()
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        self.assertGreater(sum(image.pixelColor(x, y).alpha() for x in range(0, 900, 10)
                               for y in range(0, 400, 10)), 0)
        self.state.blackout = True
        painter = QPainter(image)
        self.window.render_canvas(painter, 900, 400)
        painter.end()
        self.assertEqual(max(image.pixelColor(x, y).red() for x in range(0, 900, 10)
                             for y in range(0, 400, 10)), 0)

    def test_lyrics_only_layer_order_is_preserved(self):
        self.state.bg_mode = "Transparent"
        self.state.lyrics.lyrics_only = True
        self.state.lyrics.reactive.style = "vocal_halo"
        self.window.update_lyric_frame(self.window._lyric_snapshot, True)
        self.advance()
        images = []
        for layer in ("above", "behind"):
            self.state.lyrics.layer_order = layer
            image = QImage(900, 400, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            self.window.render_canvas(painter, 900, 400)
            painter.end()
            images.append(image)
        self.assertEqual(images[0], images[1])

    def test_reactive_colors_respect_dimmer_and_gamma(self):
        self.state.dimmer = 0.5
        self.state.led_gamma = 2.0
        self.state.lyrics.reactive.style = "spectrum_fill"
        self.advance(1.0)
        image = self.render()
        limit = round(255 * self.state.dimmer ** self.state.led_gamma) + 1
        for y in range(image.height()):
            for x in range(image.width()):
                color = image.pixelColor(x, y)
                self.assertLessEqual(max(color.red(), color.green(), color.blue()), limit)


if __name__ == "__main__":
    unittest.main()
