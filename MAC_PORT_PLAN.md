# Harmonia on macOS: plan for review

Written 2026-12-24. Updated 2026-12-24 after the first Apple-Silicon build passed on GitHub Actions. Real-device testing remains pending on a Mac.

## Goal

Harmonia runs on a Mac from the same source, and Windows behaves exactly as it does today.

Not in this plan: the Mac App Store, automatic installation of BlackHole or helper programs, and M4A or other
formats that Windows decodes today.

## Before any code (step 0)

1. Commit the current work on H (14 changed and 33 untracked entries on 2026-12-24), after a look at what is in it.
2. Pause Antigravity while the Mac work touches these files.
3. Run the tests and record the result as the baseline.

## Steps that can be done now, on Windows

One commit each, tests passing before and after.

| Step | Change | Files | Done when |
| --- | --- | --- | --- |
| 1. Platform paths (complete) | One small module decides where settings and the library live: beside the program on Windows (as now), `~/Library/Application Support/Harmonia` on a Mac | new `app/platform_paths.py`; `app/main.py` and the code that receives `app_root` for `config/` | Windows paths unchanged, proven by a test; Mac paths tested by simulating the platform |
| 2. Helper programs (complete) | Look for `ffmpeg`, `mpv`, `yt-dlp` and `libprojectM-4.dylib` on a Mac, `.exe` and `.dll` on Windows; messages name the right file | `backends/ffmpeg_export.py`, `mpv_backend.py`, `projectm_backend.py`, the messages in `app/control_window.py` | Finder tests for both platforms pass |
| 2b. MPV controls (complete) | Control MPV through a Unix socket on a Mac; Windows keeps its named pipe (added 2026-12-24) | `backends/mpv_backend.py` | Commands and replies pass a simulated socket; real control is checked in step 9 |
| 3. Live audio (complete) | A second capture engine on miniaudio with the same methods as `LoopbackEngine`; Windows keeps WASAPI. On a Mac, system sound is BlackHole chosen as an input | new `app/audio_capture_portable.py`; `app/main.py` picks the engine; the device lists and wording in `app/control_window.py` | Captures a microphone on Windows when the portable engine is forced for testing |
| 4. Windows-only extras (complete) | On a Mac, say plainly that global hotkeys are unavailable; skip Windows-only tests; choose Mac fonts where `Segoe UI` or `Consolas` is named | `app/main.py`, `app/state.py`, `app/output_window.py`, `app/ui/`, `tests/` | No change on Windows |
| 5. Mac runner (complete) | A GitHub Actions job on a Mac that installs the requirements, runs the tests, builds the app and keeps it as a download | new `.github/workflows/macos.yml`, a Mac section in `Harmonia.spec` | The job is green |

The Thesauros image library searches Windows drive letters. On a Mac it finds nothing and Harmonia falls back to its
built-in image. The plan leaves it that way.

## Steps that need the Mac

| Step | Check |
| --- | --- |
| 6. First run | Run from source; list everything that breaks |
| 7. Audio | Playback; microphone; system sound through BlackHole, including the permission prompt |
| 8. Display | Overlay transparency, click-through, exact placement and pixel size on a second display |
| 9. Helpers | MPV streaming, FFmpeg export, MilkDrop (Apple has deprecated OpenGL, so this is the one most likely to fail) |
| 10. Package | Build the `.app`, open it on a clean account, then sign and notarize if you decide to |

## Status and remaining decisions

1. **Porting steps 0 to 5:** complete. The macOS GitHub Actions build is passing.
2. **Mac architecture:** the workflow builds both Apple Silicon and Intel artifacts. Device testing still determines whether each build works beyond a successful startup smoke test.
3. **Signing:** unsigned previews require **Open Anyway**. Signing and notarization require an Apple Developer account and remain optional for later.
4. **Global hotkeys:** unavailable in the macOS build; Windows behavior is unchanged.

## Risks

- Steps 1 to 4 can pass on Windows and still fail on a Mac. Only step 6 onwards proves anything there.
- The overlay and MilkDrop may need real rework once seen on a Mac.
- BlackHole is an extra install for each user. Capturing system sound without it would be a later, separate piece.
