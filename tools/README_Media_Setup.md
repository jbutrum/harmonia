# FFmpeg and projectM setup

Harmonia runs without them. They add two features:

| Feature | Needs in `bin\` |
| --- | --- |
| Export Video | `ffmpeg.exe` |
| MilkDrop (`.milk`) presets | `projectM-4.dll`, `glew32.dll`, and the presets |

`bin\` is not in Git, so set these up again on a new checkout or PC.

## Run it

From the Harmonia folder, with Harmonia closed. This downloads FFmpeg, builds projectM and rebuilds `Harmonia.exe`:

```powershell
powershell -ExecutionPolicy Bypass -File tools\Setup_Media.ps1
```

Try `dist\Harmonia\Harmonia.exe` (start MilkDrop, export a short video), then copy it to J:

```powershell
powershell -ExecutionPolicy Bypass -File tools\Setup_Media.ps1 -Stage Deploy
```

| Stage | What it does |
| --- | --- |
| `FFmpeg` | Downloads the FFmpeg 9.1 Windows build from `BtbN/FFmpeg-Builds`, checks its SHA-256, copies `ffmpeg.exe` to `bin\`. Skipped if already there. |
| `ProjectM` | Builds `projectM-4.dll` from `bin\libprojectM-4.1.8` with GLEW. Skipped if already there. |
| `Exe` | Saves the data folders in `dist\Harmonia`, runs `Build_Portable_Exe.bat`, restores them, adds the `bin\` files. |
| `Deploy` | Runs `Deploy_To_J.bat`. Only when you name it. |

Add `-Force` to download or build again. Saved data stays in `build\dist-backup-<date>`; delete old ones when you like.

## Needed first

- `.venv` with the requirements and PyInstaller (see `Build_Portable_Exe.bat`).
- Visual Studio Build Tools with the C++ workload, including CMake and vcpkg.
- The libprojectM 4.1.8 release source in `bin\libprojectM-4.1.8` (its GitHub release has no Windows DLL), with the
  `.milk` presets under its `presets\` folder.
- An internet connection for the downloads.

## Good to know

- Running `Build_Portable_Exe.bat` on its own wipes `dist\Harmonia`, including its settings and `bin\`. Use the `Exe`
  stage instead.
- `Deploy_To_J.bat` keeps J's `config\settings.json` and `config\library.db`, and also adds anything in `bin\` that J
  does not have, including the source folders and MPV.
- projectM does not initialize GLEW, and it draws to framebuffer 0. `backends\projectm_backend.py` handles both
  (`glewInit`, and a `QOpenGLWindow` rather than a `QOpenGLWidget`).
- This FFmpeg build is GPL licensed. Do not put it in a shareable release; `tools\Verify_FFmpeg_Free_Release.ps1`
  belongs to that check.
