"""Centralized ancient Greek ontological display names, subtitles, and tooltips.

Display layer only: never used as internal JSON keys in settings.json or presets/*.json.
"""

from __future__ import annotations

UI_LABEL_STYLES: list[str] = ["technical", "bilingual", "classical"]

UI_LABEL_STYLE_NAMES: dict[str, str] = {
    "technical": "Technical",
    "bilingual": "Bilingual",
    "classical": "Classical",
}

WINDOW_TITLES: dict[str, str] = {
    "technical": "Harmonia — dvLED Music Visualizer & VJ Console",
    "bilingual": "Harmonia — The Joint of Sound & Light",
    "classical": "Ἁρμονία · Harmonia — Joint of Sound & Light",
}

HEADER_TITLES: dict[str, str] = {
    "technical": "Harmonia",
    "bilingual": "Harmonia · The Joint of Sound & Light",
    "classical": "Ἁρμονία · Harmos",
}

HEADER_SUBTITLES: dict[str, str] = {
    "technical": "dvLED System Audio Visualizer & VJ Console",
    "bilingual": "harmos (ἁρμός): fitting opposing forces into proportion",
    "classical": "The joint of sound and light · dvLED Visualizer",
}

HEADER_TOOLTIP = (
    "Harmos (ἁρμός): a joint fitting opposing things together "
    "(sound and light, continuity and pixel limit)."
)

# Brand poster copy (from Daedalus Art Poster SVGs)
HERO_TAGLINE = "OFFLINE  /  CLICK-THROUGH  /  dvLED READY"
HERO_SUBTITLE = "Sound and exact pixel geometry, held in one transparent overlay."
HESIOD_FOOTER = (
    "Hesiod, Theogony 933: Harmonia, daughter of Ares and Aphrodite, "
    "opposite Eris — opposing forces reconciled into presence."
)
ONE_PAGER_CARDS: list[dict[str, str]] = [
    {
        "key": "apeiron",
        "eyebrow": "APEIRON",
        "title": "Boundless",
        "desc": (
            "The continuous, unbounded audio signal enters from the left, "
            "unpredictable and alive."
        ),
        "accent": "#00E5FF",
    },
    {
        "key": "perainonta",
        "eyebrow": "PERAINONTA",
        "title": "Limit",
        "desc": (
            "A sharp rectangular pixel boundary with corner ticks fixes "
            "the exact geometry of the wall."
        ),
        "accent": "#E0249A",
    },
    {
        "key": "arithmos",
        "eyebrow": "ARITHMOS",
        "title": "Number",
        "desc": (
            "A crisp mirrored frequency spectrum with peak caps turns "
            "sound into measure."
        ),
        "accent": "#00E5FF",
    },
    {
        "key": "aphanes",
        "eyebrow": "APHANĒS",
        "title": "Unseen",
        "desc": (
            "Layered translucent panes keep your player and screen visible "
            "beneath the overlay."
        ),
        "accent": "#E0249A",
    },
]

