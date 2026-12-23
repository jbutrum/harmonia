"""Modular UI components for Harmonia ControlWindow."""

from app.ui.theme import _build_scaled_qss, _format_time, _paint_poster_art, _ui_metrics
from app.ui.widgets import (
    LedPreviewWidget,
    LibraryFoldersDialog,
    LibraryTable,
    PlaylistTable,
    PosterArtCanvas,
    PresetCardWidget,
)
from app.ui.studio_panel import StudioPanelMixin
from app.ui.library_panel import LibraryPanelMixin

__all__ = [
    "_format_time",
    "_paint_poster_art",
    "_ui_metrics",
    "_build_scaled_qss",
    "PosterArtCanvas",
    "PresetCardWidget",
    "LedPreviewWidget",
    "LibraryFoldersDialog",
    "LibraryTable",
    "PlaylistTable",
    "StudioPanelMixin",
    "LibraryPanelMixin",
]
