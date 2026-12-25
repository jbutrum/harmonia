"""Where Harmonia keeps what it writes: settings, library, presets, playlists and media.

Windows stays portable, everything beside the program. A Mac app cannot write inside its own bundle, so
macOS uses Application Support. Bundled read-only files (assets, bin) stay under the program root.
"""

from __future__ import annotations

from pathlib import Path
import sys


def data_root(app_root: Path, platform: str | None = None, home: Path | None = None) -> Path:
    """The folder that holds config, presets, playlists and media."""
    if (platform or sys.platform) == "darwin":
        return (home or Path.home()) / "Library" / "Application Support" / "Harmonia"
    return Path(app_root)


# Where Homebrew installs on a Mac. An app opened from Finder does not get these on its PATH.
MAC_PROGRAM_DIRS: tuple[str, ...] = ("/opt/homebrew/bin", "/usr/local/bin")
MAC_LIBRARY_DIRS: tuple[str, ...] = ("/opt/homebrew/lib", "/usr/local/lib")


def executable_name(name: str, platform: str | None = None) -> str:
    """The file name of a helper program."""
    return f"{name}.exe" if (platform or sys.platform) == "win32" else name


def projectm_library_names(platform: str | None = None) -> tuple[str, ...]:
    if (platform or sys.platform) == "darwin":
        return ("libprojectM-4.dylib",)
    return ("projectM-4.dll", "libprojectM-4.dll")


def helper_roots(app_root: Path, platform: str | None = None) -> list[Path]:
    """Folders whose bin/ may hold helpers. A Mac user cannot add files inside the app, so data_root counts."""
    roots = [Path(app_root)]
    user = data_root(app_root, platform=platform)
    if user != roots[0]:
        roots.append(user)
    return roots


def helper_folder_label(platform: str | None = None) -> str:
    """How messages name the folder to drop helpers into."""
    if (platform or sys.platform) == "darwin":
        return "~/Library/Application Support/Harmonia/bin/"
    return ".\\bin\\"


# Windows fonts Harmonia names, and what a Mac uses in their place.
MAC_FONT_SUBSTITUTES: dict[str, str] = {"Segoe UI": "Helvetica Neue", "Consolas": "Menlo"}


def global_hotkeys_available(platform: str | None = None) -> bool:
    """System-wide rescue hotkeys are a Win32 feature."""
    return (platform or sys.platform) == "win32"
