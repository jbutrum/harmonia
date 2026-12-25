"""Live audio capture through miniaudio, for systems without WASAPI (macOS).

Has the same public methods as LoopbackEngine. A Mac has no built-in loopback input, so system audio is a
virtual input device such as BlackHole, and microphone and line-in are the other inputs.
"""

from __future__ import annotations

from collections import deque
import sys
import threading
import time
from typing import Any

import miniaudio
import numpy as np

from app.audio_loopback import LoopbackEngine, _to_dbfs
from app.dsp import AudioRingBuffer

# Names of virtual devices that carry the computer's own sound.
SYSTEM_AUDIO_DEVICES: tuple[str, ...] = ("blackhole", "soundflower", "loopback")
NO_SYSTEM_AUDIO = "No system audio device found. Install BlackHole and send the Mac's sound output to it"
SAMPLE_RATE = 48000
CHANNELS = 2
STALL_SEC = 2.0


def is_system_audio_device(name: str) -> bool:
    low = str(name).casefold()
    return any(token in low for token in SYSTEM_AUDIO_DEVICES)


def make_capture_engine(ring_buffer: AudioRingBuffer, platform: str | None = None) -> Any:
    """WASAPI on Windows, miniaudio elsewhere."""
    if (platform or sys.platform) == "win32":
        return LoopbackEngine(ring_buffer=ring_buffer)
    return PortableCaptureEngine(ring_buffer)


