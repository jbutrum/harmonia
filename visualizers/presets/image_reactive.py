"""Image-Reactive visualizer presets driven by AudioFrame and Perainonta's image/slideshow folder."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

from visualizers.analyzer import AudioFrame
from visualizers.presets.base import PaletteFn, VisualizerPreset, register_preset

_SCALED_IMG_CACHE: dict[tuple[str, int, int], QImage] = {}
_PALETTE_STOP_CACHE: dict[str, list[tuple[int, int, int]]] = {}


def sample_image_palette_stops(img: QImage) -> list[tuple[int, int, int]]:
    """Sample 4 representative RGB stops sorted by luminance from an image."""
    if img.isNull():
        return [(0, 229, 255), (124, 58, 237), (224, 36, 154), (242, 185, 75)]
    thumb = img.scaled(16, 16, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    rgba = thumb.convertToFormat(QImage.Format.Format_RGBA8888)
    arr = np.frombuffer(rgba.bits(), dtype=np.uint8).reshape((-1, 4))
    rgb = arr[:, :3].astype(np.float32)
    luma = rgb[:, 0] * 0.299 + rgb[:, 1] * 0.587 + rgb[:, 2] * 0.114
    order = np.argsort(luma)
    n = len(order)
    idxs = [order[min(n - 1, int(q * n))] for q in (0.18, 0.42, 0.68, 0.90)]
    return [(int(rgb[i, 0]), int(rgb[i, 1]), int(rgb[i, 2])) for i in idxs]


def _resolve_active_image_path(state: Any) -> Path | None:
    from app.state import list_bg_slideshow_images

    raw = str(getattr(state, "bg_image_path", "") or "").strip()
    app_root = getattr(state, "_runtime_app_root", None)
    default_bg = getattr(state, "_runtime_default_bg", None)
    if default_bg is None and app_root is not None:
        cand = Path(app_root) / "assets" / "default_bg.png"
        if cand.is_file():
            default_bg = cand
    imgs = list_bg_slideshow_images(raw, app_root, default_bg)
    if not imgs:
        return None
    idx = int(getattr(state, "_runtime_slide_index", 0) or 0) % len(imgs)
    return imgs[idx]


def get_active_image_and_stops(
    state: Any,
    width: int,
    height: int,
) -> tuple[QImage | None, list[tuple[int, int, int]]]:
    path = _resolve_active_image_path(state)
    if path is None:
        return None, [(0, 229, 255), (124, 58, 237), (224, 36, 154), (242, 185, 75)]
    key_str = str(path)
    w = max(16, int(round(width)))
    h = max(16, int(round(height)))
    cache_key = (key_str, w, h)
    img = _SCALED_IMG_CACHE.get(cache_key)
    if img is None:
        raw_img = QImage(key_str)
        if raw_img.isNull():
            return None, [(0, 229, 255), (124, 58, 237), (224, 36, 154), (242, 185, 75)]
        scaled = raw_img.scaled(
            w,
            h,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        sx = max(0, (scaled.width() - w) // 2)
        sy = max(0, (scaled.height() - h) // 2)
        img = scaled.copy(sx, sy, w, h).convertToFormat(QImage.Format.Format_RGBA8888)
        if len(_SCALED_IMG_CACHE) > 24:
            _SCALED_IMG_CACHE.clear()
        _SCALED_IMG_CACHE[cache_key] = img

    stops = _PALETTE_STOP_CACHE.get(key_str)
    if stops is None:
        stops = sample_image_palette_stops(img)
        if len(_PALETTE_STOP_CACHE) > 32:
            _PALETTE_STOP_CACHE.clear()
        _PALETTE_STOP_CACHE[key_str] = stops
    if state is not None and bool(getattr(state, "img_auto_palette", False)):
        try:
            setattr(state, "_auto_palette_stops", stops)
        except Exception:
            pass
    return img, stops


@register_preset
class BeatPumpBackdropPreset(VisualizerPreset):
    name = "Beat-Pump Backdrop"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        img, _ = get_active_image_and_stops(state, int(width), int(height))
        if img is None:
            return
        beat_zoom = float(getattr(state, "img_beat_zoom", 0.5) if state is not None else 0.5)
        dimmer = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) if state is not None else 1.0)))
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))

        sub = float(frame.bands.get("sub", 0.0))
        mid = float(frame.bands.get("mid", 0.0))
        zoom = 1.0 + 0.16 * float(frame.beat) * (0.25 + beat_zoom)
        dx = math.sin(frame.phase * 0.65) * 14.0 * (0.2 + mid)
        dy = math.cos(frame.phase * 0.45) * 10.0 * (0.2 + mid)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(max(0.15, min(1.0, (0.72 + 0.28 * sub) * dimmer * eq_op)))
        cx, cy = width * 0.5, height * 0.5
        painter.translate(cx + dx, cy + dy)
        painter.scale(zoom, zoom)
        painter.translate(-cx, -cy)
        painter.drawImage(0, 0, img)
        painter.restore()

        # Subtle audio-reactive accent border
        if frame.beat > 0.15:
            painter.save()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(palette(0.5, 0.35 + 0.45 * frame.beat), max(2.0, min(width, height) * 0.008)))
            painter.drawRect(QRectF(2, 2, width - 4, height - 4))
            painter.restore()


@register_preset
class ImageMaskedSpectrumPreset(VisualizerPreset):
    name = "Image-Masked Spectrum"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        img, _ = get_active_image_and_stops(state, int(width), int(height))
        if img is None:
            return
        mask_mode = str(getattr(state, "img_mask_mode", "Bars") if state is not None else "Bars")
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))
        spec = frame.spectrum
        n = min(48, len(spec)) if len(spec) > 0 else 32
        path = QPainterPath()

        if mask_mode == "Sunburst":
            cx, cy = width * 0.5, height * 0.5
            r_in = min(width, height) * 0.16
            r_max = min(width, height) * 0.47
            for i in range(n):
                val = float(spec[int(i * len(spec) / n)]) if len(spec) > 0 else 0.2
                ang0 = (i / float(n)) * 2.0 * math.pi - math.pi * 0.5
                ang1 = ((i + 0.76) / float(n)) * 2.0 * math.pi - math.pi * 0.5
                r_out = r_in + (r_max - r_in) * max(0.12, val)
                poly = [
                    QPointF(cx + math.cos(ang0) * r_in, cy + math.sin(ang0) * r_in),
                    QPointF(cx + math.cos(ang0) * r_out, cy + math.sin(ang0) * r_out),
                    QPointF(cx + math.cos(ang1) * r_out, cy + math.sin(ang1) * r_out),
                    QPointF(cx + math.cos(ang1) * r_in, cy + math.sin(ang1) * r_in),
                ]
                sub_p = QPainterPath()
                sub_p.moveTo(poly[0])
                for pt in poly[1:]:
                    sub_p.lineTo(pt)
                sub_p.closeSubpath()
                path.addPath(sub_p)
        elif mask_mode == "Rings":
            cx, cy = width * 0.5, height * 0.5
            max_r = min(width, height) * 0.46
            rings = 6
            for i in range(rings):
                b_idx = int((i / float(rings)) * max(1, len(spec) - 1))
                val = float(spec[b_idx]) if len(spec) > 0 else 0.3
                r_outer = max_r * ((i + 1) / float(rings)) * (0.85 + 0.18 * frame.beat)
                thick = max(6.0, (max_r / float(rings)) * (0.42 + 0.48 * val))
                r_inner = max(2.0, r_outer - thick)
                ring_p = QPainterPath()
                ring_p.addEllipse(QPointF(cx, cy), r_outer, r_outer)
                hole_p = QPainterPath()
                hole_p.addEllipse(QPointF(cx, cy), r_inner, r_inner)
                path.addPath(ring_p.subtracted(hole_p))
        else:
            # Bars
            step = width / float(n)
            bw = max(2.0, step * 0.80)
            for i in range(n):
                val = float(spec[int(i * len(spec) / n)]) if len(spec) > 0 else 0.2
                bh = max(4.0, height * 0.92 * max(0.06, val))
                bx = i * step + (step - bw) * 0.5
                by = height - bh
                path.addRoundedRect(QRectF(bx, by, bw, bh), 3.0, 3.0)

        painter.save()
        painter.setOpacity(eq_op)
        painter.setClipPath(path)
        painter.drawImage(0, 0, img)
        painter.restore()

        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(palette(0.6, 0.75), 1.5))
        painter.drawPath(path)
        painter.restore()


@register_preset
class ChromaticGlitchSlicePreset(VisualizerPreset):
    name = "Chromatic Glitch / Slice"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        img, _ = get_active_image_and_stops(state, int(width), int(height))
        if img is None:
            return
        glitch_amt = float(getattr(state, "img_glitch_amount", 0.5) if state is not None else 0.5)
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))
        dimmer = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) if state is not None else 1.0)))

        high = float(frame.bands.get("high", 0.0))
        intensity = min(1.0, (float(frame.overload) * 0.65 + high * 0.65 + float(frame.beat) * 0.35) * (0.25 + glitch_amt))

        if intensity < 0.06:
            painter.save()
            painter.setOpacity(dimmer * eq_op)
            painter.drawImage(0, 0, img)
            painter.restore()
            return

        h, w = img.height(), img.width()
        arr = np.frombuffer(img.bits(), dtype=np.uint8).reshape((h, w, 4)).copy()

        # RGB chromatic split
        shift_px = max(1, int(round(intensity * 26.0)))
        arr[:, :, 0] = np.roll(arr[:, :, 0], shift_px, axis=1)
        arr[:, :, 2] = np.roll(arr[:, :, 2], -shift_px, axis=1)

        # Horizontal slice displacements
        rng = np.random.default_rng(int(frame.phase * 100.0) & 0xFFFF)
        num_slices = max(2, int(round(intensity * 10.0)))
        for _ in range(num_slices):
            y0 = int(rng.integers(0, max(1, h - 12)))
            sh = int(rng.integers(4, max(6, h // 10)))
            y1 = min(h, y0 + sh)
            dx = int(rng.integers(-shift_px * 2, shift_px * 2 + 1))
            arr[y0:y1] = np.roll(arr[y0:y1], dx, axis=1)

        c_arr = np.ascontiguousarray(arr, dtype=np.uint8)
        out_img = QImage(c_arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()

        painter.save()
        painter.setOpacity(dimmer * eq_op)
        painter.drawImage(0, 0, out_img)
        painter.restore()


_RIPPLE_GRID_CACHE: dict[tuple[int, int], tuple[np.ndarray, np.ndarray, np.ndarray]] = {}


def _get_ripple_grid(w: int, h: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    key = (w, h)
    cached = _RIPPLE_GRID_CACHE.get(key)
    if cached is not None:
        return cached
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.5
    dx = xx - cx
    dy = yy - cy
    dist = np.sqrt(dx * dx + dy * dy)
    norm_r = dist / max(1.0, min(w, h) * 0.5)
    ux = dx / np.maximum(1.0, dist)
    uy = dy / np.maximum(1.0, dist)
    if len(_RIPPLE_GRID_CACHE) > 8:
        _RIPPLE_GRID_CACHE.clear()
    _RIPPLE_GRID_CACHE[key] = (norm_r, ux, uy)
    return norm_r, ux, uy


@register_preset
class AudioDisplacementRipplePreset(VisualizerPreset):
    name = "Audio-Displacement Ripple"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        # Render at capped internal resolution for smooth 60 fps ripple math
        rw = min(360, max(32, int(width)))
        rh = max(24, int(round(rw * (height / max(1.0, width)))))
        img, _ = get_active_image_and_stops(state, rw, rh)
        if img is None:
            return
        beat_zoom = float(getattr(state, "img_beat_zoom", 0.5) if state is not None else 0.5)
        dimmer = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) if state is not None else 1.0)))
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))

        sub = float(frame.bands.get("sub", 0.0))
        amp = (0.8 + 14.0 * (float(frame.beat) * 0.7 + sub * 0.5)) * (0.3 + beat_zoom)
        norm_r, ux, uy = _get_ripple_grid(rw, rh)
        wave = np.sin(norm_r * 18.0 - frame.phase * 5.5) * amp
        yy, xx = np.mgrid[0:rh, 0:rw]
        sx = np.clip(np.round(xx + ux * wave).astype(np.int32), 0, rw - 1)
        sy = np.clip(np.round(yy + uy * wave).astype(np.int32), 0, rh - 1)

        arr = np.frombuffer(img.bits(), dtype=np.uint8).reshape((rh, rw, 4))
        warped = np.ascontiguousarray(arr[sy, sx], dtype=np.uint8)
        out_img = QImage(warped.data, rw, rh, rw * 4, QImage.Format.Format_RGBA8888).copy()

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(dimmer * eq_op)
        painter.drawImage(QRectF(0.0, 0.0, width, height), out_img)
        painter.restore()


@register_preset
class KaleidoscopeAudioMirrorPreset(VisualizerPreset):
    name = "Kaleidoscope Audio Mirror"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        img, _ = get_active_image_and_stops(state, int(width), int(height))
        if img is None:
            return
        beat_zoom = float(getattr(state, "img_beat_zoom", 0.5) if state is not None else 0.5)
        dimmer = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) if state is not None else 1.0)))
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))

        mid = float(frame.bands.get("mid", 0.0))
        zoom = 1.05 + 0.22 * float(frame.beat) * (0.25 + beat_zoom)
        rot_deg = frame.phase * 14.0 + mid * 22.0
        cx, cy = width * 0.5, height * 0.5
        radius = math.hypot(cx, cy) * 1.1
        segments = 8
        step_deg = 360.0 / float(segments)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(dimmer * eq_op)
        for i in range(segments):
            ang = i * step_deg + rot_deg
            wedge = QPainterPath()
            wedge.moveTo(cx, cy)
            a0 = math.radians(ang)
            a1 = math.radians(ang + step_deg + 0.5)
            wedge.lineTo(cx + math.cos(a0) * radius, cy + math.sin(a0) * radius)
            wedge.lineTo(cx + math.cos(a1) * radius, cy + math.sin(a1) * radius)
            wedge.closeSubpath()

            painter.save()
            painter.setClipPath(wedge)
            painter.translate(cx, cy)
            painter.rotate(ang)
            if i % 2 == 1:
                painter.scale(1.0, -1.0)
            painter.scale(zoom, zoom)
            painter.translate(-cx, -cy)
            painter.drawImage(0, 0, img)
            painter.restore()
        painter.restore()


@register_preset
class ColorSplitDuotonePreset(VisualizerPreset):
    name = "Color-Split Duotone"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        rw = min(360, max(32, int(width)))
        rh = max(24, int(round(rw * (height / max(1.0, width)))))
        img, _ = get_active_image_and_stops(state, rw, rh)
        if img is None:
            return
        dimmer = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) if state is not None else 1.0)))
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))

        bass = float(frame.bands.get("bass", 0.0))
        high = float(frame.bands.get("high", 0.0))
        c_low = palette(0.15, 1.0)
        c_high = palette(0.85, 1.0)

        arr = np.frombuffer(img.bits(), dtype=np.uint8).reshape((rh, rw, 4))
        luma = (
            arr[:, :, 0].astype(np.float32) * 0.299
            + arr[:, :, 1].astype(np.float32) * 0.587
            + arr[:, :, 2].astype(np.float32) * 0.114
        ) / 255.0
        t = np.clip(luma * (0.85 + 0.35 * high) + 0.08 * bass, 0.0, 1.0)[:, :, None]

        low_rgb = np.array([c_low.red(), c_low.green(), c_low.blue()], dtype=np.float32) * (0.45 + 0.55 * bass)
        high_rgb = np.array([c_high.red(), c_high.green(), c_high.blue()], dtype=np.float32) * (0.75 + 0.45 * high)
        out_rgb = np.clip(low_rgb * (1.0 - t) + high_rgb * t, 0.0, 255.0).astype(np.uint8)

        out_arr = np.empty_like(arr)
        out_arr[:, :, :3] = out_rgb
        out_arr[:, :, 3] = arr[:, :, 3]
        out_img = QImage(np.ascontiguousarray(out_arr).data, rw, rh, rw * 4, QImage.Format.Format_RGBA8888).copy()

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(dimmer * eq_op)
        painter.drawImage(QRectF(0.0, 0.0, width, height), out_img)
        painter.restore()


@register_preset
class LedDotMatrixPhotoPreset(VisualizerPreset):
    name = "LED Dot-Matrix Photo"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        cols = max(16, min(36, int(width / 28.0)))
        rows = max(16, min(24, int(round(cols * (height / max(1.0, width))))))
        img, _ = get_active_image_and_stops(state, cols, rows)
        if img is None:
            return
        dimmer = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) if state is not None else 1.0)))
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))
        auto_pal = bool(getattr(state, "img_auto_palette", False) if state is not None else False)

        ih, iw = img.height(), img.width()
        arr = np.frombuffer(img.bits(), dtype=np.uint8).reshape((ih, iw, 4))
        spec = frame.spectrum
        cw = width / float(iw)
        ch = height / float(ih)
        max_r = min(cw, ch) * 0.48

        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        for c in range(iw):
            s_idx = int((c / float(iw)) * len(spec)) if len(spec) > 0 else 0
            s_val = float(spec[s_idx]) if len(spec) > 0 else 0.4
            for r in range(ih):
                px = arr[r, c]
                luma = (px[0] * 0.299 + px[1] * 0.587 + px[2] * 0.114) / 255.0
                rad = max(1.2, max_r * (0.28 + 0.72 * luma) * (0.55 + 0.65 * s_val))
                if auto_pal:
                    col = palette(c / float(max(1, iw - 1)), (0.35 + 0.65 * luma) * eq_op)
                else:
                    col = QColor(
                        int(round(px[0] * dimmer)),
                        int(round(px[1] * dimmer)),
                        int(round(px[2] * dimmer)),
                        int(round(255.0 * eq_op)),
                    )
                painter.setBrush(col)
                cx = (c + 0.5) * cw
                cy = (r + 0.5) * ch
                painter.drawEllipse(QPointF(cx, cy), rad, rad)
        painter.restore()


@register_preset
class ParallaxDepthDriftPreset(VisualizerPreset):
    name = "Parallax Depth Drift"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        img, _ = get_active_image_and_stops(state, int(width), int(height))
        if img is None:
            return
        beat_zoom = float(getattr(state, "img_beat_zoom", 0.5) if state is not None else 0.5)
        dimmer = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) if state is not None else 1.0)))
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))

        mid = float(frame.bands.get("mid", 0.0))
        cx, cy = width * 0.5, height * 0.5

        # Layer 1: deep slow background pan
        dx1 = math.sin(frame.phase * 0.35) * 18.0 * (0.4 + mid)
        dy1 = math.cos(frame.phase * 0.25) * 12.0 * (0.4 + mid)
        z1 = 1.10 + 0.05 * math.sin(frame.phase * 0.3)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(0.55 * dimmer * eq_op)
        painter.translate(cx + dx1, cy + dy1)
        painter.scale(z1, z1)
        painter.translate(-cx, -cy)
        painter.drawImage(0, 0, img)
        painter.restore()

        # Layer 2: foreground parallax drift
        dx2 = -math.sin(frame.phase * 0.55) * 24.0 * (0.35 + mid)
        dy2 = -math.cos(frame.phase * 0.42) * 16.0 * (0.35 + mid)
        z2 = 1.02 + 0.08 * float(frame.beat) * (0.3 + beat_zoom)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(0.75 * dimmer * eq_op)
        painter.translate(cx + dx2, cy + dy2)
        painter.scale(z2, z2)
        painter.translate(-cx, -cy)
        painter.drawImage(0, 0, img)
        painter.restore()


@register_preset
class ScanlineWaveDisplacementPreset(VisualizerPreset):
    name = "Scanline Wave Displacement"
    category = "Image-Reactive"

    def render(
        self,
        painter: QPainter,
        frame: AudioFrame,
        width: float,
        height: float,
        palette: PaletteFn,
        state: Any = None,
    ) -> None:
        rw = min(480, max(32, int(width)))
        rh = max(24, int(round(rw * (height / max(1.0, width)))))
        img, _ = get_active_image_and_stops(state, rw, rh)
        if img is None:
            return
        glitch_amt = float(getattr(state, "img_glitch_amount", 0.5) if state is not None else 0.5)
        dimmer = max(0.05, min(1.0, float(getattr(state, "dimmer", 1.0) if state is not None else 1.0)))
        eq_op = max(0.05, min(1.0, float(getattr(state, "eq_opacity", 1.0) if state is not None else 1.0)))

        arr = np.frombuffer(img.bits(), dtype=np.uint8).reshape((rh, rw, 4)).copy()
        wf = frame.waveform
        if wf.size > 0:
            wy = np.linspace(0, wf.size - 1, rh)
            wave_rows = np.interp(wy, np.arange(wf.size), wf)
        else:
            wave_rows = np.zeros(rh, dtype=np.float32)

        max_shift = max(2.0, rw * 0.14 * (0.15 + glitch_amt))
        shifts = np.round(wave_rows * max_shift).astype(np.int32)
        xs = np.arange(rw, dtype=np.int32)[None, :]
        src_x = (xs - shifts[:, None]) % rw
        ys = np.arange(rh, dtype=np.int32)[:, None]
        displaced = arr[ys, src_x]

        swell = min(1.35, 1.0 + 0.28 * float(frame.overload))
        if swell > 1.02:
            displaced[:, :, :3] = np.clip(displaced[:, :, :3].astype(np.float32) * swell, 0.0, 255.0).astype(np.uint8)

        out_img = QImage(np.ascontiguousarray(displaced).data, rw, rh, rw * 4, QImage.Format.Format_RGBA8888).copy()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(dimmer * eq_op)
        painter.drawImage(QRectF(0.0, 0.0, width, height), out_img)
        painter.restore()
