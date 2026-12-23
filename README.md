# Harmonia

Harmonia is an offline, portable Windows audio visualizer and local music player for projectors, TVs, classrooms, stages, and dvLED walls.

## Highlights

- 100% offline: no cloud APIs, metadata lookups, telemetry, or first-run downloads
- Portable Windows release: unzip and run, with no Python install required
- dvLED discipline: 1:1 physical pixel output, PassThrough DPI scaling, true black, click-through overlay, same-screen safe stacking, and a software master dimmer
- Live input: native PyAudioWPatch WASAPI loopback for speakers, headphones, and optical S/PDIF output, plus microphone and Line-In/USB rigs (no VB-CABLE required)
- Built-In Library: searchable local/NAS collection, genre/artist/album facets, list/grid views, and a non-destructive queue
- Studio lyrics: sidecar `.lrc` playback, Enhanced-LRC word timing, preview, alignment, offset, strict `Auto-Show When Present` (OFF default), and seven optional reactive text styles
- Easy, Studio, and Pro experience modes
- Vertical/portable mixer-style controls, presets, Mythic 5-stage visuals, transparent or solid output backgrounds

## Screenshots

![Harmonia 1080p visualizer output with audio-reactive lyrics](docs/screenshots/01-output-reactive-lyrics.png)

| Studio Mode Controls | Library Browser (`Alt+L` / `Ctrl+L`) |
| --- | --- |
| ![Studio Mode reactive lyrics controls](docs/screenshots/02-studio-mode.png) | ![Harmonia Library browser with sidebar and Genre, Artist, Album facets](docs/screenshots/03-library-facets.png) |
| ![Library Album Grid view](docs/screenshots/04-library-album-grid.png) | ![Transparent overlay over neutral backdrop](docs/screenshots/06-transparent-overlay.png) |

![Wide 1920x128 ribbon layout with Backing Pill EQ](docs/screenshots/05-wide-ribbon-banner.png)

## Download

Download **Harmonia-Portable.zip** from the repository's GitHub Releases page. The ZIP contains a Windows onedir application and the user-editable portable folders.

1. Unzip to a local folder or USB drive.
2. Run `Start_Harmonia.bat` or `Harmonia.exe`.
3. Complete the Quick Setup Wizard.
4. Keep `config/`, `presets/`, `playlists/`, and `media/` beside the executable.

Verify the release archive SHA-256 against the digest published with the GitHub Release:

```powershell
Get-FileHash .\Harmonia-Portable.zip -Algorithm SHA256
```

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
