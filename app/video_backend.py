"""Compatibility re-export for Harmonia's isolated mpv + yt-dlp backend."""

from backends.mpv_backend import (  # noqa: F401
    VIDEO_FILE_EXTS,
    MpvBackend as MpvVideoBackend,
    discover_mpv_binaries,
    is_web_url,
)
