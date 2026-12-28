"""Shared application state, JSON persistence, presets, and portable playlists."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
from typing import Any

from app.ontology import STARTER_PRESET_META, UI_LABEL_STYLES
from app.palettes import PALETTE_NAMES, normalize_hex, resolve_palette_key
from app.thesauros import thesauros_images
from app.ui_skins import DEFAULT_UI_SKIN, UI_SKIN_NAMES
from visualizers.presets import preset_names

VISUAL_MODES: list[str] = [
    "Bars",
    "Segmented LED",
    "Mirrored Bars",
    "Filled Curve",
    "Triggered Wave",
    "Frequency Waves",
    "Waveform + Bars",
    "Radial",
    "Dot Matrix",
    "Polygon Ring",
    "Diamond Pulse",
    "Starburst",
    "Ismenia",
    "Five Sparti",
    "Concord",
    "Amphisbaena",
    "Elysium",
]
for _p_name in preset_names():
    if _p_name not in VISUAL_MODES:
        VISUAL_MODES.append(_p_name)

BAR_SHAPES: list[str] = [
    "Rect",
    "Rounded",
    "Capsule",
    "Diamond",
    "Triangle",
]

SCALE_MODES: list[str] = [
    "frequency",
    "notes",
    "chroma",
]

SCALE_MODE_LABELS: dict[str, str] = {
    "frequency": "Frequency (Log Hz)",
    "notes": "Musical Notes (Semitones)",
    "chroma": "12-Note Chromagram",
}

NOTE_NAMES: tuple[str, ...] = (
    "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"
)

# (label, x, y, w, h, recommended_bands)
DVLED_PROFILES: list[tuple[str, int, int, int, int, int]] = [
    ("dvLED 128x32 @ (0,0)", 0, 0, 128, 32, 32),
    ("dvLED 256x32 @ (0,0)", 0, 0, 256, 32, 64),
    ("dvLED 128x64 @ (0,0)", 0, 0, 128, 64, 32),
    ("dvLED 256x64 @ (0,0)", 0, 0, 256, 64, 64),
    ("dvLED 512x64 @ (0,0)", 0, 0, 512, 64, 64),
    ("dvLED 1920x128 @ (0,0)", 0, 0, 1920, 128, 96),
]

BG_MODES: list[str] = [
    "Transparent",
    "Black",
    "Slate (#0E1116)",
    "Image",
    "Chroma Green",
    "Chroma Magenta",
]

BLACKOUT_MODES: list[str] = [
    "fade",
    "instant",
]

BLACKOUT_MODE_LABELS: dict[str, str] = {
    "fade": "Fade Out",
    "instant": "Hard Cut (Instant)",
}

BG_IMAGE_FITS: list[str] = ["cover", "contain", "stretch"]
BG_IMAGE_FIT_LABELS: dict[str, str] = {
    "cover": "Fill (Cover)",
    "contain": "Fit (Letterbox)",
    "stretch": "Stretch",
}

BG_SLIDESHOW_TRANSITIONS: list[str] = ["cut", "crossfade", "slide_left", "zoom"]
BG_SLIDESHOW_TRANSITION_LABELS: dict[str, str] = {
    "cut": "Cut (Instant)",
    "crossfade": "Crossfade",
    "slide_left": "Slide Left",
    "zoom": "Zoom Fade",
}

MYTHIC_STAGES: list[dict[str, Any]] = [
    {
        "slot": 1,
        "short": "I · Ismenia",
        "name": "Stage I: Ismenia",
        "note": "Raw unsmoothed transient waveform (#CBD5E1).",
        "mode": "Ismenia",
        "palette": "Custom",
        "color_low": "#CBD5E1",
        "color_mid": "#E2E8F0",
        "color_high": "#94A3B8",
        "color_peak": "#FFFFFF",
        "bands": 32,
        "attack": 0.95,
        "decay": 0.45,
        "peak_effect": "off",
        "symmetry": False,
        "suggested_bg": "Slate (#0E1116)",
    },
    {
        "slot": 2,
        "short": "II · Sparti",
        "name": "Stage II: Five Sparti",
        "note": "Five gold architectural pillars with crimson spear-tip caps (1.5s hold).",
        "mode": "Five Sparti",
        "palette": "Custom",
        "color_low": "#B8901E",
        "color_mid": "#D4AF37",
        "color_high": "#F2D26B",
        "color_peak": "#C83E3B",
        "bands": 5,
        "attack": 0.82,
        "decay": 0.22,
        "peak_effect": "slow_drift",
        "symmetry": False,
    },
    {
        "slot": 3,
        "short": "III · Concord",
        "name": "Stage III: Concord",
        "note": "Vertically mirrored tension: fast crimson upper vs. slow gold foundation.",
        "mode": "Concord",
        "palette": "Custom",
        "color_low": "#D4AF37",
        "color_mid": "#D4AF37",
        "color_high": "#C83E3B",
        "color_peak": "#F2D26B",
        "bands": 96,
        "attack": 0.86,
        "decay": 0.30,
        "peak_effect": "off",
        "symmetry": True,
    },
    {
        "slot": 4,
        "short": "IV · Amphisbaena",
        "name": "Stage IV: Amphisbaena",
        "note": "360° emerald ring shifting crimson with glitch & sparks above overload threshold.",
        "mode": "Amphisbaena",
        "palette": "Custom",
        "color_low": "#2E8B57",
        "color_mid": "#3CB371",
        "color_high": "#C83E3B",
        "color_peak": "#C83E3B",
        "bands": 48,
        "attack": 0.84,
        "decay": 0.25,
        "peak_effect": "spark_trail",
        "symmetry": False,
        "overload_threshold": 0.72,
    },
    {
        "slot": 5,
        "short": "V · Elysium",
        "name": "Stage V: Elysium",
        "note": "Twin inverted, phase-offset smoothed luminous coils (Gold + Emerald).",
        "mode": "Elysium",
        "palette": "Custom",
        "color_low": "#D4AF37",
        "color_mid": "#8FB96A",
        "color_high": "#2E8B57",
        "color_peak": "#F5E1A4",
        "bands": 32,
        "attack": 0.65,
        "decay": 0.16,
        "peak_effect": "off",
        "symmetry": False,
    },
]

INPUT_MODES: list[str] = [
    "default_loopback",
    "microphone",
    "pinned_loopback",
    "line_in",
    "local_player",
]

INPUT_MODE_LABELS: dict[str, str] = {
    "default_loopback": "System Audio (Follow Default)",
    "microphone": "Microphone (Live Mic)",
    "pinned_loopback": "Specific Output (Loopback)",
    "line_in": "Line-In / Audio Rig",
    "local_player": "Built-In Library",
}

FREQ_RANGE_PRESETS: list[tuple[str, str, float, float]] = [
    ("full", "Full (20 Hz–20 kHz)", 20.0, 20000.0),
    ("music", "Music (35 Hz–14 kHz)", 35.0, 14000.0),
    ("bass", "Bass & Drums (20 Hz–2.5 kHz)", 20.0, 2500.0),
    ("vocal", "Vocal / Mic (80 Hz–8 kHz)", 80.0, 8000.0),
]

PEAK_EFFECTS: list[str] = [
    "off",
    "classic",
    "slow_drift",
    "float_up",
    "bounce",
    "spark_trail",
    "ceiling_drop",
    "double_split",
    "envelope_hold",
]

PEAK_EFFECT_LABELS: dict[str, str] = {
    "off": "Off",
    "classic": "Classic Hold",
    "slow_drift": "Slow Drift",
    "float_up": "Float Up",
    "bounce": "Bounce",
    "spark_trail": "Spark Trail",
    "ceiling_drop": "Ceiling Drop",
    "double_split": "Double Split",
    "envelope_hold": "Envelope Hold",
}

CLOCK_BEHAVIORS: list[str] = [
    "off",
    "auto_idle",
    "overlay",
    "clock_only",
]

CLOCK_BEHAVIOR_LABELS: dict[str, str] = {
    "off": "Off",
    "auto_idle": "Auto (When Quiet)",
    "overlay": "Always Overlay",
    "clock_only": "Clock Only",
}

CLOCK_STYLES: list[str] = [
    "minimal_digital",
    "retro_vfd",
    "clock_date",
    "clock_mini_spec",
    "analog_minimal",
]

CLOCK_STYLE_LABELS: dict[str, str] = {
    "minimal_digital": "Minimal Digital",
    "retro_vfd": "Retro VFD (7-Seg)",
    "clock_date": "Clock + Date",
    "clock_mini_spec": "Clock + Mini Spec",
    "analog_minimal": "Analog Minimal",
}


@dataclass
class ClockSettings:
    behavior: str = "off"  # "off" | "auto_idle" | "overlay" | "clock_only"
    style: str = "minimal_digital"
    idle_delay_sec: int = 10
    use_24h: bool = False
    show_seconds: bool = True
    color: str = "#00E5FF"


UI_SCALE_PRESETS: tuple[float, ...] = (1.0, 1.25, 1.5, 1.75)
UI_SCALE_LABELS: dict[float, str] = {
    1.0: "100%",
    1.25: "125%",
    1.5: "150%",
    1.75: "175%",
}

LYRIC_DISPLAY_MODES: list[str] = ["active_only", "active_next", "three_line", "scrolling"]
LYRIC_DISPLAY_MODE_LABELS: dict[str, str] = {
    "active_only": "Active Line Only",
    "active_next": "Active + Next Line",
    "three_line": "3-Line Stack (Prev / Active / Next)",
    "scrolling": "Scrolling Multi-Line",
}
LYRIC_ANCHORS: list[str] = [
    "top_left",
    "top_center",
    "top_right",
    "middle_left",
    "middle_center",
    "middle_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
]
LYRIC_BOX_MODES: list[str] = ["off", "pill", "block"]
LYRIC_TRANSITIONS: list[str] = ["cut", "fade", "slide"]
LYRIC_CASES: list[str] = ["original", "upper", "lower", "title"]
LYRIC_WEIGHTS: list[str] = ["normal", "semibold", "bold"]
LYRIC_ROTATIONS: list[int] = [0, 90, -90, 180]
LYRIC_REACTIVE_STYLES: tuple[str, ...] = (
    "off", "bass_breath", "vocal_halo", "spectrum_fill", "pill_eq",
    "karaoke_sweep", "tracking_breathe", "transient_split",
)
LYRIC_REACTIVE_DRIVERS: tuple[str, ...] = ("auto", "bass", "mid", "treble", "beat")
LYRIC_PRESET_FIELDS: tuple[str, ...] = (
    "layer_order",
    "lyrics_only",
    "display_mode",
    "font_family",
    "font_size_mode",
    "font_size_px",
    "font_size_pct",
    "auto_fit",
    "font_weight",
    "italic",
    "letter_spacing",
    "line_spacing",
    "text_case",
    "word_wrap",
    "active_color",
    "secondary_color",
    "secondary_opacity",
    "secondary_scale",
    "text_opacity",
    "outline_enabled",
    "outline_color",
    "outline_px",
    "shadow_enabled",
    "shadow_offset_x",
    "shadow_offset_y",
    "shadow_opacity",
    "box_mode",
    "box_color",
    "box_opacity",
    "box_pad_x",
    "box_pad_y",
    "box_radius",
    "karaoke_highlight",
    "karaoke_color",
    "vocal_glow",
    "vocal_glow_strength",
    "transition",
    "transition_ms",
    "anchor",
    "text_align",
    "offset_x_pct",
    "offset_y_pct",
    "max_width_pct",
    "margin_x_pct",
    "margin_y_pct",
    "rotation",
    "reactive",
)


@dataclass
class LyricReactiveSettings:
    style: str = "off"
    intensity_pct: int = 65
    driver: str = "auto"
    max_scale: float = 1.10
    max_shift_px: int = 6
    decay: float = 0.18
    deadzone: float = 0.03
    hit_flash_enabled: bool = False
    auto_downgrade_low_res: bool = True


@dataclass
class LyricSettings:
    enabled: bool = False
    auto_show_when_present: bool = False
    layer_order: str = "above"  # "above" | "behind"
    lyrics_only: bool = False
    auto_hide_below_px: int = 180
    override_low_res: bool = False
    allow_plain_txt: bool = False
    apply_on_preset: bool = False
    display_mode: str = "active_next"
    font_family: str = "Segoe UI"
    font_size_mode: str = "percent"  # "percent" | "px"
    font_size_px: int = 48
    font_size_pct: float = 5.5
    auto_fit: bool = True
    font_weight: str = "bold"
    italic: bool = False
    letter_spacing: float = 0.0
    line_spacing: float = 1.25
    text_case: str = "original"
    word_wrap: bool = True
    active_color: str = "#FFFFFF"
    secondary_color: str = "#C8D4E6"
    secondary_opacity: float = 0.55
    secondary_scale: float = 0.75
    text_opacity: float = 1.0
    outline_enabled: bool = True
    outline_color: str = "#000000"
    outline_px: float = 3.0
    shadow_enabled: bool = True
    shadow_offset_x: int = 2
    shadow_offset_y: int = 3
    shadow_opacity: float = 0.65
    box_mode: str = "pill"
    box_color: str = "#080B12"
    box_opacity: float = 0.58
    box_pad_x: int = 18
    box_pad_y: int = 10
    box_radius: int = 12
    karaoke_highlight: bool = True
    karaoke_color: str = "#00E5FF"
    vocal_glow: bool = False
    vocal_glow_strength: float = 0.60
    sync_offset_ms: int = 0
    transition: str = "fade"
    transition_ms: int = 240
    anchor: str = "bottom_center"
    text_align: str = "center"  # "left" | "center" | "right"
    offset_x_pct: float = 0.0
    offset_y_pct: float = 0.0
    max_width_pct: float = 88.0
    margin_x_pct: float = 4.0
    margin_y_pct: float = 6.0
    rotation: int = 0
    reactive: LyricReactiveSettings = field(default_factory=LyricReactiveSettings)

NATIVE_AUDIO_EXTS: set[str] = {".mp3", ".flac", ".wav", ".ogg"}
WMF_AUDIO_EXTS: set[str] = {".m4a", ".mp4", ".aac", ".adts", ".wma"}
EXTRA_AUDIO_EXTS: set[str] = WMF_AUDIO_EXTS | {".opus", ".aiff", ".aif"}
SUPPORTED_AUDIO_EXTS: set[str] = set(NATIVE_AUDIO_EXTS)
LIBRARY_AUDIO_EXTS: set[str] = NATIVE_AUDIO_EXTS | EXTRA_AUDIO_EXTS


def is_extension_playable(ext: str) -> bool:
    """Report built-in decoder support; individual Windows codecs may be absent."""
    low = ext.lower()
    return low in NATIVE_AUDIO_EXTS or (os.name == "nt" and low in WMF_AUDIO_EXTS)
DEFAULT_LIBRARY_ROOTS: tuple[str, ...] = ("media",)

DEFAULT_DISPLAY_PROFILES: list[dict[str, Any]] = [
    {"name": "Main Projector 1080p", "x": 0, "y": 0, "w": 1920, "h": 1080, "bands": 48, "bg_mode": "Black", "monitor": ""},
    {"name": "Transparent Overlay (Same Screen)", "x": 80, "y": 80, "w": 960, "h": 360, "bands": 48, "bg_mode": "Transparent", "monitor": ""},
    {"name": "Gym LED Ribbon 512x64", "x": 0, "y": 0, "w": 512, "h": 64, "bands": 48, "bg_mode": "Black", "monitor": ""},
    {"name": "Desk Test LED 128x64", "x": 0, "y": 0, "w": 128, "h": 64, "bands": 32, "bg_mode": "Black", "monitor": ""},
    {"name": "Ultra-Wide Banner 1920x128", "x": 0, "y": 0, "w": 1920, "h": 128, "bands": 64, "bg_mode": "Black", "monitor": ""},
    {"name": "Lobby Vertical TV 1080x1920", "x": 0, "y": 0, "w": 1080, "h": 1920, "bands": 48, "bg_mode": "Black", "monitor": ""},
]

STARTER_LOOKS: list[dict[str, Any]] = [
    {
        "slot": 1,
        "name": "Clean Stage Bars",
        "note": "Bow & Lyre — balanced rounded bars with crisp gold peak caps.",
        "mode": "Bars",
        "bar_shape": "Rounded",
        "palette": "Neon Cyan -> Magenta",
        "bg_mode": "Black",
        "eq_opacity": 1.0,
        "bands": 32,
        "bar_gap": 1,
        "peak_caps": True,
        "symmetry": False,
        "attack": 0.80,
        "decay": 0.24,
    },
    {
        "slot": 2,
        "name": "Smooth Ambient Waves",
        "note": "Elysium — calm flowing harmonic ribbons with no sharp peaks.",
        "mode": "Frequency Waves",
        "bar_shape": "Capsule",
        "palette": "Ultra Violet",
        "bg_mode": "Black",
        "eq_opacity": 1.0,
        "bands": 32,
        "bar_gap": 1,
        "peak_caps": False,
        "symmetry": False,
        "attack": 0.68,
        "decay": 0.18,
    },
    {
        "slot": 3,
        "name": "Transparent Video Overlay",
        "note": "Elements — soft see-through curve floating over slides or video.",
        "mode": "Filled Curve",
        "bar_shape": "Rounded",
        "palette": "Ice White",
        "bg_mode": "Transparent",
        "eq_opacity": 0.82,
        "bands": 48,
        "bar_gap": 1,
        "peak_caps": False,
        "symmetry": False,
        "attack": 0.72,
        "decay": 0.20,
    },
    {
        "slot": 4,
        "name": "High-Contrast LED Wall",
        "note": "Ares & Aphrodite — bold segmented fire bricks built for bright stages.",
        "mode": "Segmented LED",
        "bar_shape": "Rect",
        "palette": "Fire",
        "bg_mode": "Black",
        "eq_opacity": 1.0,
        "bands": 32,
        "bar_gap": 1,
        "peak_caps": True,
        "symmetry": False,
        "attack": 0.84,
        "decay": 0.26,
    },
]

PRESET_FIELDS: tuple[str, ...] = (
    "mode",
    "bar_shape",
    "palette",
    "color_low",
    "color_c2",
    "color_c3",
    "color_mid",
    "color_c5",
    "color_c6",
    "color_high",
    "color_peak",
    "scale_mode",
    "min_hz",
    "max_hz",
    "bands",
    "bar_gap",
    "gain_db",
    "floor_db",
    "tilt_db_oct",
    "attack",
    "decay",
    "dimmer",
    "eq_opacity",
    "bg_mode",
    "symmetry",
    "peak_caps",
    "peak_effect",
    "flip_vertical",
    "response_direction",
    "overload_threshold",
)

RESPONSE_DIRECTIONS: tuple[str, ...] = ("up", "down", "right", "left", "reverse")
RESPONSE_DIRECTION_LABELS: dict[str, str] = {
    "up": "Up (Bottom -> Top)",
    "down": "Down (Top -> Bottom)",
    "right": "Right (Left -> Right)",
    "left": "Left (Right -> Left)",
    "reverse": "Flip Horizontal (High -> Low)",
}

TRANSIENT_FIELDS: set[str] = {"flash"}


@dataclass
class AppState:
    # Visualizer parameters
    mode: str = "Bars"
    bar_shape: str = "Rect"  # "Rect" | "Rounded" | "Capsule" | "Diamond" | "Triangle"
    palette: str = "Neon Cyan -> Magenta"
    color_low: str = "#00E5FF"
    color_c2: str = ""
    color_c3: str = ""
    color_mid: str = "#7A5CFF"
    color_c5: str = ""
    color_c6: str = ""
    color_high: str = "#E0249A"
    color_peak: str = "#F2B94B"
    scale_mode: str = "frequency"  # "frequency" | "notes" | "chroma"
    min_hz: float = 35.0
    max_hz: float = 14000.0
    bands: int = 32
    bar_gap: int = 1
    gain_db: float = 6.0
    floor_db: float = -60.0
    tilt_db_oct: float = 3.0
    attack: float = 0.78
    decay: float = 0.22
    dimmer: float = 1.0
    led_gamma: float = 1.0
    eq_opacity: float = 1.0
    edge_pad: int = 0
    snap_bottom: bool = True
    symmetry: bool = False
    peak_caps: bool = True
    peak_effect: str = "classic"
    flip_vertical: bool = False
    response_direction: str = "up"
    blackout: bool = False
    blackout_mode: str = "fade"  # "fade" | "instant" (default: smooth fade out)
    blackout_fade_sec: float = 0.8  # 0.2..4.0 seconds for fade out/in
    freeze: bool = False
    align_grid: bool = False
    flash: float = 0.0  # Transient pulse (0..1), excluded from JSON persistence

    # Overlay & background compositing
    bg_mode: str = "Transparent"  # "Transparent" | "Black" | "Slate (#0E1116)" | "Image" | "Chroma Green" | "Chroma Magenta"
    bg_image_path: str = ""  # Empty = built-in assets/default_bg.png; file or folder for slideshow
    bg_image_fit: str = "cover"  # "cover" | "contain" | "stretch"
    bg_image_dim: float = 0.65  # 0.05..1.0 brightness multiplier on Image background
    bg_slideshow_interval_sec: int = 10  # 2..300 seconds per slide when bg_image_path is a folder
    bg_slideshow_shuffle: bool = False
    bg_slideshow_paused: bool = False
    bg_slideshow_transition: str = "crossfade"  # "cut" | "crossfade" | "slide_left" | "zoom"
    bg_slideshow_transition_sec: float = 0.8  # 0.2..3.0 seconds per slide transition
    stage_crossfade_sec: float = 0.8  # 0.0..3.0 smooth foreground crossfade on mode change
    stage_auto_cycle: bool = False  # Cycle Mythic Stages I -> V automatically
    stage_cycle_sec: int = 30  # 5..300 seconds per stage when Auto Cycle is ON
    overload_threshold: float = 0.72  # 0.35..0.98 threshold for Stage IV Amphisbaena
    vu_cal_db: float = 0.0  # -24.0..+24.0 dB calibration offset for Crowd / VU Meters
    img_beat_zoom: float = 0.50  # 0.0..1.0 Beat Zoom intensity for Image-Reactive presets
    img_glitch_amount: float = 0.50  # 0.0..1.0 Glitch / Slice amount for Image-Reactive presets
    img_mask_mode: str = "Bars"  # "Bars" | "Sunburst" | "Rings" for Image-Masked Spectrum
    img_auto_palette: bool = False  # Sample dominant colors from active image for visualizer palette
    span_fft_size: int = 4096  # 1024 | 2048 | 4096 | 8192 | 16384
    span_window: str = "hann"  # "hann" | "blackman_harris"
    span_slope_db: float = 4.5  # 0.0 | 3.0 | 4.5 dB/oct
    span_channel_mode: str = "Sum"  # "Sum" | "L/R" | "M/S"
    span_smoothing: float = 0.65  # 0.0..0.95
    span_show_peak_hold: bool = True
    span_show_avg: bool = True
    span_avg_window: str = "5s"  # "2s" | "5s" | "Inf"
    span_backdrop: bool = True
    milk_preset_folder: str = ""  # Optional .milk preset folder (empty = auto-discover bin\libprojectM-4.1.8\presets)
    milk_soft_cut_sec: float = 3.0
    milk_fps_cap: int = 60
    milk_locked: bool = False
    milk_auto_advance_sec: int = 30
    click_through: bool = True
    allow_fullscreen_overlay_on_control_screen: bool = False
    blackout_hides_bg: bool = False
    black_curtain: bool = False
    ui_label_style: str = "technical"  # "technical" | "bilingual" | "classical"
    ui_experience_mode: str = "easy"  # "easy" | "pro"
    ui_skin: str = DEFAULT_UI_SKIN
    custom_logo_path: str = ""  # Optional user-swappable 1:1 PNG/SVG brand logo (empty = Resonant Clasp)
    setup_completed: bool = False
    ui_scale: float = 1.25  # 1.0 | 1.25 | 1.5 | 1.75 (ControlWindow only; OutputWindow stays 1:1)
    control_w: int = 0
    control_h: int = 0
    output_monitor_name: str = ""
    output_rel_x: int = 0
    output_rel_y: int = 0
    display_profiles: list[dict[str, Any]] = field(
        default_factory=lambda: [dict(p) for p in DEFAULT_DISPLAY_PROFILES]
    )

    # Audio & playback parameters
    audio_source: str = "loopback"  # "local" or "loopback"
    input_mode: str = "default_loopback"  # "default_loopback" | "microphone" | "pinned_loopback" | "line_in" | "local_player"
    selected_device_name: str = ""
    selected_mic_name: str = ""
    mic_boost_db: float = 12.0
    mic_highpass: bool = True
    playback_device_name: str = ""
    auto_follow_default: bool = True
    auto_gain: bool = True
    noise_gate_db: float = -60.0
    mic_gate_db: float = -45.0
    show_local_player: bool = False
    volume: float = 0.85
    pre_fader: bool = True
    last_loopback_device: str = ""
    shuffle: bool = False
    repeat_mode: str = "all"  # "off", "all", "one"

    # Music Library & SMB/UNC parameters
    library_roots: list[str] = field(default_factory=lambda: list(DEFAULT_LIBRARY_ROOTS))
    library_browser_state: dict[str, Any] = field(default_factory=dict)
    smb_preload_max_mb: int = 150
    nas_probe_timeout_sec: float = 1.0

    # Output window geometry (px) — default 128x32 anchored at (0, 0) for dvLED capture
    output_x: int = 0
    output_y: int = 0
    output_w: int = 128
    output_h: int = 32

    # Offline Studio Mode lyric overlay (OFF by default)
    lyrics: LyricSettings = field(default_factory=LyricSettings)

    # High-precision offline desktop clock (OFF by default)
    clock: ClockSettings = field(default_factory=ClockSettings)

    # Optional static emblem watermark over OutputWindow (OFF by default per live-canvas discipline)
    show_emblem_watermark: bool = False


def clamp_clock_settings(cs: ClockSettings) -> ClockSettings:
    """Validate and clamp nested ClockSettings fields safely."""
    if cs.behavior not in CLOCK_BEHAVIORS:
        cs.behavior = "off"
    if cs.style not in CLOCK_STYLES:
        cs.style = "minimal_digital"
    cs.idle_delay_sec = max(2, min(300, int(cs.idle_delay_sec)))
    cs.use_24h = bool(cs.use_24h)
    cs.show_seconds = bool(cs.show_seconds)
    cs.color = normalize_hex(cs.color, "#00E5FF")
    return cs


def _strict_bool(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _strict_float(value: Any, default: float, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    try:
        numeric = float(value)
    except OverflowError:
        return default
    if not math.isfinite(numeric):
        return default
    return max(lo, min(hi, numeric))


def _strict_choice(value: Any, allowed: list[str] | tuple[str, ...], default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def clamp_lyric_reactive_settings(rs: LyricReactiveSettings) -> LyricReactiveSettings:
    """Keep reactive settings bounded, including malformed persisted values."""
    defaults = LyricReactiveSettings()
    rs.style = _strict_choice(rs.style, LYRIC_REACTIVE_STYLES, defaults.style)
    rs.driver = _strict_choice(rs.driver, LYRIC_REACTIVE_DRIVERS, defaults.driver)
    for key, lower, upper, integer in (
        ("intensity_pct", 0, 100, True),
        ("max_scale", 1.0, 2.0, False),
        ("max_shift_px", 0, 100, True),
        ("decay", 0.0, 1.0, False),
        ("deadzone", 0.0, 1.0, False),
    ):
        value = _strict_float(getattr(rs, key), getattr(defaults, key), lower, upper)
        setattr(rs, key, int(round(value)) if integer else value)
    for key in ("hit_flash_enabled", "auto_downgrade_low_res"):
        setattr(rs, key, _strict_bool(getattr(rs, key), getattr(defaults, key)))
    return rs


def clamp_lyric_settings(ls: LyricSettings) -> LyricSettings:
    """Validate and clamp all nested LyricSettings fields safely."""
    ls.enabled = _strict_bool(ls.enabled, False)
    ls.auto_show_when_present = _strict_bool(ls.auto_show_when_present, False)
    ls.layer_order = "behind" if str(ls.layer_order) == "behind" else "above"
    ls.lyrics_only = bool(ls.lyrics_only)
    ls.auto_hide_below_px = max(16, min(1080, int(ls.auto_hide_below_px)))
    ls.override_low_res = bool(ls.override_low_res)
    ls.allow_plain_txt = bool(ls.allow_plain_txt)
    ls.apply_on_preset = bool(ls.apply_on_preset)
    if ls.display_mode not in LYRIC_DISPLAY_MODES:
        ls.display_mode = "active_next"
    ls.font_family = str(ls.font_family or "Segoe UI").strip() or "Segoe UI"
    ls.font_size_mode = "px" if str(ls.font_size_mode) == "px" else "percent"
    ls.font_size_px = max(8, min(280, int(ls.font_size_px)))
    ls.font_size_pct = max(1.5, min(24.0, float(ls.font_size_pct)))
    ls.auto_fit = bool(ls.auto_fit)
    if ls.font_weight not in LYRIC_WEIGHTS:
        ls.font_weight = "bold"
    ls.italic = bool(ls.italic)
    ls.letter_spacing = max(-4.0, min(24.0, float(ls.letter_spacing)))
    ls.line_spacing = max(0.9, min(2.4, float(ls.line_spacing)))
    if ls.text_case not in LYRIC_CASES:
        ls.text_case = "original"
    ls.word_wrap = bool(ls.word_wrap)
    ls.active_color = normalize_hex(ls.active_color, "#FFFFFF")
    ls.secondary_color = normalize_hex(ls.secondary_color, "#C8D4E6")
    ls.secondary_opacity = max(0.10, min(1.0, float(ls.secondary_opacity)))
    ls.secondary_scale = max(0.45, min(1.0, float(ls.secondary_scale)))
    ls.text_opacity = max(0.10, min(1.0, float(ls.text_opacity)))
    ls.outline_enabled = bool(ls.outline_enabled)
    ls.outline_color = normalize_hex(ls.outline_color, "#000000")
    ls.outline_px = max(0.5, min(12.0, float(ls.outline_px)))
    ls.shadow_enabled = bool(ls.shadow_enabled)
    ls.shadow_offset_x = max(-24, min(24, int(ls.shadow_offset_x)))
    ls.shadow_offset_y = max(-24, min(24, int(ls.shadow_offset_y)))
    ls.shadow_opacity = max(0.0, min(1.0, float(ls.shadow_opacity)))
    if ls.box_mode not in LYRIC_BOX_MODES:
        ls.box_mode = "pill"
    ls.box_color = normalize_hex(ls.box_color, "#080B12")
    ls.box_opacity = max(0.0, min(1.0, float(ls.box_opacity)))
    ls.box_pad_x = max(0, min(80, int(ls.box_pad_x)))
    ls.box_pad_y = max(0, min(60, int(ls.box_pad_y)))
    ls.box_radius = max(0, min(64, int(ls.box_radius)))
    ls.karaoke_highlight = bool(ls.karaoke_highlight)
    ls.karaoke_color = normalize_hex(ls.karaoke_color, "#00E5FF")
    ls.vocal_glow = bool(ls.vocal_glow)
    ls.vocal_glow_strength = max(0.10, min(1.0, float(ls.vocal_glow_strength)))
    ls.sync_offset_ms = max(-5000, min(5000, int(ls.sync_offset_ms)))
    if ls.transition not in LYRIC_TRANSITIONS:
        ls.transition = "fade"
    ls.transition_ms = max(100, min(600, int(ls.transition_ms)))
    if ls.anchor not in LYRIC_ANCHORS:
        ls.anchor = "bottom_center"
    if ls.text_align not in ("left", "center", "right"):
        ls.text_align = "center"
    ls.offset_x_pct = max(-45.0, min(45.0, float(ls.offset_x_pct)))
    ls.offset_y_pct = max(-45.0, min(45.0, float(ls.offset_y_pct)))
    ls.max_width_pct = max(20.0, min(100.0, float(ls.max_width_pct)))
    ls.margin_x_pct = max(0.0, min(25.0, float(ls.margin_x_pct)))
    ls.margin_y_pct = max(0.0, min(25.0, float(ls.margin_y_pct)))
    rot_i = int(round(float(ls.rotation)))
    ls.rotation = rot_i if rot_i in LYRIC_ROTATIONS else 0
    if not isinstance(ls.reactive, LyricReactiveSettings):
        ls.reactive = LyricReactiveSettings()
    clamp_lyric_reactive_settings(ls.reactive)
    return ls


def active_noise_gate_db(state: AppState) -> float:
    """Return the active noise gate dBFS for the current input mode."""
    return float(state.mic_gate_db if state.input_mode == "microphone" else state.noise_gate_db)


def clamp_state(state: AppState) -> AppState:
    """Validate and clamp all fields to safe runtime bounds."""
    if state.mode not in VISUAL_MODES:
        state.mode = VISUAL_MODES[0]
    if state.bar_shape not in BAR_SHAPES:
        state.bar_shape = BAR_SHAPES[0]
    state.palette = resolve_palette_key(state.palette)
    if state.palette not in PALETTE_NAMES:
        state.palette = PALETTE_NAMES[0]
    state.color_low = normalize_hex(state.color_low, "#00E5FF")
    state.color_mid = normalize_hex(state.color_mid, "#7A5CFF")
    state.color_high = normalize_hex(state.color_high, "#E0249A")
    state.color_peak = normalize_hex(state.color_peak, "#F2B94B")

    if state.scale_mode not in SCALE_MODES:
        state.scale_mode = SCALE_MODES[0]
    state.min_hz = max(20.0, min(500.0, float(state.min_hz)))
    state.max_hz = max(1000.0, min(20000.0, float(state.max_hz)))
    if state.max_hz <= state.min_hz + 100.0:
        state.max_hz = min(20000.0, state.min_hz + 1000.0)
    state.bands = max(5, min(128, int(state.bands)))
    state.bar_gap = max(0, min(4, int(state.bar_gap)))
    state.gain_db = max(-24.0, min(36.0, float(state.gain_db)))
    state.floor_db = max(-96.0, min(-20.0, float(state.floor_db)))
    state.tilt_db_oct = max(-6.0, min(12.0, float(state.tilt_db_oct)))
    state.attack = max(0.05, min(1.0, float(state.attack)))
    state.decay = max(0.02, min(0.95, float(state.decay)))
    state.dimmer = max(0.05, min(1.0, float(state.dimmer)))
    state.led_gamma = max(1.0, min(2.6, float(state.led_gamma)))
    state.eq_opacity = max(0.10, min(1.0, float(state.eq_opacity)))
    state.edge_pad = max(0, min(64, int(state.edge_pad)))
    state.snap_bottom = bool(state.snap_bottom)
    state.flash = max(0.0, min(1.0, float(state.flash)))

    state.symmetry = bool(state.symmetry)
    if state.peak_effect not in PEAK_EFFECTS:
        state.peak_effect = "classic" if state.peak_caps else "off"
    state.peak_caps = state.peak_effect != "off"
    state.flip_vertical = bool(state.flip_vertical)
    if state.response_direction not in RESPONSE_DIRECTIONS:
        state.response_direction = "down" if state.flip_vertical else "up"
    elif state.flip_vertical and state.response_direction == "up":
        state.response_direction = "down"
    state.flip_vertical = state.response_direction == "down"
    for attr in ("color_c2", "color_c3", "color_c5", "color_c6"):
        val = str(getattr(state, attr, "") or "").strip()
        if val:
            setattr(state, attr, normalize_hex(val, ""))
        else:
            setattr(state, attr, "")
    state.blackout = bool(state.blackout)
    if state.blackout_mode not in BLACKOUT_MODES:
        state.blackout_mode = "fade"
    state.blackout_fade_sec = max(0.2, min(4.0, float(state.blackout_fade_sec)))
    state.freeze = bool(state.freeze)
    state.align_grid = bool(state.align_grid)

    if state.bg_mode not in BG_MODES:
        state.bg_mode = BG_MODES[0]
    state.bg_image_path = str(state.bg_image_path or "").strip()
    if state.bg_image_fit not in BG_IMAGE_FITS:
        state.bg_image_fit = "cover"
    state.bg_image_dim = max(0.05, min(1.0, float(state.bg_image_dim)))
    state.bg_slideshow_interval_sec = max(2, min(300, int(state.bg_slideshow_interval_sec)))
    state.bg_slideshow_shuffle = bool(state.bg_slideshow_shuffle)
    state.bg_slideshow_paused = bool(state.bg_slideshow_paused)
    if state.bg_slideshow_transition not in BG_SLIDESHOW_TRANSITIONS:
        state.bg_slideshow_transition = "crossfade"
    state.bg_slideshow_transition_sec = max(0.2, min(3.0, float(state.bg_slideshow_transition_sec)))
    state.stage_crossfade_sec = max(0.0, min(3.0, float(state.stage_crossfade_sec)))
    state.stage_auto_cycle = bool(state.stage_auto_cycle)
    state.stage_cycle_sec = max(5, min(300, int(state.stage_cycle_sec)))
    state.overload_threshold = max(0.35, min(0.98, float(state.overload_threshold)))
    state.vu_cal_db = max(-24.0, min(24.0, float(state.vu_cal_db)))
    state.img_beat_zoom = max(0.0, min(1.0, float(state.img_beat_zoom)))
    state.img_glitch_amount = max(0.0, min(1.0, float(state.img_glitch_amount)))
    if state.img_mask_mode not in ("Bars", "Sunburst", "Rings"):
        state.img_mask_mode = "Bars"
    state.img_auto_palette = bool(state.img_auto_palette)
    if int(state.span_fft_size) not in (1024, 2048, 4096, 8192, 16384):
        state.span_fft_size = 4096
    else:
        state.span_fft_size = int(state.span_fft_size)
    if state.span_window not in ("hann", "blackman_harris"):
        state.span_window = "hann"
    if float(state.span_slope_db) not in (0.0, 3.0, 4.5):
        state.span_slope_db = 4.5
    else:
        state.span_slope_db = float(state.span_slope_db)
    if state.span_channel_mode not in ("Sum", "L/R", "M/S"):
        state.span_channel_mode = "Sum"
    state.span_smoothing = max(0.0, min(0.95, float(state.span_smoothing)))
    state.span_show_peak_hold = bool(state.span_show_peak_hold)
    state.span_show_avg = bool(state.span_show_avg)
    if state.span_avg_window not in ("2s", "5s", "Inf"):
        state.span_avg_window = "5s"
    state.span_backdrop = bool(state.span_backdrop)
    state.milk_preset_folder = str(state.milk_preset_folder or "").strip()
    state.milk_soft_cut_sec = max(0.0, min(10.0, float(state.milk_soft_cut_sec)))
    if int(state.milk_fps_cap) not in (24, 30, 60, 120):
        state.milk_fps_cap = 60
    else:
        state.milk_fps_cap = int(state.milk_fps_cap)
    state.milk_locked = bool(state.milk_locked)
    state.milk_auto_advance_sec = max(0, min(300, int(state.milk_auto_advance_sec)))
    state.show_emblem_watermark = bool(state.show_emblem_watermark)
    state.custom_logo_path = str(state.custom_logo_path or "").strip()
    state.click_through = _strict_bool(state.click_through, True)
    state.allow_fullscreen_overlay_on_control_screen = _strict_bool(
        state.allow_fullscreen_overlay_on_control_screen, False
    )
    state.blackout_hides_bg = bool(state.blackout_hides_bg)
    state.black_curtain = bool(state.black_curtain)
    state.setup_completed = bool(state.setup_completed)
    if state.ui_experience_mode not in ("easy", "studio", "pro"):
        state.ui_experience_mode = "easy"
    if state.ui_label_style not in UI_LABEL_STYLES:
        state.ui_label_style = "technical"
    if state.ui_skin not in UI_SKIN_NAMES:
        state.ui_skin = DEFAULT_UI_SKIN
    try:
        raw_scale = float(state.ui_scale)
    except (TypeError, ValueError):
        raw_scale = 1.25
    state.ui_scale = min(UI_SCALE_PRESETS, key=lambda p: abs(p - raw_scale))
    state.control_w = 0 if int(state.control_w) <= 0 else max(680, min(3840, int(state.control_w)))
    state.control_h = 0 if int(state.control_h) <= 0 else max(560, min(2160, int(state.control_h)))
    state.output_monitor_name = str(state.output_monitor_name or "")
    state.output_rel_x = max(-16000, min(16000, int(state.output_rel_x)))
    state.output_rel_y = max(-16000, min(16000, int(state.output_rel_y)))

    cleaned_profiles: list[dict[str, Any]] = []
    if isinstance(state.display_profiles, list):
        for raw_p in state.display_profiles:
            if not isinstance(raw_p, dict):
                continue
            pname = str(raw_p.get("name") or "").strip()
            if not pname:
                continue
            bg = str(raw_p.get("bg_mode") or "Black")
            if bg not in BG_MODES:
                bg = "Black"
            try:
                px = max(-16000, min(16000, int(round(float(raw_p.get("x", 0))))))
                py = max(-16000, min(16000, int(round(float(raw_p.get("y", 0))))))
                pw = max(16, min(16384, int(round(float(raw_p.get("w", 1920))))))
                ph = max(16, min(16384, int(round(float(raw_p.get("h", 1080))))))
                pb = max(5, min(128, int(round(float(raw_p.get("bands", 32))))))
            except (TypeError, ValueError):
                continue
            cleaned_profiles.append(
                {
                    "name": pname,
                    "x": px,
                    "y": py,
                    "w": pw,
                    "h": ph,
                    "bands": pb,
                    "bg_mode": bg,
                    "monitor": str(raw_p.get("monitor") or ""),
                }
            )
    state.display_profiles = (
        cleaned_profiles if cleaned_profiles else [dict(p) for p in DEFAULT_DISPLAY_PROFILES]
    )

    if state.input_mode not in INPUT_MODES:
        state.input_mode = INPUT_MODES[0]
    state.audio_source = "local" if state.input_mode == "local_player" else "loopback"
    state.selected_device_name = str(state.selected_device_name or "")
    state.selected_mic_name = str(state.selected_mic_name or "")
    state.mic_boost_db = max(0.0, min(24.0, float(state.mic_boost_db)))
    state.mic_highpass = bool(state.mic_highpass)
    state.last_loopback_device = str(state.last_loopback_device or "")
    if not state.selected_device_name and state.last_loopback_device:
        state.selected_device_name = state.last_loopback_device
    elif state.selected_device_name and not state.last_loopback_device and state.input_mode in ("default_loopback", "pinned_loopback"):
        state.last_loopback_device = state.selected_device_name
    state.auto_follow_default = bool(state.auto_follow_default)
    state.auto_gain = bool(state.auto_gain)
    state.noise_gate_db = max(-90.0, min(-20.0, float(state.noise_gate_db)))
    state.mic_gate_db = max(-90.0, min(-20.0, float(state.mic_gate_db)))
    state.show_local_player = bool(state.show_local_player)
    state.volume = max(0.0, min(1.0, float(state.volume)))
    state.pre_fader = bool(state.pre_fader)
    state.shuffle = bool(state.shuffle)
    if state.repeat_mode not in ("off", "all", "one"):
        state.repeat_mode = "all"

    state.playback_device_name = str(state.playback_device_name or "")
    state.smb_preload_max_mb = max(10, min(1024, int(state.smb_preload_max_mb)))
    state.nas_probe_timeout_sec = max(0.2, min(5.0, float(state.nas_probe_timeout_sec)))

    raw_roots = state.library_roots if isinstance(state.library_roots, list) else []
    cleaned_roots: list[str] = []
    seen_roots: set[str] = set()
    for r in raw_roots:
        rs = str(r).strip()
        if not rs:
            continue
        norm = normalize_track_path(rs) if is_unc_path(rs) else os.path.normpath(rs)
        if is_unc_path(rs):
            norm = norm.rstrip("\\")
        key = norm.lower()
        if key not in seen_roots:
            seen_roots.add(key)
            cleaned_roots.append(norm)
    state.library_roots = cleaned_roots if cleaned_roots else list(DEFAULT_LIBRARY_ROOTS)
    if not isinstance(state.library_browser_state, dict):
        state.library_browser_state = {}

    state.output_x = max(-16000, min(16000, int(state.output_x)))
    state.output_y = max(-16000, min(16000, int(state.output_y)))
    state.output_w = max(16, min(16384, int(state.output_w)))
    state.output_h = max(16, min(16384, int(state.output_h)))
    if not isinstance(state.lyrics, LyricSettings):
        state.lyrics = LyricSettings()
    clamp_lyric_settings(state.lyrics)
    if not isinstance(state.clock, ClockSettings):
        state.clock = ClockSettings()
    clamp_clock_settings(state.clock)
    return state


def _coerce_field(current: Any, value: Any) -> Any:
    if isinstance(current, dict):
        return dict(value) if isinstance(value, dict) else dict(current)
    if isinstance(current, list):
        if isinstance(value, list):
            if current and isinstance(current[0], dict):
                return [dict(x) for x in value if isinstance(x, dict)]
            return [str(x).strip() for x in value if str(x).strip()]
        return list(current)
    if isinstance(current, bool):
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if isinstance(current, int):
        return int(round(float(value)))
    if isinstance(current, float):
        return float(value)
    return str(value)


def _apply_lyric_dict(ls: LyricSettings, data: dict[str, Any], allowed_keys: set[str] | None = None) -> None:
    for key, raw_val in data.items():
        if allowed_keys is not None and key not in allowed_keys:
            continue
        if not hasattr(ls, key):
            continue
        if key == "reactive":
            if isinstance(raw_val, dict):
                reactive = LyricReactiveSettings()
                for reactive_key, value in raw_val.items():
                    if reactive_key not in reactive.__dataclass_fields__:
                        continue
                    setattr(reactive, reactive_key, value)
                ls.reactive = clamp_lyric_reactive_settings(reactive)
            else:
                ls.reactive = LyricReactiveSettings()
            continue
        if key in ("enabled", "auto_show_when_present"):
            setattr(ls, key, _strict_bool(raw_val, False))
            continue
        current = getattr(ls, key)
        try:
            setattr(ls, key, _coerce_field(current, raw_val))
        except (TypeError, ValueError):
            continue
    clamp_lyric_settings(ls)


def _apply_clock_dict(cs: ClockSettings, data: dict[str, Any]) -> None:
    for key, raw_val in data.items():
        if not hasattr(cs, key):
            continue
        current = getattr(cs, key)
        try:
            setattr(cs, key, _coerce_field(current, raw_val))
        except (TypeError, ValueError):
            continue
    clamp_clock_settings(cs)


def _apply_dict(state: AppState, data: dict[str, Any], allowed_keys: set[str] | None = None) -> None:
    for key, raw_val in data.items():
        if key == "lyrics":
            if isinstance(raw_val, dict) and (allowed_keys is None or "lyrics" in allowed_keys):
                _apply_lyric_dict(state.lyrics, raw_val)
            continue
        if key == "clock":
            if isinstance(raw_val, dict) and (allowed_keys is None or "clock" in allowed_keys):
                _apply_clock_dict(state.clock, raw_val)
            continue
        if allowed_keys is not None and key not in allowed_keys:
            continue
        if key in TRANSIENT_FIELDS or not hasattr(state, key):
            continue
        current = getattr(state, key)
        try:
            setattr(state, key, _coerce_field(current, raw_val))
        except (TypeError, ValueError):
            continue
    # Legacy migration: if peak_effect wasn't provided in JSON, follow peak_caps
    if "peak_effect" not in data and "peak_caps" in data:
        state.peak_effect = "classic" if bool(state.peak_caps) else "off"
    clamp_state(state)


def load_settings(path: Path) -> AppState:
    """Load settings JSON into a clamped AppState (defaults if missing/corrupt)."""
    state = AppState()
    if not path.is_file():
        return clamp_state(state)
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(raw, dict):
            _apply_dict(state, raw)
    except (OSError, json.JSONDecodeError, ValueError):
        return clamp_state(AppState())
    return state


def save_settings(state: AppState, path: Path) -> None:
    """Persist non-transient settings cleanly as UTF-8 JSON."""
    clamp_state(state)
    payload = {
        k: v for k, v in asdict(state).items() if k not in TRANSIENT_FIELDS
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def read_preset_meta(path: Path) -> tuple[str, str]:
    """Return optional (display_name, note) metadata stored inside a preset JSON."""
    if not path.is_file():
        return ("", "")
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(raw, dict):
            disp = str(raw.get("display_name") or raw.get("name") or "").strip()
            note = str(raw.get("note") or "").strip()
            return (disp, note)
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return ("", "")


def save_preset(
    state: AppState,
    path: Path,
    name: str | None = None,
    display_name: str | None = None,
    note: str | None = None,
) -> None:
    """Save visualizer parameters as a portable JSON preset."""
    clamp_state(state)
    payload: dict[str, Any] = {
        "name": name or path.stem,
    }
    if display_name:
        payload["display_name"] = display_name
    if note:
        payload["note"] = note
    for field_name in PRESET_FIELDS:
        payload[field_name] = getattr(state, field_name)
    payload["lyrics"] = {
        lf: getattr(state.lyrics, lf) for lf in LYRIC_PRESET_FIELDS if lf != "reactive"
    }
    if state.lyrics.apply_on_preset:
        payload["lyrics"]["reactive"] = asdict(state.lyrics.reactive)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def load_preset(state: AppState, path: Path, apply_lyrics: bool = False) -> bool:
    """Apply a JSON preset onto state; optionally applies lyric style (never enabled/sync)."""
    if not path.is_file():
        return False
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            return False
    except (OSError, json.JSONDecodeError, ValueError):
        return False
    _apply_dict(state, raw, allowed_keys=set(PRESET_FIELDS))
    if apply_lyrics:
        lyrics = raw.get("lyrics")
        if isinstance(lyrics, dict):
            _apply_lyric_dict(state.lyrics, lyrics, allowed_keys=set(LYRIC_PRESET_FIELDS))
    return True


def ensure_default_presets(presets_dir: Path) -> None:
    """Seed four safe, zero-strobe starter looks if missing (never overwrites user presets)."""
    presets_dir.mkdir(parents=True, exist_ok=True)
    for look in STARTER_LOOKS:
        slot = int(look["slot"])
        target = presets_dir / f"preset_{slot}.json"
        if target.exists():
            continue
        payload: dict[str, Any] = {
            "name": look["name"],
            "display_name": look["name"],
            "note": look["note"],
            "mode": look["mode"],
            "bar_shape": look["bar_shape"],
            "palette": look["palette"],
            "color_low": "#00E5FF",
            "color_mid": "#7A5CFF",
            "color_high": "#E0249A",
            "color_peak": "#F2B94B",
            "scale_mode": "frequency",
            "min_hz": 35.0,
            "max_hz": 14000.0,
            "bands": look["bands"],
            "bar_gap": look["bar_gap"],
            "gain_db": 6.0,
            "floor_db": -60.0,
            "tilt_db_oct": 3.0,
            "attack": look["attack"],
            "decay": look["decay"],
            "dimmer": 1.0,
            "eq_opacity": look["eq_opacity"],
            "bg_mode": look["bg_mode"],
            "symmetry": look["symmetry"],
            "peak_caps": look["peak_caps"],
            "flip_vertical": False,
            "lyrics": {"reactive": asdict(LyricReactiveSettings())},
        }
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


MYTHIC_PRESET_FILENAMES: dict[int, str] = {
    1: "stage_1_ismenia.json",
    2: "stage_2_sparti.json",
    3: "stage_3_concord.json",
    4: "stage_4_amphisbaena.json",
    5: "stage_5_elysium.json",
}


def load_mythic_pack_manifest(manifest_path: Path) -> dict[str, Any]:
    """Load assets/mythic_pack/manifest.json into resolved Paths (graceful fallback if missing)."""
    result: dict[str, Any] = {
        "emblem_alpha": None,
        "emblem_black": None,
        "stages": {},
    }
    if not manifest_path.is_file():
        return result
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, ValueError):
        return result
    if not isinstance(raw, dict):
        return result
    base = manifest_path.parent
    entries = raw.get("assets")
    if not isinstance(entries, list):
        return result
    for item in entries:
        if not isinstance(item, dict):
            continue
        stage_id = item.get("stage_id")
        a_rel = str(item.get("ui_alpha_path") or "").strip()
        b_rel = str(item.get("dvled_black_path") or "").strip()
        a_path = (base / a_rel) if a_rel and (base / a_rel).is_file() else None
        b_path = (base / b_rel) if b_rel and (base / b_rel).is_file() else None
        if stage_id is None:
            result["emblem_alpha"] = a_path
            result["emblem_black"] = b_path
        else:
            try:
                sid = int(stage_id)
            except (TypeError, ValueError):
                continue
            result["stages"][sid] = {"alpha": a_path, "black": b_path}
    return result


def ensure_mythic_presets(presets_dir: Path) -> None:
    """Seed loadable Mythic Stage JSON presets without touching preset_1..4 starter looks."""
    presets_dir.mkdir(parents=True, exist_ok=True)
    for stg in MYTHIC_STAGES:
        slot = int(stg["slot"])
        fname = MYTHIC_PRESET_FILENAMES.get(slot)
        if not fname:
            continue
        target = presets_dir / fname
        if target.exists():
            continue
        payload: dict[str, Any] = {
            "name": stg["name"],
            "display_name": stg["name"],
            "note": stg["note"],
            "mode": stg["mode"],
            "bar_shape": "Rect",
            "palette": stg["palette"],
            "color_low": stg["color_low"],
            "color_mid": stg["color_mid"],
            "color_high": stg["color_high"],
            "color_peak": stg["color_peak"],
            "scale_mode": "frequency",
            "min_hz": 35.0,
            "max_hz": 14000.0,
            "bands": int(stg["bands"]),
            "bar_gap": 1,
            "gain_db": 6.0,
            "floor_db": -60.0,
            "tilt_db_oct": 3.0,
            "attack": float(stg["attack"]),
            "decay": float(stg["decay"]),
            "dimmer": 1.0,
            "eq_opacity": 1.0,
            "symmetry": bool(stg.get("symmetry", False)),
            "peak_effect": str(stg.get("peak_effect", "off")),
            "peak_caps": str(stg.get("peak_effect", "off")) != "off",
            "flip_vertical": False,
            "overload_threshold": float(stg.get("overload_threshold", 0.72)),
            "lyrics": {"reactive": asdict(LyricReactiveSettings())},
        }
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def ensure_preset_display_metadata(presets_dir: Path) -> None:
    """Attach missing display_name/note to preset_1..4 without altering saved parameters."""
    for slot, (disp_name, note) in STARTER_PRESET_META.items():
        target = presets_dir / f"preset_{slot}.json"
        if not target.is_file():
            continue
        try:
            raw = json.loads(target.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                continue
        except (OSError, json.JSONDecodeError, ValueError):
            continue
        changed = False
        if not raw.get("display_name"):
            raw["display_name"] = disp_name
            changed = True
        if not raw.get("note"):
            raw["note"] = note
            changed = True
        if changed:
            target.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")


def is_unc_path(raw: str | Path) -> bool:
    """Return True if raw represents a Windows UNC / SMB network path (\\\\host\\share or //host/share)."""
    s = str(raw).strip()
    return s.startswith("\\\\") or s.startswith("//")


def normalize_track_path(raw: str | Path) -> str:
    """Normalize a local or UNC path while strictly preserving leading '\\\\' on UNC paths."""
    s = str(raw).strip()
    if is_unc_path(s):
        body = s.replace("/", "\\").lstrip("\\")
        return "\\\\" + os.path.normpath(body).lstrip("\\")
    return os.path.normpath(s)


def to_portable_asset_path(file_path: Path | str, app_root: Path) -> str:
    """Return a POSIX path relative to app_root when inside it, else normalized path."""
    raw_str = str(file_path or "").strip()
    if not raw_str:
        return ""
    if is_unc_path(raw_str):
        return normalize_track_path(raw_str)
    try:
        resolved_file = Path(raw_str).resolve()
        resolved_root = app_root.resolve()
        rel = resolved_file.relative_to(resolved_root)
        return rel.as_posix()
    except (ValueError, OSError):
        return os.path.normpath(raw_str)


BG_IMAGE_EXTS: set[str] = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def _resolve_raw_bg_candidate(raw: str, app_root: Path | None) -> Path | None:
    s = str(raw or "").strip()
    if not s:
        return None
    if is_unc_path(s):
        return Path(normalize_track_path(s))
    p = Path(s)
    if p.is_absolute():
        return p
    if app_root is not None:
        return (app_root / p).resolve()
    return p.resolve()


def list_bg_slideshow_images(raw: str, app_root: Path | None, default_asset: Path | None) -> list[Path]:
    """Resolve background image file or folder of images into an ordered list of Paths."""
    cand = _resolve_raw_bg_candidate(raw, app_root)
    if cand is not None:
        try:
            if cand.is_dir():
                imgs = sorted(
                    (
                        p
                        for p in cand.iterdir()
                        if p.is_file() and p.suffix.lower() in BG_IMAGE_EXTS
                    ),
                    key=lambda p: p.name.lower(),
                )
                if imgs:
                    return imgs
            elif cand.is_file():
                return [cand]
        except OSError:
            pass
    if not str(raw or "").strip():
        # Nothing chosen: this drive's Thesauros art, then the built-in picture.
        art = thesauros_images(app_root)
        if art:
            return art
    if default_asset is not None:
        try:
            if default_asset.is_file():
                return [default_asset]
        except OSError:
            pass
    return []


def resolve_bg_image_path(raw: str, app_root: Path | None, default_asset: Path | None) -> Path | None:
    """Resolve custom background image portably; fall back to built-in default if empty/missing."""
    imgs = list_bg_slideshow_images(raw, app_root, default_asset)
    return imgs[0] if imgs else None


def to_portable_track_path(file_path: Path | str, media_dir: Path) -> str:
    """Return a POSIX path relative to media/ when inside media/, else normalized UNC/absolute path."""
    raw_str = str(file_path).strip()
    if is_unc_path(raw_str):
        return normalize_track_path(raw_str)
    try:
        resolved_file = Path(raw_str).resolve()
        resolved_media = media_dir.resolve()
        rel = resolved_file.relative_to(resolved_media)
        return rel.as_posix()
    except (ValueError, OSError):
        return os.path.normpath(raw_str)


def resolve_portable_track_path(
    raw: str,
    media_dir: Path,
    app_root: Path,
    playlist_dir: Path | None = None,
) -> Path:
    """Resolve a playlist entry preferring media/ for relative paths; never probes UNC paths."""
    if is_unc_path(raw):
        return Path(normalize_track_path(raw))
    candidate = Path(raw)
    if candidate.is_absolute():
        return Path(os.path.normpath(raw))

    search_roots = [media_dir]
    if playlist_dir is not None:
        search_roots.append(playlist_dir)
    search_roots.append(app_root)

    for root in search_roots:
        resolved = (root / candidate).resolve()
        if resolved.exists():
            return resolved
    return (media_dir / candidate).resolve()


def save_playlist(tracks: list[Path], playlist_path: Path, media_dir: Path) -> None:
    """Save a portable playlist in JSON or M3U/M3U8 format."""
    playlist_path.parent.mkdir(parents=True, exist_ok=True)
    entries = [to_portable_track_path(p, media_dir) for p in tracks]
    suffix = playlist_path.suffix.lower()
    if suffix in (".m3u", ".m3u8"):
        lines = ["#EXTM3U", *entries]
        playlist_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        payload = {"version": 1, "tracks": entries}
        playlist_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def load_playlist(playlist_path: Path, media_dir: Path, app_root: Path) -> list[Path]:
    """Load a portable JSON or M3U/M3U8 playlist into resolved Paths."""
    if not playlist_path.is_file():
        return []
    suffix = playlist_path.suffix.lower()
    raw_entries: list[str] = []
    try:
        text = playlist_path.read_text(encoding="utf-8-sig")
        if suffix in (".m3u", ".m3u8"):
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                raw_entries.append(stripped)
        else:
            data = json.loads(text)
            if isinstance(data, dict) and isinstance(data.get("tracks"), list):
                raw_entries = [str(item) for item in data["tracks"] if item]
            elif isinstance(data, list):
                raw_entries = [str(item) for item in data if item]
    except (OSError, json.JSONDecodeError, ValueError):
        return []

    playlist_dir = playlist_path.parent
    return [
        resolve_portable_track_path(entry, media_dir, app_root, playlist_dir)
        for entry in raw_entries
    ]
