from pathlib import Path
import tempfile
import unittest

from app.main import _ensure_portable_dirs
from app.platform_paths import data_root


class DataRootTests(unittest.TestCase):
    def test_windows_and_linux_stay_beside_the_program(self) -> None:
        root = Path("some") / "Harmonia"
        for platform in ("win32", "linux"):
            self.assertEqual(data_root(root, platform=platform), root)

    def test_mac_uses_application_support(self) -> None:
        home = Path("Users") / "example"
        self.assertEqual(
            data_root(Path("Harmonia.app"), platform="darwin", home=home),
            home / "Library" / "Application Support" / "Harmonia",
        )

    def test_folders_are_created_when_application_support_is_new(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = data_root(Path("Harmonia.app"), platform="darwin", home=Path(tmp))
            dirs = _ensure_portable_dirs(root)
            self.assertTrue(all(folder.is_dir() for folder in dirs.values()))
            self.assertEqual(dirs["config"], root / "config")


if __name__ == "__main__":
    unittest.main()
