"""Local & SMB streaming audio playback engine with direct PCM tap and device select."""

from __future__ import annotations

import io
import math
import os
from pathlib import Path
import threading
from typing import Any, Generator

import miniaudio
import numpy as np
from PySide6.QtCore import QThread, Signal

from app.dsp import AudioRingBuffer
from app.state import NATIVE_AUDIO_EXTS, WMF_AUDIO_EXTS, is_extension_playable, is_unc_path
from app.audio_wmf import WMFWorker

def has_pyav_support() -> bool:
    """Compatibility shim: PyAV is not used by the player."""
    return False


class _BytesStreamableSource(miniaudio.StreamableSource):
    """In-memory seekable source backing miniaudio.stream_any for RAM-buffered SMB audio."""

    def __init__(self, data: bytes) -> None:
        super().__init__()
        self._buf = io.BytesIO(data)

    def read(self, num_bytes: int) -> bytes:
        return self._buf.read(num_bytes)

    def seek(self, offset: int, origin: miniaudio.SeekOrigin) -> bool:
        try:
            if origin == miniaudio.SeekOrigin.START:
                self._buf.seek(offset, io.SEEK_SET)
            elif origin == miniaudio.SeekOrigin.CURRENT:
                self._buf.seek(offset, io.SEEK_CUR)
            elif hasattr(miniaudio.SeekOrigin, "END") and origin == miniaudio.SeekOrigin.END:
                self._buf.seek(offset, io.SEEK_END)
            else:
                return False
            return True
        except Exception:
            return False


class TrackPreloadWorker(QThread):
    """Reads SMB/UNC tracks into RAM off the GUI thread to eliminate mid-song stutters."""

    loaded = Signal(int, str, object, str)  # (generation, full_path, bytes_or_None, error_msg)

    def __init__(self, generation: int, full_path: str, max_preload_mb: int = 150) -> None:
        super().__init__()
        self._generation = int(generation)
        self._full_path = str(full_path)
        self._max_bytes = max(1, int(max_preload_mb)) * 1024 * 1024

    def run(self) -> None:
        p = self._full_path
        if not is_unc_path(p):
            # Local files stream directly with minimal memory footprint
            self.loaded.emit(self._generation, p, None, "")
            return
        try:
            st = os.stat(p)
            size_b = int(st.st_size)
            if 0 < size_b <= self._max_bytes:
                with open(p, "rb") as fh:
                    data = fh.read()
                self.loaded.emit(self._generation, p, data, "")
            else:
                # Oversized mix/set (> smb_preload_max_mb): stream directly
                self.loaded.emit(self._generation, p, None, "")
        except OSError as exc:
            self.loaded.emit(self._generation, p, None, f"NAS read failed: {exc}")
        except Exception as exc:
            self.loaded.emit(self._generation, p, None, str(exc))


def _probe_memory_info(data: bytes, ext: str) -> tuple[float, str]:
    """Return (duration_sec, format_label) from an in-memory audio byte buffer."""
    low = ext.lower()
    fmt = low.lstrip(".").upper() or "AUDIO"
    try:
        if low == ".mp3":
            info = miniaudio.mp3_get_info(data)
            return max(0.0, float(info.duration or 0.0)), "MP3"
        if low == ".flac":
            info = miniaudio.flac_get_info(data)
            return max(0.0, float(info.duration or 0.0)), "FLAC"
        if low == ".ogg":
            info = miniaudio.vorbis_get_info(data)
            return max(0.0, float(info.duration or 0.0)), "OGG"
        if low == ".wav":
            info = miniaudio.wav_get_info(data)
            return max(0.0, float(info.duration or 0.0)), "WAV"
    except Exception:
        pass
    return 0.0, fmt


