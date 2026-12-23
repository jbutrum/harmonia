import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from app.output_window import OutputWindow
from app.state import AppState, clamp_state


class OutputWindowSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_same_screen_clears_topmost_and_forces_click_through(self):
        state = AppState()
        state.output_x = 0
        state.output_y = 0
        state.output_w = 128
        state.output_h = 32
        state.click_through = False
        control = QWidget()
        control.setGeometry(0, 0, 960, 720)
        control.show()

        output = OutputWindow(state)
        output.set_control_window(control)
        output.apply_geometry(0, 0, 128, 32)

        flags = output.windowFlags()
        self.assertFalse(bool(flags & type(flags).WindowStaysOnTopHint))
        self.assertTrue(bool(flags & type(flags).WindowTransparentForInput))
        self.assertTrue(output.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
        self.assertTrue(output._same_screen_as_control)

    def test_click_through_toggle_removes_and_readds_transparent_flag(self):
        state = AppState()
        state.output_x = 0
        state.output_y = 0
        state.output_w = 640
        state.output_h = 360
        output = OutputWindow(state)

        output.set_click_through(True)
        flags = output.windowFlags()
        self.assertTrue(bool(flags & type(flags).WindowTransparentForInput))
        self.assertTrue(output.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))

        output.set_click_through(False)
        flags = output.windowFlags()
        self.assertFalse(bool(flags & type(flags).WindowTransparentForInput))
        self.assertTrue(output.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))

    def test_allow_fullscreen_overlay_setting_defaults_off_and_is_strict(self):
        state = AppState()
        self.assertIs(state.allow_fullscreen_overlay_on_control_screen, False)
        state.allow_fullscreen_overlay_on_control_screen = "true"
        clamp_state(state)
        self.assertIs(state.allow_fullscreen_overlay_on_control_screen, False)

    def test_safe_preview_and_screen_fallback_do_not_activate_control(self):
        state = AppState()
        control = QWidget()
        control.setGeometry(0, 0, 960, 720)
        output = OutputWindow(state)
        output.set_control_window(control)
        output.set_safe_preview_mode(True)
        output.show()
        self.assertTrue(output.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
        output.hide()
        control.raise_()
        self.assertFalse(output.isVisible())
        fallback = OutputWindow.safe_fallback_geometry(None)
        self.assertEqual(fallback, (80, 80, 640, 360))


if __name__ == "__main__":
    unittest.main()
