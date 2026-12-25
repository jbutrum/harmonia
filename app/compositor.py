"""Resolume-inspired 4-Layer x 8-Column VJ Compositor, Effects Chain & Masks."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QTransform

from app.bpm import BpmSnapshot
from app.palettes import sample_palette
from visualizers.analyzer import AudioFrame
from visualizers.presets import get_preset

NUM_LAYERS = 4
NUM_COLUMNS = 8

BLEND_MODES: tuple[str, ...] = (
    "Normal",
    "Add",
    "Screen",
    "Multiply",
    "Overlay",
    "Difference",
)

EFFECT_CATALOG: list[tuple[str, str]] = [
    ("brightness_contrast", "Brightness / Contrast"),
    ("saturation", "Saturation"),
    ("hue_shift", "Hue Shift"),
    ("invert", "Invert"),
    ("rgb_split", "RGB Split"),
    ("mirror", "Mirror"),
    ("pixelate", "Pixelate"),
    ("scanlines", "Scanlines"),
    ("beat_zoom", "Beat Zoom Pulse"),
    ("strobe", "Strobe / Flash"),
]

BIND_SOURCES: tuple[str, ...] = (
    "none",
    "sub",
    "bass",
    "mid",
    "high",
    "beat_phase",
    "bar_phase",
)

MASK_SHAPES: tuple[str, ...] = ("none", "rect", "circle", "image")

_QT_BLEND_MAP: dict[str, QPainter.CompositionMode] = {
    "Normal": QPainter.CompositionMode.CompositionMode_SourceOver,
    "Add": QPainter.CompositionMode.CompositionMode_Plus,
    "Screen": QPainter.CompositionMode.CompositionMode_Screen,
    "Multiply": QPainter.CompositionMode.CompositionMode_Multiply,
    "Overlay": QPainter.CompositionMode.CompositionMode_Overlay,
    "Difference": QPainter.CompositionMode.CompositionMode_Difference,
}


@dataclass
class EffectNode:
    effect_id: str
    enabled: bool = True
    amount: float = 0.5
    bind_source: str = "none"
    bind_amount: float = 0.5

    def label(self) -> str:
        for eid, title in EFFECT_CATALOG:
            if eid == self.effect_id:
                return title
        return self.effect_id


@dataclass
class MaskConfig:
    shape: str = "none"  # none | rect | circle | image
    feather: float = 0.2
    size: float = 0.85
    invert: bool = False
    image_path: str = ""


@dataclass
class ClipSlot:
    kind: str = "empty"  # empty | visualizer | image | color | mpv | lyrics
    label: str = ""
    target: str = ""
    effects: list[EffectNode] = field(default_factory=list)

    def is_empty(self) -> bool:
        return self.kind == "empty" or (self.kind in ("visualizer", "image") and not self.target)


@dataclass
class LayerState:
    index: int
    name: str
    opacity: float = 1.0
    muted: bool = False
    solo: bool = False
    blend_mode: str = "Normal"
    bus: str = "Off"  # Off | A | B
    active_col: int | None = None
    active_clip: ClipSlot | None = None
    effects: list[EffectNode] = field(default_factory=list)
    mask: MaskConfig = field(default_factory=MaskConfig)


class CompositorState:
    """Holds the 4x8 clip deck, 4 layers, A/B crossfader, and master FX/mask."""

    def __init__(self) -> None:
        self.enabled: bool = False
        self.crossfader: float = 0.5
        self.layers: list[LayerState] = [
            LayerState(index=i, name=f"Layer {i + 1}") for i in range(NUM_LAYERS)
        ]
        self.deck: list[list[ClipSlot]] = [
            [ClipSlot() for _ in range(NUM_COLUMNS)] for _ in range(NUM_LAYERS)
        ]
        self.master_effects: list[EffectNode] = []
        self.master_mask: MaskConfig = MaskConfig()
        self._seed_starter_deck()

    def _seed_starter_deck(self) -> None:
        """Pre-populate Column 1-4 with useful starter visualizer clips (untriggered until clicked)."""
        starters = [
            (0, 0, "visualizer", "Crisp Log Bars", "Crisp Log Bars"),
            (0, 1, "visualizer", "Aether Bloom", "Aether Bloom"),
            (0, 2, "visualizer", "Synthwave", "Synthwave"),
            (0, 3, "visualizer", "Stadium dB", "Stadium dB Tachometer"),
            (1, 0, "visualizer", "Minimal Halo", "Minimal Halo"),
            (1, 1, "visualizer", "Kaleidoscope", "Kaleidoscope"),
            (1, 2, "visualizer", "Solar Flare", "Solar Flare"),
            (1, 3, "visualizer", "Neon Scope", "Neon Oscilloscope"),
        ]
        for r, c, kind, label, target in starters:
            self.deck[r][c] = ClipSlot(kind=kind, label=label, target=target)

    def has_active_clips(self) -> bool:
        return any(
            (not lyr.muted) and lyr.active_clip is not None and not lyr.active_clip.is_empty()
            for lyr in self.layers
        )

    def trigger_slot(self, layer_idx: int, col_idx: int) -> ClipSlot | None:
        if not (0 <= layer_idx < NUM_LAYERS and 0 <= col_idx < NUM_COLUMNS):
            return None
        slot = self.deck[layer_idx][col_idx]
        lyr = self.layers[layer_idx]
        if slot.is_empty():
            lyr.active_col = None
            lyr.active_clip = None
            return None
        lyr.active_col = col_idx
        lyr.active_clip = slot
        self.enabled = True
        return slot

    def trigger_column(self, col_idx: int) -> int:
        if not (0 <= col_idx < NUM_COLUMNS):
            return 0
        triggered = 0
        for r in range(NUM_LAYERS):
            slot = self.deck[r][col_idx]
            if not slot.is_empty():
                self.layers[r].active_col = col_idx
                self.layers[r].active_clip = slot
                triggered += 1
        if triggered > 0:
            self.enabled = True
        return triggered

    def clear_layer(self, layer_idx: int) -> None:
        if 0 <= layer_idx < NUM_LAYERS:
            self.layers[layer_idx].active_col = None
            self.layers[layer_idx].active_clip = None


def _bind_value(source: str, frame: AudioFrame | None, bpm: BpmSnapshot) -> float:
    if source == "none":
        return 0.0
    if source == "beat_phase":
        return float(bpm.beat_phase)
    if source == "bar_phase":
        return float(bpm.bar_phase)
    if frame is not None and source in frame.bands:
        return float(frame.bands.get(source, 0.0))
    return 0.0


def _effective_amount(node: EffectNode, frame: AudioFrame | None, bpm: BpmSnapshot) -> float:
    mod = _bind_value(node.bind_source, frame, bpm) * float(node.bind_amount)
    return max(0.0, min(1.0, float(node.amount) + mod))


def _qimage_to_rgba(img: QImage) -> np.ndarray:
    conv = img.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = conv.bits()
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape((conv.height(), conv.width(), 4)).copy()
    return arr


def _rgba_to_qimage(arr: np.ndarray) -> QImage:
    h, w, _ = arr.shape
    c_arr = np.ascontiguousarray(arr, dtype=np.uint8)
    qimg = QImage(c_arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888)
    return qimg.copy()


def apply_effects(
    img: QImage,
    effects: list[EffectNode],
    frame: AudioFrame | None,
    bpm: BpmSnapshot,
) -> QImage:
    active = [e for e in effects if e.enabled]
    if not active or img.isNull():
        return img

    out = img
    for node in active:
        amt = _effective_amount(node, frame, bpm)
        eid = node.effect_id

        if eid == "beat_zoom":
            zoom = 1.0 + 0.22 * amt
            if zoom > 1.005:
                canvas = QImage(out.size(), QImage.Format.Format_ARGB32_Premultiplied)
                canvas.fill(Qt.GlobalColor.transparent)
                p = QPainter(canvas)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                cx, cy = out.width() * 0.5, out.height() * 0.5
                p.translate(cx, cy)
                p.scale(zoom, zoom)
                p.translate(-cx, -cy)
                p.drawImage(0, 0, out)
                p.end()
                out = canvas
            continue

        arr = _qimage_to_rgba(out)
        rgb = arr[:, :, :3].astype(np.float32)

        if eid == "brightness_contrast":
            contrast = 0.6 + amt * 1.2
            brightness = (amt - 0.5) * 80.0
            rgb = (rgb - 127.5) * contrast + 127.5 + brightness
        elif eid == "saturation":
            luma = rgb[:, :, 0:1] * 0.299 + rgb[:, :, 1:2] * 0.587 + rgb[:, :, 2:3] * 0.114
            sat = amt * 2.2
            rgb = luma + (rgb - luma) * sat
        elif eid == "hue_shift":
            # Fast channel rotation / phase blend
            shift = (amt * 3.0) % 3.0
            if shift < 1.0:
                t = shift
                r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
                rgb = np.stack([r * (1 - t) + g * t, g * (1 - t) + b * t, b * (1 - t) + r * t], axis=2)
            elif shift < 2.0:
                t = shift - 1.0
                r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
                rgb = np.stack([g * (1 - t) + b * t, b * (1 - t) + r * t, r * (1 - t) + g * t], axis=2)
            else:
                t = shift - 2.0
                r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
                rgb = np.stack([b * (1 - t) + r * t, r * (1 - t) + g * t, g * (1 - t) + b * t], axis=2)
        elif eid == "invert":
            inv = 255.0 - rgb
            rgb = rgb * (1.0 - amt) + inv * amt
        elif eid == "rgb_split":
            px = max(1, int(round(amt * 24.0)))
            r_shift = np.roll(rgb[:, :, 0], px, axis=1)
            b_shift = np.roll(rgb[:, :, 2], -px, axis=1)
            rgb[:, :, 0] = r_shift
            rgb[:, :, 2] = b_shift
        elif eid == "mirror":
            w = arr.shape[1]
            half_w = w // 2
            if half_w > 0:
                rgb[:, half_w : half_w * 2, :] = rgb[:, half_w - 1 :: -1, :]
                arr[:, half_w : half_w * 2, 3] = arr[:, half_w - 1 :: -1, 3]
            if amt > 0.5:
                h = arr.shape[0]
                half_h = h // 2
                if half_h > 0:
                    rgb[half_h : half_h * 2, :, :] = rgb[half_h - 1 :: -1, :, :]
                    arr[half_h : half_h * 2, :, 3] = arr[half_h - 1 :: -1, :, 3]
        elif eid == "pixelate":
            block = max(2, int(round(2 + amt * 26)))
            h, w = arr.shape[:2]
            small_h, small_w = max(1, h // block), max(1, w // block)
            ys = np.linspace(0, h - 1, small_h, dtype=int)
            xs = np.linspace(0, w - 1, small_w, dtype=int)
            sub_rgb = rgb[np.ix_(ys, xs)]
            sub_a = arr[np.ix_(ys, xs, [3])]
            ry = np.repeat(sub_rgb, max(1, h // small_h + 1), axis=0)[:h]
            rgb = np.repeat(ry, max(1, w // small_w + 1), axis=1)[:, :w, :]
            ay = np.repeat(sub_a, max(1, h // small_h + 1), axis=0)[:h]
            arr[:, :, 3] = np.repeat(ay, max(1, w // small_w + 1), axis=1)[:, :w, 0]
        elif eid == "scanlines":
            dark = 1.0 - 0.72 * amt
            rgb[::2, :, :] *= dark
        elif eid == "strobe":
            gain = 1.0 + 0.65 * amt
            rgb *= gain

        arr[:, :, :3] = np.clip(rgb, 0.0, 255.0).astype(np.uint8)
        out = _rgba_to_qimage(arr)
    return out


def apply_mask(img: QImage, mask: MaskConfig, image_cache: dict[str, QImage] | None = None) -> QImage:
    if mask.shape == "none" or img.isNull():
        return img
    arr = _qimage_to_rgba(img)
    h, w = arr.shape[:2]
    size = max(0.1, min(1.0, float(mask.size)))
    feather = max(0.01, min(1.0, float(mask.feather))) * 0.5

    if mask.shape == "circle":
        yy, xx = np.ogrid[:h, :w]
        nx = (xx - w * 0.5) / max(1.0, w * 0.5 * size)
        ny = (yy - h * 0.5) / max(1.0, h * 0.5 * size)
        dist = np.sqrt(nx * nx + ny * ny)
        alpha_m = np.clip((1.0 - dist) / feather + 0.5, 0.0, 1.0)
    elif mask.shape == "rect":
        yy, xx = np.ogrid[:h, :w]
        nx = np.abs(xx - w * 0.5) / max(1.0, w * 0.5 * size)
        ny = np.abs(yy - h * 0.5) / max(1.0, h * 0.5 * size)
        dist = np.maximum(nx, ny)
        alpha_m = np.clip((1.0 - dist) / feather + 0.5, 0.0, 1.0)
    elif mask.shape == "image" and mask.image_path:
        mimg: QImage | None = None
        if image_cache is not None and mask.image_path in image_cache:
            mimg = image_cache[mask.image_path]
        else:
            p = Path(mask.image_path)
            if p.is_file():
                loaded = QImage(str(p))
                if not loaded.isNull():
                    mimg = loaded
                    if image_cache is not None:
                        image_cache[mask.image_path] = loaded
        if mimg is None or mimg.isNull():
            return img
        scaled = mimg.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        m_arr = _qimage_to_rgba(scaled)
        alpha_m = (m_arr[:, :, 0].astype(np.float32) * 0.299 + m_arr[:, :, 1].astype(np.float32) * 0.587 + m_arr[:, :, 2].astype(np.float32) * 0.114) / 255.0
    else:
        return img

    if mask.invert:
        alpha_m = 1.0 - alpha_m
    arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * alpha_m, 0.0, 255.0).astype(np.uint8)
    return _rgba_to_qimage(arr)


class CompositorEngine:
    """Renders and blends active layers, effects, crossfader, and master FX/masks."""

    def __init__(self, state: CompositorState | None = None) -> None:
        self.state = state or CompositorState()
        self._image_cache: dict[str, QImage] = {}

    def _crossfade_gain(self, bus: str) -> float:
        xf = max(0.0, min(1.0, float(self.state.crossfader)))
        if bus == "A":
            return 1.0 if xf <= 0.5 else max(0.0, 1.0 - (xf - 0.5) * 2.0)
        if bus == "B":
            return 1.0 if xf >= 0.5 else max(0.0, xf * 2.0)
        return 1.0

    def _render_clip(
        self,
        slot: ClipSlot,
        width: int,
        height: int,
        frame: AudioFrame | None,
        palette_fn: Callable[[float, float], QColor],
        app_state: Any,
    ) -> QImage | None:
        if slot.is_empty():
            return None
        canvas = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.GlobalColor.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if slot.kind == "visualizer":
            preset = get_preset(slot.target)
            use_frame = frame if frame is not None else AudioFrame(
                spectrum=np.zeros(64, dtype=np.float32),
                peaks=np.zeros(64, dtype=np.float32),
                waveform=np.zeros(256, dtype=np.float32),
                raw_waveform=np.zeros(256, dtype=np.float32),
                smooth_waveform=np.zeros(256, dtype=np.float32),
            )
            preset.render(p, use_frame, float(width), float(height), palette_fn, app_state)
        elif slot.kind == "image":
            img = self._image_cache.get(slot.target)
            if img is None and Path(slot.target).is_file():
                loaded = QImage(slot.target)
                if not loaded.isNull():
                    self._image_cache[slot.target] = loaded
                    img = loaded
            if img is not None and not img.isNull():
                scaled = img.scaled(
                    width,
                    height,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                sx = max(0, (scaled.width() - width) // 2)
                sy = max(0, (scaled.height() - height) // 2)
                p.drawImage(0, 0, scaled, sx, sy, width, height)
        elif slot.kind == "color":
            p.fillRect(QRectF(0, 0, width, height), QColor(slot.target or "#00e5ff"))
        p.end()
        return canvas

    def composite(
        self,
        width: int,
        height: int,
        frame: AudioFrame | None,
        bpm: BpmSnapshot,
        app_state: Any,
    ) -> QImage | None:
        if not self.state.enabled or not self.state.has_active_clips():
            return None
        w = max(16, int(width))
        h = max(16, int(height))

        pal_name = str(getattr(app_state, "palette", "Neon Cyan -> Magenta"))
        dimmer = float(getattr(app_state, "dimmer", 1.0))
        eq_op = float(getattr(app_state, "eq_opacity", 1.0))

        def _pal(pos: float, alpha: float = 1.0) -> QColor:
            return sample_palette(pal_name, pos, dimmer=dimmer, alpha=alpha * eq_op)

        any_solo = any(lyr.solo for lyr in self.state.layers)
        master = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        master.fill(Qt.GlobalColor.transparent)
        mp = QPainter(master)
        mp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        for lyr in self.state.layers:
            if lyr.muted or (any_solo and not lyr.solo):
                continue
            if lyr.active_clip is None or lyr.active_clip.is_empty():
                continue
            gain = max(0.0, min(1.0, float(lyr.opacity))) * self._crossfade_gain(lyr.bus)
            if gain <= 0.005:
                continue

            layer_img = self._render_clip(lyr.active_clip, w, h, frame, _pal, app_state)
            if layer_img is None:
                continue
            if lyr.active_clip.effects:
                layer_img = apply_effects(layer_img, lyr.active_clip.effects, frame, bpm)
            if lyr.effects:
                layer_img = apply_effects(layer_img, lyr.effects, frame, bpm)
            if lyr.mask.shape != "none":
                layer_img = apply_mask(layer_img, lyr.mask, self._image_cache)

            mp.setOpacity(gain)
            mp.setCompositionMode(
                _QT_BLEND_MAP.get(lyr.blend_mode, QPainter.CompositionMode.CompositionMode_SourceOver)
            )
            mp.drawImage(0, 0, layer_img)

        mp.end()

        if self.state.master_effects:
            master = apply_effects(master, self.state.master_effects, frame, bpm)
        if self.state.master_mask.shape != "none":
            master = apply_mask(master, self.state.master_mask, self._image_cache)
        return master
