"""Live Windows audio capture (WASAPI loopback + Line-In/Mic) via PyAudioWPatch."""

from __future__ import annotations

from collections import deque
import ctypes
from ctypes import wintypes
import math
import sys
import threading
import time
from typing import Any

import numpy as np

from app.dsp import AudioRingBuffer

pyaudio: Any = None
HAS_LOOPBACK = False


class LoopbackUnavailableError(RuntimeError):
    """Raised when PyAudioWPatch or a usable WASAPI loopback device is missing."""


def _load_pyaudio() -> Any:
    """Lazy-import PyAudioWPatch; never import it during app module startup."""
    global pyaudio, HAS_LOOPBACK
    if pyaudio is not None:
        HAS_LOOPBACK = True
        return pyaudio
    try:
        import pyaudiowpatch as module
    except ImportError:
        pyaudio = None
        HAS_LOOPBACK = False
        return None
    pyaudio = module
    HAS_LOOPBACK = True
    return pyaudio


def _loopback_available() -> bool:
    return _load_pyaudio() is not None


def list_wasapi_loopback_devices() -> list[dict[str, Any]]:
    module = _load_pyaudio()
    if module is None:
        raise LoopbackUnavailableError(
            "PyAudioWPatch is not installed. Native System Audio loopback is unavailable."
        )
    pa = None
    try:
        pa = module.PyAudio()
        loopbacks = list(pa.get_loopback_device_info_generator())
        if not loopbacks:
            raise LoopbackUnavailableError("No WASAPI loopback device is currently available.")
        default_name = ""
        try:
            default_name = str(module.PyAudio.get_default_wasapi_loopback if False else "")
            default_name = str(pa.get_default_wasapi_loopback().get("name", ""))
        except Exception:
            default_name = ""
        return [
            {
                "index": int(dev["index"]),
                "name": str(dev["name"]),
                "channels": max(1, int(dev.get("maxInputChannels", 2))),
                "sample_rate": int(round(float(dev.get("defaultSampleRate", 48000)))),
                "is_default": bool(default_name and str(dev.get("name", "")) == default_name),
                "raw": dict(dev),
            }
            for dev in loopbacks
        ]
    except LoopbackUnavailableError:
        raise
    except Exception as exc:
        raise LoopbackUnavailableError(f"Could not enumerate WASAPI loopback devices: {exc}") from exc
    finally:
        if pa is not None:
            try:
                pa.terminate()
            except Exception:
                pass


