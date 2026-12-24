"""Modular visualizer preset engine and shared AudioFrame analyzer for Harmonia."""

from visualizers.analyzer import AudioFrame, AudioFrameAnalyzer
from visualizers.presets import (
    PRESET_CATEGORIES,
    PRESET_REGISTRY,
    get_preset,
    list_presets,
    preset_names,
)

__all__ = [
    "AudioFrame",
    "AudioFrameAnalyzer",
    "PRESET_CATEGORIES",
    "PRESET_REGISTRY",
    "get_preset",
    "list_presets",
    "preset_names",
]
