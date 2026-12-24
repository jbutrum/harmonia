# Harmonia User Guide

> *Sound and exact pixel geometry, held in one transparent overlay.*

Harmonia is a portable, offline-first Windows audio visualizer, media player, precision frequency meter, and lightweight VJ console built around a **C/C++ Engine Room, Python Cockpit** architecture.

---

## 1. Core Architecture & Portable Layout

Harmonia separates fast-iterating UI and visual orchestration (**Python**) from heavy real-time audio, video, and shader processing (optional **C/C++ helpers** in `.\bin\`).

```text
H:\Harmonia\                  (staged dev; deployed to J:\Harmonia via Deploy_To_J.bat)
├── Start_Harmonia.bat        Launch Harmonia
├── Deploy_To_J.bat           Portable deployment (preserves settings.json & library.db)
├── config\settings.json      All UI, preset, and audio configuration
├── config\library.db         Local music library index (e.g., local / NAS music folders)
├── playlists\                Saved portable .m3u / .m3u8 queues (gitignored)
└── bin\                      Optional drop-in C/C++ helpers (gitignored)
    ├── MPV\
    │   ├── mpv.exe           Web video/audio streaming, playlists, A–B loop, loudnorm
    │   └── yt-dlp.exe        URL resolver used by mpv (update with: yt-dlp.exe -U)
    ├── ffmpeg-9.1\           (or bin\ / bin\ffmpeg*\bin\) Optional offline .mp4 export
    │   └── ffmpeg.exe        Auto-detected by discover_ffmpeg()
    └── libprojectM-4.1.8\    Optional MilkDrop (.milk) shader engine + presets
```

* **`discover_ffmpeg()` search order:** Checks `bin\ffmpeg.exe`, `bin\ffmpeg*\ffmpeg.exe`, `bin\ffmpeg*\bin\ffmpeg.exe`, `tools\ffmpeg\ffmpeg.exe`, and `PATH`.

* **Zero mandatory external dependencies:** If `.\bin\` is empty, Harmonia still launches normally and plays local audio (`.mp3`, `.flac`, `.wav`, `.m4a`) via `miniaudio` / Windows Media Foundation alongside live `PyAudioWPatch` WASAPI loopback.
* **Transparent click-through overlay (`Aphanēs`):** Output renders with per-pixel transparency (no opaque black box unless enabled) and passes mouse clicks through to whatever sits underneath—making it safe for desktop overlays, video backdrops, and dvLED walls.

---

## 2. Interface Modes (`Easy`, `Studio`, `Pro`)

Switch tiers anytime from the top bar.

* **`Easy` Mode:** Clean **2×2 preset card grid** (`Clean Stage Bars`, `Smooth Ambient Waves`, `Transparent Video Overlay`, `High-Contrast LED Wall`) plus simple controls for `Style`, `Background`, `Shape`, `Colors`, `Brightness (LED Dimmer)`, `See-Through (Opacity)`, `Direction`, `Float`, and `Clock`.
* **`Studio` Mode:** Dedicated workspace for synced offline `.lrc` lyrics (`Logos · Lyrics Overlay`). Includes `Format & Style`, `Position & Timing`, and `Audio-Reactive` tabs, plus a **static sample-lyric preview box** so you can tune fonts, outlines, shadows, and boxes even when no track is playing.
* **`Pro` Mode:** Full VJ console split across five tabs:
  * **`Visualizer · Arithmos`:** Unified 3-column **preset button grid** (no scrolling list for categories), upgraded **8-band color picker** (`Low`–`Peak` with inline quick swatches, hex/live preview, `Save`/`Reset`/`Random`/`Auto`, and right-click/`Shift+Click` copy/paste), Mythic 5-Stage Quick Presets, and a **bottom vertical mixer fader dock** (with inline `Save` / `Save As...` and dirty `*` indicator). Secondary trims and the A/B crossfader use horizontal sliders.
  * **`Display · Perainonta`:** Output bounds (`X, Y, W, H`), `Screen` / `Snap Screen`, background/slideshow folder, overlay flags (`Click-Through`, `Blackout kills to #000000`, `Black Curtain`, `Alignment Grid`, `Standby Emblem`), `Blackout Mode / Fade`, and `Desktop Clock`.
  * **`Presets · Attunements`:** Hotkey preset cards (`1–4`) and lyric-style recall options.
  * **`Audio · Apeiron`:** WASAPI loopback / mic device selector, `mpv` + `yt-dlp` stream settings, `loudnorm`, A–B loop, speed control, and `.m3u` queue builder.
  * **`Compositor · Synthesis`:** 4-Layer × 8-Column VJ deck, A/B crossfader, drag-and-drop FX/masks, BPM sync, and SMPTE/LTC timecode cue scheduler.

**Top Performance Bar (Always Visible):**

* Live output preview thumbnail + `dB` meter
* **`BLACKOUT · YIELD`** kill switch, **`Flash (Pro)`**, **`Freeze`**, **`Align Grid`**, **`Redeploy Output`**, **`Stream URL...`**, **`Export Video...`**, and **`Test`** sweep

---

## 3. Web Streaming & Playlists (`mpv` + `yt-dlp`)

Paste any web video or audio URL (such as YouTube) directly into Harmonia just like `mpv`:

1. Press **`Ctrl+V`** / **`Ctrl+L`** (or click **`Stream URL...`**).
2. Harmonia launches `mpv.exe` via JSON IPC (`\\.\pipe\harmonia-mpv`) and automatically switches the visualizer input to **`PyAudioWPatch` WASAPI loopback** so frequencies react in real time.
3. Choose between:
   * **Audio Only (`--no-video`):** Zero video window overhead.
   * **Video Mode:** Borderless window aligned behind Harmonia's transparent overlay (`Sync Bounds`).
4. **Built-in `mpv` tools (in `Audio · Apeiron`):**
   * **Loudness Normalize (`loudnorm`):** Levels volume across YouTube tracks so visualizers and VU meters stay consistent.
   * **A–B Loop (`Set A` / `Set B` / `Clear`):** Seamless looping for drops, highlights, or ambient segments.
   * **Speed Selector:** `0.5×` – `2.0×`.
   * **Queue & `.m3u` Builder:** Append URLs or local files, reorder, shuffle, loop, and export/load portable `.m3u` playlists in `.\playlists\`.

> **Tip:** Switching back to a local track cleanly terminates the `mpv` subprocess. If YouTube changes its player signatures, update `yt-dlp` directly without touching Harmonia: `.\bin\yt-dlp.exe -U`.

---

## 4. Visualizer Gallery & Metering Modes

All built-in presets share one ~60 FPS **`AudioFrame`** (`spectrum`, `waveform`, `bands`, `beat`/`flux`, `rms_db`, `peak_db`, `session_peak_db`).

### A. Reactive Presets (`[` / `]` to Cycle)

* **Core Spectrum & Waveforms:** `Bars`, `Segmented LED`, `Mirrored Bars`, `Filled Curve`, `Triggered Wave`, `Frequency Waves`, `Waveform + Bars`, `Radial`, `Dot Matrix`, `Polygon Ring`, `Diamond Pulse`, `Starburst`, `Crisp Log Bars`, `Mirrored Center Bars`, `LED Matrix Bars`, `Waterfall Spectrogram`, `Split-Stereo Spectrum`, `Smooth Ribbon Wave`, `Neon Oscilloscope`, `Ridge-Line Horizon`, `Dual Mirror Wave`, `Energy Envelope`.
* **Ambient & Cosmic:** `Aether Bloom`, `Cosmic Nebula`, `Solar Flare`, `Starfield`, `Radial Void`.
* **Retro, Pixel & Glitch:** `BBS Glitch`, `Pixel Heartbeat`, `Pixel Party`, `Synth Board`, `Synthwave`.
* **Vibrant & Playful:** `Bubblegum Bliss`, `Chibi Meter`, `Confetti Blast`, `Lumenade`, `Metallic Candy`, `Sonic Candy`, `Unicorn Magic`.
* **Geometric, Organic & Wave:** `Kaleidoscope`, `Liquid Crystal`, `Mind Pulse`, `Neural Synapse`, `Rainbow Waveform`, `Circular Sunburst`, `Concentric Beat Rings`, `Harmonic Rose`, `Frequency Radar`, `Tunnel Grid`.

### B. Crowd & Event VU Meters (Sports / Pep Rallies)

Built for high-contrast visibility from a distance on gyms, arenas, and dvLED walls. Supports both loopback audio and **live microphone input**:

* `Analog Needle VU` — Sweeping retro needle arc (`-20` to `+3 dB`) with clip/peak lamp.
* `Crowd Roar Thermometer` — Segmented LED meter with a glowing **`session_peak_db` high-score marker**.
* `Dual Stereo LED Ladder` — Bold `L/R` segmented ladders with peak-hold ticks.
* `Stadium dB Tachometer` — Wide semi-circular gauge with numeric peak/RMS readout.
* `Hype Overload Pulse` — Escalating chevrons/rings that strobe cleanly past your redline threshold.
* Press **`R`** (or **`Reset Peak`**) to clear the high-score marker between rounds.

### C. Image-Reactive Modes (9 Presets, Your Artwork Library)

Uses the slideshow folder configured in **`Display · Perainonta`**:

* `Beat-Pump Backdrop` — Subtle zoom pulse on `beat`, drift on `mid`, brightness swell on `sub`.
* `Image-Masked Spectrum` — Reveals your artwork dynamically inside moving `Bars`, `Sunburst`, or `Rings` geometry.
* `Chromatic Glitch / Slice` — Horizontal slice offsets and RGB split on `flux` / `high` spikes.
* `Audio-Displacement Ripple` — Concentric radial wave distortion triggered by `beat` / `sub` energy.
* `Kaleidoscope Audio Mirror` — 6/8-segment radial mirror of the active image with slow `mid`-driven rotation and `beat` zoom.
* `Color-Split Duotone` — Luminance-mapped duotone tint driven by Harmonia's active palette colors, reacting to `bass` and `high` energy.
* `LED Dot-Matrix Photo` — Grid of circles/squares sampling image brightness, with dot radius modulated by matching `spectrum` bands.
* `Parallax Depth Drift` — Smooth, ambient pan/tilt/zoom layers driven by `mid` energy and `bar_phase`.
* `Scanline Wave Displacement` — Horizontal scanline offsets driven directly by the real-time `waveform`, with subtle brightness swell on `flux`.

> **Note on Auto-Palette Sync:** `Auto-Palette Sync` is a checkbox in **`Stage Output & Flags`** (not a preset row). When enabled, it samples dominant colors from the active image to automatically tint visualizer bars, glow, and peak caps.

### D. Precision Spectrum Analyzer (`SPAN / Lab`)

A calibrated metering tool for judging mix frequency balance and stereo width (Voxengo SPAN-style):

* **FFT Block Size:** `1024`, `2048`, `4096`, `8192`, `16384` (Hann / Blackman-Harris windowing).
* **Slope / Tilt:** `0.0`, `+3.0`, or **`+4.5 dB/oct`** default (pink-noise slope where balanced mixes read visually flat).
* **Channel Routing:** `Stereo (Sum)`, `L / R` split, or **`Mid / Side` (`M/S`)** dual-trace overlay.
* **Hover Crosshair:** Displays exact cursor **Frequency (Hz)**, closest **Musical Note**, and **Level (dBFS)**.

### E. Preset Grid, 8-Band Color Picker & Bottom Vertical Fader Dock (`Arithmos`)

* **3-Column Preset Button Grid:** Category pills (`All`, `Spectrum`, `Wave`, `Geo`, `VU`, `Cosmic+`, `Image`, `MilkDrop`) dynamically populate a compact 3-column grid of toggleable buttons synced with `[` / `]`.
* **Upgraded 8-Band Color Picker:** Click any swatch (`Low`–`Peak`) for an inline picker with 16 LED-safe quick swatches, hex input, live visualizer preview, and full color wheel. Right-click or `Shift+Click` to copy/paste hex colors between bands, or use **`Save`**, **`Reset`**, **`Random`**, and **`Auto`** beside the `Palette` dropdown.
* **Bottom Vertical Fader Dock:** Primary tuning controls sit across the bottom of `Arithmos` as **vertical mixer faders** (simulating the natural feel of a light or sound board) in three side-by-side groups, while secondary trims (`Overload`, `Smoothing`, `BG Dim`, `Edge Pad`, `Gamma`, `Noise Gate`, `Mic Boost`) and the A/B crossfader remain horizontal sliders:

1. **Signal & Response:** `Gain / Trim`, `Floor (Range)`, `High Tilt`, `Attack (Snap)`, `Decay (Smooth)`
2. **Geometry & Resolution:** `Bands` (up to `128`, with `5/12/16/32/64` quick pills), `Bar Gap`, `Min/Max Hz`, `Range` (`Full`, `Music`, `Bass`, `Vocal`)
3. **Stage Output & Save:** `LED Dimmer`, `EQ Opacity`, `VU Cal`, `Peak / Float`, `Direction`, `Mask`, `Bass Symmetry`, `Peak Caps`, `Flip Vertical`, `Auto-Palette Sync`, `Reset Defaults`, and inline **`Save` / `Save As...`**

*(Controls irrelevant to the active preset—like `Bar Gap` during `Cosmic Nebula`—are dimmed automatically.)*

---

## 5. VJ Compositor, FX/Masks & BPM Sync *(Phase 2)*

* **4-Layer × 8-Column Deck (`Compositor · Synthesis`):** Stack visualizers, artwork, and solid colors. Click a column header (`Col 1–8`) to trigger all assigned slots in sync.
* **Blend Modes & A/B Crossfader:** Per-layer opacity, Mute (`M`), Solo (`S`), blend modes (`Normal`, `Add`, `Screen`, `Multiply`, `Overlay`, `Difference`), and Bus `Off`/`A`/`B` assignment.
* **Effects & Masks:** Drag-and-drop ordered effect chains on **Layer** or **Master** (`Brightness/Contrast`, `Saturation`, `Hue Shift`, `Invert`, `RGB Split`, `Mirror`, `Pixelate`, `Scanlines`, `Beat Zoom Pulse`, `Strobe/Flash`) with parameter binding to `sub`, `bass`, `mid`, `high`, `beat_phase`, or `bar_phase`. Add feathered **Rect, Circle, or Image Alpha Masks**.
* **BPM Clock:** Combine auto-detect, **Tap Tempo (`Tap`)**, manual BPM entry, `÷2 / ×2`, and `Resync`.
* **Command Bus:** Every live trigger routes through one internal `dispatch(action_id, value)` interface—ready for future MIDI and DMX controllers.

---

## 6. Pro Show Control & Offline Export *(Phase 3)*

* **MilkDrop (`.milk`) Shaders (`libprojectM-4.1.8`):** Select the **`MilkDrop`** category in `Arithmos` to load hardware-accelerated `.milk` presets from your local folder, complete with `◀ Prev` / `Next ▶` (`[` / `]`), `Random`, `Auto` advance, `Lock Preset`, `FPS` cap, and `Soft Cut` transitions.
* **SMPTE Timecode (`HH:MM:SS:FF`):** Toggle frame-accurate display (`24`, `25`, `29.97 NDF/DF`, `30`, `60 fps`). Schedule VJ columns, blackouts, and flashes on exact timestamps (`+ Cue at TC`), or enable **`LTC Audio Lock`** to sync to an external Linear Timecode audio feed.
* **FFmpeg MP4 Export (`Export Video...`):** If `.\bin\ffmpeg.exe` is present, render any local audio track + active visualizer (and optional `.lrc` lyrics) offline at deterministic `30` or `60 fps` (`1080p`, `1440p`, `4K`) into a razor-sharp `.mp4` with zero dropped frames.

---

## 7. Quick Keyboard Shortcuts

| Key | Action |
| --- | --- |
| **`Ctrl+V` / `Ctrl+L`** | Paste / open web video or audio URL via `mpv` (or focus Library on `Alt+L`/`Ctrl+L`) |
| **`[` / `]`** | Previous / Next visualizer or `.milk` preset |
| **`Space`** | Toggle Blackout (`Fade Out` or `Hard Cut`) |
| **`F`** | Freeze / unfreeze visuals |
| **`R`** | Reset Peak / High-Score hold (VU meters & `SPAN / Lab`) |
| **`Alt+1` – `Alt+5`** | Trigger Mythic 5-Stage Quick Presets (`I · Ismenia` – `V · Elysium`) |
| **`N`** | Next Mythic stage |
| **`Ctrl+Shift+H`** | Global rescue: bring Console Window to front from anywhere |
| **`Ctrl+Shift+B`** | Global Emergency Blackout (instant Hard Cut E-Stop) |
| **`Ctrl+Q`** | Quit Harmonia after confirmation |
