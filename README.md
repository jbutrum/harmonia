# Harmonia

Harmonia is an offline, portable Windows audio visualizer, local music player, precision frequency meter, and lightweight VJ console for projectors, TVs, classrooms, stages, and dvLED walls.

Built on a **C/C++ Engine Room, Python Cockpit** architecture, Harmonia keeps UI, presets, and show orchestration in Python while delegating heavy real-time decoding, shader rendering, and offline video export to optional drop-in C/C++ binaries in `.\bin\` (gitignored):

- `bin\MPV\` — `mpv.exe` + `yt-dlp.exe` for optional web video/audio streaming, `.m3u` playlists, A–B looping, speed control, and `loudnorm` filtering via JSON IPC
- `bin\libprojectM-4.1.8\` — hardware-accelerated `.milk` MilkDrop shader engine + presets
- `bin\ffmpeg-9.1\` / `bin\` — optional `ffmpeg.exe` for deterministic offline `.mp4` frame-capture export

*(Harmonia launches and plays local files cleanly even when `.\bin\` is empty—zero Python or external binaries are required in the compiled executable.)*

## Highlights

- **100% offline & portable:** no cloud APIs, metadata lookups, telemetry, or first-run downloads; runs from a folder or USB drive
- **dvLED discipline:** 1:1 physical pixel output, PassThrough DPI scaling, true `#000000` black, click-through overlay (`Aphanēs`), same-screen safe stacking, and a software master dimmer (`5–100%`)
- **Live input + local player:** native `PyAudioWPatch` WASAPI loopback for speakers, headphones, and optical S/PDIF output, plus microphone/Line-In rigs (no VB-CABLE required) alongside `miniaudio` / WMF local playback
- **Built-In Library:** searchable local/NAS collection, genre/artist/album facets, list/grid views, and a non-destructive queue
- **Studio lyrics:** sidecar `.lrc` playback, Enhanced-LRC word timing, static live sample preview, alignment, offset, strict `Auto-Show When Present` (OFF default), and reactive text styles
- **Easy, Studio, and 5-tab Pro Mode:**
  - `Visualizer · Arithmos` — 3-column **button-grid preset picker** (57+ gallery presets including **9 Image-Reactive** modes, **5 Crowd / Event VU Meters**, **SPAN / Lab** precision analyzer, and **MilkDrop** `.milk`), upgraded **8-band color picker** (quick swatches, hex/live preview, `Save`/`Reset`/`Random`/`Auto`, right-click/`Shift+Click` copy/paste), save-on-the-fly Mythic 5-Stage Quick Presets, and a **vertical mixer fader** bottom dock
  - `Display · Perainonta` — multi-monitor bounds, `Screen Snap`, `Simulate Resolution`, background slideshows, blackout modes, and Desktop Clock
  - `Presets · Attunements` — hotkey preset cards (`1–4`) and lyric-style recall
  - `Audio · Apeiron` — WASAPI loopback/mic routing, `mpv` + `yt-dlp` stream controls (`loudnorm`, A–B loop, speed), and `.m3u` queue builder
  - `Compositor · Synthesis` — 4-Layer × 8-Column VJ deck, horizontal A/B crossfader, drag-and-drop FX/masks, BPM clock, and SMPTE/LTC timecode cues
- **Hardware-console control layout:** vertical mixer faders for primary level/mix throws in `Arithmos`, paired with horizontal sliders for secondary trims, FX, A/B crossfader, and timeline scrubbing

## Screenshots

![Harmonia 1080p visualizer output with audio-reactive lyrics](docs/screenshots/01-output-reactive-lyrics.png)

| Studio Mode Controls | Library Browser (`Alt+L` / `Ctrl+L`) |
| --- | --- |
| ![Studio Mode reactive lyrics controls](docs/screenshots/02-studio-mode.png) | ![Harmonia Library browser with sidebar and Genre, Artist, Album facets](docs/screenshots/03-library-facets.png) |
| ![Library Album Grid view](docs/screenshots/04-library-album-grid.png) | ![Transparent overlay over neutral backdrop](docs/screenshots/06-transparent-overlay.png) |
| ![Pro Mode Visualizer Arithmos vertical mixer](docs/screenshots/07-pro-mixer-arithmos.png) | ![Display Perainonta bounds and slideshow](docs/screenshots/08-display-perainonta.png) |
| ![Crowd and Event VU Meters](docs/screenshots/09-crowd-vu-meters.png) | ![Visualizer Gallery showcase](docs/screenshots/10-visualizer-gallery-showcase.png) |

