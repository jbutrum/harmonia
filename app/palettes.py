"""Color ramp definitions, LED master dimmer, gamma, black-floor cutoff, and alpha."""

from __future__ import annotations

from PySide6.QtGui import QColor

from app.ontology import PALETTE_ALIASES

PALETTES: dict[str, list[tuple[float, tuple[int, int, int]]]] = {
    "Neon Cyan -> Magenta": [
        (0.0, (0, 229, 255)),
        (0.5, (122, 92, 255)),
        (1.0, (224, 36, 154)),
    ],
    "Fire": [
        (0.0, (140, 10, 0)),
        (0.35, (255, 70, 0)),
        (0.75, (255, 195, 0)),
        (1.0, (255, 255, 210)),
    ],
    "Acid Green": [
        (0.0, (0, 130, 50)),
        (0.45, (40, 255, 65)),
        (0.8, (185, 255, 40)),
        (1.0, (245, 255, 175)),
    ],
    "Warm Gold": [
        (0.0, (125, 45, 5)),
        (0.45, (245, 135, 15)),
        (0.8, (255, 215, 75)),
        (1.0, (255, 250, 215)),
    ],
    "Ice White": [
        (0.0, (35, 95, 190)),
        (0.5, (130, 205, 255)),
        (1.0, (255, 255, 255)),
    ],
    "Ultra Violet": [
        (0.0, (45, 0, 130)),
        (0.45, (145, 20, 255)),
        (0.8, (255, 65, 215)),
        (1.0, (190, 235, 255)),
    ],
    "VFD Classic": [
        (0.0, (0, 185, 135)),
        (0.62, (35, 255, 175)),
        (0.82, (255, 205, 45)),
        (1.0, (255, 60, 45)),
    ],
    "Retro Amber": [
        (0.0, (110, 42, 0)),
        (0.45, (235, 118, 8)),
        (0.8, (255, 186, 48)),
        (1.0, (255, 238, 170)),
    ],
    "Rainbow Spectrum": [
        (0.0, (255, 36, 48)),
        (0.15, (255, 125, 20)),
        (0.30, (255, 225, 35)),
        (0.45, (45, 235, 95)),
        (0.60, (0, 225, 255)),
        (0.74, (55, 105, 255)),
        (0.87, (145, 65, 255)),
        (1.0, (245, 45, 175)),
    ],
    "Cyber Sunset": [
        (0.0, (55, 18, 120)),
        (0.38, (215, 38, 145)),
        (0.72, (255, 115, 65)),
        (1.0, (255, 225, 120)),
    ],
    "Ocean Deep": [
        (0.0, (8, 52, 130)),
        (0.42, (0, 155, 195)),
        (0.78, (35, 235, 220)),
        (1.0, (205, 255, 248)),
    ],
    "Synthwave": [
        (0.0, (115, 25, 245)),
        (0.5, (255, 45, 175)),
        (1.0, (0, 240, 255)),
    ],
    "Matrix Emerald": [
        (0.0, (6, 85, 38)),
        (0.5, (22, 225, 98)),
        (0.85, (115, 255, 160)),
        (1.0, (225, 255, 235)),
    ],
    "Ruby Red": [
        (0.0, (105, 6, 28)),
        (0.45, (215, 22, 55)),
        (0.82, (255, 78, 95)),
        (1.0, (255, 200, 210)),
    ],
    "Arctic Mint": [
        (0.0, (38, 115, 175)),
        (0.5, (72, 232, 205)),
        (1.0, (225, 255, 250)),
    ],
    "Pure Mono": [
        (0.0, (82, 92, 108)),
        (0.5, (185, 195, 208)),
        (1.0, (255, 255, 255)),
    ],
    "Custom": [
        (0.0, (0, 229, 255)),
        (0.5, (122, 92, 255)),
        (1.0, (224, 36, 154)),
    ],
}

PALETTE_NAMES: list[str] = list(PALETTES.keys())


def _clamp(value: float, lo: float, hi: float) -> float:
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


def _black_floor_channel(val: int, cutoff: int) -> int:
    if val < cutoff:
        return 0
    return val if val <= 255 else 255


def normalize_hex(raw: str, fallback: str = "#00E5FF") -> str:
    """Validate and normalize a #RRGGBB hex color string (uppercase)."""
    s = str(raw or "").strip()
    if s.startswith("#"):
        body = s[1:]
    else:
        body = s
    if len(body) == 6:
        try:
            int(body, 16)
            return "#" + body.upper()
        except ValueError:
            pass
    fb = str(fallback or "#00E5FF").strip()
    if fb.startswith("#") and len(fb) == 7:
        return fb.upper()
    return "#00E5FF"


