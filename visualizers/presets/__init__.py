"""Auto-registered visualizer preset gallery organized into 4 families."""

from __future__ import annotations

from visualizers.presets.base import (
    PRESET_CATEGORIES,
    PRESET_REGISTRY,
    VisualizerPreset,
    get_preset,
    list_presets,
    preset_names,
    register_preset,
)

# Explicit module imports keep PyInstaller --onedir discovery 100% deterministic.
from visualizers.presets import (  # noqa: F401
    ambient,
    cosmic,
    geometric,
    image_reactive,
    radial,
    retro,
    span_lab,
    spectrum,
    vibrant,
    vu_meters,
    waveform,
)

__all__ = [
    "PRESET_CATEGORIES",
    "PRESET_REGISTRY",
    "VisualizerPreset",
    "get_preset",
    "list_presets",
    "preset_names",
    "register_preset",
]
