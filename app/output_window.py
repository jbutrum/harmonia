"""Clean frameless transparent/dvLED output canvas with pixel-crisp bars and waves."""

from __future__ import annotations

from datetime import datetime
import math
import random
from pathlib import Path
import time
from typing import Callable

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QGuiApplication,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.assets import MythicAssetLoader, get_asset_loader
from app.bpm import BpmClock, BpmSnapshot
from app.compositor import CompositorEngine
from app.dsp import PrecisionSpectrumProcessor
from visualizers.presets.image_reactive import get_active_image_and_stops
from app.lyrics import LyricSnapshot
from app.palettes import sample_custom_gradient, sample_custom_stops, sample_hex_color, sample_palette
from app.state import AppState, list_bg_slideshow_images, resolve_bg_image_path
from visualizers.analyzer import AudioFrame, AudioFrameAnalyzer
from visualizers.presets import PRESET_CATEGORIES, get_preset


SIMULATOR_PRESETS: tuple[tuple[str, int, int], ...] = (
    ("LED 128 × 64 (2:1)", 128, 64),
    ("LED 256 × 96 (8:3)", 256, 96),
    ("Ribbon 512 × 64 (8:1)", 512, 64),
    ("Banner 1920 × 128 (15:1)", 1920, 128),
    ("HD 1280 × 720 (16:9)", 1280, 720),
    ("Full HD 1920 × 1080 (16:9)", 1920, 1080),
    ("Portrait Totem 1080 × 1920 (9:16)", 1080, 1920),
    ("QHD 2560 × 1440 (16:9)", 2560, 1440),
    ("4K UHD 3840 × 2160 (16:9)", 3840, 2160),
)


