# Download and Open Harmonia on macOS

Harmonia macOS builds are unsigned preview downloads from GitHub Actions. They are not notarized by Apple.

## 1. Choose the download for your Mac

Open **About This Mac**:

| Mac processor | Download artifact |
| --- | --- |
| Apple M1, M2, M3, M4, or another Apple Silicon chip | `Harmonia-macos-apple-silicon-unsigned` |
| Intel processor | `Harmonia-macos-intel-unsigned` |

If you are unsure, open **Terminal** and run:

```sh
uname -m
```

- `arm64` means Apple Silicon.
- `x86_64` means Intel.

## 2. Download the build

1. Open the [macOS workflow page](https://github.com/jbutrum/harmonia/actions/workflows/macos.yml).
2. Select the newest run marked **passed**.
3. Scroll to **Artifacts**.
4. Download the artifact that matches your Mac.
5. Open the downloaded ZIP and move `Harmonia.app` to **Applications**.

GitHub keeps workflow artifacts for 30 days. Run the workflow again to create a fresh download.

## 3. Open an unsigned app for the first time

macOS will normally block the app because it has no Apple Developer signature.

1. Open `Harmonia.app` once.
2. Open **System Settings → Privacy & Security**.
3. Find the Harmonia security message and click **Open Anyway**.
4. Confirm with **Open**.

You may need to repeat the permission prompt once after moving or updating the app.

## 4. Optional system-audio setup

To visualize sound playing from the Mac:

1. Install [BlackHole](https://existential.audio/blackhole/) (2ch is enough).
2. In macOS **Audio MIDI Setup**, create a Multi-Output Device that includes your speakers and BlackHole.
3. Select that Multi-Output Device in macOS sound settings.
4. In Harmonia, choose **BlackHole** as the system-audio input.

A microphone or line input can be selected directly and does not require BlackHole.

## 5. What to test

- Microphone and selected line-input audio
- System audio with BlackHole
- Local music playback
- Output overlay on a second display
- Overlay transparency and click-through behavior
- MPV streaming controls
- Video/export tools
- MilkDrop if bundled or available

Global Windows hotkeys are unavailable on macOS.

## Reporting a problem

Include the Mac chip, macOS version, downloaded artifact name, and a screenshot or short description of the failure.