class PortableCaptureEngine:
    HOLD_SEC = LoopbackEngine.HOLD_SEC
    component_name = "miniaudio"

    def __init__(self, ring_buffer: AudioRingBuffer) -> None:
        self._ring_buffer = ring_buffer
        self._lock = threading.Lock()
        self._device: Any = None
        self._active_name = ""
        self._active_mode = ""
        self._status = "Idle"
        self._error_reason = ""
        self._last_reconnect_reason = "Startup"
        self._started_at = 0.0
        self._reset_levels_locked()

    def _reset_levels_locked(self) -> None:
        self._rms = 0.0
        self._peak = 0.0
        self._rms_dbfs = -120.0
        self._peak_dbfs = -120.0
        self._last_packet_time = 0.0
        self._last_audio_time = 0.0
        self._cb_timestamps: deque[float] = deque(maxlen=512)

    @staticmethod
    def is_available() -> bool:
        return True

    def is_running(self) -> bool:
        with self._lock:
            return self._device is not None

    def active_device_name(self) -> str:
        with self._lock:
            return self._active_name

    def active_mode(self) -> str:
        with self._lock:
            return self._active_mode

    def status_text(self) -> str:
        with self._lock:
            return self._status

    def get_input_level_rms(self) -> float:
        with self._lock:
            if self._device is None or self._last_audio_time <= 0.0:
                return 0.0
            if (time.monotonic() - self._last_audio_time) > self.HOLD_SEC:
                return 0.0
            return self._rms

    def get_diagnostics(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            stamps = [t for t in self._cb_timestamps if t >= now - 2.0]
            gaps = [(b - a) * 1000.0 for a, b in zip(stamps, stamps[1:])]
            recent = self._last_audio_time > 0.0 and (now - self._last_audio_time) <= self.HOLD_SEC
            span = max(0.25, stamps[-1] - stamps[0]) if gaps else 1.0
            return {
                "stream_alive": self._device is not None,
                "device_name": self._active_name,
                "cb_per_sec": len(gaps) / span,
                "max_gap_ms": max(gaps, default=0.0),
                "status_flags": 0,
                "peak_dbfs": self._peak_dbfs if recent else -120.0,
                "rms_dbfs": self._rms_dbfs if recent else -120.0,
                "fmt_name": "float32",
                "sample_rate": SAMPLE_RATE,
                "channels": CHANNELS,
                "last_packet_time": self._last_packet_time,
                "last_audio_time": self._last_audio_time,
                "last_reconnect_reason": self._last_reconnect_reason,
                "error_reason": self._error_reason,
            }

    # --- devices ---
    def _captures(self) -> list[dict[str, Any]]:
        try:
            return list(miniaudio.Devices().get_captures())
        except Exception:
            return []

    def list_devices(self, mode: str = "pinned_loopback", refresh_pa: bool = False) -> list[dict[str, Any]]:
        system_audio = mode in ("default_loopback", "pinned_loopback")
        matches = [d for d in self._captures() if is_system_audio_device(d["name"]) == system_audio]
        return [
            {
                "index": index,
                "name": str(dev["name"]),
                "channels": CHANNELS,
                "sample_rate": SAMPLE_RATE,
                "is_default": index == 0,
                "raw": dev,
            }
            for index, dev in enumerate(matches)
        ]

    def get_default_loopback_info(self) -> dict[str, Any] | None:
        devices = self.list_devices("default_loopback")
        return devices[0] if devices else None

    def _resolve(self, mode: str, device_name: str) -> dict[str, Any] | None:
        devices = self.list_devices(mode)
        if mode != "default_loopback":
            for dev in devices:
                if dev["name"] == device_name:
                    return dev
        return devices[0] if devices else None

    # --- capture ---
    def _on_audio(self, data: Any) -> None:
        now = time.monotonic()
        samples = np.frombuffer(data, dtype=np.float32)
        usable = (samples.size // CHANNELS) * CHANNELS
        mono = samples[:usable].reshape(-1, CHANNELS).mean(axis=1) if usable else samples[:0]
        peak = float(np.max(np.abs(mono))) if mono.size else 0.0
        rms = float(np.sqrt(np.mean(np.square(mono)))) if mono.size else 0.0
        with self._lock:
            self._last_packet_time = now
            self._cb_timestamps.append(now)
            self._peak, self._rms = peak, rms
            self._peak_dbfs, self._rms_dbfs = _to_dbfs(peak), _to_dbfs(rms)
            if peak > 1e-6:
                self._last_audio_time = now
        if peak > 1e-6:
            self._ring_buffer.write(mono, SAMPLE_RATE, timestamp=now)

    def _feed(self):
        while True:
            data = yield
            self._on_audio(data)

    def _open(self, dev: dict[str, Any], on_data) -> Any:
        device = miniaudio.CaptureDevice(
            input_format=miniaudio.SampleFormat.FLOAT32,
            nchannels=CHANNELS,
            sample_rate=SAMPLE_RATE,
            buffersize_msec=20,
            device_id=dev["raw"]["id"],
        )
        try:
            on_data_started = on_data()
            next(on_data_started)
            device.start(on_data_started)
        except Exception:
            device.close()
            raise
        return device

    def _fail(self, mode: str, reason: str, error: str) -> tuple[bool, str]:
        with self._lock:
            self._active_name = ""
            self._active_mode = mode
            self._error_reason = error
            self._status = f"Disconnected / Reconnecting: {error}"
            self._last_reconnect_reason = reason
            return False, self._status

    def start(
        self,
        mode: str = "default_loopback",
        device_name: str = "",
        refresh_pa: bool = False,
        reason: str = "Startup",
    ) -> tuple[bool, str]:
        self.stop()
        chosen = self._resolve(mode, device_name)
        if chosen is None:
            if mode == "microphone":
                error = "No microphone found (check System Settings > Privacy & Security > Microphone)"
            elif mode == "line_in":
                error = "No physical input devices found"
            else:
                error = NO_SYSTEM_AUDIO
            return self._fail(mode, reason, error)
        try:
            device = self._open(chosen, self._feed)
        except Exception as exc:
            return self._fail(mode, reason, str(exc) or "Stream open failed")
        with self._lock:
            self._device = device
            self._started_at = time.monotonic()
            self._active_name = chosen["name"]
            self._active_mode = mode
            self._error_reason = ""
            self._last_reconnect_reason = reason
            self._status = f"Quiet / Idle: {chosen['name']}"
            return True, self._status

    def poll_watchdog(
        self,
        mode: str,
        selected_device_name: str = "",
        auto_follow_default: bool = True,
    ) -> tuple[bool, str]:
        """Reopen only when buffers stop arriving. Silence still delivers buffers."""
        if mode == "local_player":
            return False, self.status_text()
        with self._lock:
            alive = self._device is not None
            last = max(self._last_packet_time, self._started_at)
        if alive and time.monotonic() - last <= STALL_SEC:
            return False, self.status_text()
        return self.start(mode=mode, device_name=selected_device_name, reason="Stream stopped/error")

    def stop(self) -> None:
        with self._lock:
            device, self._device = self._device, None
            self._active_name = ""
            self._status = "Idle"
        if device is not None:
            try:
                device.close()  # outside the lock: the audio thread takes it
            except Exception:
                pass
        with self._lock:
            self._reset_levels_locked()

    def scan_active_outputs(self, sample_sec: float = 0.40) -> list[dict[str, Any]]:
        """Listen briefly to each system audio device and report which one carries sound."""
        results = []
        for dev in self.list_devices("pinned_loopback")[:8]:
            seen = [0.0, 0.0]

            def probe(seen=seen):
                while True:
                    samples = np.frombuffer((yield), dtype=np.float32)
                    if samples.size and float(np.max(np.abs(samples))) > seen[0]:
                        seen[0] = float(np.max(np.abs(samples)))
                        seen[1] = float(np.sqrt(np.mean(np.square(samples))))

            try:
                device = self._open(dev, probe)
                time.sleep(max(0.15, min(0.8, float(sample_sec))))
                device.close()
            except Exception:
                pass
            results.append(
                {
                    "name": dev["name"],
                    "is_default": dev["is_default"],
                    "peak_dbfs": _to_dbfs(seen[0]),
                    "rms_dbfs": _to_dbfs(seen[1]),
                    "has_signal": _to_dbfs(seen[0]) > -55.0,
                }
            )
        results.sort(key=lambda r: (r["has_signal"], r["is_default"], r["peak_dbfs"]), reverse=True)
        return results

    def close(self) -> None:
        self.stop()
