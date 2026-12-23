# Harmonia v1.0.0 Release Template

## Release Summary

Harmonia is a 100% offline, portable Windows audio visualizer and local music player designed for projectors, TVs, classrooms, stages, and dvLED walls.

## Included

- Easy, Studio, and Pro experience modes
- Built-In Library browser with search, sidebar views, `Has Lyrics (LRC)` filtering, genre/artist/album facets, list/grid views, and queue controls
- Miniaudio playback for WAV, FLAC, MP3, and Ogg Vorbis
- Windows Media Foundation playback for M4A, MP4 audio, AAC, ADTS, and WMA
- Offline sidecar `.lrc` lyrics, strict `Auto-Show When Present` (OFF default), and optional reactive text styles
- WASAPI loopback, microphone, and Line-In/USB rig capture
- dvLED-safe transparent/black output, alignment tools, 9-point lyric anchors, dimming, and rotation
- Portable first-run layout with no personal settings or media bundled

## Keyboard controls

- `Alt+L` / `Ctrl+L`: open or focus Library
- `Ctrl+F`: Library search
- `Enter`: play selected Library track/album
- `Alt+Enter` / `Shift+Q`: enqueue selection
- `Ctrl+Q`: quit with confirmation; bare `Q` is not bound

## Public-Release Checks

- [ ] SHA-256 digest generated and added to release description
- [ ] Portable ZIP smoke-tested on a clean Windows 10/11 PC
- [ ] FFmpeg/PyAV codec scan reports zero hits
- [ ] Source portability scan reports zero personal paths or UNC names
- [ ] Third-party notices reviewed
- [ ] MIT `LICENSE` reviewed and owner sign-off recorded
- [ ] Mythic Pack/icon artwork provenance confirmed
- [ ] Screenshots sanitized for private library titles and copyrighted lyrics
- [ ] Windows N Media Feature Pack limitations documented

## Known limitations

- Opus requires an external player with Windows loopback or Line-In in the FFmpeg-free release.
- WMF codec availability depends on Windows edition and installed Media Feature Pack codecs.
- The real-audio-device test is skipped unless `HARMONIA_TEST_AUDIO_DEVICE=1` is explicitly enabled.

## Integrity

Attach `Harmonia-Portable.zip` and publish its SHA-256 digest in the GitHub Release assets or notes.