class LocalAudioPlayer:
    """Decodes and plays local & UNC audio with lock-safe PCM tap and device selection."""

    def __init__(
        self,
        ring_buffer: AudioRingBuffer,
        sample_rate: int = 48000,
        channels: int = 2,
    ) -> None:
        self._ring_buffer = ring_buffer
        self.sample_rate = max(8000, int(sample_rate))
        self.channels = max(1, int(channels))

        self._lock = threading.Lock()
        self._path: Path | None = None
        self._memory_bytes: bytes | None = None
        self._duration_sec = 0.0
        self._total_frames = 0
        self._position_frames = 0
        self._device_name = ""

        self._volume = 0.85
        self._pre_fader = True
        self._playing = False
        self._paused = False
        self._eof_reached = False
        self._track_ended_flag = False
        self._last_rms_dbfs = -120.0

        self._gen: Generator[Any, int, None] | None = None
        self._wmf: WMFWorker | None = None
        self._playback_error = ""
        self._decoder_failed = False
        self._gen_primed = False
        self._remainder = np.zeros((0, self.channels), dtype=np.float32)

        self._device: miniaudio.PlaybackDevice | None = None
        self._device_started = False

    @staticmethod
    def list_playback_devices() -> list[dict[str, Any]]:
        """Enumerate available Windows playback output devices via miniaudio."""
        out: list[dict[str, Any]] = []
        try:
            devs = miniaudio.Devices()
            for d in devs.get_playbacks():
                name = str(d.get("name") or "").strip()
                if name:
                    out.append({"name": name, "id": d.get("id")})
        except Exception:
            pass
        return out

    @staticmethod
    def probe_file(path: Path) -> dict[str, Any]:
        """Read basic title, format, and duration metadata for a local audio file."""
        fmt = path.suffix.lstrip(".").upper() or "AUDIO"
        duration = 0.0
        try:
            info = miniaudio.get_file_info(str(path))
            duration = float(getattr(info, "duration", 0.0) or 0.0)
            file_fmt = getattr(info, "file_format", None)
            if file_fmt is not None and hasattr(file_fmt, "name"):
                fmt = str(file_fmt.name).upper()
        except Exception:
            duration = 0.0
        return {
            "path": path,
            "title": path.stem,
            "format": fmt,
            "duration": max(0.0, duration),
        }

    def _open_stream_locked(self, seek_frame: int) -> None:
        if self._gen is not None:
            try:
                self._gen.close()
            except Exception:
                pass
            self._gen = None
        self._gen_primed = False
        self._remainder = np.zeros((0, self.channels), dtype=np.float32)
        if self._path is None:
            return

        safe_seek = max(0, int(seek_frame))
        if self._total_frames > 0:
            safe_seek = min(safe_seek, self._total_frames)
        ext = self._path.suffix.lower()
        self._playback_error = ""
        self._decoder_failed = False

        if ext in WMF_AUDIO_EXTS:
            seek_sec = safe_seek / float(self.sample_rate)
            if self._wmf is not None and self._wmf.status()[0]:
                self._wmf.close()
                self._wmf = None
            if self._wmf is None:
                self._wmf = WMFWorker(self._path, self._memory_bytes, self.sample_rate,
                                      self.channels, seek_sec)
            else:
                self._wmf.seek(seek_sec)
        elif self._memory_bytes is not None:
            self._gen = miniaudio.stream_any(
                _BytesStreamableSource(self._memory_bytes),
                output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=self.channels,
                sample_rate=self.sample_rate,
                frames_to_read=1024,
                seek_frame=safe_seek,
            )
        else:
            self._gen = miniaudio.stream_file(
                str(self._path),
                output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=self.channels,
                sample_rate=self.sample_rate,
                frames_to_read=1024,
                seek_frame=safe_seek,
            )

        self._position_frames = safe_seek
        self._eof_reached = False

    def load(
        self,
        path: Path,
        preloaded_bytes: bytes | None = None,
        duration_hint: float = 0.0,
        title: str = "",
        format_name: str = "",
    ) -> dict[str, Any]:
        """Load a local or RAM-preloaded UNC audio track and prepare its decoder stream."""
        raw_str = str(path)
        if is_unc_path(raw_str):
            target = Path(raw_str)
        else:
            target = Path(raw_str).resolve()

        ext = target.suffix.lower()
        if not is_extension_playable(ext):
            raise RuntimeError(f"Format '{ext}' is not supported by the built-in decoders on this platform.")

        if preloaded_bytes is not None:
            mem_dur, mem_fmt = _probe_memory_info(preloaded_bytes, ext)
            dur = mem_dur if mem_dur > 0.0 else max(0.0, float(duration_hint or 0.0))
            meta = {
                "path": target,
                "title": title or target.stem,
                "format": format_name or mem_fmt,
                "duration": dur,
            }
        else:
            if not os.path.isfile(str(target)):
                raise FileNotFoundError(f"Audio file not found: {target}")
            if ext in NATIVE_AUDIO_EXTS:
                meta = self.probe_file(target)
                if meta["duration"] <= 0.0 and duration_hint > 0.0:
                    meta["duration"] = float(duration_hint)
            else:
                dur = 0.0
                if dur <= 0.0 and duration_hint > 0.0:
                    dur = float(duration_hint)
                meta = {
                    "path": target,
                    "title": title or target.stem,
                    "format": format_name or ext.lstrip(".").upper(),
                    "duration": dur,
                }
            if title:
                meta["title"] = title
            if format_name:
                meta["format"] = format_name

        with self._lock:
            if self._wmf is not None:
                self._wmf.close()
                self._wmf = None
            self._path = target
            self._memory_bytes = preloaded_bytes
            self._duration_sec = float(meta["duration"])
            self._total_frames = int(round(self._duration_sec * self.sample_rate))
            self._playing = False
            self._paused = False
            self._track_ended_flag = False
            self._last_rms_dbfs = -120.0
            self._playback_error = ""
            self._open_stream_locked(0)
        return meta

    def set_output_device(self, device_name: str) -> tuple[bool, str]:
        """Select playback output device by name (empty string = Windows default)."""
        target_name = str(device_name or "").strip()
        old_dev = None
        should_restart = False
        with self._lock:
            if target_name == self._device_name and self._device is not None:
                return True, ""
            self._device_name = target_name
            if self._device is not None:
                old_dev = self._device
                self._device = None
                self._device_started = False
                should_restart = self._playing and not self._paused

        if old_dev is not None:
            try:
                old_dev.stop()
            except Exception:
                pass
            try:
                old_dev.close()
            except Exception:
                pass

        if should_restart:
            with self._lock:
                return self._ensure_device_started_locked()
        return True, ""

    def _resolve_device_id_locked(self) -> Any:
        if not self._device_name:
            return None
        want = self._device_name.lower()
        for dev in self.list_playback_devices():
            if dev["name"].lower() == want:
                return dev["id"]
        for dev in self.list_playback_devices():
            if want in dev["name"].lower():
                return dev["id"]
        return None

    def _ensure_device_started_locked(self) -> tuple[bool, str]:
        if self._device is not None and self._device_started:
            return True, ""

        try:
            dev_id = self._resolve_device_id_locked()
            device = miniaudio.PlaybackDevice(
                output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=self.channels,
                sample_rate=self.sample_rate,
                buffersize_msec=120,
                device_id=dev_id,
            )
            cb_gen = self._device_callback()
            next(cb_gen)  # PlaybackDevice requires a primed generator
            device.start(cb_gen)
            self._device = device
            self._device_started = True
            return True, ""
        except Exception as exc:
            self._device = None
            self._device_started = False
            return False, f"Failed to start audio output device: {exc}"

    def _device_callback(self) -> Generator[bytes, int, None]:
        """Variable-frame callback generator feeding miniaudio PlaybackDevice."""
        num_frames = yield b""
        while True:
            n = int(num_frames) if num_frames else 1024
            if n <= 0:
                n = 1024
            with self._lock:
                if not self._playing or self._paused or (self._gen is None and self._wmf is None) or self._eof_reached:
                    self._last_rms_dbfs = -120.0
                    out = np.zeros((n, self.channels), dtype=np.float32)
                else:
                    out, ended = self._pull_frames_locked(n)
                    if ended:
                        self._playing = False
                        self._paused = False
                        self._track_ended_flag = True
                        self._last_rms_dbfs = -120.0
            num_frames = yield out.tobytes()

    def _decode_chunk_locked(self, needed_frames: int) -> np.ndarray | None:
        if self._eof_reached:
            return None
        if self._wmf is not None:
            raw, eof, error, duration = self._wmf.read_nowait()
            self._update_wmf_status_locked(error, duration)
            if error:
                return None
            if raw is None:
                self._eof_reached = eof
                return None
            arr = np.frombuffer(raw, dtype=np.float32)
            usable = (arr.size // self.channels) * self.channels
            return arr[:usable].reshape(-1, self.channels).copy() if usable else None
        if self._gen is None:
            return None
        try:
            if not self._gen_primed:
                self._gen_primed = True
                raw = next(self._gen)
            else:
                raw = self._gen.send(max(256, int(needed_frames)))
        except StopIteration:
            self._eof_reached = True
            return None
        except Exception as exc:
            self._eof_reached = True
            self._playing = False
            self._decoder_failed = True
            self._playback_error = f"Audio decoding failed: {exc}"
            return None

        if raw is None or len(raw) == 0:
            self._eof_reached = True
            return None

        arr = np.frombuffer(raw, dtype=np.float32)
        usable = (arr.size // self.channels) * self.channels
        if usable <= 0:
            return None
        return arr[:usable].reshape(-1, self.channels).copy()

    def _pull_frames_locked(self, num_frames: int) -> tuple[np.ndarray, bool]:
        """Pull num_frames PCM frames, tap mono float32 to ring buffer, and scale output."""
        n = max(1, int(num_frames))
        chunks: list[np.ndarray] = []
        collected = 0

        if self._remainder.shape[0] > 0:
            take = min(n, self._remainder.shape[0])
            chunks.append(self._remainder[:take])
            self._remainder = self._remainder[take:]
            collected += take

        while collected < n and not self._eof_reached:
            needed = n - collected
            decoded = self._decode_chunk_locked(needed)
            if decoded is None:
                break
            take = min(needed, decoded.shape[0])
            chunks.append(decoded[:take])
            if take < decoded.shape[0]:
                self._remainder = decoded[take:]
            collected += take

        if chunks:
            raw_block = np.concatenate(chunks, axis=0)
        else:
            raw_block = np.zeros((0, self.channels), dtype=np.float32)

        actual_frames = raw_block.shape[0]
        if actual_frames < n:
            pad = np.zeros((n - actual_frames, self.channels), dtype=np.float32)
            full_block = np.concatenate((raw_block, pad), axis=0)
        else:
            full_block = raw_block

        vol = self._volume
        scaled_block = (full_block * vol).astype(np.float32, copy=False)

        if actual_frames > 0:
            self._position_frames += actual_frames
            tap_source = raw_block if self._pre_fader else (raw_block * vol)
            if self.channels > 1:
                mono = tap_source.mean(axis=1)
            else:
                mono = tap_source[:, 0]
            rms = float(np.sqrt(np.mean(mono * mono)))
            self._last_rms_dbfs = 20.0 * math.log10(max(rms, 1e-6))
            self._ring_buffer.write(mono, self.sample_rate)

        ended = self._eof_reached and self._remainder.shape[0] == 0 and not self._decoder_failed
        return scaled_block, ended

    def pull_frames_for_test(self, num_frames: int) -> np.ndarray:
        """Headless decode helper verifying PCM tap, volume scaling, seeking, and EOF."""
        with self._lock:
            out, ended = self._pull_frames_locked(num_frames)
            if ended:
                self._playing = False
                self._paused = False
                self._track_ended_flag = True
            return out

    def play(self) -> tuple[bool, str]:
        with self._lock:
            if self._path is None:
                return False, "No audio file loaded."
            if self._eof_reached or (self._gen is None and self._wmf is None):
                self._open_stream_locked(0)
            self._track_ended_flag = False
            self._paused = False
            self._playing = True
            ok, err = self._ensure_device_started_locked()
            if not ok:
                self._playing = False
            return ok, err

    def pause(self) -> None:
        with self._lock:
            if self._playing:
                self._playing = False
                self._paused = True
                self._last_rms_dbfs = -120.0

    def stop(self) -> None:
        with self._lock:
            self._playing = False
            self._paused = False
            self._track_ended_flag = False
            self._last_rms_dbfs = -120.0
            if self._path is not None:
                self._open_stream_locked(0)

    def seek(self, seconds: float) -> None:
        with self._lock:
            if self._path is None:
                return
            target_sec = max(0.0, float(seconds))
            if self._duration_sec > 0.0:
                target_sec = min(self._duration_sec, target_sec)
            target_frame = int(round(target_sec * self.sample_rate))
            self._open_stream_locked(target_frame)
            self._track_ended_flag = False

    def set_volume(self, volume: float) -> None:
        with self._lock:
            self._volume = max(0.0, min(1.0, float(volume)))

    def set_pre_fader(self, enabled: bool) -> None:
        with self._lock:
            self._pre_fader = bool(enabled)

    def get_rms_dbfs(self) -> float:
        with self._lock:
            return self._last_rms_dbfs

    def current_path(self) -> Path | None:
        with self._lock:
            return self._path

    def get_position_sec(self) -> float:
        with self._lock:
            pos = self._position_frames / float(self.sample_rate)
            if self._duration_sec > 0.0:
                return min(self._duration_sec, pos)
            return pos

    def get_duration_sec(self) -> float:
        with self._lock:
            if self._wmf is not None:
                error, duration = self._wmf.status()
                self._update_wmf_status_locked(error, duration)
            return self._duration_sec

    def _update_wmf_status_locked(self, error: str, duration: float) -> None:
        if duration > 0:
            self._duration_sec = duration
            self._total_frames = int(round(duration * self.sample_rate))
        if error and not self._decoder_failed:
            self._playback_error = error
            self._decoder_failed = True
            self._playing = False
            self._paused = False
            self._eof_reached = True

    def consume_playback_error(self) -> str:
        """Return asynchronous decoder failures once, without auto-advancing."""
        with self._lock:
            if self._wmf is not None and not self._playback_error and not self._eof_reached:
                error, duration = self._wmf.status()
                self._update_wmf_status_locked(error, duration)
            error, self._playback_error = self._playback_error, ""
            return error

    def is_playing(self) -> bool:
        with self._lock:
            return self._playing and not self._paused

    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    def consume_track_ended(self) -> bool:
        """Thread-safe one-shot check for playlist auto-advancement."""
        with self._lock:
            if self._track_ended_flag:
                self._track_ended_flag = False
                return True
            return False

    def close(self) -> None:
        with self._lock:
            self._playing = False
            self._paused = False
            self._last_rms_dbfs = -120.0
            device = self._device
            self._device = None
            self._device_started = False
            self._memory_bytes = None
            if self._wmf is not None:
                self._wmf.close()
                self._wmf = None
            if self._gen is not None:
                try:
                    self._gen.close()
                except Exception:
                    pass
                self._gen = None
        if device is not None:
            try:
                device.stop()
            except Exception:
                pass
            try:
                device.close()
            except Exception:
                pass