class WasapiLoopbackCapture:
    """Standalone native WASAPI loopback capture with a silence watchdog."""

    def __init__(
        self,
        on_pcm: Any,
        preferred_device_name: str = "",
        frames_per_buffer: int = 1024,
        silence_timeout_sec: float = 0.25,
    ) -> None:
        self._on_pcm = on_pcm
        self._preferred_name = preferred_device_name
        self._frames_per_buffer = max(32, int(frames_per_buffer))
        self._silence_timeout_sec = max(0.03, float(silence_timeout_sec))
        self._pa = None
        self._stream = None
        self._stop = threading.Event()
        self._watchdog: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_packet_ts = 0.0
        self._silence_sent = False
        self.device_name = ""
        self.sample_rate = 48000
        self.channels = 2

    @staticmethod
    def _normalized_name(name: str) -> str:
        return str(name).casefold().replace("[loopback]", "").strip()

    def start(self) -> None:
        module = _load_pyaudio()
        if module is None:
            raise LoopbackUnavailableError("PyAudioWPatch is not installed.")
        pa = module.PyAudio()
        try:
            loopbacks = list(pa.get_loopback_device_info_generator())
            if not loopbacks:
                raise LoopbackUnavailableError("No WASAPI loopback device is currently available.")
            dev = None
            preferred = self._normalized_name(self._preferred_name)
            if preferred:
                dev = next((d for d in loopbacks if preferred == self._normalized_name(str(d.get("name", "")))), None)
            if dev is None:
                try:
                    dev = dict(pa.get_default_wasapi_loopback())
                except Exception:
                    dev = dict(loopbacks[0])
            if dev is None:
                raise LoopbackUnavailableError("Could not resolve a WASAPI loopback endpoint.")

            self.device_name = str(dev.get("name", ""))
            self.sample_rate = int(round(float(dev.get("defaultSampleRate", 48000))))
            self.channels = max(1, int(dev.get("maxInputChannels", 2)))

            stream = None
            is_float = True
            try:
                stream = pa.open(
                    format=module.paFloat32,
                    channels=self.channels,
                    rate=self.sample_rate,
                    input=True,
                    input_device_index=int(dev["index"]),
                    frames_per_buffer=self._frames_per_buffer,
                    stream_callback=self._callback(True),
                )
            except OSError:
                is_float = False
                stream = pa.open(
                    format=module.paInt16,
                    channels=self.channels,
                    rate=self.sample_rate,
                    input=True,
                    input_device_index=int(dev["index"]),
                    frames_per_buffer=self._frames_per_buffer,
                    stream_callback=self._callback(False),
                )

            self._pa = pa
            self._stream = stream
            self._stop.clear()
            with self._lock:
                self._last_packet_ts = time.monotonic()
                self._silence_sent = False
            stream.start_stream()
            self._watchdog = threading.Thread(target=self._silence_watchdog_loop, name="harmonia-wasapi-watchdog", daemon=True)
            self._watchdog.start()
        except LoopbackUnavailableError:
            try:
                pa.terminate()
            except Exception:
                pass
            raise
        except Exception as exc:
            try:
                pa.terminate()
            except Exception:
                pass
            raise LoopbackUnavailableError(f"Could not open WASAPI loopback '{self.device_name}': {exc}") from exc

    def _callback(self, is_float: bool):
        module = _load_pyaudio()
        channels = self.channels
        dtype = np.float32 if is_float else np.int16
        bytes_per_frame = channels * np.dtype(dtype).itemsize

        def callback(in_data, frame_count, time_info, status_flags):
            if self._stop.is_set() or not in_data:
                return (None, module.paContinue)
            usable = (len(in_data) // bytes_per_frame) * bytes_per_frame
            if usable <= 0:
                return (None, module.paContinue)
            pcm = np.frombuffer(in_data[:usable], dtype=dtype).reshape(-1, channels)
            if not is_float:
                pcm = pcm.astype(np.float32) / 32768.0
            if channels == 1:
                stereo = np.repeat(pcm, 2, axis=1)
            elif channels == 2:
                stereo = pcm
            else:
                stereo = pcm[:, :2]
            with self._lock:
                self._last_packet_ts = time.monotonic()
                self._silence_sent = False
            self._on_pcm(stereo.copy(), self.sample_rate)
            return (None, module.paContinue)

        return callback

    def _silence_watchdog_loop(self) -> None:
        zeros = np.zeros((self._frames_per_buffer, 2), dtype=np.float32)
        poll_sec = max(0.03, self._silence_timeout_sec / 4.0)
        while not self._stop.wait(poll_sec):
            emit = False
            with self._lock:
                if time.monotonic() - self._last_packet_ts >= self._silence_timeout_sec and not self._silence_sent:
                    self._silence_sent = True
                    emit = True
            if emit:
                self._on_pcm(zeros.copy(), self.sample_rate)

    def stop(self) -> None:
        self._stop.set()
        if self._watchdog is not None and self._watchdog.is_alive():
            self._watchdog.join(timeout=1.0)
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                if stream.is_active():
                    stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        pa = self._pa
        self._pa = None
        if pa is not None:
            try:
                pa.terminate()
            except Exception:
                pass


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


_CLSID_MMDeviceEnumerator = _GUID(
    0xBCDE0395, 0xE52F, 0x467C, (ctypes.c_ubyte * 8)(0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E)
)
_IID_IMMDeviceEnumerator = _GUID(
    0xA95664D2, 0x9614, 0x4F35, (ctypes.c_ubyte * 8)(0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6)
)


def _get_windows_default_render_endpoint_id() -> str | None:
    """Query the live Windows default audio render endpoint GUID via COM (no new deps)."""
    if sys.platform != "win32":
        return None
    ole32 = ctypes.windll.ole32
    enum_ptr = ctypes.c_void_p()
    dev_ptr = ctypes.c_void_p()
    id_ptr = ctypes.c_wchar_p()
    com_inited = False
    try:
        hr = ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
        if hr in (0, 1):
            com_inited = True

        hr = ole32.CoCreateInstance(
            ctypes.byref(_CLSID_MMDeviceEnumerator),
            None,
            1 | 4 | 16,  # CLSCTX_ALL
            ctypes.byref(_IID_IMMDeviceEnumerator),
            ctypes.byref(enum_ptr),
        )
        if hr != 0 or not enum_ptr.value:
            return None

        enum_vtbl = ctypes.cast(
            ctypes.cast(enum_ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
            ctypes.POINTER(ctypes.c_void_p),
        )
        get_default_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
        )(enum_vtbl[4])
        if get_default_fn(enum_ptr, 0, 0, ctypes.byref(dev_ptr)) != 0 or not dev_ptr.value:
            return None

        dev_vtbl = ctypes.cast(
            ctypes.cast(dev_ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
            ctypes.POINTER(ctypes.c_void_p),
        )
        get_id_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_wchar_p),
        )(dev_vtbl[5])
        if get_id_fn(dev_ptr, ctypes.byref(id_ptr)) != 0 or not id_ptr.value:
            return None
        return str(id_ptr.value)
    except Exception:
        return None
    finally:
        if id_ptr.value:
            try:
                ole32.CoTaskMemFree(id_ptr)
            except Exception:
                pass
        for ptr in (dev_ptr, enum_ptr):
            if ptr.value:
                try:
                    vtbl = ctypes.cast(
                        ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
                        ctypes.POINTER(ctypes.c_void_p),
                    )
                    release_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
                    release_fn(ptr)
                except Exception:
                    pass
        if com_inited:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


