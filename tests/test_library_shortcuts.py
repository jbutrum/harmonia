"""Regression tests for application-wide library keyboard routing."""

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QWidget

from app.main import ShortcutFilter


class LibraryShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_alt_l_opens_browser_without_switching_experience(self) -> None:
        control = Mock()
        handler = ShortcutFilter(control, lambda: None)
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_L, Qt.KeyboardModifier.AltModifier)
        with patch.object(QApplication, "activeModalWidget", return_value=None), \
             patch.object(QApplication, "activePopupWidget", return_value=None):
            self.assertTrue(handler.eventFilter(None, event))
        control.toggle_classic_browser.assert_called_once_with()
        control._on_toggle_library_drawer.assert_not_called()

    def test_browser_shortcuts_are_not_consumed_by_global_hotkeys(self) -> None:
        browser = QWidget()
        child = QWidget(browser)
        control = Mock()
        control._classic_browser = browser
        handler = ShortcutFilter(control, lambda: None)
        with patch.object(QApplication, "activeModalWidget", return_value=None), \
             patch.object(QApplication, "activePopupWidget", return_value=None), \
             patch.object(QApplication, "focusWidget", return_value=child):
            for key, modifiers in (
                (Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier),
                (Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier),
                (Qt.Key.Key_Q, Qt.KeyboardModifier.NoModifier),
            ):
                event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers)
                self.assertFalse(handler.eventFilter(child, event))
        control.toggle_freeze.assert_not_called()
        control.prev_track.assert_not_called()


if __name__ == "__main__":
    unittest.main()
