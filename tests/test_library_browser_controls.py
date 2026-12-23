import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.ui.library_browser import LibraryBrowser


class LibraryBrowserControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_lrc_sidebar_toggle_stays_synced(self):
        class Library:
            def query_tracks(self):
                return []

        browser = LibraryBrowser(Library())
        for row in range(browser.sidebar.count()):
            item = browser.sidebar.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == "has_lrc":
                browser.sidebar.setCurrentItem(item)
                break
        self.assertTrue(browser.lrc_only.isChecked())
        browser.lrc_only.setChecked(False)
        self.assertEqual(browser.sidebar.currentItem().data(Qt.ItemDataRole.UserRole), "all_music")
        state = browser.export_state()
        self.assertIn("lrc_only", state)
        self.assertIn("sidebar_key", state)
        browser.close()


if __name__ == "__main__":
    unittest.main()