![Wide 1920x128 ribbon layout with Backing Pill EQ](docs/screenshots/05-wide-ribbon-banner.png)

## Library and keyboard controls

- `Alt+L` or `Ctrl+L`: open/focus the Library browser
- `Ctrl+F`: inside the Library, focus Search
- `Enter`: in the track table/grid, play the selected track or album
- `Alt+Enter` or `Shift+Q`: enqueue selection without interrupting playback
- `Ctrl+Q`: Quit Harmonia after confirmation; bare `Q` is never used for quitting or enqueueing
- `Space`: blackout; `Ctrl+Shift+H`: rescue console; `1–4`: preset slots

## Supported audio

- `miniaudio`: WAV, FLAC, MP3, Ogg Vorbis
- Windows Media Foundation: M4A, MP4 (audio stream), AAC, ADTS, WMA
- Windows N editions may require Microsoft's free Media Feature Pack
- Opus is not advertised as built-in local playback in the FFmpeg-free release; use an external player with loopback or Line-In

## macOS preview builds

GitHub Actions produces unsigned macOS apps for both Apple-Silicon and Intel Macs.

| Your Mac | Download |
| --- | --- |
| Apple M1/M2/M3/M4 or another Apple-Silicon Mac | `Harmonia-macos-apple-silicon-unsigned` |
| Intel Mac | `Harmonia-macos-intel-unsigned` |

1. Open the [macOS workflow page](https://github.com/jbutrum/harmonia/actions/workflows/macos.yml).
2. Open the newest run marked **passed**.
3. Download the artifact that matches your Mac under **Artifacts**.
4. Unzip it and move `Harmonia.app` to **Applications**.
5. If macOS blocks it, open **System Settings → Privacy & Security**, then choose **Open Anyway**.

For chip detection, installation, BlackHole setup, and testing steps, follow [MACOS_DOWNLOAD.md](MACOS_DOWNLOAD.md).

- The preview uses macOS `Application Support/Harmonia` for settings and the library database.
- Windows global hotkeys are unavailable on macOS.
- The artifacts are unsigned; signing and notarization require a future Apple Developer setup.

The shareable release excludes PyAV/FFmpeg codecs and Qt Multimedia plugins. Open-source licensing and third-party notices are not a legal clearance claim; an owner must finalize Harmonia's own license and artwork provenance before public redistribution.

## Building from source on Windows

Use a 64-bit Windows Python environment. The finalized build used Python 3.15.2.

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pyinstaller Pillow
```

Core runtime dependencies declared in `requirements.txt`:

- PySide6
- NumPy
- miniaudio
- PyAudioWPatch
- tinytag >= 2.3.3

PyInstaller and Pillow are build/runtime packaging dependencies for the Windows release. PyAV is **dev-only** when used by the synthetic fixture generator; it must not be imported by `app/` or bundled in the shareable build.

Build the FFmpeg-free shareable candidate:

```bat
Build_Shareable_Release.bat
```

Audit source and release portability:

```powershell
.\Verify_Portability.ps1 -SourceAudit
.\Verify_Portability.ps1 -Root .\dist\Harmonia-Portable -StrictShareable
.\tools\Verify_FFmpeg_Free_Release.ps1 -Root .\dist\Harmonia-Portable -RequireCleanPortableLayout
```

Run the local test suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -q
```

## Repository layout

- `app/` - application source
- `assets/` and `presets/` - offline presentation assets and starter looks
- `tests/` - regression and synthetic fixture tests
- `tools/` - build/audit/licensing helpers
- `docs/Quick_Start_Guide.html` - printable offline user guide
- `dist/Harmonia-Portable/` - finalized portable runtime when built

## License and notices

Harmonia source and documentation are MIT-licensed; see [LICENSE](LICENSE). This MIT License does not claim exclusive copyright over purely AI-generated raw artwork pixels. See the visual-assets section in `LICENSE` and [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) for provenance and third-party obligations.

Machine-generated third-party notices are in `THIRD_PARTY_NOTICES.txt`, with the built-copy also present in `dist/Harmonia-Portable/THIRD_PARTY_NOTICES.txt` when a release is built.

The repository includes explicit owner-decision placeholders for Harmonia's license/EULA and provenance confirmation for the Mythic Pack artwork and application icon.
