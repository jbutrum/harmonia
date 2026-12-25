"""Studio Mode audio-reactive lyric control tests."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.audio_capture_portable import make_capture_engine
from app.audio_player import LocalAudioPlayer
from app.control_window import ControlWindow
from app.dsp import AudioRingBuffer
from app.output_window import OutputWindow
from app.state import AppState, LYRIC_REACTIVE_DRIVERS, LYRIC_REACTIVE_STYLES, save_preset


STYLE_LABELS = {
    "off": "Off",
    "bass_breath": "Bass Breath",
    "vocal_halo": "Vocal Halo",
    "spectrum_fill": "EQ Inside Text",
    "pill_eq": "Backing Pill EQ",
    "karaoke_sweep": "Karaoke Sweep",
    "tracking_breathe": "Tracking Breathe",
    "transient_split": "Transient Split",
}


class StudioReactiveControlsTests(unittest.TestCase):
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

    def tearDown(self) -> None:
        self.control.deleteLater()
        self.output.deleteLater()
        self.app.processEvents()
        self.directory.cleanup()

    def test_controls_have_expected_styles_defaults_and_update_state(self) -> None:
        style_control = self.control.st_cmb_lyric_reactive_style
        self.assertEqual(
            [style_control.itemData(i) for i in range(style_control.count())],
            list(LYRIC_REACTIVE_STYLES),
        )
        self.assertEqual(
            [style_control.itemText(i) for i in range(style_control.count())],
            [STYLE_LABELS[key] for key in LYRIC_REACTIVE_STYLES],
        )
        driver_control = self.control.st_cmb_lyric_reactive_driver
        self.assertEqual(
            [driver_control.itemData(i) for i in range(driver_control.count())],
            list(LYRIC_REACTIVE_DRIVERS),
        )

        reactive = self.state.lyrics.reactive
        self.assertEqual(
            (
                reactive.style, reactive.intensity_pct, reactive.driver,
                reactive.max_scale, reactive.max_shift_px, reactive.decay,
                reactive.deadzone, reactive.hit_flash_enabled,
                reactive.auto_downgrade_low_res,
            ),
            ("off", 65, "auto", 1.10, 6, 0.18, 0.03, False, True),
        )
        self.assertEqual(self.control.st_sld_lyric_reactive_intensity.value(), 65)
        self.assertEqual(self.control.st_spn_lyric_reactive_max_scale.value(), 1.10)
        self.assertEqual(self.control.st_spn_lyric_reactive_max_shift.value(), 6)
        self.assertEqual(self.control.st_spn_lyric_reactive_decay.value(), 0.18)
        self.assertEqual(self.control.st_spn_lyric_reactive_deadzone.value(), 0.03)

        style_control.setCurrentIndex(style_control.findData("transient_split"))
        driver_control.setCurrentIndex(driver_control.findData("beat"))
        self.control.st_sld_lyric_reactive_intensity.setValue(88)
        self.control.st_spn_lyric_reactive_max_scale.setValue(1.35)
        self.control.st_spn_lyric_reactive_max_shift.setValue(14)
        self.control.st_spn_lyric_reactive_decay.setValue(0.42)
        self.control.st_spn_lyric_reactive_deadzone.setValue(0.12)
        self.control.st_chk_lyric_reactive_hit_flash.setChecked(True)
        self.control.st_chk_lyric_reactive_low_res.setChecked(False)
        self.assertEqual(
            (
                reactive.style, reactive.intensity_pct, reactive.driver,
                reactive.max_scale, reactive.max_shift_px, reactive.decay,
                reactive.deadzone, reactive.hit_flash_enabled,
                reactive.auto_downgrade_low_res,
            ),
            ("transient_split", 88, "beat", 1.35, 14, 0.42, 0.12, True, False),
        )

    def test_preset_reload_syncs_reactive_controls(self) -> None:
        self.state.lyrics.apply_on_preset = True
        reactive = self.state.lyrics.reactive
        reactive.style = "vocal_halo"
        reactive.intensity_pct = 41
        reactive.driver = "mid"
        reactive.max_scale = 1.25
        reactive.max_shift_px = 11
        reactive.decay = 0.37
        reactive.deadzone = 0.08
        reactive.hit_flash_enabled = True
        reactive.auto_downgrade_low_res = False
        preset = self.control.presets_dir / "reactive_controls.json"
        save_preset(self.state, preset)

        reactive.style = "off"
        reactive.intensity_pct = 65
        reactive.driver = "auto"
        reactive.max_scale = 1.10
        reactive.max_shift_px = 6
        reactive.decay = 0.18
        reactive.deadzone = 0.03
        reactive.hit_flash_enabled = False
        reactive.auto_downgrade_low_res = True
        self.control._sync_controls_from_state()

        self.control.refresh_presets()
        index = self.control.cmb_presets.findText(preset.stem)
        self.assertGreaterEqual(index, 0)
        self.control.cmb_presets.setCurrentIndex(index)
        self.control._on_load_selected_preset()

        self.assertEqual(self.control.st_cmb_lyric_reactive_style.currentData(), "vocal_halo")
        self.assertEqual(self.control.st_cmb_lyric_reactive_driver.currentData(), "mid")
        self.assertEqual(self.control.st_sld_lyric_reactive_intensity.value(), 41)
        self.assertEqual(self.control.st_spn_lyric_reactive_max_scale.value(), 1.25)
        self.assertEqual(self.control.st_spn_lyric_reactive_max_shift.value(), 11)
        self.assertEqual(self.control.st_spn_lyric_reactive_decay.value(), 0.37)
        self.assertEqual(self.control.st_spn_lyric_reactive_deadzone.value(), 0.08)
        self.assertTrue(self.control.st_chk_lyric_reactive_hit_flash.isChecked())
        self.assertFalse(self.control.st_chk_lyric_reactive_low_res.isChecked())


if __name__ == "__main__":
    unittest.main()
