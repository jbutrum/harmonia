"""Integration tests for the separate visualizer fader window."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QLabel

from app.audio_capture_portable import make_capture_engine
from app.audio_player import LocalAudioPlayer
from app.control_window import ControlWindow
from app.dsp import AudioRingBuffer
from app.output_window import OutputWindow
from app.state import AppState, save_preset
from app.ui_skins import UI_SKIN_COLORS, UI_SKIN_NAMES


class FaderWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.state = AppState(input_mode="local_player")
        ring = AudioRingBuffer()
        self.player = LocalAudioPlayer(ring)
        self.loopback = make_capture_engine(ring)
        self.output = OutputWindow(self.state, app_root=self.root)
        with patch.object(LocalAudioPlayer, "list_playback_devices", return_value=[]):
            self.control = ControlWindow(
                self.state, self.root, self.player, self.loopback, self.output, lambda: None
            )
        self.control.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.control.deleteLater()
        self.output.deleteLater()
        self.app.processEvents()
        self.directory.cleanup()

    def test_bidirectional_faders_and_ranges(self) -> None:
        self.control.open_fader_window()
        window = self.control._fader_window
        self.assertIsNotNone(window)
        assert window is not None
        sources = {
            "Bands": self.control.sld_bands,
            "Gain / Trim": self.control.sld_gain,
            "Floor": self.control.sld_floor,
            "High Tilt": self.control.sld_tilt,
            "Attack": self.control.sld_attack,
            "Decay": self.control.sld_decay,
            "LED Dimmer": self.control.sld_dimmer,
            "EQ Opacity": self.control.sld_opacity,
            "Bar Gap": self.control.sld_bar_gap,
            "Overload": self.control.sld_overload,
            "Noise Gate": self.control.sld_noise_gate,
            "Edge Pad": self.control.sld_edge_pad,
            "LED Gamma": self.control.sld_gamma,
            "BG Image Dim": self.control.sld_bg_dim,
        }
        self.assertEqual(set(window.faders), set(sources))
        for name, source in sources.items():
            with self.subTest(name=name):
                fader = window.faders[name]
                self.assertEqual(fader.orientation(), Qt.Orientation.Vertical)
                self.assertEqual((fader.minimum(), fader.maximum()), (source.minimum(), source.maximum()))
                self.assertEqual(fader.value(), source.value())
                fader.setValue(source.minimum())
                self.assertEqual(source.value(), source.minimum())
                source.setValue(source.maximum())
                self.assertEqual(fader.value(), source.maximum())
        self.assertEqual(window.faders["LED Dimmer"].minimum(), 5)
        window.faders["Gain / Trim"].setValue(13)
        self.assertEqual(self.state.gain_db, 6.5)
        self.assertEqual(self.control.easy_sld_sens.value(), 13)
        labels = [label.text() for label in window.findChildren(QLabel)]
        self.assertIn("+6.5 dB", labels)
        window.faders["LED Dimmer"].setValue(42)
        self.assertEqual(self.state.dimmer, 0.42)
        self.assertEqual(self.control.easy_sld_dimmer.value(), 42)
        self.assertEqual(self.control.st_sld_dimmer.value(), 42)
        self.control.easy_sld_dimmer.setValue(67)
        self.assertEqual(window.faders["LED Dimmer"].value(), 67)
        self.control.st_sld_dimmer.setValue(73)
        self.assertEqual(window.faders["LED Dimmer"].value(), 73)

    def test_modes_presets_skin_scale_and_reopen(self) -> None:
        output_state = (self.output.styleSheet(), self.output.windowFlags(), self.output.cursor().shape())
        for mode in ("easy", "studio", "pro"):
            self.control.apply_experience_mode(mode)
            self.assertTrue(self.control.btn_faders.isVisible())
        self.control.open_fader_window()
        window = self.control._fader_window
        assert window is not None
        self.control._on_scale_clicked("chroma")
        self.assertFalse(window.faders["Bands"].isEnabled())
        self.assertIn("12*", [label.text() for label in window.findChildren(QLabel)])
        self.control._on_scale_clicked("frequency")
        self.assertTrue(window.faders["Bands"].isEnabled())
        self.state.dimmer = 0.38
        self.state.gain_db = 4.5
        preset = self.control.presets_dir / "fader_test.json"
        save_preset(self.state, preset)
        self.state.dimmer = 0.8
        self.state.gain_db = 1.0
        self.control.refresh_presets()
        index = self.control.cmb_presets.findText(preset.stem)
        self.assertGreaterEqual(index, 0)
        self.control.cmb_presets.setCurrentIndex(index)
        self.control._on_load_selected_preset()
        self.assertEqual(window.faders["LED Dimmer"].value(), 38)
        self.assertEqual(window.faders["Gain / Trim"].value(), 9)
        for skin in UI_SKIN_NAMES:
            self.control.cmb_ui_skin.setCurrentIndex(self.control.cmb_ui_skin.findData(skin))
            self.app.processEvents()
            expected = UI_SKIN_COLORS[skin].get("#0B0F17", "#0B0F17")
            self.assertEqual(window.palette().color(QPalette.ColorRole.Window).name(), expected.lower())
            self.assertIn("QSlider::groove:vertical", self.control.styleSheet())
        self.control.apply_ui_scale(1.75, resize_window=False)
        self.assertEqual(window.faders["LED Dimmer"].minimumHeight(), round(190 * 1.75))
        window.close()
        self.control.open_fader_window()
        self.assertIs(self.control._fader_window, window)
        self.assertTrue(window.isVisible())
        self.assertEqual(
            (self.output.styleSheet(), self.output.windowFlags(), self.output.cursor().shape()),
            output_state,
        )


if __name__ == "__main__":
    unittest.main()