# Section headers & tooltips across all three label styles
SECTIONS: dict[str, dict[str, str]] = {
    "audio_input": {
        "technical": "Live Audio Input",
        "bilingual": "Apeiron · Live Audio Input",
        "classical": "Ἄπειρον · Apeiron",
        "subtitle": "Live Audio Input — continuous stream",
        "tooltip": "Ta apeira (Philolaus): the unbounded continuum of live sound.",
    },
    "live_preview": {
        "technical": "dvLED Live Preview (Pixel-Exact)",
        "bilingual": "Optikon · Live Preview (Pixel-Exact)",
        "classical": "Ὀπτικόν · Optikon",
        "subtitle": "Pixel-Exact Live Preview",
        "tooltip": "Scaled 1:1 mirror of the bounded dvLED output canvas.",
    },
    "output_bounds": {
        "technical": "dvLED Output Region",
        "bilingual": "Perainonta · Output Bounds",
        "classical": "Περαίνοντα · Perainonta",
        "subtitle": "dvLED Output Region — X, Y, W, H, Pad",
        "tooltip": "Ta perainonta (Philolaus): numerical limits fixing space and edge.",
    },
    "spectrum": {
        "technical": "Visualizer && VJ Controls",
        "bilingual": "Arithmos · Spectrum && Attunement",
        "classical": "Ἀριθμός · Arithmos",
        "subtitle": "Spectrum & Attunement — ratio, color, decay",
        "tooltip": "Fitting continuous pitch into finite ratio, color, and decay.",
    },
    "presets": {
        "technical": "Preset Bank (Hotkeys 1–4)",
        "bilingual": "Presets · Four Attunements",
        "classical": "Τέσσαρες Ἁρμονίαι · Four Attunements",
        "subtitle": "Quick-recall preset slots (keys 1–4)",
        "tooltip": "Saved ratios for instant recall via hotkeys 1–4.",
    },
    "local_player": {
        "technical": "Local Media Player",
        "bilingual": "Mousikē · Local Media Player",
        "classical": "Μουσική · Mousikē",
        "subtitle": "Built-in offline file player",
        "tooltip": "Optional built-in file player for local WAV/FLAC/OGG/MP3 playback.",
    },
    "lyrics": {
        "technical": "Lyrics Overlay",
        "bilingual": "Logos · Lyrics Overlay",
        "classical": "Λόγος · Logos",
        "subtitle": "Offline synced lyric overlay",
        "tooltip": "Logos (speech & verse): local synced lyrics layered in proportion with sound.",
    },
}

# Compact tab titles (kept short so tabs never clip or jump width across styles)
TAB_TITLES: dict[str, dict[str, str]] = {
    "vj_console": {
        "technical": "VJ Console",
        "bilingual": "VJ Console",
        "classical": "Ἁρμονία · Console",
    },
    "audio": {
        "technical": "Audio Source",
        "bilingual": "Audio · Apeiron",
        "classical": "Ἄπειρον · Audio",
    },
    "music_library": {
        "technical": "Music Library",
        "bilingual": "Library · Mousikē",
        "classical": "Μουσική · Library",
    },
    "visualizer": {
        "technical": "Visualizer",
        "bilingual": "Visualizer · Arithmos",
        "classical": "Ἀριθμός · Visualizer",
    },
    "display": {
        "technical": "dvLED && Display",
        "bilingual": "Display · Perainonta",
        "classical": "Περαίνοντα · Display",
    },
    "presets": {
        "technical": "Presets",
        "bilingual": "Presets · Attunements",
        "classical": "Ἁρμονίαι · Presets",
    },
    "player": {
        "technical": "Local Player",
        "bilingual": "Local Player",
        "classical": "Μουσική",
    },
    "lyrics": {
        "technical": "Lyrics",
        "bilingual": "Lyrics · Logos",
        "classical": "Λόγος · Lyrics",
    },
}

CONTROL_LABELS: dict[str, dict[str, str]] = {
    "gate": {
        "technical": "Gate:",
        "bilingual": "Gate (Eris):",
        "classical": "Eris:",
    },
    "symmetry": {
        "technical": "Bass Symmetry",
        "bilingual": "Bass Symmetry (Palintropos)",
        "classical": "Palintropos · Symmetry",
    },
    "blackout": {
        "technical": "Blackout",
        "bilingual": "Blackout · Yield",
        "classical": "Rest · Blackout",
    },
    "click_through": {
        "technical": "Click-Through Overlay (passes mouse clicks behind EQ)",
        "bilingual": "Click-Through · Aphanēs (passes clicks behind EQ)",
        "classical": "Aphanēs · Unapparent Click-Through",
    },
}