def recommended_max_bands(usable_w: int, bar_gap: int = 1) -> int:
    """Return the maximum number of discrete bars that stay visibly separable at width."""
    pitch = max(1, 1 + max(0, int(bar_gap)))
    return max(8, max(1, int(usable_w)) // pitch)


def _fit_bands_for_width(
    levels: np.ndarray,
    peaks: np.ndarray,
    usable_w: int,
    bar_gap: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Max-pool levels/peaks when band count exceeds what pixel width can visibly resolve."""
    n = int(levels.shape[0])
    safe_n = recommended_max_bands(usable_w, bar_gap)
    if n <= safe_n or safe_n <= 0:
        return levels, peaks
    edges = np.linspace(0, n, safe_n + 1, dtype=int)
    pooled_lv = np.empty(safe_n, dtype=np.float32)
    has_peaks = int(peaks.shape[0]) >= n
    pooled_pk = np.empty(safe_n, dtype=np.float32) if has_peaks else peaks
    for i in range(safe_n):
        a = int(edges[i])
        b = max(a + 1, int(edges[i + 1]))
        pooled_lv[i] = float(np.max(levels[a:b]))
        if has_peaks:
            pooled_pk[i] = float(np.max(peaks[a:b]))
    return pooled_lv, pooled_pk


def _fit_peak_extras(
    src_n: int,
    usable_w: int,
    bar_gap: int,
    peak_alpha: np.ndarray | None,
    peak_trails: np.ndarray | None,
) -> tuple[np.ndarray | None, np.ndarray | None]:
    """Max-pool peak_alpha and peak_trails in lockstep with _fit_bands_for_width."""
    safe_n = recommended_max_bands(usable_w, bar_gap)
    if src_n <= safe_n or safe_n <= 0:
        return peak_alpha, peak_trails
    edges = np.linspace(0, src_n, safe_n + 1, dtype=int)
    out_a = None
    if peak_alpha is not None and peak_alpha.shape[0] >= src_n:
        out_a = np.empty(safe_n, dtype=np.float32)
        for i in range(safe_n):
            a = int(edges[i])
            b = max(a + 1, int(edges[i + 1]))
            out_a[i] = float(np.max(peak_alpha[a:b]))
    out_t = None
    if peak_trails is not None and peak_trails.ndim == 2 and peak_trails.shape[1] >= src_n:
        out_t = np.empty((peak_trails.shape[0], safe_n), dtype=np.float32)
        for i in range(safe_n):
            a = int(edges[i])
            b = max(a + 1, int(edges[i + 1]))
            out_t[:, i] = np.max(peak_trails[:, a:b], axis=1)
    return out_a, out_t


_SEVEN_SEG_MAP: dict[str, str] = {
    "0": "abcdef",
    "1": "bc",
    "2": "abdeg",
    "3": "abcdg",
    "4": "bcfg",
    "5": "acdfg",
    "6": "acdefg",
    "7": "abc",
    "8": "abcdefg",
    "9": "abcdfg",
    "A": "abcefg",
    "P": "abefg",
    "-": "g",
    " ": "",
}


def _build_h_seg(x: float, y: float, length: float, thick: float, slant: float) -> QPolygonF:
    """Beveled horizontal 7-segment polygon."""
    half = thick * 0.5
    bevel = min(half, length * 0.22)
    return QPolygonF(
        [
            QPointF(x + bevel + slant, y),
            QPointF(x + length - bevel + slant, y),
            QPointF(x + length + slant * 0.5, y + half),
            QPointF(x + length - bevel, y + thick),
            QPointF(x + bevel, y + thick),
            QPointF(x + slant * 0.5, y + half),
        ]
    )


def _build_v_seg(x: float, y: float, length: float, thick: float, slant_top: float, slant_bot: float) -> QPolygonF:
    """Beveled vertical 7-segment polygon."""
    half = thick * 0.5
    bevel = min(half, length * 0.22)
    mid_slant = (slant_top + slant_bot) * 0.5
    return QPolygonF(
        [
            QPointF(x + half + slant_top, y),
            QPointF(x + thick + slant_top * 0.85 + mid_slant * 0.15, y + bevel),
            QPointF(x + thick + slant_bot * 0.85 + mid_slant * 0.15, y + length - bevel),
            QPointF(x + half + slant_bot, y + length),
            QPointF(x + slant_bot * 0.85 + mid_slant * 0.15, y + length - bevel),
            QPointF(x + slant_top * 0.85 + mid_slant * 0.15, y + bevel),
        ]
    )


def _draw_seven_seg_string(
    painter: QPainter,
    text: str,
    center_x: float,
    center_y: float,
    digit_h: float,
    lit_color: QColor,
    ghost_color: QColor | None = None,
    glow_color: QColor | None = None,
) -> None:
    """Draw a beveled vector 7-segment string centered at (center_x, center_y)."""
    if not text:
        return
    dh = max(10.0, float(digit_h))
    dw = dh * 0.54
    thick = max(1.3, dh * 0.13)
    gap = max(0.8, dh * 0.04)
    spacing = max(1.5, dh * 0.14)
    colon_w = max(3.0, dh * 0.22)
    skew = dh * 0.07

    advances = [colon_w if ch == ":" else dw for ch in text]
    total_w = sum(advances) + spacing * max(0, len(text) - 1)
    x_cursor = center_x - total_w * 0.5
    top_y = center_y - dh * 0.5
    v_len = max(2.0, (dh - thick) * 0.5 - gap * 0.5)
    h_len = max(2.0, dw - thick - gap)

    painter.setPen(Qt.PenStyle.NoPen)
    for ch, adv in zip(text, advances):
        if ch == ":":
            dot_r = max(1.0, thick * 0.58)
            for frac, sk_f in ((0.32, 0.65), (0.68, 0.30)):
                pt = QPointF(x_cursor + colon_w * 0.5 + skew * sk_f, top_y + dh * frac)
                if glow_color is not None and glow_color.alpha() > 0:
                    painter.setBrush(glow_color)
                    painter.drawEllipse(pt, dot_r * 1.6, dot_r * 1.6)
                painter.setBrush(lit_color)
                painter.drawEllipse(pt, dot_r, dot_r)
            x_cursor += adv + spacing
            continue

        lit = _SEVEN_SEG_MAP.get(ch.upper(), "")
        segs = {
            "a": _build_h_seg(x_cursor + thick * 0.5 + gap * 0.5, top_y, h_len, thick, skew * 0.90),
            "g": _build_h_seg(x_cursor + thick * 0.5 + gap * 0.5, top_y + (dh - thick) * 0.5, h_len, thick, skew * 0.45),
            "d": _build_h_seg(x_cursor + thick * 0.5 + gap * 0.5, top_y + dh - thick, h_len, thick, 0.0),
            "f": _build_v_seg(x_cursor, top_y + thick * 0.5 + gap * 0.25, v_len, thick, skew * 0.92, skew * 0.48),
            "b": _build_v_seg(x_cursor + dw - thick, top_y + thick * 0.5 + gap * 0.25, v_len, thick, skew * 0.92, skew * 0.48),
            "e": _build_v_seg(x_cursor, top_y + dh * 0.5 + gap * 0.25, v_len, thick, skew * 0.48, 0.02),
            "c": _build_v_seg(x_cursor + dw - thick, top_y + dh * 0.5 + gap * 0.25, v_len, thick, skew * 0.48, 0.02),
        }
        if ghost_color is not None and ghost_color.alpha() > 0:
            painter.setBrush(ghost_color)
            for name, poly in segs.items():
                if name not in lit:
                    painter.drawPolygon(poly)
        if lit:
            if glow_color is not None and glow_color.alpha() > 0:
                painter.setPen(QPen(glow_color, max(1.0, thick * 0.6), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.setBrush(glow_color)
                for name in lit:
                    painter.drawPolygon(segs[name])
                painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(lit_color)
            for name in lit:
                painter.drawPolygon(segs[name])
        x_cursor += adv + spacing


def _apply_symmetry(values: np.ndarray) -> np.ndarray:
    """Fold spectrum so bass sits at the horizontal center and highs fan outward."""
    n = values.shape[0]
    if n <= 2:
        return values
    half = n // 2
    src_x = np.linspace(0.0, float(n - 1), half, dtype=np.float32)
    idx = np.arange(n, dtype=np.float32)
    half_vals = np.interp(src_x, idx, values).astype(np.float32)
    if n % 2 == 0:
        return np.concatenate((half_vals[::-1], half_vals))
    return np.concatenate((half_vals[::-1], half_vals[:1], half_vals))


def _apply_text_case(text: str, mode: str) -> str:
    if mode == "upper":
        return text.upper()
    if mode == "lower":
        return text.lower()
    if mode == "title":
        return text.title()
    return text


def _wrap_lyric_line(text: str, fm: QFontMetricsF, max_w: float) -> list[str]:
    """Word-wrap a single lyric string to fit within max_w pixels."""
    if not text:
        return []
    if fm.horizontalAdvance(text) <= max_w:
        return [text]
    words = text.split()
    if not words:
        return [text]
    lines: list[str] = []
    cur = words[0]
    for w_tok in words[1:]:
        cand = f"{cur} {w_tok}"
        if fm.horizontalAdvance(cand) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w_tok
    lines.append(cur)
    return lines


class OutputWindow(QWidget):
    """Frameless, always-on-top, hidden-cursor canvas supporting custom dvLED sizes."""

    def __init__(
        self,
        state: AppState,
        app_root: Path | None = None,
        default_bg_path: Path | None = None,
        mythic_pack: dict | None = None,
        asset_loader: MythicAssetLoader | None = None,
    ) -> None:
        super().__init__(None)
        self.state = state
        self._app_root = app_root
        self._default_bg_path = default_bg_path
        setattr(state, "_runtime_app_root", app_root)
        setattr(state, "_runtime_default_bg", default_bg_path)
        self._asset_loader = asset_loader if asset_loader is not None else get_asset_loader(app_root)
        self._mythic_pack = (
            mythic_pack
            if isinstance(mythic_pack, dict)
            else self._asset_loader.as_legacy_pack_dict()
        )
        self._watermark_img_cache: tuple[str, QImage] | None = None
        self._bg_cache_key: tuple[str, int, int, int, str] | None = None
        self._bg_cache_img: QImage | None = None
        self._bg_slide_paths: list[Path] = []
        self._bg_slide_index: int = 0
        self._bg_slide_last_t: float = time.monotonic()
        self._bg_slide_dir_key: tuple[str, bool] | None = None
        self._bg_slide_prev_img: QImage | None = None
        self._bg_slide_trans_t0: float = 0.0
        self._bg_slide_trans_active: bool = False
        self._levels = np.zeros(max(5, state.bands), dtype=np.float32)
        self._levels_slow = np.zeros(max(5, state.bands), dtype=np.float32)
        self._peaks = np.zeros(max(5, state.bands), dtype=np.float32)
        self._peak_alpha = np.ones(max(5, state.bands), dtype=np.float32)
        self._peak_trails = np.zeros((3, max(5, state.bands)), dtype=np.float32)
        self._audio_active = False
        self._bass = 0.0
        self._band_energies: tuple[float, float, float] = (0.0, 0.0, 0.0)
        self._beat_pulse = 0.0
        self._overload_energy = 0.0
        self._waveform = np.zeros(256, dtype=np.float32)
        self._raw_waveform = np.zeros(256, dtype=np.float32)
        self._smooth_waveform = np.zeros(256, dtype=np.float32)
        self._phase = 0.0
        self._last_phase_t = time.monotonic()
        self._frame_analyzer = AudioFrameAnalyzer()
        self._audio_frame: AudioFrame | None = None
        self._span_processor = PrecisionSpectrumProcessor()
        self._ring_buffer = None
        self.bpm_clock = BpmClock()
        self._bpm_snapshot: BpmSnapshot = self.bpm_clock.snapshot()
        self.compositor = CompositorEngine()
        self.setMouseTracking(True)

        # Preallocated spark particle pool for Stage IV Amphisbaena (x, y, vx, vy, life)
        self._sparks = np.zeros((64, 5), dtype=np.float32)
        self._spark_cursor = 0
        self._spark_rng = np.random.default_rng(42)

        # Smooth foreground crossfade snapshot state
        self._last_mode: str = state.mode
        self._xfade_img: QImage | None = None
        self._xfade_t0: float = 0.0
        self._xfade_dur: float = 0.0
        self._in_xfade_capture: bool = False

        # High-precision desktop clock transition state
        self._clock_blend = 0.0
        self._last_sound_t = self._last_phase_t

        # Two-mode blackout visibility state (1.0 = fully visible, 0.0 = blacked out)
        self._blackout_vis = 0.0 if state.blackout else 1.0
        self._blackout_last_state = bool(state.blackout)

        # Offline lyric layer state
        self._lyric_snapshot: LyricSnapshot | None = None
        self._show_lyrics: bool = False
        self._lyric_last_key: tuple[int, str] = (-2, "")
        self._lyric_trans_t0: float = 0.0
        self._lyric_now: float = self._last_phase_t
        self._lyric_reactive_level = 0.0
        self._lyric_transient = 0.0
        self._lyric_previous_attack = 0.0
        self._lyric_rms = 0.0
        self._lyric_reactive_style = "off"

        self.setWindowTitle("Harmonia Output")
        self.setMinimumSize(16, 16)
        self._control_window = None
        self._same_screen_as_control = False
        self._safe_preview_mode = False
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        # Requires FramelessWindowHint on Windows; do NOT set WA_OpaquePaintEvent
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self._configure_window_flags()
        self.apply_geometry(
            state.output_x, state.output_y, state.output_w, state.output_h
        )

    def set_control_window(self, control_window: QWidget) -> None:
        self._control_window = control_window
        self._configure_window_flags()

    @staticmethod
    def safe_fallback_geometry(screen) -> tuple[int, int, int, int]:
        if screen is None:
            return (80, 80, 640, 360)
        rect = screen.availableGeometry()
        return (
            rect.x() + 80,
            rect.y() + 80,
            min(640, max(128, rect.width() - 120)),
            min(360, max(64, rect.height() - 120)),
        )

    def shares_control_screen(self) -> bool:
        control_screen = None
        if self._control_window is not None:
            try:
                control_screen = self._control_window.screen()
            except Exception:
                control_screen = None
        if control_screen is None:
            control_screen = QGuiApplication.primaryScreen()
        cx, cy = self.x() + self.width() // 2, self.y() + self.height() // 2
        target_screen = None
        for screen in QGuiApplication.screens():
            if screen.geometry().contains(cx, cy):
                target_screen = screen
                break
        if target_screen is None:
            target_screen = QGuiApplication.primaryScreen()
        if control_screen is None or target_screen is None:
            return False
        if control_screen is target_screen:
            return True
        control_rect = control_screen.geometry()
        output_rect = QRect(self.x(), self.y(), self.width(), self.height())
        return control_rect.intersects(output_rect)

    def set_safe_preview_mode(self, enabled: bool) -> None:
        self._safe_preview_mode = bool(enabled)
        self._configure_window_flags()

    def _is_large_opaque_on_control_screen(self) -> bool:
        """True only when an opaque OutputWindow covers >= 80% of ControlWindow's screen."""
        if not self._same_screen_as_control:
            return False
        if self.state.bg_mode == "Transparent" or self.state.click_through:
            return False
        screen = None
        if self._control_window is not None:
            try:
                screen = self._control_window.screen()
            except Exception:
                screen = None
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            return False
        sg = screen.geometry()
        if sg.width() <= 0 or sg.height() <= 0:
            return False
        return (self.width() * self.height()) >= 0.80 * (sg.width() * sg.height())

    def _configure_window_flags(self) -> None:
        if getattr(self, "_updating_window_flags", False):
            return
        self._updating_window_flags = True
        was_visible = self.isVisible()
        self._same_screen_as_control = bool(self._control_window is not None and self.shares_control_screen())
        block_fullscreen = (
            self._is_large_opaque_on_control_screen()
            and not bool(getattr(self.state, "allow_fullscreen_overlay_on_control_screen", False))
            and not self._safe_preview_mode
        )
        flags = Qt.WindowType.FramelessWindowHint
        if not self._same_screen_as_control:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        if self.state.click_through or self._same_screen_as_control:
            flags |= Qt.WindowType.WindowTransparentForInput

        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        if block_fullscreen:
            self.hide()
            try:
                self.lower()
                if self._control_window is not None:
                    self._control_window.raise_()
            except Exception:
                pass
        elif was_visible or self._control_window is not None:
            self.show()
            if not self._same_screen_as_control:
                self.raise_()
        self._updating_window_flags = False

    def showEvent(self, event) -> None:  # type: ignore[override]
        if not getattr(self, "_updating_window_flags", False):
            self._configure_window_flags()
        super().showEvent(event)

    def moveEvent(self, event) -> None:  # type: ignore[override]
        super().moveEvent(event)
        if not getattr(self, "_updating_window_flags", False):
            self._configure_window_flags()

    def apply_geometry(self, x: int, y: int, w: int, h: int) -> None:
        w = max(16, int(w))
        h = max(16, int(h))
        self.setGeometry(int(x), int(y), w, h)
        self._configure_window_flags()
        self.update()

    def set_blackout(self, enabled: bool, instant: bool = False) -> None:
        """Set blackout state using configured fade mode or an immediate hard cut."""
        en = bool(enabled)
        self.state.blackout = en
        self._blackout_last_state = en
        if instant or self.state.blackout_mode == "instant":
            self._blackout_vis = 0.0 if en else 1.0
        self.update()

    def set_click_through(self, enabled: bool) -> None:
        enabled_b = bool(enabled)
        self.state.click_through = enabled_b
        was_visible = self.isVisible()
        geo = self.geometry()
        self._configure_window_flags()
        self.setGeometry(geo)
        if was_visible and not self._is_large_opaque_on_control_screen():
            self.show()
            self.raise_()

    def invalidate_bg_cache(self) -> None:
        """Clear cached background image and slideshow list so edits or folder changes reload immediately."""
        self._bg_cache_key = None
        self._bg_cache_img = None
        self._bg_slide_dir_key = None

    def _sync_slideshow_list(self) -> None:
        key = (str(self.state.bg_image_path or "").strip(), bool(self.state.bg_slideshow_shuffle))
        if self._bg_slide_dir_key == key and self._bg_slide_paths:
            return
        paths = list_bg_slideshow_images(self.state.bg_image_path, self._app_root, self._default_bg_path)
        if self.state.bg_slideshow_shuffle and len(paths) > 1:
            paths = list(paths)
            random.shuffle(paths)
        self._bg_slide_paths = paths
        self._bg_slide_index = 0
        self._bg_slide_last_t = time.monotonic()
        self._bg_slide_dir_key = key

    def _trigger_slide_transition(self, now: float) -> None:
        if self.state.bg_slideshow_transition != "cut" and self._bg_cache_img is not None:
            self._bg_slide_prev_img = self._bg_cache_img
            self._bg_slide_trans_t0 = float(now)
            self._bg_slide_trans_active = True
        else:
            self._bg_slide_prev_img = None
            self._bg_slide_trans_active = False

    def tick_image_slideshow(self, now: float | None = None) -> None:
        """Advance slideshow index when Image-Reactive presets run over Transparent/non-Image backgrounds."""
        cur_t = time.monotonic() if now is None else float(now)
        self._sync_slideshow_list()
        if (
            len(self._bg_slide_paths) > 1
            and not self.state.bg_slideshow_paused
            and (cur_t - self._bg_slide_last_t) >= float(max(2, self.state.bg_slideshow_interval_sec))
        ):
            self._bg_slide_index = (self._bg_slide_index + 1) % len(self._bg_slide_paths)
            setattr(self.state, "_runtime_slide_index", self._bg_slide_index)
            self._bg_slide_last_t = cur_t

    def advance_slideshow(self, step: int = 1, now: float | None = None) -> None:
        """Advance to the next (or previous) slideshow image immediately."""
        self._sync_slideshow_list()
        if len(self._bg_slide_paths) > 1:
            cur_t = time.monotonic() if now is None else float(now)
            self._trigger_slide_transition(cur_t)
            self._bg_slide_index = (self._bg_slide_index + int(step)) % len(self._bg_slide_paths)
            setattr(self.state, "_runtime_slide_index", self._bg_slide_index)
            self._bg_slide_last_t = cur_t
            self.update()

    def _get_bg_image_scaled(self, w: int, h: int, now: float | None = None) -> QImage | None:
        self._sync_slideshow_list()
        if not self._bg_slide_paths:
            return None
        cur_t = time.monotonic() if now is None else float(now)
        if (
            len(self._bg_slide_paths) > 1
            and not self.state.bg_slideshow_paused
            and not self.state.blackout
            and not self.state.freeze
            and (cur_t - self._bg_slide_last_t) >= float(max(2, self.state.bg_slideshow_interval_sec))
        ):
            self._trigger_slide_transition(cur_t)
            self._bg_slide_index = (self._bg_slide_index + 1) % len(self._bg_slide_paths)
            setattr(self.state, "_runtime_slide_index", self._bg_slide_index)
            self._bg_slide_last_t = cur_t
        resolved = self._bg_slide_paths[self._bg_slide_index % len(self._bg_slide_paths)]
        try:
            mtime_ns = resolved.stat().st_mtime_ns
        except OSError:
            return None
        fit = self.state.bg_image_fit
        key = (str(resolved), int(mtime_ns), int(w), int(h), fit)
        if self._bg_cache_key == key and self._bg_cache_img is not None:
            return self._bg_cache_img

        src = QImage(str(resolved))
        if src.isNull():
            return None
        canvas = QImage(int(w), int(h), QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(QColor(0, 0, 0, 255))
        cp = QPainter(canvas)
        cp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if fit == "stretch":
            cp.drawImage(QRectF(0.0, 0.0, float(w), float(h)), src)
        elif fit == "contain":
            scaled = src.scaled(int(w), int(h), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            cp.drawImage((int(w) - scaled.width()) // 2, (int(h) - scaled.height()) // 2, scaled)
        else:
            # cover: fill full canvas preserving aspect ratio (center crop)
            scaled = src.scaled(int(w), int(h), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            sx = max(0, (scaled.width() - int(w)) // 2)
            sy = max(0, (scaled.height() - int(h)) // 2)
            cp.drawImage(0, 0, scaled, sx, sy, int(w), int(h))
        cp.end()
        self._bg_cache_key = key
        self._bg_cache_img = canvas
        return canvas

    def begin_crossfade(self, duration_sec: float | None = None, now: float | None = None) -> None:
        """Snapshot the current foreground (alpha-only) and smoothly fade into the new mode."""
        if self._in_xfade_capture or self.state.blackout:
            return
        dur = float(self.state.stage_crossfade_sec if duration_sec is None else duration_sec)
        if dur <= 0.01:
            self._xfade_img = None
            self._xfade_dur = 0.0
            return
        cw, ch = max(16, int(self.width())), max(16, int(self.height()))
        # Cap snapshot resolution to avoid heavy CPU copies on 4K walls
        if cw * ch > 1920 * 1080:
            scale = math.sqrt((1920.0 * 1080.0) / float(cw * ch))
            cw = max(16, int(round(cw * scale)))
            ch = max(16, int(round(ch * scale)))
        snap = QImage(cw, ch, QImage.Format.Format_ARGB32_Premultiplied)
        snap.fill(Qt.GlobalColor.transparent)
        orig_mode = self.state.mode
        orig_bg = self.state.bg_mode
        self._in_xfade_capture = True
        try:
            self.state.mode = self._last_mode
            self.state.bg_mode = "Transparent"
            sp = QPainter(snap)
            self.render_canvas(sp, cw, ch, logical_ref_h=max(1, self.height()))
            sp.end()
        finally:
            self.state.mode = orig_mode
            self.state.bg_mode = orig_bg
            self._in_xfade_capture = False
        self._xfade_img = snap
        self._xfade_t0 = time.monotonic() if now is None else float(now)
        self._xfade_dur = dur

    def update_frame(
        self,
        levels: np.ndarray,
        peaks: np.ndarray,
        bass_energy: float,
        waveform: np.ndarray,
        band_energies: tuple[float, float, float] | None = None,
        beat_pulse: float = 0.0,
        peak_alpha: np.ndarray | None = None,
        peak_trails: np.ndarray | None = None,
        audio_active: bool | None = None,
        now: float | None = None,
        raw_waveform: np.ndarray | None = None,
        smooth_waveform: np.ndarray | None = None,
        levels_slow: np.ndarray | None = None,
        overload_energy: float = 0.0,
    ) -> None:
        cur_t = time.monotonic() if now is None else float(now)
        dt = max(0.0, min(0.1, cur_t - self._last_phase_t))
        self._last_phase_t = cur_t
        self._bpm_snapshot = self.bpm_clock.tick(dt, beat_energy=float(beat_pulse), now=cur_t)

        bo_target = 0.0 if self.state.blackout else 1.0
        self._blackout_last_state = bool(self.state.blackout)
        if self.state.blackout_mode == "instant":
            self._blackout_vis = bo_target
        else:
            fade_s = max(0.05, float(self.state.blackout_fade_sec))
            step = dt / fade_s
            if self._blackout_vis < bo_target:
                self._blackout_vis = min(bo_target, self._blackout_vis + step)
            elif self._blackout_vis > bo_target:
                self._blackout_vis = max(bo_target, self._blackout_vis - step)

        if self.state.mode != self._last_mode:
            if not self._in_xfade_capture and self.state.stage_crossfade_sec > 0.01:
                self.begin_crossfade(self.state.stage_crossfade_sec, now=cur_t)
            self._last_mode = self.state.mode

        if self._xfade_img is not None and (cur_t - self._xfade_t0) >= self._xfade_dur:
            self._xfade_img = None
            self._xfade_dur = 0.0

        if not self.state.freeze:
            self._phase += dt * (2.4 + 2.2 * float(bass_energy) + 1.8 * float(beat_pulse))

        self._levels = levels
        self._levels_slow = levels_slow if levels_slow is not None else levels
        self._peaks = peaks
        if peak_alpha is not None:
            self._peak_alpha = peak_alpha
        elif self._peak_alpha.shape[0] != peaks.shape[0]:
            self._peak_alpha = np.ones_like(peaks, dtype=np.float32)
        if peak_trails is not None:
            self._peak_trails = peak_trails
        elif self._peak_trails.shape[1] != peaks.shape[0]:
            self._peak_trails = np.zeros((3, int(peaks.shape[0])), dtype=np.float32)

        is_active = (
            bool(audio_active)
            if audio_active is not None
            else bool(bass_energy > 0.02 or (levels.size > 0 and float(np.max(levels)) > 0.02))
        )
        self._audio_active = is_active
        if is_active:
            self._last_sound_t = cur_t

        beh = self.state.clock.behavior
        if beh == "off":
            self._clock_blend = 0.0
        elif beh in ("clock_only", "overlay"):
            self._clock_blend = 1.0
        elif beh == "auto_idle":
            if is_active:
                self._clock_blend = max(0.0, self._clock_blend - dt / 0.25)
            elif (cur_t - self._last_sound_t) >= float(self.state.clock.idle_delay_sec):
                self._clock_blend = min(1.0, self._clock_blend + dt / 0.80)
            else:
                self._clock_blend = max(0.0, self._clock_blend - dt / 0.25)

        self._bass = float(bass_energy)
        self._beat_pulse = max(0.0, min(1.0, float(beat_pulse)))
        self._overload_energy = max(0.0, min(1.0, float(overload_energy)))
        self._band_energies = (
            band_energies if band_energies is not None else (self._bass, self._bass * 0.6, self._bass * 0.3)
        )
        self._waveform = waveform
        self._raw_waveform = raw_waveform if raw_waveform is not None else waveform
        self._smooth_waveform = smooth_waveform if smooth_waveform is not None else waveform
        self._audio_frame = self._frame_analyzer.build_frame(
            levels,
            peaks,
            self._waveform,
            bass_energy=self._bass,
            band_energies=self._band_energies,
            beat_pulse=self._beat_pulse,
            overload_energy=self._overload_energy,
            raw_waveform=self._raw_waveform,
            smooth_waveform=self._smooth_waveform,
            phase=self._phase,
            dt=dt,
            audio_active=self._audio_active,
            freeze=bool(self.state.freeze),
            vu_cal_db=float(getattr(self.state, "vu_cal_db", 0.0) or 0.0),
        )

        reactive = self.state.lyrics.reactive
        bands = tuple(max(0.0, min(1.0, float(v))) for v in self._band_energies)
        default_driver = {
            "bass_breath": "bass",
            "vocal_halo": "mid",
            "tracking_breathe": "bass",
            "transient_split": "attack",
            "karaoke_sweep": "beat",
        }.get(reactive.style, "rms")
        driver = default_driver if reactive.driver == "auto" else reactive.driver
        self._lyric_rms = (
            min(1.0, float(np.sqrt(np.mean(np.square(self._raw_waveform)))))
            if self._raw_waveform.size else 0.0
        )
        target = {
            "bass": bands[0], "mid": bands[1], "treble": bands[2],
            "beat": self._beat_pulse, "attack": max(bands[1], bands[2], self._beat_pulse),
            "rms": self._lyric_rms,
        }.get(driver, 0.0)
        if not is_active:
            target = 0.0
        onset = max(0.0, target - self._lyric_previous_attack)
        self._lyric_previous_attack = target
        self._lyric_transient = max(onset, self._lyric_transient * math.exp(-dt / 0.035))
        if reactive.style != self._lyric_reactive_style:
            self._lyric_reactive_level = 0.0
            self._lyric_reactive_style = reactive.style
        if reactive.style == "transient_split":
            target = self._lyric_transient
        target = max(0.0, min(1.0, (target - reactive.deadzone) / max(0.001, 1.0 - reactive.deadzone)))
        target *= reactive.intensity_pct / 100.0
        release = math.exp(-dt / (0.035 if reactive.style == "transient_split" else max(0.001, reactive.decay)))
        self._lyric_reactive_level = max(target, self._lyric_reactive_level * release)

        # Update pooled radial spark particles for Stage IV Amphisbaena
        if not self.state.freeze:
            alive = self._sparks[:, 4] > 0.01
            if np.any(alive):
                self._sparks[alive, 0] += self._sparks[alive, 2] * dt
                self._sparks[alive, 1] += self._sparks[alive, 3] * dt
                self._sparks[alive, 4] = np.maximum(0.0, self._sparks[alive, 4] - dt * 1.45)
            if self.state.mode == "Amphisbaena" and self._overload_energy > 0.08:
                spawn_n = 1 + int(self._overload_energy * 3.0)
                for _ in range(spawn_n):
                    idx = self._spark_cursor % 64
                    self._spark_cursor += 1
                    ang = float(self._spark_rng.uniform(0.0, 2.0 * math.pi))
                    spd = float(self._spark_rng.uniform(0.45, 1.25)) * (0.6 + 0.8 * self._overload_energy)
                    self._sparks[idx, 0] = math.cos(ang) * 0.26
                    self._sparks[idx, 1] = math.sin(ang) * 0.26
                    self._sparks[idx, 2] = math.cos(ang) * spd
                    self._sparks[idx, 3] = math.sin(ang) * spd
                    self._sparks[idx, 4] = 1.0
        if self.state.mode in PRESET_CATEGORIES.get("Image-Reactive", []) and self.state.bg_mode != "Image":
            self.tick_image_slideshow(now=cur_t)
        if self.state.mode == "SPAN / Lab" and self._audio_frame is not None:
            pcm = self._raw_waveform
            sr = 48000
            if self._ring_buffer is not None:
                try:
                    pcm, sr, _ = self._ring_buffer.read_latest(int(self.state.span_fft_size))
                except Exception:
                    pass
            self._audio_frame.span_data = self._span_processor.process(
                pcm,
                sr,
                dt,
                fft_size=int(self.state.span_fft_size),
                window_kind=str(self.state.span_window),
                slope_db=float(self.state.span_slope_db),
                channel_mode=str(self.state.span_channel_mode),
                smoothing=float(self.state.span_smoothing),
                avg_window=str(self.state.span_avg_window),
            )
        self.update()

    def update_lyric_frame(
        self,
        snapshot: LyricSnapshot | None,
        show_lyrics: bool,
        now: float | None = None,
    ) -> None:
        cur_t = time.monotonic() if now is None else float(now)
        self._lyric_now = cur_t
        self._show_lyrics = bool(show_lyrics)
        self._lyric_snapshot = snapshot
        if snapshot is not None and snapshot.has_lyrics and show_lyrics:
            key = (snapshot.active_index, snapshot.active_text)
            if key != self._lyric_last_key:
                self._lyric_last_key = key
                self._lyric_trans_t0 = cur_t
        else:
            self._lyric_last_key = (-2, "")

    def set_ring_buffer(self, ring_buffer) -> None:
        self._ring_buffer = ring_buffer

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self.state.mode == "SPAN / Lab" and self.width() > 40 and self.height() > 40:
            w, h = float(self.width()), float(self.height())
            pad_l = max(36.0, w * 0.045)
            pad_r = max(14.0, w * 0.018)
            pad_t = max(26.0, h * 0.055)
            pad_b = max(24.0, h * 0.065)
            pw = max(1.0, w - pad_l - pad_r)
            ph = max(1.0, h - pad_t - pad_b)
            pos = event.position()
            nx = max(0.0, min(1.0, (pos.x() - pad_l) / pw))
            ny = max(0.0, min(1.0, (pos.y() - pad_t) / ph))
            setattr(self.state, "_span_hover_norm", (nx, ny))
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if getattr(self.state, "_span_hover_norm", None) is not None:
            setattr(self.state, "_span_hover_norm", None)
            self.update()
        super().leaveEvent(event)

    def reset_vu_session_peak(self) -> None:
        self._frame_analyzer.reset_session_peak()
        self._span_processor.reset_peak_hold()
        if self._audio_frame is not None:
            self._audio_frame.session_peak_db = -60.0
            self._audio_frame.vu_session_norm = 0.0
            self._audio_frame.span_data = None
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        self.render_canvas(painter, self.width(), self.height(), logical_ref_h=self.height())
        painter.end()

    def render_canvas(
        self,
        painter: QPainter,
        width: int,
        height: int,
        logical_ref_h: int | None = None,
        now_dt: datetime | None = None,
    ) -> None:
        """Render the exact frame at (width, height); shared by OutputWindow and previews."""
        w = max(1, int(width))
        h = max(1, int(height))
        ref_h = max(1, int(logical_ref_h if logical_ref_h is not None else h))
        rect = QRect(0, 0, w, h)

        # Wipe previous frame alpha completely to prevent bar or lyric ghosting/trails
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        painter.fillRect(rect, Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        s = self.state
        # Backwards-compat guard for direct headless tests mutating state.blackout without set_blackout/update_frame
        if bool(s.blackout) != self._blackout_last_state:
            self._blackout_last_state = bool(s.blackout)
            self._blackout_vis = 0.0 if s.blackout else 1.0
        v_raw = max(0.0, min(1.0, float(self._blackout_vis)))
        vis = v_raw * v_raw * (3.0 - 2.0 * v_raw)

        if s.blackout_hides_bg and vis <= 0.005:
            painter.fillRect(rect, QColor(0, 0, 0, 255))
        elif s.bg_mode == "Black":
            painter.fillRect(rect, QColor(0, 0, 0, 255))
        elif s.bg_mode == "Slate (#0E1116)":
            d_s = max(0.05, min(1.0, float(s.dimmer)))
            painter.fillRect(
                rect,
                QColor(int(round(14 * d_s)), int(round(17 * d_s)), int(round(22 * d_s)), 255),
            )
        elif s.bg_mode == "Image":
            cur_t = time.monotonic()
            bg_img = self._get_bg_image_scaled(w, h, now=cur_t)
            if bg_img is not None:
                if (
                    self._bg_slide_trans_active
                    and self._bg_slide_prev_img is not None
                    and s.bg_slideshow_transition != "cut"
                ):
                    dur = max(0.1, float(s.bg_slideshow_transition_sec))
                    prog = max(0.0, min(1.0, (cur_t - self._bg_slide_trans_t0) / dur))
                    ease = prog * prog * (3.0 - 2.0 * prog)
                    tmode = s.bg_slideshow_transition
                    if tmode == "slide_left":
                        dx_prev = -float(w) * ease
                        dx_new = float(w) * (1.0 - ease)
                        painter.drawImage(QRectF(dx_prev, 0.0, float(w), float(h)), self._bg_slide_prev_img)
                        painter.drawImage(QRectF(dx_new, 0.0, float(w), float(h)), bg_img)
                    elif tmode == "zoom":
                        painter.drawImage(0, 0, self._bg_slide_prev_img)
                        z = 1.08 - 0.08 * ease
                        zw = float(w) * z
                        zh = float(h) * z
                        painter.save()
                        painter.setOpacity(painter.opacity() * ease)
                        painter.drawImage(QRectF((float(w) - zw) * 0.5, (float(h) - zh) * 0.5, zw, zh), bg_img)
                        painter.restore()
                    else:
                        # crossfade
                        painter.drawImage(0, 0, self._bg_slide_prev_img)
                        painter.save()
                        painter.setOpacity(painter.opacity() * ease)
                        painter.drawImage(0, 0, bg_img)
                        painter.restore()
                    if prog >= 1.0:
                        self._bg_slide_trans_active = False
                        self._bg_slide_prev_img = None
                else:
                    painter.drawImage(0, 0, bg_img)
                eff_bg_dim = max(0.05, min(1.0, float(s.bg_image_dim) * float(s.dimmer)))
                if eff_bg_dim < 0.999:
                    painter.fillRect(rect, QColor(0, 0, 0, int(round(255.0 * (1.0 - eff_bg_dim)))))
            else:
                painter.fillRect(rect, QColor(0, 0, 0, 255))
        elif s.bg_mode == "Chroma Green":
            painter.fillRect(rect, QColor(0, 255, 0, 255))
        elif s.bg_mode == "Chroma Magenta":
            painter.fillRect(rect, QColor(255, 0, 255, 255))
        # "Transparent" leaves alpha at 0 so whatever sits behind shows through

        if vis > 0.005 and w > 4 and h > 4:
            if vis < 0.999:
                painter.save()
                painter.setOpacity(painter.opacity() * vis)
            beh = s.clock.behavior
            clock_blend = 0.0
            eq_vis_alpha = 1.0
            if beh == "clock_only":
                clock_blend = 1.0
                eq_vis_alpha = 0.0
            elif beh == "overlay":
                clock_blend = 1.0
                eq_vis_alpha = 0.78
            elif beh == "auto_idle":
                clock_blend = max(0.0, min(1.0, float(self._clock_blend)))
                eq_vis_alpha = max(0.0, 1.0 - clock_blend)

            ls = s.lyrics
            can_draw_lyrics = (
                beh != "clock_only"
                and eq_vis_alpha > 0.05
                and self._show_lyrics
                and self._lyric_snapshot is not None
                and self._lyric_snapshot.has_lyrics
                and (ref_h >= ls.auto_hide_below_px or ls.override_low_res)
            )
            draw_eq = (beh != "clock_only") and (eq_vis_alpha > 0.01) and (not (ls.lyrics_only and self._show_lyrics))

            if can_draw_lyrics and ls.layer_order == "behind":
                self._render_lyrics(painter, float(w), float(h), float(ref_h))

            if draw_eq:
                levels = self._levels
                peaks = self._peaks
                p_alpha = self._peak_alpha
                p_trails = self._peak_trails
                if s.symmetry and levels.size > 2:
                    levels = _apply_symmetry(levels)
                    peaks = _apply_symmetry(peaks)
                    if p_alpha.shape[0] == self._levels.shape[0]:
                        p_alpha = _apply_symmetry(p_alpha)
                    if p_trails.ndim == 2 and p_trails.shape[1] == self._levels.shape[0]:
                        p_trails = np.vstack([_apply_symmetry(p_trails[r]) for r in range(p_trails.shape[0])])

                orig_eq_op = s.eq_opacity
                if eq_vis_alpha < 0.999:
                    painter.save()
                    painter.setOpacity(painter.opacity() * eq_vis_alpha)

                xf_in = 1.0
                if (not self._in_xfade_capture) and self._xfade_img is not None and self._xfade_dur > 0.01:
                    prog = max(0.0, min(1.0, (self._last_phase_t - self._xfade_t0) / self._xfade_dur))
                    xf_in = 1.0 - (1.0 - prog) ** 3
                    if xf_in < 0.999:
                        painter.save()
                        painter.setOpacity(painter.opacity() * (1.0 - xf_in))
                        painter.drawImage(QRectF(0.0, 0.0, float(w), float(h)), self._xfade_img)
                        painter.restore()
                        painter.save()
                        painter.setOpacity(painter.opacity() * xf_in)

                direction = s.response_direction
                if direction == "up" and s.flip_vertical:
                    direction = "down"
                rw, rh = w, h
                did_xform = direction != "up"
                if direction == "down":
                    painter.save()
                    painter.translate(0.0, float(h))
                    painter.scale(1.0, -1.0)
                elif direction == "right":
                    painter.save()
                    painter.translate(float(w), 0.0)
                    painter.rotate(90.0)
                    rw, rh = h, w
                elif direction == "left":
                    painter.save()
                    painter.translate(0.0, float(h))
                    painter.rotate(-90.0)
                    rw, rh = h, w
                elif direction == "reverse":
                    painter.save()
                    painter.translate(float(w), 0.0)
                    painter.scale(-1.0, 1.0)

                mode = s.mode
                shaped_aa = s.bar_shape != "Rect"
                comp_img = (
                    self.compositor.composite(w, h, self._audio_frame, self._bpm_snapshot, s)
                    if (self.compositor.state.enabled and self.compositor.state.has_active_clips())
                    else None
                )
                if comp_img is not None:
                    painter.drawImage(0, 0, comp_img)
                elif mode == "Bars":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, shaped_aa)
                    self._render_bars(painter, rw, rh, levels, peaks, peak_alpha=p_alpha, peak_trails=p_trails)
                elif mode == "Segmented LED":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, shaped_aa)
                    self._render_segmented_led(painter, rw, rh, levels, peaks, peak_alpha=p_alpha, peak_trails=p_trails)
                elif mode == "Mirrored Bars":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, shaped_aa)
                    self._render_mirrored_bars(painter, rw, rh, levels, peaks, peak_alpha=p_alpha, peak_trails=p_trails)
                elif mode == "Filled Curve":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_filled_curve(painter, float(rw), float(rh), levels, peaks)
                elif mode == "Triggered Wave":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_triggered_wave(painter, float(rw), float(rh), self._waveform)
                elif mode == "Frequency Waves":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_frequency_waves(painter, float(rw), float(rh), self._band_energies)
                elif mode == "Waveform + Bars":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, shaped_aa)
                    self._render_bars(painter, rw, rh, levels, peaks, dim_mult=0.40, alpha_mult=0.72, peak_alpha=p_alpha, peak_trails=p_trails)
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_triggered_wave(painter, float(rw), float(rh), self._waveform)
                elif mode == "Radial":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_radial(painter, float(rw), float(rh), levels, peaks, self._bass)
                elif mode == "Dot Matrix":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_dot_matrix(painter, float(rw), float(rh), levels, peaks, peak_alpha=p_alpha, peak_trails=p_trails)
                elif mode == "Polygon Ring":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_polygon_ring(painter, float(rw), float(rh), levels, peaks, self._bass)
                elif mode == "Diamond Pulse":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_diamond_pulse(painter, float(rw), float(rh), levels, peaks, self._bass)
                elif mode == "Starburst":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_starburst(painter, float(rw), float(rh), levels, peaks, self._bass)
                elif mode == "Ismenia":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                    self._render_ismenia(painter, float(rw), float(rh), self._raw_waveform)
                elif mode == "Five Sparti":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_five_sparti(painter, float(rw), float(rh), levels, peaks, p_alpha)
                elif mode == "Concord":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    slow_lv = self._levels_slow
                    if s.symmetry and slow_lv.size > 2:
                        slow_lv = _apply_symmetry(slow_lv)
                    self._render_concord(painter, float(rw), float(rh), levels, slow_lv)
                elif mode == "Amphisbaena":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_amphisbaena(painter, float(rw), float(rh), levels, peaks, self._bass, self._overload_energy)
                elif mode == "Elysium":
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    self._render_elysium(painter, float(rw), float(rh), self._smooth_waveform)
                else:
                    preset = get_preset(mode)
                    if preset is not None:
                        frame = self._audio_frame
                        if frame is None:
                            frame = self._frame_analyzer.build_frame(
                                levels,
                                peaks,
                                self._waveform,
                                bass_energy=self._bass,
                                band_energies=self._band_energies,
                                beat_pulse=self._beat_pulse,
                                overload_energy=self._overload_energy,
                                raw_waveform=self._raw_waveform,
                                smooth_waveform=self._smooth_waveform,
                                phase=self._phase,
                                dt=1.0 / 60.0,
                                audio_active=self._audio_active,
                                freeze=True,
                            )
                        elif s.symmetry and levels.size > 2:
                            frame = AudioFrame(
                                spectrum=levels,
                                peaks=peaks,
                                waveform=frame.waveform,
                                raw_waveform=frame.raw_waveform,
                                smooth_waveform=frame.smooth_waveform,
                                bands=frame.bands,
                                beat=frame.beat,
                                overload=frame.overload,
                                spectrogram_ring=frame.spectrogram_ring,
                                phase=frame.phase,
                                dt=frame.dt,
                                audio_active=frame.audio_active,
                            )
                        preset.render(
                            painter,
                            frame,
                            float(rw),
                            float(rh),
                            lambda t, alpha_mult=1.0: self._color_at(t, alpha_mult=alpha_mult),
                            state=s,
                        )
                    else:
                        painter.setRenderHint(QPainter.RenderHint.Antialiasing, shaped_aa)
                        self._render_bars(painter, rw, rh, levels, peaks, peak_alpha=p_alpha, peak_trails=p_trails)

                if did_xform:
                    painter.restore()
                if xf_in < 0.999:
                    painter.restore()
                if eq_vis_alpha < 0.999:
                    painter.restore()
                _ = orig_eq_op

            # Lyrics always render upright (never affected by flip_vertical)
            if can_draw_lyrics and ls.layer_order != "behind":
                self._render_lyrics(painter, float(w), float(h), float(ref_h))

            if clock_blend > 0.01:
                self._render_clock(painter, float(w), float(h), clock_blend, now_dt=now_dt)

            if s.show_emblem_watermark and (not self._in_xfade_capture):
                self._render_emblem_watermark(painter, float(w), float(h))

            if s.flash > 0.01:
                v = int(round(255.0 * s.dimmer))
                a = min(255, int(round(s.flash * s.eq_opacity * 200.0)))
                painter.fillRect(rect, QColor(v, v, v, a))

            if vis < 0.999:
                painter.restore()

        if s.blackout_hides_bg and 0.005 < vis < 0.999:
            painter.fillRect(rect, QColor(0, 0, 0, int(round(255.0 * (1.0 - vis)))))

        if s.align_grid:
            self._render_align_grid(painter, w, h)

    def _render_lyrics(self, painter: QPainter, w: float, h: float, ref_h: float) -> None:
        snap = self._lyric_snapshot
        if snap is None or not snap.has_lyrics:
            return
        s = self.state
        ls = s.lyrics
        reactive = ls.reactive
        style = reactive.style
        physical_short_side = min(w, h) * ref_h / max(1.0, h)
        if reactive.auto_downgrade_low_res and physical_short_side < 180:
            if style in ("vocal_halo", "spectrum_fill", "transient_split"):
                style = "pill_eq"
        reactive_level = self._lyric_reactive_level

        # Build logical lyric rows: list of (is_active, text)
        raw_rows: list[tuple[bool, str]] = []
        dm = ls.display_mode
        if dm == "active_only":
            if snap.active_text:
                raw_rows.append((True, snap.active_text))
        elif dm == "active_next":
            if snap.active_text:
                raw_rows.append((True, snap.active_text))
            if snap.next_text:
                raw_rows.append((False, snap.next_text))
        elif dm == "three_line":
            if snap.prev_text:
                raw_rows.append((False, snap.prev_text))
            if snap.active_text:
                raw_rows.append((True, snap.active_text))
            if snap.next_text:
                raw_rows.append((False, snap.next_text))
        elif dm == "scrolling":
            for rel_idx, txt in snap.window_lines:
                if txt:
                    raw_rows.append((rel_idx == 0, txt))
        else:
            if snap.active_text:
                raw_rows.append((True, snap.active_text))

        if not raw_rows:
            return

        rows = [(is_act, _apply_text_case(txt, ls.text_case)) for is_act, txt in raw_rows]

        # Apply canvas rotation (90 / -90 swap effective width & height)
        rot = int(ls.rotation)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        if rot != 0:
            painter.translate(w * 0.5, h * 0.5)
            painter.rotate(float(rot))
            if rot in (90, -90):
                eff_w, eff_h = h, w
            else:
                eff_w, eff_h = w, h
            painter.translate(-eff_w * 0.5, -eff_h * 0.5)
        else:
            eff_w, eff_h = w, h

        # Scale px-based properties proportionally when rendering scaled preview vs 1:1 output
        px_scale = h / max(1.0, ref_h)

        def _make_font(size_px: float, is_active: bool) -> QFont:
            f = QFont(ls.font_family)
            f.setPixelSize(max(6, int(round(size_px))))
            if ls.font_weight == "normal":
                f.setWeight(QFont.Weight.Normal)
            elif ls.font_weight == "semibold":
                f.setWeight(QFont.Weight.DemiBold)
            else:
                f.setWeight(QFont.Weight.Bold)
            f.setItalic(bool(ls.italic))
            spacing = float(ls.letter_spacing)
            if is_active and style == "tracking_breathe":
                spacing += float(reactive.max_shift_px) * reactive_level
            if abs(spacing) > 0.01:
                f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing * px_scale)
            return f

        if ls.font_size_mode == "px":
            active_px = float(ls.font_size_px) * px_scale
        else:
            active_px = eff_h * (float(ls.font_size_pct) / 100.0)
        active_px = max(6.0, active_px)

        margin_x = eff_w * (float(ls.margin_x_pct) / 100.0)
        margin_y = eff_h * (float(ls.margin_y_pct) / 100.0)
        max_w = max(24.0, eff_w * (float(ls.max_width_pct) / 100.0) - 2.0 * margin_x * 0.0)
        # Keep max_w bounded inside safe margins
        max_w = min(max_w, max(24.0, eff_w - 2.0 * margin_x))

        # Auto-fit long active lines cleanly before wrapping
        if ls.auto_fit:
            min_px = max(6.0, 10.0 * px_scale)
            longest_act = max((txt for is_act, txt in rows if is_act), key=len, default="")
            if longest_act:
                while active_px > min_px:
                    fm_test = QFontMetricsF(_make_font(active_px, True))
                    if fm_test.horizontalAdvance(longest_act) <= max_w:
                        break
                    active_px = max(min_px, active_px - max(1.0, active_px * 0.07))

        sec_px = max(6.0, active_px * float(ls.secondary_scale))
        active_font = _make_font(active_px, True)
        sec_font = _make_font(sec_px, False)
        active_fm = QFontMetricsF(active_font)
        sec_fm = QFontMetricsF(sec_font)

        # Build laid-out visual lines: (text, font, fm, is_active, advance_w, ascent, descent, line_h)
        pad_x = float(ls.box_pad_x) * px_scale if ls.box_mode != "off" else 0.0
        pad_y = float(ls.box_pad_y) * px_scale if ls.box_mode != "off" else 0.0
        inner_max_w = max(16.0, max_w - 2.0 * pad_x)

        visual_lines: list[tuple[str, QFont, QFontMetricsF, bool, float, float, float, float]] = []
        for is_act, txt in rows:
            f = active_font if is_act else sec_font
            fm = active_fm if is_act else sec_fm
            wrapped = _wrap_lyric_line(txt, fm, inner_max_w) if ls.word_wrap else [txt]
            lh = max(1.0, (fm.ascent() + fm.descent()) * float(ls.line_spacing))
            for seg in wrapped:
                adv = fm.horizontalAdvance(seg)
                visual_lines.append((seg, f, fm, is_act, adv, fm.ascent(), fm.descent(), lh))

        if not visual_lines:
            painter.restore()
            return

        total_text_w = max(vl[4] for vl in visual_lines)
        total_text_h = sum(vl[7] for vl in visual_lines)
        # Trim excess trailing line-spacing gap on last line
        last_lh = visual_lines[-1][7]
        last_raw_h = visual_lines[-1][5] + visual_lines[-1][6]
        total_text_h -= max(0.0, last_lh - last_raw_h)

        block_w = total_text_w + (2.0 * pad_x if ls.box_mode == "block" else 0.0)
        block_h = total_text_h + (2.0 * pad_y if ls.box_mode == "block" else 0.0)

        # 9-point anchor positioning with percentage margins & offsets
        anchor = ls.anchor
        if "left" in anchor:
            bx = margin_x
        elif "right" in anchor:
            bx = eff_w - margin_x - block_w
        else:
            bx = (eff_w - block_w) * 0.5

        if anchor.startswith("top"):
            by = margin_y
        elif anchor.startswith("bottom"):
            by = eff_h - margin_y - block_h
        else:
            by = (eff_h - block_h) * 0.5

        bx += eff_w * (float(ls.offset_x_pct) / 100.0)
        by += eff_h * (float(ls.offset_y_pct) / 100.0)

        # Ease-out cubic transition animation
        trans_alpha = 1.0
        slide_dy = 0.0
        if ls.transition in ("fade", "slide"):
            dur_s = max(0.08, float(ls.transition_ms) / 1000.0)
            prog = max(0.0, min(1.0, (self._lyric_now - self._lyric_trans_t0) / dur_s))
            ease = 1.0 - (1.0 - prog) ** 3
            trans_alpha = ease
            if ls.transition == "slide":
                slide_dy = (1.0 - ease) * active_fm.height() * 0.35

        by += slide_dy
        eff_dim = max(0.05, min(1.0, float(s.dimmer)))
        base_alpha = max(0.0, min(1.0, float(ls.text_opacity) * trans_alpha))
        radius = max(0.0, float(ls.box_radius) * px_scale)

        if ls.box_mode == "block" and ls.box_opacity > 0.01:
            box_c = sample_hex_color(ls.box_color, eff_dim, float(ls.box_opacity) * base_alpha, gamma=s.led_gamma)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(box_c)
            painter.drawRoundedRect(QRectF(bx, by, block_w, block_h), radius, radius)

        cur_y = by + (pad_y if ls.box_mode == "block" else 0.0)
        content_x = bx + (pad_x if ls.box_mode == "block" else 0.0)
        align = ls.text_align

        outline_w = max(0.5, float(ls.outline_px) * 2.0 * px_scale)
        sh_dx = float(ls.shadow_offset_x) * px_scale
        sh_dy = float(ls.shadow_offset_y) * px_scale

        # Compute karaoke sung-character count from Enhanced-LRC inline word timestamps
        sung_chars_total = 0
        has_karaoke = bool((ls.karaoke_highlight or style == "karaoke_sweep") and snap.timed and snap.active_words)
        if has_karaoke:
            joined_parts: list[str] = []
            for wt, wseg in snap.active_words:
                if wt <= snap.effective_time_sec:
                    joined_parts.append(wseg)
            raw_sung = "".join(joined_parts)
            raw_sung = " ".join(raw_sung.split()) if "  " in raw_sung else raw_sung.lstrip()
            sung_chars_total = len(_apply_text_case(raw_sung, ls.text_case))
        elif style == "karaoke_sweep" and snap.timed:
            has_karaoke = True
            sung_chars_total = int(round(len(_apply_text_case(snap.active_text, ls.text_case)) *
                                         max(0.0, min(1.0, snap.line_progress))))

        vocal_e = max(0.0, min(1.0, float(self._band_energies[1]) + 0.25 * float(self._beat_pulse)))
        active_char_cursor = 0

        for seg, f, fm, is_act, adv, ascent, descent, lh in visual_lines:
            if align == "left":
                lx = content_x
            elif align == "right":
                lx = content_x + (total_text_w - adv)
            else:
                lx = content_x + (total_text_w - adv) * 0.5

            line_alpha = base_alpha if is_act else (base_alpha * float(ls.secondary_opacity))
            if ls.box_mode == "pill" and ls.box_opacity > 0.01 and seg:
                pill_c = sample_hex_color(
                    ls.box_color,
                    eff_dim,
                    float(ls.box_opacity) * line_alpha,
                    gamma=s.led_gamma,
                )
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pill_c)
                painter.drawRoundedRect(
                    QRectF(lx - pad_x, cur_y - pad_y * 0.45, adv + 2.0 * pad_x, ascent + descent + pad_y * 0.9),
                    radius,
                    radius,
                )

            if is_act and style == "pill_eq" and reactive_level > 0.0 and seg:
                meter_h = max(1.0, min(4.0 * px_scale, descent * 0.65))
                count = min(24, max(1, int(adv / max(2.0, 3.0 * px_scale))))
                levels = self._levels
                meter_c = sample_hex_color(ls.karaoke_color, eff_dim, line_alpha * 0.8, gamma=s.led_gamma)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(meter_c)
                for i in range(count):
                    level = float(levels[min(levels.size - 1, i * levels.size // count)]) if levels.size else reactive_level
                    bar_h = meter_h * max(0.0, min(1.0, level * reactive.intensity_pct / 100.0))
                    painter.drawRect(QRectF(lx + adv * i / count, cur_y + ascent + descent - bar_h,
                                            max(0.5, adv / count - px_scale), bar_h))

            baseline_y = cur_y + ascent
            path = QPainterPath()
            path.addText(QPointF(lx, baseline_y), f, seg)

            if is_act and style == "bass_breath" and reactive_level > 0.0:
                center = path.boundingRect().center()
                scale = 1.0 + (float(reactive.max_scale) - 1.0) * reactive_level
                transform = QTransform()
                transform.translate(center.x(), center.y())
                transform.scale(scale, scale)
                transform.translate(-center.x(), -center.y())
                path = transform.map(path)

            if is_act and style == "transient_split" and reactive_level > 0.001:
                shift = float(reactive.max_shift_px) * reactive_level * px_scale
                for offset, color in ((-shift, "#ff4060"), (shift, "#40cfff")):
                    ghost = sample_hex_color(color, eff_dim, line_alpha * reactive_level * 0.6, gamma=s.led_gamma)
                    painter.save()
                    painter.translate(offset, 0)
                    painter.fillPath(path, ghost)
                    painter.restore()

            if is_act and style == "vocal_halo" and reactive_level > 0.001:
                for width, opacity in ((8.0, 0.12), (4.0, 0.22), (2.0, 0.35)):
                    halo = sample_hex_color(ls.karaoke_color, eff_dim, line_alpha * opacity * reactive_level,
                                            gamma=s.led_gamma)
                    painter.strokePath(path, QPen(halo, max(0.5, width * px_scale), Qt.PenStyle.SolidLine,
                                                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))

            # Audio-reactive vocal energy halo behind the active lyric line
            if is_act and ls.vocal_glow and vocal_e > 0.04:
                glow_strength = max(0.1, min(1.0, float(ls.vocal_glow_strength)))
                glow_w = (outline_w if ls.outline_enabled else 2.0 * px_scale) + (
                    6.0 + 14.0 * vocal_e * glow_strength
                ) * px_scale
                glow_c = sample_hex_color(
                    ls.karaoke_color,
                    eff_dim,
                    0.38 * vocal_e * glow_strength * line_alpha,
                    gamma=s.led_gamma,
                )
                g_pen = QPen(glow_c, glow_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                painter.strokePath(path, g_pen)

            if ls.shadow_enabled and ls.shadow_opacity > 0.01:
                sh_c = QColor(0, 0, 0, int(round(255.0 * min(1.0, float(ls.shadow_opacity) * line_alpha))))
                painter.save()
                painter.translate(sh_dx, sh_dy)
                painter.fillPath(path, sh_c)
                painter.restore()

            if ls.outline_enabled:
                out_c = sample_hex_color(ls.outline_color, eff_dim, line_alpha, gamma=s.led_gamma)
                pen = QPen(out_c, outline_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                painter.strokePath(path, pen)

            fill_hex = ls.active_color if is_act else ls.secondary_color
            fill_c = sample_hex_color(fill_hex, eff_dim, line_alpha, gamma=s.led_gamma)
            painter.fillPath(path, fill_c)

            if is_act and style == "spectrum_fill" and reactive_level > 0.0 and not path.isEmpty():
                bounds = path.boundingRect().adjusted(-1, -1, 1, 1)
                iw, ih = max(1, math.ceil(bounds.width())), max(1, math.ceil(bounds.height()))
                image = QImage(iw, ih, QImage.Format.Format_ARGB32_Premultiplied)
                image.fill(Qt.GlobalColor.transparent)
                ip = QPainter(image)
                ip.setPen(Qt.PenStyle.NoPen)
                ip.setBrush(sample_hex_color(ls.karaoke_color, eff_dim, line_alpha * 0.85 * reactive_level, gamma=s.led_gamma))
                count = min(32, max(1, iw))
                for i in range(count):
                    level = float(self._levels[min(self._levels.size - 1, i * self._levels.size // count)]) if self._levels.size else self._lyric_rms
                    height = ih * max(0.0, min(1.0, level * reactive.intensity_pct / 100.0))
                    ip.drawRect(QRectF(i * iw / count, ih - height, max(1.0, iw / count), height))
                mask = QImage(iw, ih, QImage.Format.Format_ARGB32_Premultiplied)
                mask.fill(Qt.GlobalColor.transparent)
                mp = QPainter(mask)
                mp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                mp.translate(-bounds.x(), -bounds.y())
                mp.fillPath(path, Qt.GlobalColor.white)
                mp.end()
                ip.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                ip.drawImage(0, 0, mask)
                ip.end()
                painter.drawImage(bounds.topLeft(), image)

            # Exact-kerning clipped karaoke word highlight over the identical QPainterPath
            if is_act and has_karaoke and sung_chars_total > active_char_cursor and seg:
                local_sung = min(len(seg), sung_chars_total - active_char_cursor)
                if local_sung > 0:
                    clip_w = fm.horizontalAdvance(seg[:local_sung])
                    painter.save()
                    painter.setClipRect(
                        QRectF(lx - 2.0 * px_scale, cur_y - ascent, clip_w + 2.0 * px_scale, (ascent + descent) * 2.2),
                        Qt.ClipOperation.IntersectClip,
                    )
                    kar_c = sample_hex_color(ls.karaoke_color, eff_dim, line_alpha, gamma=s.led_gamma)
                    painter.fillPath(path, kar_c)
                    if (style == "karaoke_sweep" and reactive.hit_flash_enabled
                            and self._audio_active and self._beat_pulse > 0.0):
                        warmth = sample_hex_color("#ffb050", eff_dim,
                                                  line_alpha * self._beat_pulse * reactive.intensity_pct / 100.0,
                                                  gamma=s.led_gamma)
                        painter.fillPath(path, warmth)
                    painter.restore()

            if is_act:
                active_char_cursor += len(seg) + 1  # account for space removed during word-wrap
            cur_y += lh

        painter.restore()

    def _color_at(
        self,
        t: float,
        dimmer_mult: float = 1.0,
        alpha_mult: float = 1.0,
    ) -> QColor:
        s = self.state
        eff_dim = max(0.05, s.dimmer * dimmer_mult)
        eff_alpha = s.eq_opacity * alpha_mult
        if s.palette == "Custom":
            extras = [s.color_c2, s.color_c3, s.color_c5, s.color_c6]
            if any(str(x or "").strip() for x in extras):
                return sample_custom_stops(
                    [s.color_low, s.color_c2, s.color_c3, s.color_mid, s.color_c5, s.color_c6, s.color_high],
                    t,
                    eff_dim,
                    eff_alpha,
                    gamma=s.led_gamma,
                )
            return sample_custom_gradient(
                s.color_low,
                s.color_mid,
                s.color_high,
                t,
                eff_dim,
                eff_alpha,
                gamma=s.led_gamma,
            )
        if bool(getattr(s, "img_auto_palette", False)):
            _, stops = get_active_image_and_stops(s, max(16, self.width()), max(16, self.height()))
            if stops:
                return sample_custom_stops(
                    stops,
                    t,
                    eff_dim,
                    eff_alpha,
                    gamma=s.led_gamma,
                )
        return sample_palette(
            s.palette,
            t,
            eff_dim,
            eff_alpha,
            gamma=s.led_gamma,
        )

    def _peak_color(self, alpha_mult: float = 1.0) -> QColor:
        """Peak cap / accent color driven by state.color_peak (default #F2B94B gold)."""
        return sample_hex_color(
            self.state.color_peak,
            max(0.05, min(1.0, self.state.dimmer)),
            self.state.eq_opacity * alpha_mult,
            gamma=self.state.led_gamma,
        )

    @staticmethod
    def _draw_bar_shape(
        painter: QPainter,
        rect: QRectF,
        brush: QColor | QLinearGradient | QBrush,
        shape: str,
        mirrored: bool = False,
    ) -> None:
        rw, rh = rect.width(), rect.height()
        if rw <= 0.0 or rh <= 0.0:
            return
        if shape == "Rect":
            painter.fillRect(rect, brush)
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(brush))
        if shape == "Rounded":
            r = min(rw * 0.35, rh * 0.35, max(6.0, rw * 0.40))
            painter.drawRoundedRect(rect, r, r)
        elif shape == "Capsule":
            r = min(rw, rh) * 0.5
            painter.drawRoundedRect(rect, r, r)
        elif shape == "Diamond":
            cx, cy = rect.center().x(), rect.center().y()
            poly = QPolygonF(
                [
                    QPointF(cx, rect.top()),
                    QPointF(rect.right(), cy),
                    QPointF(cx, rect.bottom()),
                    QPointF(rect.left(), cy),
                ]
            )
            painter.drawPolygon(poly)
        elif shape == "Triangle":
            cx, cy = rect.center().x(), rect.center().y()
            if mirrored:
                poly = QPolygonF(
                    [
                        QPointF(cx, rect.top()),
                        QPointF(rect.right(), cy),
                        QPointF(cx, rect.bottom()),
                        QPointF(rect.left(), cy),
                    ]
                )
            else:
                poly = QPolygonF(
                    [
                        QPointF(cx, rect.top()),
                        QPointF(rect.right(), rect.bottom()),
                        QPointF(rect.left(), rect.bottom()),
                    ]
                )
            painter.drawPolygon(poly)
        else:
            painter.fillRect(rect, brush)

    @staticmethod
    def _draw_cap_shape(
        painter: QPainter,
        rect: QRectF,
        color: QColor,
        shape: str,
    ) -> None:
        rw, rh = rect.width(), rect.height()
        if rw <= 0.0 or rh <= 0.0:
            return
        if shape == "Rect":
            painter.fillRect(rect, color)
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        if shape == "Rounded":
            r = min(rw * 0.35, rh * 0.45, max(4.0, rw * 0.40))
            painter.drawRoundedRect(rect, r, r)
        elif shape == "Capsule":
            r = min(rw, rh) * 0.5
            painter.drawRoundedRect(rect, r, r)
        elif shape == "Diamond":
            cx, cy = rect.center().x(), rect.center().y()
            d = max(1.5, min(rw * 0.5, max(rh * 1.15, 2.0)))
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(cx, cy - d * 0.7),
                        QPointF(cx + d, cy),
                        QPointF(cx, cy + d * 0.7),
                        QPointF(cx - d, cy),
                    ]
                )
            )
        elif shape == "Triangle":
            cx = rect.center().x()
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(cx, rect.top() - max(1.0, rh * 0.35)),
                        QPointF(rect.right(), rect.bottom()),
                        QPointF(rect.left(), rect.bottom()),
                    ]
                )
            )
        else:
            painter.fillRect(rect, color)

    def _band_t(self, i: int, n: int) -> float:
        if n <= 1:
            return 0.5
        if self.state.symmetry:
            center = (n - 1) * 0.5
            return abs(i - center) / max(center, 1.0)
        return i / (n - 1)

    def _draw_peak_effect_column(
        self,
        painter: QPainter,
        x: float,
        bar_w: float,
        cap_h: float,
        base_y: float,
        span_h: float,
        pad: float,
        pk: float,
        lv: float,
        pk_alpha: float,
        trails: np.ndarray | None,
        i: int,
        shape: str,
        alpha_mult: float = 1.0,
        direction: int = -1,
    ) -> None:
        """Render the active peak/float effect for one bar column (direction=-1 upward, +1 downward)."""
        effect = self.state.peak_effect
        if effect == "off" or not self.state.peak_caps:
            return
        if pk <= 0.004 and effect != "ceiling_drop":
            return
        eff_a = max(0.0, min(1.0, float(pk_alpha))) * alpha_mult
        if eff_a <= 0.01:
            return

        def _cap_y(val: float, ch: float) -> float:
            if direction < 0:
                return max(pad, base_y - float(val) * span_h - ch)
            return min(base_y + span_h - ch, base_y + float(val) * span_h)

        # Spark trail echoes behind falling cap
        if effect == "spark_trail" and trails is not None and trails.ndim == 2 and i < trails.shape[1]:
            for row, a_mul, w_mul in ((2, 0.16, 0.65), (1, 0.30, 0.78), (0, 0.48, 0.90)):
                tv = float(trails[row, i])
                if tv > 0.01 and abs(tv - pk) > 0.012:
                    tw = max(1.0, bar_w * w_mul)
                    tx = x + (bar_w - tw) * 0.5
                    ty = _cap_y(tv, cap_h)
                    self._draw_cap_shape(
                        painter,
                        QRectF(tx, ty, tw, cap_h),
                        self._peak_color(eff_a * a_mul),
                        shape,
                    )

        # Envelope hold subtle connector highlight above bar top
        if effect == "envelope_hold" and pk > lv + 0.03:
            y_pk = _cap_y(pk, cap_h)
            y_lv = _cap_y(lv, 0.0)
            y_lo = min(y_pk + (cap_h if direction < 0 else 0.0), y_lv)
            y_hi = max(y_pk + (cap_h if direction < 0 else 0.0), y_lv)
            if y_hi - y_lo > 1.0:
                line_w = max(1.0, bar_w * 0.35)
                lx = x + (bar_w - line_w) * 0.5
                painter.fillRect(QRectF(lx, y_lo, line_w, y_hi - y_lo), self._peak_color(eff_a * 0.24))

        # Double split secondary floating cap
        if effect == "double_split" and pk > 0.10:
            inner_pk = max(0.02, pk - 0.085)
            iy = _cap_y(inner_pk, max(1.0, cap_h * 0.75))
            self._draw_cap_shape(
                painter,
                QRectF(x, iy, bar_w, max(1.0, cap_h * 0.75)),
                self._peak_color(eff_a * 0.55),
                shape,
            )

        # Primary cap
        if pk > 0.004 or effect == "ceiling_drop":
            clamped_pk = max(0.0, min(1.06, float(pk)))
            py = _cap_y(clamped_pk, cap_h)
            self._draw_cap_shape(
                painter,
                QRectF(x, py, bar_w, cap_h),
                self._peak_color(eff_a),
                shape,
            )

    def _render_bars(
        self,
        painter: QPainter,
        w: int,
        h: int,
        levels: np.ndarray,
        peaks: np.ndarray,
        dim_mult: float = 1.0,
        alpha_mult: float = 1.0,
        peak_alpha: np.ndarray | None = None,
        peak_trails: np.ndarray | None = None,
    ) -> None:
        pad = min(int(self.state.edge_pad), max(0, (min(w, h) - 4) // 2))
        snap_bottom = bool(getattr(self.state, "snap_bottom", True))
        usable_w = max(1, w - 2 * pad)
        usable_h = max(1, h - pad) if snap_bottom else max(1, h - 2 * pad)
        src_n = int(levels.shape[0])
        levels, peaks = _fit_bands_for_width(levels, peaks, usable_w, self.state.bar_gap)
        peak_alpha, peak_trails = _fit_peak_extras(src_n, usable_w, self.state.bar_gap, peak_alpha, peak_trails)
        n = int(levels.shape[0])
        if n <= 0:
            return
        base_y = h if snap_bottom else h - pad
        cap_h = 1 if h <= 48 else max(2, min(14, int(round(h * 0.012))))

        shape = self.state.bar_shape
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            x0 = pad + round(i * usable_w / n)
            x1 = pad + round((i + 1) * usable_w / n)
            slot_w = max(1, x1 - x0)
            gap = min(int(self.state.bar_gap), max(0, slot_w - 1))
            bar_w = max(1, slot_w - gap)
            x = x0

            t = self._band_t(i, n)
            lv = float(levels[i])
            if lv > 0.002:
                bar_h = max(1, int(round(lv * usable_h)))
                y = base_y - bar_h
                grad = QLinearGradient(float(x), float(base_y), float(x), float(y))
                grad.setColorAt(0.0, self._color_at(t, (0.55 if h <= 48 else 0.45) * dim_mult, alpha_mult))
                grad.setColorAt(1.0, self._color_at(min(1.0, t + 0.15), dim_mult, alpha_mult))
                self._draw_bar_shape(painter, QRectF(float(x), float(y), float(bar_w), float(bar_h)), grad, shape)

            if self.state.peak_caps and i < peaks.shape[0]:
                pa = float(peak_alpha[i]) if (peak_alpha is not None and i < peak_alpha.shape[0]) else 1.0
                self._draw_peak_effect_column(
                    painter,
                    float(x),
                    float(bar_w),
                    float(cap_h),
                    float(base_y),
                    float(usable_h),
                    float(pad),
                    float(peaks[i]),
                    lv,
                    pa,
                    peak_trails,
                    i,
                    shape,
                    alpha_mult=alpha_mult,
                    direction=-1,
                )

    def _render_segmented_led(
        self,
        painter: QPainter,
        w: int,
        h: int,
        levels: np.ndarray,
        peaks: np.ndarray,
        peak_alpha: np.ndarray | None = None,
        peak_trails: np.ndarray | None = None,
    ) -> None:
        pad = min(int(self.state.edge_pad), max(0, (min(w, h) - 4) // 2))
        snap_bottom = bool(getattr(self.state, "snap_bottom", True))
        usable_w = max(1, w - 2 * pad)
        usable_h = max(1, h - pad) if snap_bottom else max(1, h - 2 * pad)
        src_n = int(levels.shape[0])
        levels, peaks = _fit_bands_for_width(levels, peaks, usable_w, self.state.bar_gap)
        peak_alpha, peak_trails = _fit_peak_extras(src_n, usable_w, self.state.bar_gap, peak_alpha, peak_trails)
        n = int(levels.shape[0])
        if n <= 0:
            return
        base_y = h if snap_bottom else h - pad

        if h <= 40:
            brick_h, brick_gap = 2, 1
        elif h <= 96:
            brick_h, brick_gap = 3, 1
        else:
            brick_h, brick_gap = max(4, h // 28), max(1, h // 128)
        pitch = brick_h + brick_gap
        num_segs = max(4, (usable_h + brick_gap) // pitch)

        shape = self.state.bar_shape
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            x0 = pad + round(i * usable_w / n)
            x1 = pad + round((i + 1) * usable_w / n)
            slot_w = max(1, x1 - x0)
            gap = min(int(self.state.bar_gap), max(0, slot_w - 1))
            bar_w = max(1, slot_w - gap)
            x = x0

            lv = float(levels[i])
            lit_segs = int(round(lv * num_segs)) if lv > 0.002 else 0
            for seg in range(lit_segs):
                seg_t = seg / max(1, num_segs - 1)
                sy = base_y - (seg + 1) * pitch + brick_gap
                if sy < pad:
                    continue
                c = self._color_at(seg_t, 0.72 + 0.28 * seg_t, 1.0)
                self._draw_bar_shape(painter, QRectF(float(x), float(sy), float(bar_w), float(brick_h)), c, shape)

            if self.state.peak_caps and i < peaks.shape[0]:
                pk = float(peaks[i])
                pa = float(peak_alpha[i]) if (peak_alpha is not None and i < peak_alpha.shape[0]) else 1.0
                if self.state.peak_effect in ("spark_trail", "double_split", "envelope_hold", "float_up", "ceiling_drop"):
                    self._draw_peak_effect_column(
                        painter,
                        float(x),
                        float(bar_w),
                        float(brick_h),
                        float(base_y),
                        float(usable_h),
                        float(pad),
                        pk,
                        lv,
                        pa,
                        peak_trails,
                        i,
                        shape,
                        alpha_mult=1.0,
                        direction=-1,
                    )
                elif pk > 0.004 and pa > 0.01:
                    p_seg = min(num_segs - 1, max(0, int(round(pk * num_segs)) - 1))
                    py = base_y - (p_seg + 1) * pitch + brick_gap
                    if py >= pad:
                        self._draw_cap_shape(
                            painter,
                            QRectF(float(x), float(py), float(bar_w), float(brick_h)),
                            self._peak_color(pa),
                            shape,
                        )

    def _render_mirrored_bars(
        self,
        painter: QPainter,
        w: int,
        h: int,
        levels: np.ndarray,
        peaks: np.ndarray,
        peak_alpha: np.ndarray | None = None,
        peak_trails: np.ndarray | None = None,
    ) -> None:
        pad = min(int(self.state.edge_pad), max(0, (min(w, h) - 4) // 2))
        usable_w = max(1, w - 2 * pad)
        src_n = int(levels.shape[0])
        levels, peaks = _fit_bands_for_width(levels, peaks, usable_w, self.state.bar_gap)
        peak_alpha, peak_trails = _fit_peak_extras(src_n, usable_w, self.state.bar_gap, peak_alpha, peak_trails)
        n = int(levels.shape[0])
        if n <= 0:
            return
        half_h = max(1, (h - 2 * pad) // 2)
        mid_y = h // 2
        cap_h = 1 if h <= 48 else max(2, min(14, int(round(h * 0.012))))
        center_h = 1 if h < 120 else max(1, min(4, int(round(h * 0.002))))

        shape = self.state.bar_shape
        painter.setPen(Qt.PenStyle.NoPen)
        if h >= 48:
            painter.fillRect(QRect(pad, mid_y, usable_w, center_h), self._color_at(0.25, 0.25, 0.7))

        for i in range(n):
            x0 = pad + round(i * usable_w / n)
            x1 = pad + round((i + 1) * usable_w / n)
            slot_w = max(1, x1 - x0)
            gap = min(int(self.state.bar_gap), max(0, slot_w - 1))
            bar_w = max(1, slot_w - gap)
            x = x0

            t = self._band_t(i, n)
            lv = float(levels[i])
            if lv > 0.002:
                ext = max(1, int(round(lv * half_h)))
                y_top = max(pad, mid_y - ext)
                total_h = min(h - pad - y_top, ext * 2)
                grad = QLinearGradient(float(x), float(y_top), float(x), float(y_top + total_h))
                c_edge = self._color_at(min(1.0, t + 0.12), 1.0, 1.0)
                c_mid = self._color_at(t, 0.55, 1.0)
                grad.setColorAt(0.0, c_edge)
                grad.setColorAt(0.5, c_mid)
                grad.setColorAt(1.0, c_edge)
                self._draw_bar_shape(
                    painter,
                    QRectF(float(x), float(y_top), float(bar_w), float(total_h)),
                    grad,
                    shape,
                    mirrored=True,
                )

            if self.state.peak_caps and i < peaks.shape[0]:
                pk = float(peaks[i])
                pa = float(peak_alpha[i]) if (peak_alpha is not None and i < peak_alpha.shape[0]) else 1.0
                self._draw_peak_effect_column(
                    painter,
                    float(x),
                    float(bar_w),
                    float(cap_h),
                    float(mid_y),
                    float(half_h),
                    float(pad),
                    pk,
                    lv,
                    pa,
                    peak_trails,
                    i,
                    shape,
                    alpha_mult=1.0,
                    direction=-1,
                )
                self._draw_peak_effect_column(
                    painter,
                    float(x),
                    float(bar_w),
                    float(cap_h),
                    float(mid_y),
                    float(half_h),
                    float(pad),
                    pk,
                    lv,
                    pa,
                    peak_trails,
                    i,
                    shape,
                    alpha_mult=1.0,
                    direction=1,
                )

    def _render_filled_curve(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        peaks: np.ndarray,
    ) -> None:
        n = int(levels.shape[0])
        if n < 2:
            return
        pad = float(min(int(self.state.edge_pad), max(0, int((min(w, h) - 4) // 2))))
        snap_bottom = bool(getattr(self.state, "snap_bottom", True))
        usable_w = max(1.0, w - 2.0 * pad)
        usable_h = max(1.0, h - pad) if snap_bottom else max(1.0, h - 2.0 * pad)
        base_y = h if snap_bottom else h - pad

        pts = [
            QPointF(
                pad + (i / (n - 1)) * usable_w,
                base_y - float(levels[i]) * usable_h,
            )
            for i in range(n)
        ]

        crest_path = QPainterPath(pts[0])
        for i in range(1, n):
            prev = pts[i - 1]
            curr = pts[i]
            mid = QPointF((prev.x() + curr.x()) * 0.5, (prev.y() + curr.y()) * 0.5)
            crest_path.quadTo(prev, mid)
        crest_path.lineTo(pts[-1])

        fill_path = QPainterPath(crest_path)
        fill_path.lineTo(pts[-1].x(), base_y)
        fill_path.lineTo(pts[0].x(), base_y)
        fill_path.closeSubpath()

        fill_grad = QLinearGradient(pad, 0.0, pad + usable_w, 0.0)
        for s in (0.0, 0.33, 0.66, 1.0):
            c = self._color_at(abs(s - 0.5) * 2.0 if self.state.symmetry else s, 0.55, 0.72)
            fill_grad.setColorAt(s, c)
        painter.fillPath(fill_path, fill_grad)

        crest_grad = QLinearGradient(pad, 0.0, pad + usable_w, 0.0)
        for s in (0.0, 0.33, 0.66, 1.0):
            crest_grad.setColorAt(
                s, self._color_at(abs(s - 0.5) * 2.0 if self.state.symmetry else s, 1.0, 1.0)
            )
        line_w = 1.2 if h <= 48 else max(2.0, min(12.0, h * 0.008))
        painter.setPen(QPen(crest_grad, line_w))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(crest_path)

        if self.state.peak_caps and peaks.shape[0] == n and h > 40:
            peak_path = QPainterPath()
            for i in range(n):
                p = QPointF(
                    pad + (i / (n - 1)) * usable_w,
                    base_y - float(peaks[i]) * usable_h,
                )
                if i == 0:
                    peak_path.moveTo(p)
                else:
                    peak_path.lineTo(p)
            pk_lw = 1.0 if h <= 360 else max(1.0, min(5.0, h * 0.0025))
            painter.setPen(QPen(self._peak_color(0.67), pk_lw))
            painter.drawPath(peak_path)

    def _render_triggered_wave(
        self,
        painter: QPainter,
        w: float,
        h: float,
        waveform: np.ndarray,
    ) -> None:
        wn = int(waveform.shape[0])
        if wn < 2:
            return
        pad = float(min(int(self.state.edge_pad), max(0, int((min(w, h) - 4) // 2))))
        usable_w = max(1.0, w - 2.0 * pad)
        mid_y = h * 0.5
        amp = max(2.0, (h - 2.0 * pad) * 0.44)

        path = QPainterPath()
        for i in range(wn):
            px = pad + (i / (wn - 1)) * usable_w
            py = mid_y - float(np.clip(waveform[i], -1.0, 1.0)) * amp
            if i == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        glow_w = 2.6 if h <= 48 else max(4.0, min(22.0, h * 0.016))
        core_w = 1.2 if h <= 48 else max(1.6, min(9.0, h * 0.006))
        painter.setPen(QPen(self._color_at(0.45, 0.72, 0.62), glow_w))
        painter.drawPath(path)
        painter.setPen(QPen(self._peak_color(1.0), core_w))
        painter.drawPath(path)

    def _render_frequency_waves(
        self,
        painter: QPainter,
        w: float,
        h: float,
        band_energies: tuple[float, float, float],
    ) -> None:
        """Render 3 overlapping harmonic sine ribbons driven by Bass / Mid / High energy."""
        bass_e, mid_e, high_e = band_energies
        pad = float(min(int(self.state.edge_pad), max(0, int((min(w, h) - 4) // 2))))
        usable_w = max(1.0, w - 2.0 * pad)
        mid_y = h * 0.5
        max_amp = max(2.0, (h - 2.0 * pad) * 0.46)
        samples = min(256, max(64, int(w)))

        ribbons = (
            (bass_e, 1.6, 0.0, 0.12, 0.90, 0.85),
            (mid_e, 3.1, 1.4, 0.50, 0.95, 0.85),
            (high_e, 5.4, 2.7, 0.92, 1.00, 0.90),
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        base_lw = 1.3 if h <= 48 else max(2.2, min(14.0, h * 0.010))

        for energy, freq_cycles, speed_mult, pal_t, dim_m, alp_m in ribbons:
            amp = max_amp * max(0.03, min(1.0, energy))
            phase = self._phase * (1.0 + speed_mult * 0.45) + speed_mult
            path = QPainterPath()
            for i in range(samples):
                u = i / (samples - 1)
                env = math.sin(math.pi * u)  # Smoothly taper edges to center line
                y = mid_y + math.sin(u * 2.0 * math.pi * freq_cycles + phase) * amp * env
                x = pad + u * usable_w
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            painter.setPen(QPen(self._color_at(pal_t, dim_m * 0.55, alp_m * 0.55), base_lw * 2.2))
            painter.drawPath(path)
            painter.setPen(QPen(self._color_at(pal_t, dim_m, alp_m), base_lw))
            painter.drawPath(path)

        # Subtle gold (#F2B94B) end ticks anchoring left/right tension edges (Bow & Lyre motif)
        tick_h = max(3.0, (h - 2.0 * pad) * 0.28)
        tick_w = 1.0 if h <= 48 else max(2.0, min(8.0, min(w, h) * 0.004))
        painter.setPen(QPen(self._peak_color(0.92), tick_w))
        painter.drawLine(QPointF(pad + tick_w * 0.5, mid_y - tick_h), QPointF(pad + tick_w * 0.5, mid_y + tick_h))
        right_x = max(pad + tick_w * 0.5, w - pad - tick_w * 0.5)
        painter.drawLine(QPointF(right_x, mid_y - tick_h), QPointF(right_x, mid_y + tick_h))

    def _render_radial(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        peaks: np.ndarray,
        bass: float,
    ) -> None:
        n = int(levels.shape[0])
        if n <= 0:
            return
        cx = w * 0.5
        cy = h * 0.5
        min_dim = min(w, h)
        base_r = min_dim * (0.20 + 0.07 * min(1.0, max(0.0, bass)) + 0.055 * self._beat_pulse)
        max_len = min_dim * 0.27

        ring_color = self._color_at(0.1, min(1.0, 0.75 + 0.25 * min(1.0, bass) + 0.20 * self._beat_pulse), 1.0)
        painter.setPen(QPen(ring_color, max(1.0, min(16.0, min_dim * 0.012))))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), base_r, base_r)

        stroke_w = max(1.0, min(18.0, (2.0 * math.pi * base_r) / max(n, 1) * 0.58))
        two_pi = 2.0 * math.pi
        for i in range(n):
            angle = (i / n) * two_pi - math.pi * 0.5
            cos_a = math.cos(angle)
            sin_a = math.sin(angle)
            t = self._band_t(i, n)
            lv = float(levels[i])
            if lv > 0.003:
                r_end = base_r + 1.5 + lv * max_len
                pen = QPen(
                    self._color_at(t, 0.95, 1.0),
                    stroke_w,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
                painter.setPen(pen)
                painter.drawLine(
                    QPointF(cx + cos_a * (base_r + 1.5), cy + sin_a * (base_r + 1.5)),
                    QPointF(cx + cos_a * r_end, cy + sin_a * r_end),
                )

            if self.state.peak_caps and i < peaks.shape[0]:
                pk = float(peaks[i])
                if pk > 0.006:
                    r_pk = base_r + 3.0 + pk * max_len
                    painter.setPen(QPen(self._peak_color(1.0), max(1.0, stroke_w * 0.7)))
                    painter.drawPoint(QPointF(cx + cos_a * r_pk, cy + sin_a * r_pk))

    def _render_dot_matrix(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        peaks: np.ndarray,
        peak_alpha: np.ndarray | None = None,
        peak_trails: np.ndarray | None = None,
    ) -> None:
        """Floating shaped audio-reactive beads/dots with faint echo trails and peak tip."""
        pad = float(min(int(self.state.edge_pad), max(0, int((min(w, h) - 4) // 2))))
        usable_w = max(1.0, w - 2.0 * pad)
        usable_h = max(1.0, h - 2.0 * pad)
        src_n = int(levels.shape[0])
        gap_eff = max(1, int(self.state.bar_gap))
        levels, peaks = _fit_bands_for_width(levels, peaks, int(usable_w), gap_eff)
        peak_alpha, peak_trails = _fit_peak_extras(src_n, int(usable_w), gap_eff, peak_alpha, peak_trails)
        n = int(levels.shape[0])
        if n <= 0:
            return
        base_y = h - pad
        shape = self.state.bar_shape
        step_x = usable_w / n
        dot_size = max(2.0, min(step_x * 0.78, usable_h * 0.18))
        rows = max(4, min(20, int(usable_h / max(dot_size * 1.15, 2.5))))

        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            cx = pad + (i + 0.5) * step_x
            t = self._band_t(i, n)
            lv = float(levels[i])
            if lv > 0.004:
                # Faint echo bead column rising toward main crest
                lit_rows = max(1, int(round(lv * rows)))
                for r_idx in range(lit_rows):
                    frac = (r_idx + 1) / float(rows)
                    y = base_y - frac * usable_h
                    fade = 0.28 + 0.72 * ((r_idx + 1) / float(lit_rows))
                    sz = dot_size * (0.62 + 0.38 * fade)
                    self._draw_bar_shape(
                        painter,
                        QRectF(cx - sz * 0.5, y - sz * 0.5, sz, sz),
                        self._color_at(t, 0.55 + 0.45 * fade, fade),
                        "Capsule" if shape == "Rect" else shape,
                    )

            if self.state.peak_caps and i < peaks.shape[0]:
                pk = float(peaks[i])
                pa = float(peak_alpha[i]) if (peak_alpha is not None and i < peak_alpha.shape[0]) else 1.0
                psz = max(2.0, dot_size * 0.9)
                self._draw_peak_effect_column(
                    painter,
                    cx - psz * 0.5,
                    psz,
                    psz,
                    base_y,
                    usable_h,
                    pad,
                    pk,
                    lv,
                    pa,
                    peak_trails,
                    i,
                    shape,
                    alpha_mult=1.0,
                    direction=-1,
                )

    def _render_polygon_ring(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        peaks: np.ndarray,
        bass: float,
    ) -> None:
        """Closed audio-reactive geometric polygon around center with harmonic echo ring."""
        n = int(levels.shape[0])
        if n < 3:
            return
        cx, cy = w * 0.5, h * 0.5
        min_dim = min(w, h)
        base_r = min_dim * (0.18 + 0.07 * min(1.0, max(0.0, bass)) + 0.055 * self._beat_pulse)
        max_ext = min_dim * 0.28
        two_pi = 2.0 * math.pi
        smooth = self.state.bar_shape in ("Rounded", "Capsule")

        outer_pts: list[QPointF] = []
        inner_pts: list[QPointF] = []
        for i in range(n):
            ang = (i / n) * two_pi - math.pi * 0.5 + self._phase * 0.12
            lv = float(levels[i])
            r_out = base_r + lv * max_ext
            r_in = max(2.0, base_r * 0.58 + lv * max_ext * 0.32)
            outer_pts.append(QPointF(cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out))
            inner_pts.append(QPointF(cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in))

        def _build_closed(pts: list[QPointF]) -> QPainterPath:
            path = QPainterPath()
            if smooth and len(pts) >= 3:
                m0 = QPointF((pts[-1].x() + pts[0].x()) * 0.5, (pts[-1].y() + pts[0].y()) * 0.5)
                path.moveTo(m0)
                for idx in range(len(pts)):
                    curr = pts[idx]
                    nxt = pts[(idx + 1) % len(pts)]
                    mid = QPointF((curr.x() + nxt.x()) * 0.5, (curr.y() + nxt.y()) * 0.5)
                    path.quadTo(curr, mid)
                path.closeSubpath()
            else:
                path.moveTo(pts[0])
                for pt in pts[1:]:
                    path.lineTo(pt)
                path.closeSubpath()
            return path

        outer_path = _build_closed(outer_pts)
        inner_path = _build_closed(inner_pts)

        fill_grad = QLinearGradient(cx - min_dim * 0.45, cy, cx + min_dim * 0.45, cy)
        fill_grad.setColorAt(0.0, self._color_at(0.0, 0.55, 0.34))
        fill_grad.setColorAt(0.5, self._color_at(0.5, 0.55, 0.28))
        fill_grad.setColorAt(1.0, self._color_at(1.0, 0.55, 0.34))
        painter.fillPath(outer_path, fill_grad)

        crest_grad = QLinearGradient(cx - min_dim * 0.45, cy, cx + min_dim * 0.45, cy)
        crest_grad.setColorAt(0.0, self._color_at(0.0, 1.0, 1.0))
        crest_grad.setColorAt(0.5, self._color_at(0.5, 1.0, 1.0))
        crest_grad.setColorAt(1.0, self._color_at(1.0, 1.0, 1.0))
        lw = max(1.2, min(16.0, min_dim * 0.012))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self._color_at(0.35, 0.65, 0.65), max(1.0, lw * 0.65)))
        painter.drawPath(inner_path)
        painter.setPen(QPen(crest_grad, lw))
        painter.drawPath(outer_path)

        if self.state.peak_caps:
            pk_c = self._peak_color(0.95)
            d = max(1.8, min(18.0, min_dim * 0.016))
            for i in range(min(n, peaks.shape[0])):
                pk = float(peaks[i])
                if pk > 0.04:
                    ang = (i / n) * two_pi - math.pi * 0.5 + self._phase * 0.12
                    rp = base_r + pk * max_ext + 2.0
                    px = cx + math.cos(ang) * rp
                    py = cy + math.sin(ang) * rp
                    self._draw_cap_shape(
                        painter,
                        QRectF(px - d * 0.5, py - d * 0.5, d, d),
                        pk_c,
                        self.state.bar_shape,
                    )

    def _render_diamond_pulse(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        peaks: np.ndarray,
        bass: float,
    ) -> None:
        """Nested concentric geometric shapes expanding with bass/mid/high energy."""
        n = int(levels.shape[0])
        if n <= 0:
            return
        cx, cy = w * 0.5, h * 0.5
        half_w = max(4.0, w * 0.44)
        half_h = max(4.0, h * 0.44)
        third = max(1, n // 3)
        e_low = min(1.0, max(float(bass), float(np.mean(levels[:third]))) + 0.25 * self._beat_pulse)
        e_mid = float(np.mean(levels[third : third * 2])) if n > 1 else e_low * 0.7
        e_high = float(np.mean(levels[third * 2 :])) if n > 2 else e_mid * 0.7
        pk_top = float(np.max(peaks)) if peaks.size > 0 else e_low

        rings = (
            (e_low, 0.92, 0.05, 0.25, 0.90),
            (e_mid, 0.68, 0.50, 0.30, 0.95),
            (e_high, 0.44, 0.95, 0.36, 1.00),
        )
        shape = self.state.bar_shape
        lw = max(1.4, min(18.0, min(w, h) * 0.016))

        for energy, span, pal_t, fill_alpha, stroke_alpha in rings:
            scale = max(0.14, min(1.0, 0.22 + 0.78 * energy))
            rw = half_w * span * scale
            rh = half_h * span * scale
            rect = QRectF(cx - rw, cy - rh, rw * 2.0, rh * 2.0)

            fill_c = self._color_at(pal_t, 0.60, fill_alpha)
            edge_c = self._color_at(pal_t, 1.0, stroke_alpha)

            painter.setBrush(fill_c)
            painter.setPen(QPen(edge_c, lw))
            if shape == "Rect":
                painter.drawRect(rect)
            elif shape == "Rounded":
                r = min(rw, rh) * 0.28
                painter.drawRoundedRect(rect, r, r)
            elif shape == "Capsule":
                painter.drawEllipse(rect)
            elif shape == "Triangle":
                painter.drawPolygon(
                    QPolygonF(
                        [
                            QPointF(cx, rect.top()),
                            QPointF(rect.right(), rect.bottom()),
                            QPointF(rect.left(), rect.bottom()),
                        ]
                    )
                )
            else:
                # Diamond (default signature shape)
                painter.drawPolygon(
                    QPolygonF(
                        [
                            QPointF(cx, rect.top()),
                            QPointF(rect.right(), cy),
                            QPointF(cx, rect.bottom()),
                            QPointF(rect.left(), cy),
                        ]
                    )
                )

        # Corner / apex accent ticks in peak color
        if self.state.peak_caps and pk_top > 0.03:
            pk_c = self._peak_color(0.95)
            tk = max(2.0, min(24.0, min(w, h) * 0.022)) * (1.0 + 0.35 * self._beat_pulse)
            ext = max(0.22, min(1.0, 0.22 + 0.78 * pk_top))
            rx, ry = half_w * 0.96 * ext, half_h * 0.96 * ext
            for px, py in ((cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)):
                self._draw_cap_shape(
                    painter,
                    QRectF(px - tk * 0.5, py - tk * 0.5, tk, tk),
                    pk_c,
                    "Diamond" if shape == "Rect" else shape,
                )

    def _render_starburst(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        peaks: np.ndarray,
        bass: float,
    ) -> None:
        """Rotating radial constellation starburst with shaped tapered spokes and glowing core."""
        n = int(levels.shape[0])
        if n <= 0:
            return
        cx, cy = w * 0.5, h * 0.5
        min_dim = min(w, h)
        core_r = max(2.0, min_dim * (0.07 + 0.05 * min(1.0, max(0.0, bass)) + 0.045 * self._beat_pulse))
        max_len = max(4.0, min_dim * (0.42 + 0.12 * self._beat_pulse))
        rot = self._phase * 0.22
        two_pi = 2.0 * math.pi
        shape = self.state.bar_shape
        half_w = max(1.0, min(16.0, (two_pi * core_r) / max(n, 1) * 0.75))

        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            ang = (i / n) * two_pi + rot
            cos_a = math.cos(ang)
            sin_a = math.sin(ang)
            lv = float(levels[i])
            t = self._band_t(i, n)
            if lv > 0.004:
                r0 = core_r * 0.85
                r1 = core_r + lv * max_len
                c = self._color_at(t, 0.95, 0.95)
                if shape in ("Rect", "Capsule", "Rounded"):
                    pen = QPen(
                        c,
                        max(1.2, half_w * 1.3),
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap if shape != "Rect" else Qt.PenCapStyle.FlatCap,
                    )
                    painter.setPen(pen)
                    painter.drawLine(
                        QPointF(cx + cos_a * r0, cy + sin_a * r0),
                        QPointF(cx + cos_a * r1, cy + sin_a * r1),
                    )
                    painter.setPen(Qt.PenStyle.NoPen)
                else:
                    # Tapered Diamond / Triangle star ray polygon
                    px_perp, py_perp = -sin_a * half_w, cos_a * half_w
                    r_mid = r0 + (r1 - r0) * (0.45 if shape == "Diamond" else 0.12)
                    painter.setBrush(c)
                    painter.drawPolygon(
                        QPolygonF(
                            [
                                QPointF(cx + cos_a * r0, cy + sin_a * r0),
                                QPointF(cx + cos_a * r_mid + px_perp, cy + sin_a * r_mid + py_perp),
                                QPointF(cx + cos_a * r1, cy + sin_a * r1),
                                QPointF(cx + cos_a * r_mid - px_perp, cy + sin_a * r_mid - py_perp),
                            ]
                        )
                    )

            if self.state.peak_caps and i < peaks.shape[0]:
                pk = float(peaks[i])
                if pk > 0.02:
                    rp = core_r + pk * max_len + 2.5
                    tip = max(2.0, half_w * 1.45)
                    self._draw_cap_shape(
                        painter,
                        QRectF(cx + cos_a * rp - tip * 0.5, cy + sin_a * rp - tip * 0.5, tip, tip),
                        self._peak_color(1.0),
                        "Diamond" if shape == "Rect" else shape,
                    )

        # Glowing core node in peak color
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._peak_color(0.95))
        painter.drawEllipse(QPointF(cx, cy), core_r * 0.72, core_r * 0.72)

    def _render_ismenia(
        self,
        painter: QPainter,
        w: float,
        h: float,
        raw_wave: np.ndarray,
    ) -> None:
        """Stage I: Ismenia — raw unsmoothed jagged transient waveform (#CBD5E1)."""
        wn = int(raw_wave.shape[0])
        if wn < 2:
            return
        pad = float(min(int(self.state.edge_pad), max(0, int((min(w, h) - 4) // 2))))
        usable_w = max(1.0, w - 2.0 * pad)
        mid_y = h * 0.5
        amp = max(2.0, (h - 2.0 * pad) * 0.45)

        # Faint calibration zero-crossing hairline
        painter.setPen(QPen(self._color_at(0.2, 0.35, 0.30), 1.0))
        painter.drawLine(QPointF(pad, mid_y), QPointF(pad + usable_w, mid_y))

        path = QPainterPath()
        for i in range(wn):
            px = pad + (i / (wn - 1)) * usable_w
            py = mid_y - float(np.clip(raw_wave[i], -1.0, 1.0)) * amp
            if i == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)

        lw = 1.0 if h <= 64 else max(1.2, min(4.0, h * 0.004))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self._color_at(0.5, 1.0, 1.0), lw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
        painter.drawPath(path)

    def _render_five_sparti(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        peaks: np.ndarray,
        peak_alpha: np.ndarray | None,
    ) -> None:
        """Stage II: Five Sparti — 5 architectural gold pillars + crimson spear-tip caps."""
        if levels.size == 0:
            return
        if levels.size == 5:
            lv5 = levels
            pk5 = peaks if peaks.size == 5 else levels
            pa5 = peak_alpha if (peak_alpha is not None and peak_alpha.size == 5) else np.ones(5, dtype=np.float32)
        else:
            edges = np.linspace(0, levels.size, 6, dtype=int)
            lv5 = np.array([float(np.max(levels[edges[i]:max(edges[i]+1, edges[i+1])])) for i in range(5)], dtype=np.float32)
            pk5 = np.array([float(np.max(peaks[edges[i]:max(edges[i]+1, edges[i+1])])) if peaks.size >= levels.size else lv5[i] for i in range(5)], dtype=np.float32)
            pa5 = np.ones(5, dtype=np.float32)

        pad_x = max(float(self.state.edge_pad), w * 0.08)
        pad_y = max(float(self.state.edge_pad), h * 0.08 if h > 48 else 2.0)
        usable_w = max(10.0, w - 2.0 * pad_x)
        usable_h = max(4.0, h - 2.0 * pad_y)
        base_y = h - pad_y

        # Centered architectural spacing: pillar occupies ~54% of each column pitch
        slot_w = usable_w / 5.0
        pillar_w = max(3.0, min(slot_w * 0.56, h * 0.55 if w > h * 4 else slot_w * 0.56))
        spear_h = max(3.0, min(pillar_w * 0.72, usable_h * 0.16))

        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(5):
            cx = pad_x + (i + 0.5) * slot_w
            x = cx - pillar_w * 0.5
            lv = float(lv5[i])
            if lv > 0.004:
                bh = max(2.0, lv * usable_h)
                y = base_y - bh
                grad = QLinearGradient(cx, base_y, cx, y)
                grad.setColorAt(0.0, self._color_at(0.0, 0.55, 0.95))
                grad.setColorAt(0.55, self._color_at(0.5, 0.95, 1.0))
                grad.setColorAt(1.0, self._color_at(1.0, 1.0, 1.0))
                painter.fillRect(QRectF(x, y, pillar_w, bh), grad)
                # Subtle fluted inner rib line on tall pillars
                if pillar_w >= 14.0:
                    painter.fillRect(QRectF(cx - 1.0, y, 2.0, bh), QColor(255, 255, 255, int(round(36 * self.state.eq_opacity))))

            # Crimson spear-tip peak hold cap
            pk = float(pk5[i])
            pa = float(pa5[i])
            if pk > 0.008 and pa > 0.02:
                tip_base_y = max(pad_y + spear_h, base_y - pk * usable_h)
                tip_poly = QPolygonF(
                    [
                        QPointF(cx, tip_base_y - spear_h),
                        QPointF(x + pillar_w * 1.08, tip_base_y),
                        QPointF(x - pillar_w * 0.08, tip_base_y),
                    ]
                )
                painter.setBrush(self._peak_color(pa))
                painter.drawPolygon(tip_poly)

    def _render_concord(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        levels_slow: np.ndarray,
    ) -> None:
        """Stage III: Concord — vertically mirrored fast crimson upper vs. slow gold lower."""
        n = int(levels.shape[0])
        if n < 2:
            return
        slow = levels_slow if levels_slow.shape[0] == n else levels
        pad = float(min(int(self.state.edge_pad), max(0, int((min(w, h) - 4) // 2))))
        usable_w = max(1.0, w - 2.0 * pad)
        mid_y = h * 0.5
        half_h = max(2.0, (h - 2.0 * pad) * 0.46)

        def _build_filled(vals: np.ndarray, sign: float) -> tuple[QPainterPath, QPainterPath]:
            pts = [QPointF(pad + (i / (n - 1)) * usable_w, mid_y + sign * float(vals[i]) * half_h) for i in range(n)]
            crest = QPainterPath(pts[0])
            for i in range(1, n):
                prev = pts[i - 1]
                curr = pts[i]
                mid = QPointF((prev.x() + curr.x()) * 0.5, (prev.y() + curr.y()) * 0.5)
                crest.quadTo(prev, mid)
            crest.lineTo(pts[-1])
            filled = QPainterPath(crest)
            filled.lineTo(pts[-1].x(), mid_y)
            filled.lineTo(pts[0].x(), mid_y)
            filled.closeSubpath()
            return crest, filled

        up_slow_crest, up_slow_fill = _build_filled(slow, -1.0)
        up_fast_crest, up_fast_fill = _build_filled(levels, -1.0)
        dn_slow_crest, dn_slow_fill = _build_filled(slow, 1.0)

        lw = 1.1 if h <= 64 else max(1.6, min(6.0, h * 0.006))

        # Lower foundation: Aphrodite Gold (_color_at(0.0)) slow envelope
        g_dn = QLinearGradient(0.0, mid_y, 0.0, mid_y + half_h)
        g_dn.setColorAt(0.0, self._color_at(0.0, 0.50, 0.58))
        g_dn.setColorAt(1.0, self._color_at(0.0, 0.95, 0.88))
        painter.fillPath(dn_slow_fill, g_dn)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self._color_at(0.0, 1.0, 0.98), lw))
        painter.drawPath(dn_slow_crest)

        # Upper ghost of slow gold foundation behind fast crimson transients
        painter.fillPath(up_slow_fill, self._color_at(0.0, 0.45, 0.24))
        _ = up_slow_crest

        # Upper fast transients: Ares Crimson (_color_at(1.0)) punching through
        g_up = QLinearGradient(0.0, mid_y, 0.0, mid_y - half_h)
        g_up.setColorAt(0.0, self._color_at(1.0, 0.45, 0.52))
        g_up.setColorAt(1.0, self._color_at(1.0, 1.0, 0.92))
        painter.fillPath(up_fast_fill, g_up)
        painter.setPen(QPen(self._color_at(1.0, 1.0, 1.0), lw))
        painter.drawPath(up_fast_crest)

        # Razor-sharp horizontal centerline
        painter.setPen(QPen(self._peak_color(0.95), 1.0 if h <= 64 else 1.5))
        painter.drawLine(QPointF(pad, mid_y), QPointF(pad + usable_w, mid_y))

    def _render_amphisbaena(
        self,
        painter: QPainter,
        w: float,
        h: float,
        levels: np.ndarray,
        peaks: np.ndarray,
        bass: float,
        overload: float,
    ) -> None:
        """Stage IV: Amphisbaena — 360° emerald ring shifting crimson + glitch/sparks on overload."""
        n = int(levels.shape[0])
        if n < 3:
            return
        ov = max(0.0, min(1.0, float(overload)))
        ultra_wide = w > h * 3.0
        min_dim = min(w, h)
        cx = w * (0.5 if not ultra_wide else 0.5)
        cy = h * 0.5
        base_r = min_dim * (0.21 + 0.06 * min(1.0, max(0.0, bass)))
        max_len = min_dim * 0.25
        two_pi = 2.0 * math.pi

        # Morph smoothly from emerald (_color_at(0.0)) to crimson (_color_at(1.0)) as overload rises
        c_em = self._color_at(0.0, 1.0, 1.0)
        c_cr = self._color_at(1.0, 1.0, 1.0)
        morphed = QColor(
            int(round(c_em.red() + (c_cr.red() - c_em.red()) * ov)),
            int(round(c_em.green() + (c_cr.green() - c_em.green()) * ov)),
            int(round(c_em.blue() + (c_cr.blue() - c_em.blue()) * ov)),
            c_em.alpha(),
        )
        glow_c = QColor(morphed.red(), morphed.green(), morphed.blue(), int(round(morphed.alpha() * (0.22 + 0.35 * ov))))

        # Subtle outer halo on overload (photosensitivity-safe, no full-screen flash)
        ring_w = max(1.4, min(14.0, min_dim * 0.015))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if ov > 0.05:
            painter.setPen(QPen(glow_c, ring_w * (2.6 + 2.2 * ov)))
            painter.drawEllipse(QPointF(cx, cy), base_r, base_r)

        painter.setPen(QPen(morphed, ring_w))
        painter.drawEllipse(QPointF(cx, cy), base_r, base_r)

        # Bounded photosensitivity-safe angular slice glitch jitter strictly proportional to overload
        stroke_w = max(1.0, min(14.0, (two_pi * base_r) / max(n, 1) * 0.56))
        for i in range(n):
            ang = (i / n) * two_pi - math.pi * 0.5
            jitter_r = 0.0
            if ov > 0.05 and (i % 5 == 0):
                jitter_r = math.sin(self._phase * 4.5 + i * 2.3) * max_len * 0.18 * ov
            cos_a, sin_a = math.cos(ang), math.sin(ang)
            lv = float(levels[i])
            if lv > 0.004 or abs(jitter_r) > 0.5:
                r0 = max(2.0, base_r + 1.5 + jitter_r * 0.4)
                r1 = max(r0 + 1.0, base_r + 1.5 + lv * max_len + jitter_r)
                painter.setPen(QPen(morphed, stroke_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(QPointF(cx + cos_a * r0, cy + sin_a * r0), QPointF(cx + cos_a * r1, cy + sin_a * r1))

            if self.state.peak_caps and i < peaks.shape[0]:
                pk = float(peaks[i])
                if pk > 0.03:
                    rp = base_r + 3.0 + pk * max_len + jitter_r
                    painter.setPen(QPen(self._peak_color(0.9 if ov > 0.1 else 0.55), max(1.5, stroke_w * 0.65)))
                    painter.drawPoint(QPointF(cx + cos_a * rp, cy + sin_a * rp))

        # Pooled spark particles erupting outward (horizontally stretched on ultra-wide ribbons)
        painter.setPen(Qt.PenStyle.NoPen)
        sx_scale = (w * 0.48) if ultra_wide else min_dim
        sy_scale = min_dim
        spark_r = max(1.2, min(5.5, min_dim * 0.011))
        for p_idx in range(64):
            life = float(self._sparks[p_idx, 4])
            if life > 0.02:
                px = cx + float(self._sparks[p_idx, 0]) * sx_scale
                py = cy + float(self._sparks[p_idx, 1]) * sy_scale
                sc = QColor(c_cr.red(), c_cr.green(), c_cr.blue(), int(round(c_cr.alpha() * life)))
                painter.setBrush(sc)
                painter.drawEllipse(QPointF(px, py), spark_r * (0.5 + 0.7 * life), spark_r * (0.5 + 0.7 * life))

    def _render_elysium(
        self,
        painter: QPainter,
        w: float,
        h: float,
        smooth_wave: np.ndarray,
    ) -> None:
        """Stage V: Elysium — twin inverted, phase-offset luminous coils (Gold + Emerald)."""
        wn = int(smooth_wave.shape[0])
        if wn < 4:
            return
        pad = float(min(int(self.state.edge_pad), max(0, int((min(w, h) - 4) // 2))))
        usable_w = max(1.0, w - 2.0 * pad)
        mid_y = h * 0.5
        amp = max(2.0, (h - 2.0 * pad) * 0.42)

        def _make_smooth_coil(wave_arr: np.ndarray, invert: bool, shift: int) -> QPainterPath:
            shifted = np.roll(wave_arr, shift) if shift != 0 else wave_arr
            sign = -1.0 if invert else 1.0
            pts: list[QPointF] = []
            step = max(1, wn // 96)
            idxs = list(range(0, wn, step))
            if idxs[-1] != wn - 1:
                idxs.append(wn - 1)
            for k, i in enumerate(idxs):
                u = i / float(wn - 1)
                env = math.sin(math.pi * u)  # Soft tapered edges like energy coils
                px = pad + u * usable_w
                py = mid_y - sign * float(np.clip(shifted[i], -1.0, 1.0)) * amp * (0.25 + 0.75 * env)
                pts.append(QPointF(px, py))
            path = QPainterPath(pts[0])
            for k in range(1, len(pts)):
                prev = pts[k - 1]
                curr = pts[k]
                mid = QPointF((prev.x() + curr.x()) * 0.5, (prev.y() + curr.y()) * 0.5)
                path.quadTo(prev, mid)
            path.lineTo(pts[-1])
            return path

        coil_gold = _make_smooth_coil(smooth_wave, invert=False, shift=0)
        coil_em = _make_smooth_coil(smooth_wave, invert=True, shift=max(4, wn // 14))

        base_lw = 1.4 if h <= 64 else max(2.0, min(10.0, h * 0.0085))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # 3-pass soft luminous bloom for both intertwined coils
        for path, pal_t in ((coil_gold, 0.0), (coil_em, 1.0)):
            painter.setPen(QPen(self._color_at(pal_t, 0.65, 0.16), base_lw * 5.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)
            painter.setPen(QPen(self._color_at(pal_t, 0.85, 0.36), base_lw * 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)
            painter.setPen(QPen(self._color_at(pal_t, 1.0, 1.0), base_lw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)

    def _render_emblem_watermark(self, painter: QPainter, w: float, h: float) -> None:
        """Optional dvLED-safe Standby / Idle Emblem using custom logo or #000000-floor/alpha asset."""
        img: QImage | None = None
        raw_custom = str(getattr(self.state, "custom_logo_path", "") or "").strip()
        if raw_custom:
            custom_p = resolve_bg_image_path(raw_custom, self._app_root)
            if custom_p is not None and custom_p.is_file():
                key = f"custom:{custom_p}"
                if self._watermark_img_cache is None or self._watermark_img_cache[0] != key:
                    if custom_p.suffix.lower() == ".svg":
                        from app.ui.icons import render_brand_pixmap

                        loaded = render_brand_pixmap(512, custom_path=custom_p).toImage()
                    else:
                        loaded = QImage(str(custom_p))
                    if not loaded.isNull():
                        self._watermark_img_cache = (key, loaded)
                if self._watermark_img_cache is not None and self._watermark_img_cache[0] == key:
                    img = self._watermark_img_cache[1]

        variant = "black" if self.state.bg_mode == "Black" else "alpha"
        if img is None:
            img = self._asset_loader.get_image("emblem", variant=variant)
        if img is None:
            img = self._asset_loader.get_image("emblem", variant="alpha")
        if img is None or img.isNull():
            # Fallback to legacy mythic_pack dict if provided without loader manifest
            asset = self._mythic_pack.get("emblem_black" if variant == "black" else "emblem_alpha")
            if asset is None:
                asset = self._mythic_pack.get("emblem_alpha")
            if asset is None or not Path(asset).is_file():
                return
            key = str(Path(asset))
            if self._watermark_img_cache is None or self._watermark_img_cache[0] != key:
                loaded = QImage(key)
                if loaded.isNull():
                    return
                self._watermark_img_cache = (key, loaded)
            img = self._watermark_img_cache[1]

        s = self.state
        eff_dim = max(0.05, min(1.0, float(s.dimmer))) ** max(1.0, float(s.led_gamma))
        eff_op = max(0.05, min(1.0, float(s.eq_opacity)))
        if not self._audio_active:
            # Standby / Idle mode: crisp centered emblem scaled cleanly from physical output size
            side = max(16.0, min(w, h) * (0.62 if min(w, h) <= 96 else 0.42))
            tx = (w - side) * 0.5
            ty = (h - side) * 0.5
            alpha = eff_dim * eff_op * 0.85
        else:
            # Active audio mode: restrained corner badge
            side = max(14.0, min(w, h) * 0.14)
            margin = max(4.0, min(w, h) * 0.04)
            tx = w - side - margin
            ty = h - side - margin
            alpha = eff_dim * eff_op * 0.55

        target = QRectF(tx, ty, side, side)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(max(0.02, min(1.0, alpha)))
        painter.drawImage(target, img)
        painter.restore()

    def _render_clock(
        self,
        painter: QPainter,
        w: float,
        h: float,
        clock_alpha: float,
        now_dt: datetime | None = None,
    ) -> None:
        """Render one of the 5 high-precision offline desktop clock styles."""
        s = self.state
        cs = s.clock
        dt_now = now_dt if now_dt is not None else datetime.now()
        eff_dim = max(0.05, min(1.0, float(s.dimmer)))
        eff_a = max(0.0, min(1.0, float(clock_alpha) * float(s.eq_opacity)))
        if eff_a <= 0.01:
            return

        if cs.use_24h:
            time_str = dt_now.strftime("%H:%M:%S" if cs.show_seconds else "%H:%M")
            ampm = ""
        else:
            hr12 = dt_now.hour % 12 or 12
            if cs.show_seconds:
                time_str = f"{hr12:02d}:{dt_now.minute:02d}:{dt_now.second:02d}"
            else:
                time_str = f"{hr12:02d}:{dt_now.minute:02d}"
            ampm = "AM" if dt_now.hour < 12 else "PM"

        date_str = (
            dt_now.strftime("%a · %b %d, %Y").upper()
            if (w >= 260 and h >= 72)
            else dt_now.strftime("%b %d").upper()
        )
        fg = sample_hex_color(cs.color, eff_dim, eff_a, gamma=s.led_gamma)
        fg_dim = sample_hex_color(cs.color, eff_dim * 0.62, eff_a * 0.78, gamma=s.led_gamma)
        sh = QColor(0, 0, 0, int(round(190.0 * eff_a)))

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        style = cs.style
        if style == "retro_vfd":
            chars = len(time_str)
            # Fit cleanly inside width & height for 128x32 up to 4K
            est_w_ratio = max(1.0, chars * 0.68 - 0.14)
            dh = min(h * 0.68, (w * 0.86) / est_w_ratio)
            if ampm and w >= 180 and h >= 44:
                dh = min(dh, (w * 0.74) / est_w_ratio)
            dh = max(10.0, dh)
            ghost_c = sample_hex_color(cs.color, eff_dim * 0.25, eff_a * 0.10, gamma=s.led_gamma)
            glow_c = sample_hex_color(cs.color, eff_dim, eff_a * 0.18, gamma=s.led_gamma)
            cx_clock = w * (0.45 if (ampm and w >= 180 and h >= 44) else 0.5)
            _draw_seven_seg_string(painter, time_str, cx_clock, h * 0.5, dh, fg, ghost_c, glow_c)
            if ampm and w >= 180 and h >= 44:
                f_ap = QFont("Consolas")
                f_ap.setBold(True)
                f_ap.setPixelSize(max(8, int(round(dh * 0.28))))
                painter.setFont(f_ap)
                painter.setPen(fg_dim)
                painter.drawText(
                    QRectF(w * 0.80, h * 0.5 - dh * 0.42, w * 0.16, dh * 0.84),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                    ampm,
                )

        elif style == "clock_date":
            has_date_room = h >= 36
            display_time = time_str if not ampm or w < 180 else f"{time_str} {ampm}"
            t_px = max(10.0, min(h * (0.48 if has_date_room else 0.68), (w * 0.86) / max(3.5, len(display_time) * 0.60)))
            ft = QFont("Consolas")
            ft.setBold(True)
            ft.setPixelSize(int(round(t_px)))
            painter.setFont(ft)
            time_rect = QRectF(0.0, h * (0.08 if has_date_room else 0.0), w, h * (0.58 if has_date_room else 1.0))
            painter.setPen(sh)
            painter.drawText(time_rect.translated(max(1.0, t_px * 0.04), max(1.0, t_px * 0.05)), Qt.AlignmentFlag.AlignCenter, display_time)
            painter.setPen(fg)
            painter.drawText(time_rect, Qt.AlignmentFlag.AlignCenter, display_time)
            if has_date_room:
                d_px = max(7.0, min(t_px * 0.34, h * 0.20, (w * 0.88) / max(4.0, len(date_str) * 0.64)))
                fd = QFont("Consolas")
                fd.setWeight(QFont.Weight.DemiBold)
                fd.setPixelSize(int(round(d_px)))
                painter.setFont(fd)
                date_rect = QRectF(0.0, h * 0.64, w, h * 0.28)
                painter.setPen(sh)
                painter.drawText(date_rect.translated(1.0, 1.0), Qt.AlignmentFlag.AlignCenter, date_str)
                painter.setPen(fg_dim)
                painter.drawText(date_rect, Qt.AlignmentFlag.AlignCenter, date_str)

        elif style == "clock_mini_spec":
            # Time in upper region (or left on ultra-wide banners), compact mini spectrum beside/below
            ultra_wide = w > h * 3.2
            display_time = time_str if not ampm or (w < 190 and not ultra_wide) else f"{time_str} {ampm}"
            if ultra_wide:
                t_area = QRectF(w * 0.04, 0.0, w * 0.44, h)
                spec_rect = QRectF(w * 0.52, h * 0.16, w * 0.44, h * 0.68)
            else:
                t_area = QRectF(w * 0.04, h * 0.06, w * 0.92, h * 0.52)
                spec_rect = QRectF(w * 0.08, h * 0.64, w * 0.84, h * 0.28)

            t_px = max(10.0, min(t_area.height() * 0.72, (t_area.width() * 0.92) / max(3.5, len(display_time) * 0.62)))
            ft = QFont("Consolas")
            ft.setBold(True)
            ft.setPixelSize(int(round(t_px)))
            painter.setFont(ft)
            painter.setPen(sh)
            painter.drawText(t_area.translated(max(1.0, t_px * 0.04), max(1.0, t_px * 0.05)), Qt.AlignmentFlag.AlignCenter, display_time)
            painter.setPen(fg)
            painter.drawText(t_area, Qt.AlignmentFlag.AlignCenter, display_time)

            lv = self._levels
            m_count = min(24, max(10, int(spec_rect.width() / 8.0)))
            if lv.size > 0 and spec_rect.height() >= 6.0:
                edges = np.linspace(0, lv.size, m_count + 1, dtype=int)
                slot_w = spec_rect.width() / float(m_count)
                gap = max(1.0, slot_w * 0.22)
                bw = max(1.0, slot_w - gap)
                painter.setPen(Qt.PenStyle.NoPen)
                for i in range(m_count):
                    a = int(edges[i])
                    b = max(a + 1, int(edges[i + 1]))
                    val = float(np.max(lv[a:b]))
                    bh = max(2.0 if val < 0.02 else 2.0, val * spec_rect.height())
                    bx = spec_rect.left() + i * slot_w
                    by = spec_rect.bottom() - bh
                    bc = sample_hex_color(cs.color, eff_dim * (0.42 + 0.58 * val), eff_a * (0.45 + 0.55 * val), gamma=s.led_gamma)
                    painter.fillRect(QRectF(bx, by, bw, bh), bc)

        elif style == "analog_minimal":
            ultra_wide = w > h * 3.0
            if ultra_wide:
                r = max(8.0, h * 0.42)
                cx = max(r + 6.0, w * 0.24)
                cy = h * 0.5
            else:
                r = max(8.0, min(w, h) * 0.40)
                cx = w * 0.5
                cy = h * 0.5

            ring_w = max(1.2, r * 0.045)
            painter.setBrush(QColor(0, 0, 0, int(round(90.0 * eff_a))))
            painter.setPen(QPen(fg_dim, ring_w))
            painter.drawEllipse(QPointF(cx, cy), r, r)

            # Hour ticks (major ticks at 12, 3, 6, 9)
            for idx in range(12):
                ang = (idx / 12.0) * 2.0 * math.pi - math.pi * 0.5
                is_major = idx % 3 == 0
                r_in = r * (0.76 if is_major else 0.85)
                r_out = r * 0.93
                painter.setPen(QPen(fg if is_major else fg_dim, max(1.0, r * (0.04 if is_major else 0.02))))
                painter.drawLine(
                    QPointF(cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in),
                    QPointF(cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out),
                )

            sec_f = float(dt_now.second) + float(dt_now.microsecond) * 1e-6
            min_f = float(dt_now.minute) + sec_f / 60.0
            hr_f = float(dt_now.hour % 12) + min_f / 60.0

            def _draw_hand(frac: float, length: float, width_px: float, color: QColor) -> None:
                ang = frac * 2.0 * math.pi - math.pi * 0.5
                painter.setPen(QPen(color, max(1.0, width_px), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(QPointF(cx, cy), QPointF(cx + math.cos(ang) * length, cy + math.sin(ang) * length))

            _draw_hand(hr_f / 12.0, r * 0.52, r * 0.068, fg)
            _draw_hand(min_f / 60.0, r * 0.74, r * 0.046, fg)
            if cs.show_seconds:
                sec_c = self._peak_color(eff_a)
                _draw_hand(sec_f / 60.0, r * 0.82, r * 0.024, sec_c)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fg)
            painter.drawEllipse(QPointF(cx, cy), max(1.5, r * 0.055), max(1.5, r * 0.055))

            if ultra_wide:
                display_time = time_str if not ampm else f"{time_str} {ampm}"
                t_area = QRectF(cx + r + w * 0.04, 0.0, w - (cx + r + w * 0.08), h)
                t_px = max(10.0, min(h * 0.58, (t_area.width() * 0.90) / max(3.5, len(display_time) * 0.62)))
                ft = QFont("Consolas")
                ft.setBold(True)
                ft.setPixelSize(int(round(t_px)))
                painter.setFont(ft)
                painter.setPen(sh)
                painter.drawText(t_area.translated(1.5, 1.5), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, display_time)
                painter.setPen(fg)
                painter.drawText(t_area, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, display_time)

        else:
            # "minimal_digital"
            display_time = time_str if not ampm or w < 180 else f"{time_str} {ampm}"
            t_px = max(10.0, min(h * 0.62, (w * 0.88) / max(3.5, len(display_time) * 0.62)))
            ft = QFont("Consolas")
            ft.setBold(True)
            ft.setPixelSize(int(round(t_px)))
            painter.setFont(ft)
            rect = QRectF(0.0, 0.0, w, h)
            painter.setPen(sh)
            painter.drawText(rect.translated(max(1.0, t_px * 0.04), max(1.0, t_px * 0.05)), Qt.AlignmentFlag.AlignCenter, display_time)
            painter.setPen(fg)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, display_time)

        painter.restore()

    def _render_align_grid(self, painter: QPainter, w: int, h: int) -> None:
        # Compact pixel-exact alignment pattern for low-res dvLED ribbons & ultra-wide banners
        if w <= 256 or h <= 140:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setBrush(Qt.BrushStyle.NoBrush)

            border_w = 1 if h <= 80 else 2
            border_color = QColor(255, 180, 40, 255) if getattr(self, "_same_screen_as_control", False) else QColor(0, 255, 180, 255)
            painter.setPen(QPen(border_color, float(border_w)))
            inset = border_w // 2
            painter.drawRect(inset, inset, max(0, w - border_w), max(0, h - border_w))

            # Center crosshair
            cx, cy = w // 2, h // 2
            painter.setPen(QPen(QColor(255, 255, 255, 255), 1.0))
            painter.drawLine(cx, border_w, cx, max(border_w, h - border_w - 1))
            painter.drawLine(border_w, cy, max(border_w, w - border_w - 1), cy)

            # Distinct RGBY corner markers to catch crop/mirror errors
            m = 2 if min(w, h) < 72 else max(4, min(10, min(w, h) // 12))
            painter.fillRect(0, 0, m, m, QColor(255, 0, 0, 255))                              # TL: Red
            painter.fillRect(max(0, w - m), 0, m, m, QColor(0, 255, 0, 255))                 # TR: Green
            painter.fillRect(0, max(0, h - m), m, m, QColor(0, 120, 255, 255))               # BL: Blue
            painter.fillRect(max(0, w - m), max(0, h - m), m, m, QColor(255, 255, 0, 255))   # BR: Yellow

            label = f"{w}x{h}" if w <= 320 else f"{w} x {h} @ ({self.x()}, {self.y()})"
            if getattr(self, "_same_screen_as_control", False):
                label = f"Same screen as controls · {label}"
            font_pt = 7 if h <= 48 else max(8, min(18, int(h * 0.22)))
            font = QFont("Consolas", font_pt)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(label)
            th = fm.height()
            pad_x = 4 if h <= 64 else 10
            pad_y = 2 if h <= 64 else 4
            if tw + pad_x * 2 <= w and th + pad_y * 2 <= h:
                bx = (w - tw) // 2 - pad_x
                by = (h - th) // 2 - pad_y
                painter.fillRect(bx, by, tw + pad_x * 2, th + pad_y * 2, QColor(0, 0, 0, 255))
                painter.setPen(QColor(255, 255, 255, 255))
                painter.drawText(QRect(bx, by, tw + pad_x * 2, th + pad_y * 2), Qt.AlignmentFlag.AlignCenter, label)
            return

        # Full proportional alignment grid for HD, portrait totems, QHD, and 4K displays
        min_dim = float(min(w, h))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        dash_w = max(1.0, min(4.0, min_dim * 0.0014))
        grid_pen = QPen(QColor(0, 220, 255, 255), dash_w, Qt.PenStyle.DashLine)
        painter.setPen(grid_pen)
        for frac in (0.25, 0.5, 0.75):
            painter.drawLine(QPointF(w * frac, 0.0), QPointF(w * frac, float(h)))
            painter.drawLine(QPointF(0.0, h * frac), QPointF(float(w), h * frac))

        border_w = max(3.0, min(10.0, min_dim * 0.004))
        border_color = QColor(255, 180, 40, 255) if getattr(self, "_same_screen_as_control", False) else QColor(0, 255, 180, 255)
        painter.setPen(QPen(border_color, border_w))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        half_b = border_w * 0.5
        painter.drawRect(QRectF(half_b, half_b, max(1.0, w - border_w), max(1.0, h - border_w)))

        cx, cy = w * 0.5, h * 0.5
        cross_half = max(24.0, min(90.0, min_dim * 0.04))
        cross_w = max(2.0, min(6.0, min_dim * 0.0025))
        painter.setPen(QPen(QColor(255, 70, 70, 255), cross_w))
        painter.drawLine(QPointF(cx - cross_half, cy), QPointF(cx + cross_half, cy))
        painter.drawLine(QPointF(cx, cy - cross_half), QPointF(cx, cy + cross_half))

        tick_w = max(3.0, min(10.0, min_dim * 0.004))
        painter.setPen(QPen(QColor(255, 220, 0, 255), tick_w))
        tick = max(28.0, min(120.0, min_dim * 0.075))
        off = max(2.0, half_b)
        for x0, dx in ((off, tick), (w - off, -tick)):
            for y0, dy in ((off, tick), (h - off, -tick)):
                painter.drawLine(QPointF(x0, y0), QPointF(x0 + dx, y0))
                painter.drawLine(QPointF(x0, y0), QPointF(x0, y0 + dy))

        label = f"{w} x {h} @ ({self.x()}, {self.y()})"
        if getattr(self, "_same_screen_as_control", False):
            label = f"Same screen as controls · {label}"
        font_pt = max(11, min(48, int(min_dim * 0.036)))
        font = QFont("Consolas", font_pt)
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        pad_x = max(14, int(font_pt * 0.85))
        pad_y = max(8, int(font_pt * 0.45))
        tw = fm.horizontalAdvance(label) + pad_x * 2
        th = fm.height() + pad_y * 2
        box = QRectF(
            cx - tw * 0.5,
            max(12.0, cy + cross_half * 1.15 if h > 220 else cy - th * 0.5),
            tw,
            th,
        )
        painter.fillRect(box, QColor(0, 0, 0, 255))
        painter.setPen(QPen(QColor(0, 255, 180, 255), max(1.5, border_w * 0.5)))
        painter.drawRect(box)
        painter.setPen(QColor(255, 255, 255, 255))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)


class BlackCurtainWindow(QWidget):
    """Opaque #000000 backdrop hiding wallpaper/taskbar behind a dedicated output screen."""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("Harmonia Black Curtain")
        # Deliberately omit Qt.WindowType.Tool per dvLED output discipline
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setCursor(Qt.CursorShape.BlankCursor)

    def set_ring_buffer(self, ring_buffer) -> None:
        self._ring_buffer = ring_buffer

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self.state.mode == "SPAN / Lab" and self.width() > 40 and self.height() > 40:
            w, h = float(self.width()), float(self.height())
            pad_l = max(36.0, w * 0.045)
            pad_r = max(14.0, w * 0.018)
            pad_t = max(26.0, h * 0.055)
            pad_b = max(24.0, h * 0.065)
            pw = max(1.0, w - pad_l - pad_r)
            ph = max(1.0, h - pad_t - pad_b)
            pos = event.position()
            nx = max(0.0, min(1.0, (pos.x() - pad_l) / pw))
            ny = max(0.0, min(1.0, (pos.y() - pad_t) / ph))
            setattr(self.state, "_span_hover_norm", (nx, ny))
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if getattr(self.state, "_span_hover_norm", None) is not None:
            setattr(self.state, "_span_hover_norm", None)
            self.update()
        super().leaveEvent(event)

    def reset_vu_session_peak(self) -> None:
        self._frame_analyzer.reset_session_peak()
        self._span_processor.reset_peak_hold()
        if self._audio_frame is not None:
            self._audio_frame.session_peak_db = -60.0
            self._audio_frame.vu_session_norm = 0.0
            self._audio_frame.span_data = None
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 255))
        painter.end()

    def set_same_screen_safe(self, same_screen: bool) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | (Qt.WindowType.WindowTransparentForInput)
            | (Qt.WindowType.WindowStaysOnTopHint if not same_screen else Qt.WindowType.NoDropShadowWindowHint)
        )
        if same_screen:
            self.hide()
        else:
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

    def apply_monitor_geometry(self, rect: QRect) -> None:
        self.setGeometry(rect)
        self.update()


class _SimulatorCanvasWidget(QWidget):
    """Aspect-preserving virtual-resolution mirror of OutputWindow.render_canvas."""

    def __init__(self, output_window: OutputWindow) -> None:
        super().__init__()
        self._output = output_window
        self._sim_w = 128
        self._sim_h = 64
        self._image: QImage | None = None
        self.setMinimumSize(320, 180)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_virtual_size(self, w: int, h: int) -> None:
        self._sim_w = max(16, min(4096, int(w)))
        self._sim_h = max(16, min(4096, int(h)))
        self.refresh()

    def refresh(self) -> None:
        img = QImage(self._sim_w, self._sim_h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        self._output.render_canvas(p, self._sim_w, self._sim_h, logical_ref_h=self._sim_h)
        p.end()
        self._image = img
        self.update()

    def set_ring_buffer(self, ring_buffer) -> None:
        self._ring_buffer = ring_buffer

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self.state.mode == "SPAN / Lab" and self.width() > 40 and self.height() > 40:
            w, h = float(self.width()), float(self.height())
            pad_l = max(36.0, w * 0.045)
            pad_r = max(14.0, w * 0.018)
            pad_t = max(26.0, h * 0.055)
            pad_b = max(24.0, h * 0.065)
            pw = max(1.0, w - pad_l - pad_r)
            ph = max(1.0, h - pad_t - pad_b)
            pos = event.position()
            nx = max(0.0, min(1.0, (pos.x() - pad_l) / pw))
            ny = max(0.0, min(1.0, (pos.y() - pad_t) / ph))
            setattr(self.state, "_span_hover_norm", (nx, ny))
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if getattr(self.state, "_span_hover_norm", None) is not None:
            setattr(self.state, "_span_hover_norm", None)
            self.update()
        super().leaveEvent(event)

    def reset_vu_session_peak(self) -> None:
        self._frame_analyzer.reset_session_peak()
        self._span_processor.reset_peak_hold()
        if self._audio_frame is not None:
            self._audio_frame.session_peak_db = -60.0
            self._audio_frame.vu_session_norm = 0.0
            self._audio_frame.span_data = None
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#06090F"))
        if self._image is None or self._image.isNull():
            painter.end()
            return

        avail_w = max(1.0, float(self.width() - 24))
        avail_h = max(1.0, float(self.height() - 24))
        scale = min(avail_w / float(self._sim_w), avail_h / float(self._sim_h))
        draw_w = max(1.0, self._sim_w * scale)
        draw_h = max(1.0, self._sim_h * scale)
        dx = (self.width() - draw_w) * 0.5
        dy = (self.height() - draw_h) * 0.5
        target = QRectF(dx, dy, draw_w, draw_h)

        # Subtle checkerboard behind transparent pixels so alpha clearly reads
        painter.fillRect(target, QColor("#141B27"))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self._sim_w > 512)
        painter.drawImage(target, self._image)
        painter.setPen(QPen(QColor("#00E5FF"), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(target.adjusted(-0.5, -0.5, 0.5, 0.5))
        painter.end()


class SimulatorWindow(QWidget):
    """Floating resizable window to preview any virtual LED/TV resolution before wiring hardware."""

    def __init__(
        self,
        output_window: OutputWindow,
        parent: QWidget | None = None,
        on_apply_size: Callable[[int, int], None] | None = None,
    ) -> None:
        super().__init__(None)
        self._output = output_window
        self._on_apply_size_cb = on_apply_size
        self._syncing = False
        self._last_refresh_t = 0.0
        self.setWindowTitle("Harmonia — Resolution Simulator")
        self.resize(860, 520)
        self.setStyleSheet(
            "QWidget { background: #0B0F17; color: #EEF3FA; font-size: 13px; }"
            "QComboBox, QSpinBox { background: #141B27; border: 1px solid #253042; border-radius: 5px; padding: 4px 8px; }"
            "QCheckBox { spacing: 6px; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel("Preset:"))
        self.cmb_preset = QComboBox()
        for label, pw, ph in SIMULATOR_PRESETS:
            self.cmb_preset.addItem(label, (pw, ph))
        self.cmb_preset.addItem("Custom", None)
        self.cmb_preset.currentIndexChanged.connect(self._on_preset_changed)
        bar.addWidget(self.cmb_preset)

        bar.addWidget(QLabel("W:"))
        self.spn_w = QSpinBox()
        self.spn_w.setRange(16, 4096)
        self.spn_w.setValue(128)
        self.spn_w.valueChanged.connect(self._on_custom_size)
        bar.addWidget(self.spn_w)

        bar.addWidget(QLabel("H:"))
        self.spn_h = QSpinBox()
        self.spn_h.setRange(16, 4096)
        self.spn_h.setValue(64)
        self.spn_h.valueChanged.connect(self._on_custom_size)
        bar.addWidget(self.spn_h)

        self.chk_grid = QCheckBox("Alignment Guide")
        self.chk_grid.toggled.connect(self._on_toggle_grid)
        bar.addWidget(self.chk_grid)

        self.btn_apply = QPushButton("Apply to Output")
        self.btn_apply.setToolTip("Apply this simulated W × H to the live OutputWindow")
        self.btn_apply.clicked.connect(self._on_apply_clicked)
        bar.addWidget(self.btn_apply)

        bar.addStretch(1)
        self.lbl_info = QLabel("")
        self.lbl_info.setStyleSheet("color: #9AA8BC; font-family: Consolas;")
        bar.addWidget(self.lbl_info)
        root.addLayout(bar)

        self.canvas = _SimulatorCanvasWidget(output_window)
        root.addWidget(self.canvas, 1)
        self._update_info()

    def _on_apply_clicked(self) -> None:
        pw = int(self.spn_w.value())
        ph = int(self.spn_h.value())
        self._output.state.output_w = pw
        self._output.state.output_h = ph
        self._output.apply_geometry(self._output.state.output_x, self._output.state.output_y, pw, ph)
        if self._on_apply_size_cb is not None:
            self._on_apply_size_cb(pw, ph)

    def _on_preset_changed(self, idx: int) -> None:
        data = self.cmb_preset.itemData(idx)
        if not data:
            return
        pw, ph = int(data[0]), int(data[1])
        self._syncing = True
        self.spn_w.setValue(pw)
        self.spn_h.setValue(ph)
        self._syncing = False
        self.canvas.set_virtual_size(pw, ph)
        self._last_refresh_t = time.monotonic()
        self._update_info()

    def _on_custom_size(self) -> None:
        if self._syncing:
            return
        w, h = self.spn_w.value(), self.spn_h.value()
        self._syncing = True
        matched = False
        for i in range(self.cmb_preset.count() - 1):
            if self.cmb_preset.itemData(i) == (w, h):
                self.cmb_preset.setCurrentIndex(i)
                matched = True
                break
        if not matched:
            self.cmb_preset.setCurrentIndex(self.cmb_preset.count() - 1)
        self._syncing = False
        self.canvas.set_virtual_size(w, h)
        self._last_refresh_t = time.monotonic()
        self._update_info()

    def _on_toggle_grid(self, checked: bool) -> None:
        self._output.state.align_grid = bool(checked)
        self.refresh(force=True)

    def _update_info(self) -> None:
        w, h = self.spn_w.value(), self.spn_h.value()
        safe = recommended_max_bands(w, self._output.state.bar_gap)
        self.lbl_info.setText(f"{w}x{h}  ({w / max(1, h):.2f}:1)  ·  safe bands <= {safe}")

    def set_virtual_size(self, w: int, h: int) -> None:
        self.spn_w.setValue(max(16, min(4096, int(w))))
        self.spn_h.setValue(max(16, min(4096, int(h))))
        self._on_custom_size()

    def refresh(self, force: bool = False) -> bool:
        """Refresh virtual canvas with adaptive throttling for high-resolution previews."""
        if not self.isVisible() or self.isMinimized():
            return False
        now = time.monotonic()
        if not force:
            pixels = self.spn_w.value() * self.spn_h.value()
            if pixels > 1920 * 1080 and (now - self._last_refresh_t) < (1.0 / 24.0):
                return False
            if pixels > 1280 * 720 and (now - self._last_refresh_t) < (1.0 / 35.0):
                return False
        self._last_refresh_t = now
        self.chk_grid.blockSignals(True)
        self.chk_grid.setChecked(bool(self._output.state.align_grid))
        self.chk_grid.blockSignals(False)
        self._update_info()
        self.canvas.refresh()
        return True
