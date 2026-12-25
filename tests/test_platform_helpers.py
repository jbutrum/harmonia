from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.platform_paths import executable_name, helper_folder_label, helper_roots
from backends.ffmpeg_export import discover_ffmpeg
from backends.mpv_backend import discover_mpv_binaries
from backends.projectm_backend import discover_projectm_dll

WINDOWS_FILES = ("ffmpeg.exe", "mpv.exe", "yt-dlp.exe", "projectM-4.dll")
MAC_FILES = ("ffmpeg", "mpv", "yt-dlp", "libprojectM-4.dylib")


def found_names(root: Path, platform: str) -> list[str]:
    paths = [
        discover_ffmpeg(root, platform),
        *discover_mpv_binaries(root, platform),
        discover_projectm_dll(root, platform),
    ]
    return [p.name if p else "" for p in paths]


class HelperDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "program"
        self.home = Path(tmp.name) / "home"
        for target, value in (
            ("shutil.which", lambda name: None),
            ("pathlib.Path.home", lambda: self.home),
            ("backends.ffmpeg_export.MAC_PROGRAM_DIRS", ()),
            ("backends.mpv_backend.MAC_PROGRAM_DIRS", ()),
            ("backends.projectm_backend.MAC_LIBRARY_DIRS", ()),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def put(self, folder: Path, names: tuple[str, ...]) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        for name in names:
            (folder / name).write_bytes(b"x")

    def test_each_platform_finds_only_its_own_names(self) -> None:
        self.put(self.root / "bin", WINDOWS_FILES)
        self.assertEqual(found_names(self.root, "win32"), list(WINDOWS_FILES))
        self.assertEqual(found_names(self.root, "darwin"), ["", "", "", ""])
        self.put(self.root / "bin", MAC_FILES)
        self.assertEqual(found_names(self.root, "darwin"), list(MAC_FILES))

    def test_mac_also_looks_in_application_support(self) -> None:
        self.put(self.home / "Library" / "Application Support" / "Harmonia" / "bin", MAC_FILES)
        self.assertEqual(found_names(self.root, "darwin"), list(MAC_FILES))
        self.assertEqual(helper_roots(self.root, "win32"), [self.root])

    def test_names_and_messages(self) -> None:
        self.assertEqual(executable_name("ffmpeg", "win32"), "ffmpeg.exe")
        self.assertEqual(executable_name("ffmpeg", "darwin"), "ffmpeg")
        self.assertEqual(helper_folder_label("win32"), ".\\bin\\")
        self.assertIn("Application Support", helper_folder_label("darwin"))


if __name__ == "__main__":
    unittest.main()
