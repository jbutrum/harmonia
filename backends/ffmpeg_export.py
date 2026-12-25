"""Optional offline FFmpeg MP4 video exporter (zero mandatory dependencies)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

import miniaudio
import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QColor, QImage, QPainter

from app.dsp import AudioRingBuffer, DspEngine
from app.lyrics import load_lyrics_for_track
from app.palettes import sample_palette
from app.platform_paths import MAC_PROGRAM_DIRS, executable_name, helper_roots
from app.state import AppState
from visualizers.analyzer import AudioFrameAnalyzer
from visualizers.presets import get_preset


def discover_ffmpeg(app_root: Path | None = None, platform: str | None = None) -> Path | None:
    """Check bin/ffmpeg, bin/ffmpeg*/**, tools/ffmpeg/, then PATH (and Homebrew on a Mac)."""
    platform = platform or sys.platform
    exe = executable_name("ffmpeg", platform)
    if app_root is not None:
        candidates: list[Path] = []
        for root in helper_roots(app_root, platform):
            candidates += [
                root / "bin" / exe,
                root / "bin" / "ffmpeg" / exe,
                root / "bin" / "ffmpeg" / "bin" / exe,
                root / "tools" / "ffmpeg" / exe,
                root / exe,
            ]
            bin_dir = root / "bin"
            if bin_dir.is_dir():
                for sub in sorted(bin_dir.glob("ffmpeg*")):
                    if sub.is_dir():
                        candidates.append(sub / exe)
                        candidates.append(sub / "bin" / exe)
        for cand in candidates:
            if cand.is_file():
                return cand
    found = shutil.which("ffmpeg")
    if found:
        return Path(found)
    if platform == "darwin":
        for folder in MAC_PROGRAM_DIRS:
            if (Path(folder) / exe).is_file():
                return Path(folder) / exe
    return None


def decode_audio_mono(audio_path: Path, ffmpeg_path: Path | None, sample_rate: int = 48000) -> np.ndarray:
    """Decode local audio file to mono float32 PCM using miniaudio or optional ffmpeg."""
    ext = audio_path.suffix.lower()
    if ext in (".wav", ".flac", ".mp3", ".ogg"):
        try:
            decoded = miniaudio.decode_file(
                str(audio_path),
                output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=1,
                sample_rate=sample_rate,
            )
            return np.asarray(decoded.samples, dtype=np.float32)
        except Exception:
            pass

    if ffmpeg_path is not None and ffmpeg_path.is_file():
        cmd = [
            str(ffmpeg_path),
            "-v",
            "error",
            "-i",
            str(audio_path),
            "-f",
            "f32le",
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            "-",
        ]
        kwargs: dict[str, Any] = {}
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        res = subprocess.run(cmd, capture_output=True, check=False, **kwargs)
        if res.returncode == 0 and res.stdout:
            return np.frombuffer(res.stdout, dtype=np.float32).copy()
    raise RuntimeError(f"Unable to decode audio file: {audio_path.name}")


class VideoExportWorker(QThread):
    """Deterministic frame-by-frame offline renderer piping RGBA frames into ffmpeg."""

    progress = Signal(int, int, float)  # current_frame, total_frames, eta_sec
    finished_ok = Signal(bool, str)

    def __init__(
        self,
        ffmpeg_path: Path,
        audio_path: Path,
        output_path: Path,
        width: int,
        height: int,
        fps: int,
        preset_name: str,
        palette_name: str,
        include_lyrics: bool = True,
        state_snapshot: AppState | None = None,
    ) -> None:
        super().__init__()
        self.ffmpeg_path = Path(ffmpeg_path)
        self.audio_path = Path(audio_path)
        self.output_path = Path(output_path)
        self.width = max(64, int(width) & ~1)
        self.height = max(64, int(height) & ~1)
        self.fps = max(1, int(fps))
        self.preset_name = preset_name
        self.palette_name = palette_name
        self.include_lyrics = include_lyrics
        self.state = state_snapshot or AppState()
        self._cancelled = False
        self._proc: subprocess.Popen[bytes] | None = None

    def cancel(self) -> None:
        self._cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def run(self) -> None:
        sr = 48000
        try:
            pcm = decode_audio_mono(self.audio_path, self.ffmpeg_path, sample_rate=sr)
        except Exception as exc:
            self.finished_ok.emit(False, str(exc))
            return

        total_samples = pcm.shape[0]
        duration_sec = total_samples / float(sr)
        total_frames = max(1, int(round(duration_sec * self.fps)))
        dt = 1.0 / float(self.fps)

        dsp = DspEngine(fft_size=4096, low_fft_size=16384, waveform_points=256, silence_timeout_sec=1.0)
        ring = AudioRingBuffer()
        fed_idx = 0
        phase = 0.0
        analyzer = AudioFrameAnalyzer()
        preset = get_preset(self.preset_name)
        lyric_doc = load_lyrics_for_track(self.audio_path) if self.include_lyrics else None

        cmd = [
            str(self.ffmpeg_path),
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{self.width}x{self.height}",
            "-r",
            str(self.fps),
            "-i",
            "-",
            "-i",
            str(self.audio_path),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(self.output_path),
        ]
        kwargs: dict[str, Any] = {}
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        # FFmpeg logs to a file: an unread stderr pipe fills up and stalls a long export.
        log = tempfile.TemporaryFile()
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=log,
                **kwargs,
            )
        except OSError as exc:
            self.finished_ok.emit(False, f"Failed to start ffmpeg: {exc}")
            return

        img = QImage(self.width, self.height, QImage.Format.Format_RGBA8888)
        t_start = time.monotonic()

        def _pal(pos: float, alpha_mult: float = 1.0) -> QColor:
            return sample_palette(self.palette_name, pos, dimmer=1.0, alpha=alpha_mult)

        try:
            assert self._proc.stdin is not None
            for fi in range(total_frames):
                if self._cancelled:
                    self._proc.terminate()
                    self.finished_ok.emit(False, "Export cancelled.")
                    return

                t_sec = fi * dt
                end_idx = min(total_samples, int(round(t_sec * sr)))
                ring.write(pcm[fed_idx:end_idx], sr, timestamp=t_sec)
                fed_idx = end_idx
                dsp.update(ring, self.state, dt, now=t_sec)
                phase += dt * (2.4 + 2.2 * dsp.bass_energy + 1.8 * dsp.beat_pulse)
                frame = analyzer.build_frame(
                    dsp.levels,
                    dsp.peaks,
                    dsp.waveform,
                    bass_energy=dsp.bass_energy,
                    band_energies=dsp.band_energies,
                    beat_pulse=dsp.beat_pulse,
                    overload_energy=dsp.overload_energy,
                    raw_waveform=dsp.raw_waveform,
                    smooth_waveform=dsp.smooth_waveform,
                    phase=phase,
                    dt=dt,
                    audio_active=dsp.audio_active,
                )

                img.fill(QColor(0, 0, 0, 255))
                p = QPainter(img)
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                preset.render(p, frame, float(self.width), float(self.height), _pal, self.state)

                if lyric_doc is not None:
                    text = lyric_doc.lookup(t_sec).active_text
                    if text.strip():
                        from PySide6.QtCore import QRectF, Qt
                        from PySide6.QtGui import QFont, QPen

                        p.setPen(QPen(QColor(0, 229, 255, 190), 1.5))
                        p.setBrush(QColor(8, 11, 18, 200))
                        bw = min(self.width * 0.82, 920.0)
                        bh = max(48.0, self.height * 0.08)
                        bx = (self.width - bw) * 0.5
                        by = self.height * 0.78
                        p.drawRoundedRect(QRectF(bx, by, bw, bh), 12, 12)
                        p.setPen(QColor("#ffffff"))
                        p.setFont(QFont("Segoe UI", max(14, int(round(self.height * 0.03))), QFont.Weight.Bold))
                        p.drawText(QRectF(bx + 12, by, bw - 24, bh), Qt.AlignmentFlag.AlignCenter, text)
                p.end()

                self._proc.stdin.write(bytes(img.constBits()))

                if fi % max(1, self.fps // 2) == 0 or fi == total_frames - 1:
                    elapsed = max(0.01, time.monotonic() - t_start)
                    rate = (fi + 1) / elapsed
                    eta = (total_frames - (fi + 1)) / max(0.1, rate)
                    self.progress.emit(fi + 1, total_frames, eta)

            self._proc.stdin.close()
            self._proc.wait(timeout=120)
            if self._proc.returncode == 0:
                self.finished_ok.emit(True, f"Exported {total_frames} frames to {self.output_path.name}")
            else:
                log.seek(0)
                err_txt = log.read().decode("utf-8", errors="ignore").strip().splitlines()[-1:]
                self.finished_ok.emit(False, f"ffmpeg exited {self._proc.returncode}: {err_txt}")
        except Exception as exc:
            self.finished_ok.emit(False, f"Export error: {exc}")