def _to_dbfs(amp: float) -> float:
    return 20.0 * math.log10(max(amp, 1e-9))


def evaluate_signal_hint(
    stream_alive: bool,
    rms_dbfs: float,
    peak_dbfs: float,
    last_audio_age: float,
    noise_gate_db: float,
    input_mode: str = "",
) -> tuple[str, str]:
    """Return a calm, plain-English (severity, message) status hint for schools & artists."""
    is_mic = input_mode == "microphone"
    system = "Mac" if sys.platform == "darwin" else "Windows"
    privacy = "System Settings > Privacy & Security" if sys.platform == "darwin" else "Windows Privacy"
    if not stream_alive:
        if is_mic:
            return ("warn", f"Microphone unavailable — check {privacy} > Microphone settings")
        return ("warn", "Waiting for audio device...")
    recent = last_audio_age >= 0.0 and last_audio_age < 1.50
    if recent and peak_dbfs >= -1.0:
        if is_mic:
            return ("clip", "Mic too loud — lower Mic Boost or step back")
        return ("clip", "Input too loud — turn down mixer/source")
    if recent and (rms_dbfs >= noise_gate_db or peak_dbfs >= noise_gate_db + 3.0):
        if -55.0 < peak_dbfs < -34.0:
            if is_mic:
                return ("quiet", f"Mic very quiet — raise Mic Boost or {system} mic level")
            return ("quiet", f"Very quiet — check {system}/mixer volume")
        return ("ok", "Live microphone connected" if is_mic else "Live audio connected")
    if is_mic:
        return ("idle", "Microphone ready — speak, clap, or play music")
    return ("idle", "Connected — waiting for audio to play")