CONTROL_TOOLTIPS: dict[str, str] = {
    "gate": "Eris threshold: suppresses ambient discord and hiss during silence.",
    "bg_mode": (
        "Aphanēs (Heraclitus): Transparent reveals the signal without obscuring "
        "what lies behind; Black/Chroma isolate for capture keying."
    ),
    "click_through": (
        "Aphanēs (Heraclitus): the unapparent connection—present without "
        "obscuring or blocking controls beneath the overlay."
    ),
    "symmetry": (
        "Palintropos (Heraclitus): opposing tension held in balance like a bow and lyre."
    ),
    "blackout": "Blackout [Space]: yields back to rest / silence (or true #000000).",
    "dimmer": "RGB brightness scaling for dvLED hardware (5–100%).",
    "eq_opacity": "Alpha transparency of drawn EQ bars/waves over background video (10–100%).",
}

# Display labels for internal palette keys (internal keys remain unchanged in JSON)
PALETTE_DISPLAY_NAMES: dict[str, str] = {
    "Neon Cyan -> Magenta": "Ares & Aphrodite",
    "Fire": "Eris Ember",
    "Acid Green": "Empedocles Emerald",
    "Warm Gold": "Pythagorean Gold",
    "Ice White": "Aphanēs Ice",
    "Ultra Violet": "Aether Violet",
    "VFD Classic": "Phosphor VFD",
    "Retro Amber": "Helios Amber",
    "Rainbow Spectrum": "Iris Spectrum",
    "Cyber Sunset": "Eos Horizon",
    "Ocean Deep": "Poseidon Deep",
    "Synthwave": "Neon Harmos",
    "Matrix Emerald": "Emerald Flux",
    "Ruby Red": "Crimson Pulse",
    "Arctic Mint": "Boreas Mint",
    "Pure Mono": "Monolith White",
    "Custom": "Custom Palette",
}

# Reverse alias map so old/custom presets referencing display names resolve cleanly
PALETTE_ALIASES: dict[str, str] = {
    display.lower(): internal for internal, display in PALETTE_DISPLAY_NAMES.items()
}

# Unified starter metadata for preset_1.json .. preset_4.json (plain-English name first)
STARTER_PRESET_META: dict[int, tuple[str, str]] = {
    1: (
        "Clean Stage Bars",
        "Bow & Lyre — balanced rounded bars with crisp gold peak caps.",
    ),
    2: (
        "Smooth Ambient Waves",
        "Elysium — calm flowing harmonic ribbons with no sharp peaks.",
    ),
    3: (
        "Transparent Video Overlay",
        "Elements — soft see-through curve floating over slides or video.",
    ),
    4: (
        "High-Contrast LED Wall",
        "Ares & Aphrodite — bold segmented fire bricks built for bright stages.",
    ),
}

# Offline 5-pillar summary for the About Harmonia (?) dialog
ABOUT_PILLARS: list[tuple[str, str]] = [
    (
        "Hesiod · Theogony",
        "Harmonia is born from Ares and Aphrodite—radiance emerging from opposing forces.",
    ),
    (
        "Heraclitus · Palintropos & Aphanēs",
        "Balanced tension like bow and lyre; the unapparent joint stronger than the obvious.",
    ),
    (
        "Philolaus · Apeiron & Perainonta",
        "Continuous sound (the unlimited) meets exact pixel bounds and ratio (the limiting).",
    ),
    (
        "Empedocles · Elemental Mixture",
        "Four roots combine and separate in proportion without erasing what lies beneath.",
    ),
    (
        "Plato · Phaedo (Attunement)",
        "Not a substance stored apart, but the living proportion arising while the instrument plays.",
    ),
]


def normalize_style(style: str) -> str:
    return style if style in UI_LABEL_STYLES else "bilingual"


def palette_display_name(internal_key: str, style: str) -> str:
    st = normalize_style(style)
    if st == "technical":
        return internal_key
    disp = PALETTE_DISPLAY_NAMES.get(internal_key, internal_key)
    if st == "classical":
        return disp
    return f"{disp} ({internal_key})" if disp != internal_key else internal_key
