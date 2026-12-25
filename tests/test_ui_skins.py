"""Regression tests for portable, control-window-only skins."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QComboBox, QWidget

from app.audio_capture_portable import make_capture_engine
from app.audio_player import LocalAudioPlayer
from app.control_window import ControlWindow
from app.dsp import AudioRingBuffer
from app.output_window import OutputWindow
from app.state import AppState, UI_SCALE_PRESETS, load_preset, load_settings, save_preset, save_settings
from app.ui.theme import _build_scaled_qss, _ui_metrics
from app.ui_skins import DEFAULT_UI_SKIN, UI_SKIN_COLORS, UI_SKIN_NAMES


class SkinControl(ControlWindow):
    """Exercise the actual selector and theme code without opening audio devices."""

    def __init__(self, state: AppState) -> None:
        QWidget.__init__(self)
        self.state = state
        self._updating_ui = False
        self.cmb_ui_skin = QComboBox(self)
        for key, name in UI_SKIN_NAMES.items():
            self.cmb_ui_skin.addItem(name, key)
        self.cmb_ui_skin.setCurrentIndex(self.cmb_ui_skin.findData(state.ui_skin))
        self.cmb_ui_skin.currentIndexChanged.connect(self._on_ui_skin_combo_changed)
        self._apply_theme()


class SkinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_five_distinct_skins_at_every_scale(self) -> None:
        self.assertEqual(len(UI_SKIN_NAMES), 6)
        self.assertEqual(set(UI_SKIN_NAMES), set(UI_SKIN_COLORS))
        for scale in UI_SCALE_PRESETS:
            metrics = _ui_metrics(scale)
            styles = [_build_scaled_qss(metrics, key) for key in UI_SKIN_NAMES]
            self.assertEqual(len(set(styles)), 6)
            self.assertEqual(styles[0], _build_scaled_qss(metrics))
            for style in styles:
                self.assertIn(f"font-size: {metrics['font_base']}px", style)
                self.assertIn("QPushButton#blackoutBtn:checked", style)
                self.assertIn("#DC2626", style)

    def test_selector_updates_style_and_survives_scale_rebuild(self) -> None:
        state = AppState()
        control = SkinControl(state)
        try:
            initial_style = control.styleSheet()
            for skin in UI_SKIN_NAMES:
                control.cmb_ui_skin.setCurrentIndex(control.cmb_ui_skin.findData(skin))
                self.assertEqual(state.ui_skin, skin)
                self.assertEqual(control.styleSheet(), _build_scaled_qss(_ui_metrics(state.ui_scale), skin))
                if skin != DEFAULT_UI_SKIN:
                    self.assertNotEqual(control.styleSheet(), initial_style)
                state.ui_scale = 1.75
                control._apply_theme()
                self.assertEqual(control.styleSheet(), _build_scaled_qss(_ui_metrics(1.75), skin))
        finally:
            control.deleteLater()

    def test_settings_round_trip_and_missing_or_invalid_skin(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            for skin in UI_SKIN_NAMES:
                save_settings(AppState(ui_skin=skin), path)
                self.assertEqual(load_settings(path).ui_skin, skin)
            for payload in ({}, {"ui_skin": "unknown"}):
                path.write_text(json.dumps(payload), encoding="utf-8")
                self.assertEqual(load_settings(path).ui_skin, DEFAULT_UI_SKIN)

    def test_library_browser_settings_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            browser_state = {"geometry": "abc", "facets": {"artist": ["The Beatles"]}}
            save_settings(AppState(library_browser_state=browser_state), path)
            self.assertEqual(load_settings(path).library_browser_state, browser_state)

    def test_full_control_window_modes_scaling_and_output_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = AppState(input_mode="local_player")
            ring = AudioRingBuffer()
            player = LocalAudioPlayer(ring)
            loopback = make_capture_engine(ring)
            output = OutputWindow(state, app_root=root)
            with patch.object(LocalAudioPlayer, "list_playback_devices", return_value=[]):
                control = ControlWindow(state, root, player, loopback, output, lambda: None)
            try:
                control.show()
                self.app.processEvents()
                output_style = output.styleSheet()
                output_flags = output.windowFlags()
                output_cursor = output.cursor().shape()
                for mode in ("easy", "studio", "pro"):
                    control.apply_experience_mode(mode)
                    self.assertTrue(control.cmb_ui_skin.isVisible())
                    for skin in UI_SKIN_NAMES:
                        control.cmb_ui_skin.setCurrentIndex(control.cmb_ui_skin.findData(skin))
                        self.assertEqual(state.ui_skin, skin)
                        self.assertEqual(control.styleSheet(), _build_scaled_qss(_ui_metrics(state.ui_scale), skin))
                for scale in UI_SCALE_PRESETS:
                    control.apply_ui_scale(scale, resize_window=False)
                    self.assertEqual(control.styleSheet(), _build_scaled_qss(_ui_metrics(scale), state.ui_skin))
                    self.assertEqual(control.cmb_ui_skin.currentData(), state.ui_skin)
                with patch("app.control_window.QuickSetupWizard") as wizard:
                    control.open_quick_setup_wizard()
                    self.assertEqual(wizard.call_args.kwargs["qss"], control.styleSheet())
                    wizard.return_value.exec.assert_called_once_with()
                self.assertEqual(output.styleSheet(), output_style)
                self.assertEqual(output.windowFlags(), output_flags)
                self.assertEqual(output.cursor().shape(), output_cursor)
            finally:
                control.deleteLater()
                output.deleteLater()
                self.app.processEvents()

    def test_presets_do_not_change_or_store_skin(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preset.json"
            state = AppState(ui_skin="ember")
            save_preset(state, path)
            self.assertNotIn("ui_skin", json.loads(path.read_text(encoding="utf-8")))
            state.ui_skin = "ocean"
            load_preset(state, path)
            self.assertEqual(state.ui_skin, "ocean")

    def test_easy_page_reflows_without_horizontal_scroll(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = AppState(input_mode="local_player")
            ring = AudioRingBuffer()
            output = OutputWindow(state, app_root=root)
            with patch.object(LocalAudioPlayer, "list_playback_devices", return_value=[]):
                control = ControlWindow(state, root, LocalAudioPlayer(ring), make_capture_engine(ring), output, lambda: None)
            try:
                control.show()
                control.resize(768, 900)
                control.apply_experience_mode("easy")
                long_name = "A Very Long Preset & " + "UnbrokenPresetName" * 4
                with patch("app.control_window.read_preset_meta", return_value=(long_name, "")):
                    control._refresh_preset_slot_labels()
                control.easy_cmb_device.addItem("Audio device " + "with a long name " * 20)
                control.easy_cmb_device.setCurrentIndex(control.easy_cmb_device.count() - 1)
                for scale in UI_SCALE_PRESETS:
                    control.apply_ui_scale(scale, resize_window=False)
                    for mic in (False, True):
                        control.easy_mic_row.setVisible(mic)
                        control.easy_btn_browser.setVisible(not mic)
                        for image in (False, True):
                            control.easy_btn_bg_img.setVisible(image)
                            control.easy_btn_bg_folder.setVisible(image)
                            self.app.processEvents()
                            self.app.processEvents()
                            with self.subTest(scale=scale, mic=mic, image=image):
                                page = control.easy_page.widget()
                                self.assertEqual(control.width(), 768)
                                self.assertEqual(control.easy_page.horizontalScrollBar().maximum(), 0)
                                widgets = [
                                    control.easy_cmb_input, control.easy_cmb_device,
                                    control.easy_btn_refresh, control.easy_sld_sens,
                                    control.easy_sld_dimmer, control.easy_sld_opacity,
                                    *control._easy_mood_btns.values(),
                                ]
                                if mic:
                                    widgets.extend((control.easy_sld_mic_boost, control.easy_chk_mic_hp,
                                                    control.easy_btn_cal_room))
                                if image:
                                    widgets.extend((control.easy_btn_bg_img, control.easy_btn_bg_folder))
                                for widget in widgets:
                                    left = widget.mapTo(page, QPoint(0, 0)).x()
                                    self.assertGreaterEqual(left, 0, widget.objectName())
                                    self.assertLessEqual(left + widget.width(), page.width(), widget.objectName())
                                    self.assertGreaterEqual(widget.width(), widget.minimumSizeHint().width())
                                    self.assertGreaterEqual(widget.height(), widget.minimumSizeHint().height())
                                for button in control._easy_mood_btns.values():
                                    self.assertIn(long_name, button.toolTip())
                                    self.assertIn("\n", button.text())
            finally:
                control.deleteLater()
                output.deleteLater()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
