"""Base protocol and auto-registration registry for Harmonia visualizer presets."""

from __future__ import annotations

from typing import Any, Callable, Protocol

from PySide6.QtGui import QColor, QPainter

from visualizers.analyzer import AudioFrame

PaletteFn = Callable[[float, float], QColor]


class VisualizerPresetProtocol(Protocol):
    name: str
    category: str

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None: ...


class VisualizerPreset:
    """Base class for all Harmonia modular visualizer presets."""

    name: str = "Unnamed Preset"
    category: str = "Spectrum / Spectrogram"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        raise NotImplementedError


PRESET_REGISTRY: dict[str, VisualizerPreset] = {}
PRESET_CATEGORIES: dict[str, list[str]] = {}


def register_preset(cls: type[VisualizerPreset]) -> type[VisualizerPreset]:
    """Instantiate and register a VisualizerPreset subclass."""
    inst = cls()
    PRESET_REGISTRY[inst.name] = inst
    PRESET_CATEGORIES.setdefault(inst.category, [])
    if inst.name not in PRESET_CATEGORIES[inst.category]:
        PRESET_CATEGORIES[inst.category].append(inst.name)
    return cls


def get_preset(name: str) -> VisualizerPreset | None:
    return PRESET_REGISTRY.get(str(name or ""))


def list_presets() -> list[VisualizerPreset]:
    return list(PRESET_REGISTRY.values())


def preset_names() -> list[str]:
    return list(PRESET_REGISTRY.keys())