def hex_to_rgb(raw: str, fallback: tuple[int, int, int] = (0, 229, 255)) -> tuple[int, int, int]:
    """Parse a #RRGGBB hex string into an (r, g, b) integer tuple."""
    s = str(raw or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def palette_anchor_hexes(name: str) -> tuple[str, str, str]:
    """Return (low_hex, mid_hex, high_hex) sampled at t=0.0, 0.5, 1.0 for a built-in palette."""
    c0 = sample_palette(name, 0.0, dimmer=1.0, alpha=1.0, gamma=1.0, black_floor_cutoff=0)
    c1 = sample_palette(name, 0.5, dimmer=1.0, alpha=1.0, gamma=1.0, black_floor_cutoff=0)
    c2 = sample_palette(name, 1.0, dimmer=1.0, alpha=1.0, gamma=1.0, black_floor_cutoff=0)
    return (
        f"#{c0.red():02X}{c0.green():02X}{c0.blue():02X}",
        f"#{c1.red():02X}{c1.green():02X}{c1.blue():02X}",
        f"#{c2.red():02X}{c2.green():02X}{c2.blue():02X}",
    )


def palette_anchor_hexes_7(name: str) -> tuple[str, str, str, str, str, str, str]:
    """Return 7 evenly spaced #RRGGBB stops (t=0..1) for a built-in palette."""
    out: list[str] = []
    for i in range(7):
        c = sample_palette(name, i / 6.0, dimmer=1.0, alpha=1.0, gamma=1.0, black_floor_cutoff=0)
        out.append(f"#{c.red():02X}{c.green():02X}{c.blue():02X}")
    return (out[0], out[1], out[2], out[3], out[4], out[5], out[6])


def sample_custom_stops(
    stop_hexes: list[str],
    t: float,
    dimmer: float = 1.0,
    alpha: float = 1.0,
    gamma: float = 1.0,
    black_floor_cutoff: int = 3,
) -> QColor:
    """Multi-stop linear RGB interpolation using custom hex colors."""
    valid = [hex_to_rgb(h, (0, 229, 255)) for h in stop_hexes if str(h or "").strip()]
    if not valid:
        valid = [(0, 229, 255), (122, 92, 255), (224, 36, 154)]
    if len(valid) == 1:
        rgb0 = rgb1 = valid[0]
        frac = 0.0
    else:
        pos = _clamp(float(t), 0.0, 1.0)
        scaled = pos * (len(valid) - 1)
        idx = min(len(valid) - 2, int(scaled))
        frac = scaled - idx
        rgb0, rgb1 = valid[idx], valid[idx + 1]
    lin_dim = _clamp(float(dimmer), 0.05, 1.0)
    scale = lin_dim ** max(1.0, float(gamma))
    a = int(round(255.0 * _clamp(float(alpha), 0.0, 1.0)))
    cutoff = max(0, int(black_floor_cutoff))
    r = int(round((rgb0[0] + (rgb1[0] - rgb0[0]) * frac) * scale))
    g = int(round((rgb0[1] + (rgb1[1] - rgb0[1]) * frac) * scale))
    b = int(round((rgb0[2] + (rgb1[2] - rgb0[2]) * frac) * scale))
    return QColor(
        _black_floor_channel(max(0, r), cutoff),
        _black_floor_channel(max(0, g), cutoff),
        _black_floor_channel(max(0, b), cutoff),
        a,
    )


def sample_hex_color(
    hex_str: str,
    dimmer: float = 1.0,
    alpha: float = 1.0,
    gamma: float = 1.0,
    black_floor_cutoff: int = 3,
) -> QColor:
    """Scale a single #RRGGBB color through dimmer, gamma, black-floor cutoff, and alpha."""
    r0, g0, b0 = hex_to_rgb(hex_str, (242, 185, 75))
    lin_dim = _clamp(float(dimmer), 0.05, 1.0)
    scale = lin_dim ** max(1.0, float(gamma))
    a = int(round(255.0 * _clamp(float(alpha), 0.0, 1.0)))
    cutoff = max(0, int(black_floor_cutoff))
    return QColor(
        _black_floor_channel(int(round(r0 * scale)), cutoff),
        _black_floor_channel(int(round(g0 * scale)), cutoff),
        _black_floor_channel(int(round(b0 * scale)), cutoff),
        a,
    )


def sample_custom_gradient(
    low_hex: str,
    mid_hex: str,
    high_hex: str,
    t: float,
    dimmer: float = 1.0,
    alpha: float = 1.0,
    gamma: float = 1.0,
    black_floor_cutoff: int = 3,
) -> QColor:
    """3-stop linear RGB interpolation using custom hex colors."""
    pos = _clamp(float(t), 0.0, 1.0)
    c0 = hex_to_rgb(low_hex, (0, 229, 255))
    c1 = hex_to_rgb(mid_hex, (122, 92, 255))
    c2 = hex_to_rgb(high_hex, (224, 36, 154))
    if pos <= 0.5:
        frac = pos * 2.0
        rgb0, rgb1 = c0, c1
    else:
        frac = (pos - 0.5) * 2.0
        rgb0, rgb1 = c1, c2
    lin_dim = _clamp(float(dimmer), 0.05, 1.0)
    scale = lin_dim ** max(1.0, float(gamma))
    a = int(round(255.0 * _clamp(float(alpha), 0.0, 1.0)))
    cutoff = max(0, int(black_floor_cutoff))
    r = int(round((rgb0[0] + (rgb1[0] - rgb0[0]) * frac) * scale))
    g = int(round((rgb0[1] + (rgb1[1] - rgb0[1]) * frac) * scale))
    b = int(round((rgb0[2] + (rgb1[2] - rgb0[2]) * frac) * scale))
    return QColor(
        _black_floor_channel(max(0, r), cutoff),
        _black_floor_channel(max(0, g), cutoff),
        _black_floor_channel(max(0, b), cutoff),
        a,
    )


def resolve_palette_key(name: str) -> str:
    """Resolve an internal palette key or ontological display alias to its internal key."""
    if name in PALETTES:
        return name
    aliased = PALETTE_ALIASES.get(str(name).strip().lower())
    if aliased and aliased in PALETTES:
        return aliased
    return PALETTE_NAMES[0]


def sample_palette(
    name: str,
    t: float,
    dimmer: float = 1.0,
    alpha: float = 1.0,
    gamma: float = 1.0,
    black_floor_cutoff: int = 3,
) -> QColor:
    """Linearly interpolate a QColor with gamma-curved dimmer, black-floor cutoff, and alpha."""
    stops = PALETTES[resolve_palette_key(name)]
    pos = _clamp(float(t), 0.0, 1.0)
    lin_dim = _clamp(float(dimmer), 0.05, 1.0)
    scale = lin_dim ** max(1.0, float(gamma))
    a = int(round(255.0 * _clamp(float(alpha), 0.0, 1.0)))
    cutoff = max(0, int(black_floor_cutoff))

    c0 = stops[0][1]
    if pos <= stops[0][0]:
        return QColor(
            _black_floor_channel(int(round(c0[0] * scale)), cutoff),
            _black_floor_channel(int(round(c0[1] * scale)), cutoff),
            _black_floor_channel(int(round(c0[2] * scale)), cutoff),
            a,
        )

    for i in range(len(stops) - 1):
        p0, rgb0 = stops[i]
        p1, rgb1 = stops[i + 1]
        if pos <= p1:
            span = max(p1 - p0, 1e-6)
            frac = (pos - p0) / span
            r = int(round((rgb0[0] + (rgb1[0] - rgb0[0]) * frac) * scale))
            g = int(round((rgb0[1] + (rgb1[1] - rgb0[1]) * frac) * scale))
            b = int(round((rgb0[2] + (rgb1[2] - rgb0[2]) * frac) * scale))
            return QColor(
                _black_floor_channel(max(0, r), cutoff),
                _black_floor_channel(max(0, g), cutoff),
                _black_floor_channel(max(0, b), cutoff),
                a,
            )

    clast = stops[-1][1]
    return QColor(
        _black_floor_channel(int(round(clast[0] * scale)), cutoff),
        _black_floor_channel(int(round(clast[1] * scale)), cutoff),
        _black_floor_channel(int(round(clast[2] * scale)), cutoff),
        a,
    )


def build_palette_lut(
    name: str,
    steps: int,
    dimmer: float = 1.0,
    alpha: float = 1.0,
    gamma: float = 1.0,
    black_floor_cutoff: int = 3,
) -> list[QColor]:
    """Precompute an evenly spaced QColor lookup table for fast rendering."""
    count = max(2, int(steps))
    return [
        sample_palette(name, i / (count - 1), dimmer, alpha, gamma, black_floor_cutoff)
        for i in range(count)
    ]
