from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from app.platform_paths import projectm_library_names
from backends.projectm_backend import (
    ProjectMController,
    discover_default_milk_folder,
    discover_projectm_dll,
    scan_milk_presets,
)


class TestProjectMBackend(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_scan_milk_presets_and_cycling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "pack"
            sub.mkdir()
            (sub / "alpha.milk").write_text("MILKDROP_PRESET_VERSION=201\n", encoding="utf-8")
            (sub / "beta.milk").write_text("MILKDROP_PRESET_VERSION=201\n", encoding="utf-8")
            found = scan_milk_presets(root)
            self.assertEqual([p.name for p in found], ["alpha.milk", "beta.milk"])

            ctrl = ProjectMController(app_root=root)
            ctrl.refresh_presets(root)
            self.assertEqual(ctrl.select_preset(0), "alpha.milk")
            self.assertEqual(ctrl.next_preset(), "beta.milk")
            self.assertEqual(ctrl.prev_preset(), "alpha.milk")
            ctrl.cleanup()

    def test_missing_dll_graceful_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("backends.projectm_backend.shutil.which", return_value=None):
                self.assertIsNone(discover_projectm_dll(Path(tmp)))
                ctrl = ProjectMController(app_root=Path(tmp))
                ok, msg = ctrl.ensure_started(0, 0, 640, 360)
                self.assertFalse(ok)
                self.assertIn(projectm_library_names()[0], msg)

    def test_bundled_milk_folder_discovery(self) -> None:
        root = Path(__file__).resolve().parent.parent
        folder = discover_default_milk_folder(root)
        if folder is not None:
            presets = scan_milk_presets(folder)
            self.assertGreater(len(presets), 0)


if __name__ == "__main__":
    unittest.main()