class LoopbackEngine:
    """Captures Windows default loopback, pinned loopback, or physical Line-In/Mic."""

    HOLD_SEC = 0.50
    component_name = "PyAudioWPatch"

    def __init__(self, ring_buffer: AudioRingBuffer) -> None:
        self._ring_buffer = ring_buffer
        self._lock = threading.Lock()
        self._pa: Any = None
        self._stream: Any = None
        self._active_name = ""
        self._active_mode = ""
        self._active_endpoint_id: str | None = None
        self._status = "Idle"
        self._error_reason = ""
        self._last_reconnect_reason = "Startup"

        self._stream_alive = False
        self._channels = 2
        self._sample_rate = 48000
        self._fmt_name = "paFloat32"

        self._rms = 0.0
        self._peak = 0.0
        self._rms_dbfs = -120.0
        self._peak_dbfs = -120.0
        self._last_packet_time = 0.0
        self._last_audio_time = 0.0
        self._status_flags_count = 0
        self._cb_timestamps: deque[float] = deque(maxlen=512)
        self._max_gap_ms = 0.0

    @staticmethod
    def is_available() -> bool:
        return _loopback_available()

    def _ensure_pa_locked(self) -> Any:
        module = _load_pyaudio()
        if module is None:
            return None
        if self._pa is None:
            self._pa = pyaudio.PyAudio()
        return self._pa

    def _recreate_pa_locked(self) -> Any:
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None
        module = _load_pyaudio()
        if module is None:
            return None
        self._pa = module.PyAudio()
        return self._pa

    def is_running(self) -> bool:
        with self._lock:
            return self._stream_alive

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
        """Return recent mono RMS amplitude (0.0..1.0) with 0.5 s hold."""
        with self._lock:
            if not self._stream_alive or self._last_audio_time <= 0.0:
                return 0.0
            if (time.monotonic() - self._last_audio_time) > self.HOLD_SEC:
                return 0.0
            return self._rms

    def get_diagnostics(self) -> dict[str, Any]:
        """Return decoupled stream health and real-time callback telemetry."""
        now = time.monotonic()
        with self._lock:
            # Prune rolling callback timestamps older than 2.0 s for accurate live cb/s & gap
            cutoff = now - 2.0
            while self._cb_timestamps and self._cb_timestamps[0] < cutoff:
                self._cb_timestamps.popleft()
            ts_list = list(self._cb_timestamps)
            if len(ts_list) >= 2:
                span = max(0.25, ts_list[-1] - ts_list[0])
                cb_per_sec = (len(ts_list) - 1) / span
                max_gap_ms = max(
                    (ts_list[i] - ts_list[i - 1]) * 1000.0 for i in range(1, len(ts_list))
                )
            elif len(ts_list) == 1:
                cb_per_sec = 0.5
                max_gap_ms = 0.0
            else:
                cb_per_sec = 0.0
                max_gap_ms = 0.0

            audio_recent = (
                self._last_audio_time > 0.0 and (now - self._last_audio_time) <= self.HOLD_SEC
            )
            return {
                "stream_alive": self._stream_alive,
                "device_name": self._active_name,
                "cb_per_sec": cb_per_sec,
                "max_gap_ms": max_gap_ms,
                "status_flags": self._status_flags_count,
                "peak_dbfs": self._peak_dbfs if audio_recent else -120.0,
                "rms_dbfs": self._rms_dbfs if audio_recent else -120.0,
                "fmt_name": self._fmt_name,
                "sample_rate": self._sample_rate,
                "channels": self._channels,
                "last_packet_time": self._last_packet_time,
                "last_audio_time": self._last_audio_time,
                "last_reconnect_reason": self._last_reconnect_reason,
                "error_reason": self._error_reason,
            }

    def get_default_loopback_info(self) -> dict[str, Any] | None:
        if _load_pyaudio() is None:
            return None
        with self._lock:
            pa = self._ensure_pa_locked()
            if pa is None:
                return None
            try:
                return dict(pa.get_default_wasapi_loopback())
            except Exception:
                try:
                    wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
                    default_out_idx = int(wasapi_info["defaultOutputDevice"])
                    default_out = pa.get_device_info_by_index(default_out_idx)
                    default_name = str(default_out.get("name", ""))
                    for dev in pa.get_loopback_device_info_generator():
                        if default_name and default_name in str(dev.get("name", "")):
                            return dict(dev)
                except Exception:
                    return None
        return None

    @staticmethod
    def _get_default_input_name_locked(pa: Any) -> str:
        """Return the Windows default WASAPI capture/microphone device name, or empty string."""
        if pa is None or _load_pyaudio() is None:
            return ""
        try:
            wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            def_in_idx = int(wasapi_info.get("defaultInputDevice", -1))
            if def_in_idx >= 0:
                return str(pa.get_device_info_by_index(def_in_idx).get("name", ""))
        except Exception:
            pass
        try:
            return str(pa.get_default_input_device_info().get("name", ""))
        except Exception:
            return ""

    def list_devices(
        self,
        mode: str = "pinned_loopback",
        refresh_pa: bool = False,
    ) -> list[dict[str, Any]]:
        if _load_pyaudio() is None:
            return []

        devices: list[dict[str, Any]] = []
        with self._lock:
            if refresh_pa and not self._stream_alive:
                pa = self._recreate_pa_locked()
            else:
                pa = self._ensure_pa_locked()
            if pa is None:
                return []

            try:
                if mode in ("default_loopback", "pinned_loopback"):
                    default_name = ""
                    try:
                        default_name = str(pa.get_default_wasapi_loopback().get("name", ""))
                    except Exception:
                        default_name = ""
                    for dev in pa.get_loopback_device_info_generator():
                        name = str(dev.get("name", ""))
                        devices.append(
                            {
                                "index": int(dev["index"]),
                                "name": name,
                                "channels": max(1, int(dev.get("maxInputChannels", 2))),
                                "sample_rate": int(
                                    round(float(dev.get("defaultSampleRate", 48000)))
                                ),
                                "is_default": bool(default_name and name == default_name),
                                "raw": dict(dev),
                            }
                        )
                elif mode in ("microphone", "line_in"):
                    wasapi_idx = None
                    try:
                        wasapi_idx = pa.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
                    except Exception:
                        wasapi_idx = None
                    default_in_name = self._get_default_input_name_locked(pa)

                    wasapi_inputs: list[dict[str, Any]] = []
                    fallback_inputs: list[dict[str, Any]] = []
                    for dev in pa.get_device_info_generator():
                        if (
                            int(dev.get("maxInputChannels", 0)) <= 0
                            or bool(dev.get("isLoopbackDevice", False))
                        ):
                            continue
                        dname = str(dev.get("name", ""))
                        entry = {
                            "index": int(dev["index"]),
                            "name": dname,
                            "channels": max(1, int(dev.get("maxInputChannels", 1))),
                            "sample_rate": int(
                                round(float(dev.get("defaultSampleRate", 48000)))
                            ),
                            "is_default": bool(default_in_name and dname == default_in_name),
                            "raw": dict(dev),
                        }
                        if wasapi_idx is not None and dev.get("hostApi") == wasapi_idx:
                            wasapi_inputs.append(entry)
                        else:
                            fallback_inputs.append(entry)
                    devices = wasapi_inputs if wasapi_inputs else fallback_inputs
                    if mode == "microphone":
                        mic_tokens = ("mic", "headset", "array", "webcam", "usb", "yeti", "blue", "rode", "shure")
                        devices.sort(
                            key=lambda d: (
                                bool(d["is_default"]),
                                any(tok in d["name"].lower() for tok in mic_tokens),
                                d["name"].lower(),
                            ),
                            reverse=True,
                        )
            except Exception:
                return []
        return devices

    def _open_device_info_locked(
        self,
        dev_info: dict[str, Any],
        mode: str,
        reason: str,
    ) -> tuple[bool, str]:
        pa = self._ensure_pa_locked()
        if pa is None or _load_pyaudio() is None:
            self._status = "PyAudioWPatch unavailable"
            self._error_reason = self._status
            return False, self._status

        channels = max(1, int(dev_info.get("maxInputChannels", 2)))
        sample_rate = max(8000, int(round(float(dev_info.get("defaultSampleRate", 48000)))))
        dev_index = int(dev_info["index"])
        dev_name = str(dev_info.get("name", ""))

        self._channels = channels
        self._sample_rate = sample_rate
        self._rms = 0.0
        self._peak = 0.0
        self._rms_dbfs = -120.0
        self._peak_dbfs = -120.0
        self._last_packet_time = 0.0
        self._last_audio_time = 0.0
        self._status_flags_count = 0
        self._cb_timestamps.clear()
        self._max_gap_ms = 0.0
        self._last_reconnect_reason = reason

        format_attempts = (
            ("paFloat32", pyaudio.paFloat32, np.float32, 1.0),
            ("paInt32", pyaudio.paInt32, np.int32, 2147483648.0),
            ("paInt16", pyaudio.paInt16, np.int16, 32768.0),
        )
        last_err: Exception | None = None

        # Prefer native PortAudio/WASAPI buffer period (0), fall back to 1024 if driver rejects 0
        for fpb in (0, 1024):
            for fmt_name, fmt_const, np_dtype, scale in format_attempts:
                stream = None
                try:
                    def _callback(
                        in_data: bytes | None,
                        frame_count: int,
                        time_info: dict[str, Any],
                        status_flags: int,
                        _dt=np_dtype,
                        _sc=scale,
                    ) -> tuple[None, int]:
                        now = time.monotonic()
                        with self._lock:
                            self._last_packet_time = now
                            self._cb_timestamps.append(now)
                            if status_flags:
                                self._status_flags_count += 1
                        if in_data:
                            arr = np.frombuffer(in_data, dtype=_dt)
                            if _dt != np.float32:
                                arr = arr.astype(np.float32) / _sc
                            usable = (arr.size // channels) * channels
                            if usable > 0:
                                if channels > 1:
                                    mono = arr[:usable].reshape(-1, channels).mean(axis=1)
                                else:
                                    mono = arr[:usable]
                                peak_val = float(np.max(np.abs(mono)))
                                rms_val = float(np.sqrt(np.mean(np.square(mono))))
                                with self._lock:
                                    self._peak = peak_val
                                    self._rms = rms_val
                                    self._peak_dbfs = _to_dbfs(peak_val)
                                    self._rms_dbfs = _to_dbfs(rms_val)
                                    if peak_val > 1e-6:
                                        self._last_audio_time = now
                                if peak_val > 1e-6:
                                    self._ring_buffer.write(mono, sample_rate, timestamp=now)
                        return (None, pyaudio.paContinue)

                    stream = pa.open(
                        format=fmt_const,
                        channels=channels,
                        rate=sample_rate,
                        input=True,
                        input_device_index=dev_index,
                        frames_per_buffer=fpb,
                        stream_callback=_callback,
                    )
                    stream.start_stream()

                    self._stream = stream
                    self._fmt_name = fmt_name
                    self._active_name = dev_name
                    self._active_mode = mode
                    self._active_endpoint_id = (
                        _get_windows_default_render_endpoint_id()
                        if mode == "default_loopback"
                        else None
                    )
                    self._stream_alive = True
                    self._error_reason = ""
                    self._status = f"Quiet / Idle: {dev_name}"
                    return True, self._status
                except Exception as exc:
                    last_err = exc
                    if stream is not None:
                        try:
                            stream.stop_stream()
                            stream.close()
                        except Exception:
                            pass

        self._stream = None
        self._active_name = ""
        self._active_mode = mode
        self._stream_alive = False
        self._error_reason = str(last_err) if last_err else "Stream open failed"
        self._status = f"Disconnected / Reconnecting: {self._error_reason}"
        return False, self._status

    def _resolve_device_locked(
        self,
        mode: str,
        device_name: str,
    ) -> dict[str, Any] | None:
        pa = self._ensure_pa_locked()
        if pa is None or _load_pyaudio() is None:
            return None

        if mode == "default_loopback":
            try:
                return dict(pa.get_default_wasapi_loopback())
            except Exception:
                try:
                    wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
                    default_out_idx = int(wasapi_info["defaultOutputDevice"])
                    default_out = pa.get_device_info_by_index(default_out_idx)
                    default_name = str(default_out.get("name", ""))
                    loopbacks = list(pa.get_loopback_device_info_generator())
                    for dev in loopbacks:
                        if default_name and default_name in str(dev.get("name", "")):
                            return dict(dev)
                    return dict(loopbacks[0]) if loopbacks else None
                except Exception:
                    return None

        if mode == "pinned_loopback":
            loopbacks = list(pa.get_loopback_device_info_generator())
            preferred = str(device_name).casefold().replace("[loopback]", "").strip()
            if preferred:
                for dev in loopbacks:
                    name = str(dev.get("name", "")).casefold().replace("[loopback]", "").strip()
                    if name == preferred:
                        return dict(dev)
            try:
                default_dev = dict(pa.get_default_wasapi_loopback())
                if default_dev:
                    return default_dev
            except Exception:
                pass
            return dict(loopbacks[0]) if loopbacks else None

        if mode in ("microphone", "line_in"):
            wasapi_idx = None
            try:
                wasapi_idx = pa.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
            except Exception:
                wasapi_idx = None
            default_in_name = self._get_default_input_name_locked(pa)
            wasapi_inputs = []
            fallback_inputs = []
            for dev in pa.get_device_info_generator():
                if int(dev.get("maxInputChannels", 0)) <= 0 or bool(
                    dev.get("isLoopbackDevice", False)
                ):
                    continue
                if wasapi_idx is not None and dev.get("hostApi") == wasapi_idx:
                    wasapi_inputs.append(dev)
                else:
                    fallback_inputs.append(dev)
            candidates = wasapi_inputs if wasapi_inputs else fallback_inputs
            if device_name:
                for dev in candidates:
                    if str(dev.get("name", "")) == device_name:
                        return dict(dev)
            if default_in_name:
                for dev in candidates:
                    if str(dev.get("name", "")) == default_in_name:
                        return dict(dev)
            return dict(candidates[0]) if candidates else None

        return None

    def start(
        self,
        mode: str = "default_loopback",
        device_name: str = "",
        refresh_pa: bool = False,
        reason: str = "Startup",
    ) -> tuple[bool, str]:
        """Start live capture for default_loopback, pinned_loopback, or line_in."""
        if _load_pyaudio() is None:
            with self._lock:
                self._error_reason = "PyAudioWPatch is not installed"
                self._status = f"Disconnected / Reconnecting: {self._error_reason}"
            return False, self._status

        self.stop()
        with self._lock:
            try:
                if refresh_pa:
                    self._recreate_pa_locked()
                chosen = self._resolve_device_locked(mode, device_name)
                if chosen is None:
                    self._stream_alive = False
                    self._active_name = ""
                    self._active_mode = mode
                    self._error_reason = (
                        "No microphone found (check Windows Privacy > Microphone)"
                        if mode == "microphone"
                        else (
                            "No physical input devices found"
                            if mode == "line_in"
                            else "No WASAPI loopback devices found"
                        )
                    )
                    self._status = f"Disconnected / Reconnecting: {self._error_reason}"
                    self._last_reconnect_reason = reason
                    return False, self._status
                return self._open_device_info_locked(chosen, mode, reason)
            except Exception as exc:
                self._stream_alive = False
                self._active_name = ""
                self._error_reason = str(exc)
                self._status = f"Disconnected / Reconnecting: {self._error_reason}"
                self._last_reconnect_reason = reason
                return False, self._status

    def poll_watchdog(
        self,
        mode: str,
        selected_device_name: str = "",
        auto_follow_default: bool = True,
    ) -> tuple[bool, str]:
        """Check ONLY real stream failures or Windows default endpoint name changes.

        Never closes/reopens on silent gaps or slow callbacks.
        """
        if mode == "local_player" or _load_pyaudio() is None:
            return False, self.status_text()

        needs_reopen = False
        reason = ""
        with self._lock:
            stream = self._stream
            stream_active = False
            if stream is not None:
                try:
                    stream_active = bool(stream.is_active())
                except Exception:
                    stream_active = False

            if not self._stream_alive or not stream_active:
                needs_reopen = True
                reason = "Stream stopped/error"
            elif mode == "default_loopback" and auto_follow_default:
                live_id = _get_windows_default_render_endpoint_id()
                if live_id and self._active_endpoint_id and live_id != self._active_endpoint_id:
                    needs_reopen = True
                    reason = "Default output changed"
                elif not live_id:
                    try:
                        default_dev = self._resolve_device_locked("default_loopback", "")
                        if default_dev and str(default_dev.get("name", "")) != self._active_name:
                            needs_reopen = True
                            reason = "Default output changed"
                    except Exception:
                        pass

        if not needs_reopen:
            return False, self.status_text()

        ok, msg = self.start(
            mode=mode,
            device_name=selected_device_name,
            refresh_pa=True,
            reason=reason,
        )
        return ok, msg

    def stop(self) -> None:
        with self._lock:
            stream = self._stream
            self._stream = None
            self._stream_alive = False
            self._active_name = ""
            self._rms = 0.0
            self._peak = 0.0
            self._rms_dbfs = -120.0
            self._peak_dbfs = -120.0
            self._last_packet_time = 0.0
            self._last_audio_time = 0.0
            self._cb_timestamps.clear()
            self._status = "Idle"

        if stream is not None:
            try:
                if stream.is_active():
                    stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

    def scan_active_outputs(self, sample_sec: float = 0.40) -> list[dict[str, Any]]:
        """Briefly probe WASAPI loopback outputs to detect which one has live audio moving.

        Uses its own temporary PyAudio handle so live capture streams stay undisturbed.
        """
        if _load_pyaudio() is None:
            return []

        results: list[dict[str, Any]] = []
        tmp_pa = None
        try:
            tmp_pa = pyaudio.PyAudio()
            default_name = ""
            try:
                default_name = str(tmp_pa.get_default_wasapi_loopback().get("name", ""))
            except Exception:
                default_name = ""
            loopbacks = list(tmp_pa.get_loopback_device_info_generator())[:8]
            for dev in loopbacks:
                name = str(dev.get("name", ""))
                is_default = bool(default_name and name == default_name)
                channels = max(1, int(dev.get("maxInputChannels", 2)))
                rate = max(8000, int(round(float(dev.get("defaultSampleRate", 48000)))))
                peak_seen = {"v": 0.0, "rms": 0.0}

                def _probe_cb(in_data, _fc, _ti, _sf, _p=peak_seen, _ch=channels):
                    if in_data:
                        arr = np.frombuffer(in_data, dtype=np.float32)
                        if arr.size >= _ch:
                            pk = float(np.max(np.abs(arr)))
                            if pk > _p["v"]:
                                _p["v"] = pk
                                _p["rms"] = float(np.sqrt(np.mean(np.square(arr))))
                    return (None, pyaudio.paContinue)

                s = None
                try:
                    s = tmp_pa.open(
                        format=pyaudio.paFloat32,
                        channels=channels,
                        rate=rate,
                        input=True,
                        input_device_index=int(dev["index"]),
                        frames_per_buffer=0,
                        stream_callback=_probe_cb,
                    )
                    s.start_stream()
                    t_end = time.monotonic() + max(0.15, min(0.8, float(sample_sec)))
                    while time.monotonic() < t_end:
                        if peak_seen["v"] >= 0.0056:  # ~ -45 dBFS early exit
                            break
                        time.sleep(0.04)
                except Exception:
                    pass
                finally:
                    if s is not None:
                        try:
                            s.stop_stream()
                            s.close()
                        except Exception:
                            pass

                pk_db = _to_dbfs(peak_seen["v"])
                rms_db = _to_dbfs(peak_seen["rms"])
                results.append(
                    {
                        "name": name,
                        "is_default": is_default,
                        "peak_dbfs": pk_db,
                        "rms_dbfs": rms_db,
                        "has_signal": pk_db > -55.0,
                    }
                )
        except Exception:
            return []
        finally:
            if tmp_pa is not None:
                try:
                    tmp_pa.terminate()
                except Exception:
                    pass

        results.sort(key=lambda r: (r["has_signal"], r["is_default"], r["peak_dbfs"]), reverse=True)
        return results

    def close(self) -> None:
        self.stop()
        with self._lock:
            pa = self._pa
            self._pa = None
        if pa is not None:
            try:
                pa.terminate()
            except Exception:
                pass


LiveAudioEngine = LoopbackEngine
