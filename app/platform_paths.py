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
