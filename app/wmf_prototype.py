"""Thread-affine Windows Media Foundation float PCM source reader."""

from __future__ import annotations

import ctypes
import os
import queue
import threading
import uuid
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path


class WMFError(RuntimeError):
    """A Windows Media Foundation operation failed."""


class _GUID(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_uint32), ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16), ("data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def parse(cls, value: str) -> _GUID:
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


class _PropValue(ctypes.Union):
    _fields_ = [("signed", ctypes.c_int64), ("unsigned", ctypes.c_uint64),
                ("padding", ctypes.c_byte * 16)]


class _PropVariant(ctypes.Structure):
    _anonymous_ = ("value",)
    _fields_ = [("vt", ctypes.c_uint16), ("reserved1", ctypes.c_uint16),
                ("reserved2", ctypes.c_uint16), ("reserved3", ctypes.c_uint16),
                ("value", _PropValue)]


_MAJOR = _GUID.parse("48eba18e-f8c9-4687-bf11-0a74c9f96a8f")
_SUBTYPE = _GUID.parse("f7e34c9a-42e8-4714-b74b-cb29d72c35e5")
_CHANNELS = _GUID.parse("37e48bf5-645e-4c5b-89de-ada9e29b696a")
_RATE = _GUID.parse("5faeeae7-0290-4c31-9e8a-c534f68d9dba")
_AUDIO = _GUID.parse("73647561-0000-0010-8000-00aa00389b71")
_FLOAT = _GUID.parse("00000003-0000-0010-8000-00aa00389b71")
_DURATION = _GUID.parse("6c990d33-bb8e-477a-8598-0d5d96fcd88a")
_ATTRIBUTES = _GUID.parse("2cd2d921-c447-44a7-a13c-4adabfc247e3")
_ORIGIN_NAME = _GUID.parse("fc358288-3cb6-460c-a424-b6681260375a")
_NULL_GUID = _GUID()
_AUDIO_STREAM = 0xFFFFFFFD
_MEDIA_SOURCE = 0xFFFFFFFF


def _check(hr: int, operation: str) -> None:
    if hr < 0:
        raise WMFError(f"{operation} failed (HRESULT 0x{hr & 0xffffffff:08X})")


def _method(obj: ctypes.c_void_p, index: int, result: type, *args: type):
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *args)(table[index])


def _release(obj: ctypes.c_void_p) -> None:
    if obj.value:
        _method(obj, 2, ctypes.c_ulong)(obj)
        obj.value = None


class WMFReader:
    """Read interleaved float32 PCM at the source's native rate and channels."""

    def __init__(self, path: str | Path, data: bytes | None = None,
                 sample_rate: int | None = None, channels: int | None = None) -> None:
        if os.name != "nt":
            raise WMFError("Windows Media Foundation is only available on Windows.")
        self._thread = threading.get_ident()
        self._reader = ctypes.c_void_p()
        self._initialized = False
        self._started = False
        self._target_rate = sample_rate
        self._target_channels = channels
        self._discard_frames = 0
        self._seek_target_hns = 0
        self._played_hns = 0
        self._fallback_mode = False
        self._fallback_checked = False
        self._fallback_initial_chunk = True
        self._last_timestamp_hns = 0
        self._at_eof = False
        self._suffix = Path(path).suffix.lower()
        self._ole = ctypes.WinDLL("ole32")
        self._mf = ctypes.WinDLL("mfplat")
        self._readwrite = ctypes.WinDLL("mfreadwrite")
        try:
            self._ole.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
            self._ole.CoInitializeEx.restype = ctypes.c_long
            _check(self._ole.CoInitializeEx(None, 0), "CoInitializeEx")
            self._initialized = True
            self._mf.MFStartup.argtypes = [wintypes.ULONG, wintypes.DWORD]
            self._mf.MFStartup.restype = ctypes.c_long
            _check(self._mf.MFStartup(0x00020070, 0), "MFStartup")
            self._started = True
            if data is None:
                self._readwrite.MFCreateSourceReaderFromURL.argtypes = [
                    wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
                self._readwrite.MFCreateSourceReaderFromURL.restype = ctypes.c_long
                _check(self._readwrite.MFCreateSourceReaderFromURL(
                    str(path), None, ctypes.byref(self._reader)), "Opening audio")
            else:
                self._open_bytes(str(path), data)
            self._configure()
        except BaseException:
            self.close()
            raise

    def _open_bytes(self, path: str, data: bytes) -> None:
        if len(data) > 0xffffffff:
            raise WMFError("Preloaded audio is too large for a memory stream.")
        shlwapi = ctypes.WinDLL("shlwapi")
        shlwapi.SHCreateMemStream.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        shlwapi.SHCreateMemStream.restype = ctypes.c_void_p
        payload = ctypes.create_string_buffer(data)
        stream = ctypes.c_void_p(shlwapi.SHCreateMemStream(payload, len(data)))
        if not stream.value:
            raise WMFError("Could not create an audio memory stream.")
        byte_stream = ctypes.c_void_p()
        attrs = ctypes.c_void_p()
        try:
            self._mf.MFCreateMFByteStreamOnStream.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
            self._mf.MFCreateMFByteStreamOnStream.restype = ctypes.c_long
            _check(self._mf.MFCreateMFByteStreamOnStream(stream, ctypes.byref(byte_stream)),
                   "Creating audio byte stream")
            query = _method(byte_stream, 0, ctypes.c_long, ctypes.POINTER(_GUID),
                            ctypes.POINTER(ctypes.c_void_p))
            _check(query(byte_stream, ctypes.byref(_ATTRIBUTES), ctypes.byref(attrs)),
                   "Accessing audio byte stream attributes")
            set_string = _method(attrs, 25, ctypes.c_long, ctypes.POINTER(_GUID), wintypes.LPCWSTR)
            _check(set_string(attrs, ctypes.byref(_ORIGIN_NAME), path), "Setting audio origin")
            self._readwrite.MFCreateSourceReaderFromByteStream.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
            self._readwrite.MFCreateSourceReaderFromByteStream.restype = ctypes.c_long
            _check(self._readwrite.MFCreateSourceReaderFromByteStream(
                byte_stream, None, ctypes.byref(self._reader)), "Opening audio")
        finally:
            _release(attrs)
            _release(byte_stream)
            _release(stream)

    def _configure(self) -> None:
        media_type = ctypes.c_void_p()
        self._mf.MFCreateMediaType.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        self._mf.MFCreateMediaType.restype = ctypes.c_long
        _check(self._mf.MFCreateMediaType(ctypes.byref(media_type)), "Creating media type")
        try:
            set_guid = _method(media_type, 24, ctypes.c_long,
                               ctypes.POINTER(_GUID), ctypes.POINTER(_GUID))
            _check(set_guid(media_type, ctypes.byref(_MAJOR), ctypes.byref(_AUDIO)), "Setting audio type")
            _check(set_guid(media_type, ctypes.byref(_SUBTYPE), ctypes.byref(_FLOAT)), "Setting float PCM")
            set_uint = _method(media_type, 21, ctypes.c_long,
                               ctypes.POINTER(_GUID), ctypes.c_uint32)
            if self._target_rate is not None:
                _check(set_uint(media_type, ctypes.byref(_RATE), self._target_rate), "Setting sample rate")
            if self._target_channels is not None:
                _check(set_uint(media_type, ctypes.byref(_CHANNELS), self._target_channels), "Setting channels")
            set_type = _method(self._reader, 7, ctypes.c_long,
                               wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)
            _check(set_type(self._reader, _AUDIO_STREAM, None, media_type), "Negotiating float PCM")
        finally:
            _release(media_type)
        current = ctypes.c_void_p()
        get_type = _method(self._reader, 6, ctypes.c_long,
                           wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
        _check(get_type(self._reader, _AUDIO_STREAM, ctypes.byref(current)), "Getting PCM format")
        try:
            get_uint = _method(current, 7, ctypes.c_long,
                               ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_uint32))
            channels, rate = ctypes.c_uint32(), ctypes.c_uint32()
            _check(get_uint(current, ctypes.byref(_CHANNELS), ctypes.byref(channels)), "Getting channels")
            _check(get_uint(current, ctypes.byref(_RATE), ctypes.byref(rate)), "Getting sample rate")
            self.channels, self.sample_rate = channels.value, rate.value
        finally:
            _release(current)

    def _check_thread(self) -> None:
        if threading.get_ident() != self._thread:
            raise WMFError("WMFReader must be used and closed on its creating thread.")
        if not self._reader.value:
            raise WMFError("WMFReader is closed.")

    def duration(self) -> float:
        self._check_thread()
        value = _PropVariant()
        get_attr = _method(self._reader, 12, ctypes.c_long, wintypes.DWORD,
                           ctypes.POINTER(_GUID), ctypes.POINTER(_PropVariant))
        _check(get_attr(self._reader, _MEDIA_SOURCE, ctypes.byref(_DURATION),
                        ctypes.byref(value)), "Getting duration")
        try:
            if value.vt != 21:
                raise WMFError(f"Unexpected duration type: {value.vt}")
            return value.unsigned / 10_000_000
        finally:
            self._ole.PropVariantClear(ctypes.byref(value))

    def seek(self, seconds: float) -> None:
        self._check_thread()
        if seconds < 0:
            raise ValueError("Seek position must be non-negative.")
        target_hns = int(round(max(0.0, float(seconds)) * 10_000_000))

        flush = _method(self._reader, 10, ctypes.c_long, wintypes.DWORD)
        _check(flush(self._reader, _AUDIO_STREAM), "Flushing pre-seek audio")

        value = _PropVariant()
        value.vt = 20
        value.signed = target_hns
        method = _method(self._reader, 8, ctypes.c_long,
                         ctypes.POINTER(_GUID), ctypes.POINTER(_PropVariant))
        hr = method(self._reader, ctypes.byref(_NULL_GUID), ctypes.byref(value))
        if hr < 0:
            if self._suffix in (".aac", ".adts"):
                self._reset_and_advance(target_hns)
                return
            _check(hr, "Setting current position")

        self._discard_frames = 0
        self._seek_target_hns = target_hns
        self._played_hns = target_hns
        self._fallback_mode = False
        self._fallback_checked = False
        self._fallback_initial_chunk = True
        self._at_eof = False

    def position_sec(self) -> float:
        self._check_thread()
        return max(0.0, self._played_hns) / 10_000_000

    def _reset_and_advance(self, target_hns: int) -> None:
        """Deterministic reset-and-advance fallback for raw or timestamp-inaccurate streams."""
        flush = _method(self._reader, 10, ctypes.c_long, wintypes.DWORD)
        _check(flush(self._reader, _AUDIO_STREAM), "Flushing fallback audio")
        value = _PropVariant()
        value.vt = 20
        value.signed = 0
        method = _method(self._reader, 8, ctypes.c_long,
                         ctypes.POINTER(_GUID), ctypes.POINTER(_PropVariant))
        _check(method(self._reader, ctypes.byref(_NULL_GUID), ctypes.byref(value)),
               "Resetting audio to zero")
        self._fallback_mode = True
        self._fallback_checked = True
        self._fallback_initial_chunk = True
        self._discard_frames = int(round(target_hns / 10_000_000 * self.sample_rate))
        self._seek_target_hns = target_hns
        self._played_hns = target_hns
        self._at_eof = False

    def read(self, interrupted: Callable[[], bool] | None = None) -> bytes:
        self._check_thread()
        if self._at_eof:
            return b""
        read = _method(self._reader, 9, ctypes.c_long, wintypes.DWORD, wintypes.DWORD,
                       ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(ctypes.c_longlong),
                       ctypes.POINTER(ctypes.c_void_p))
        while True:
            if interrupted is not None and interrupted():
                return b""
            flags = wintypes.DWORD()
            timestamp = ctypes.c_longlong()
            sample = ctypes.c_void_p()
            _check(read(self._reader, _AUDIO_STREAM, 0, None, ctypes.byref(flags),
                        ctypes.byref(timestamp), ctypes.byref(sample)), "Reading audio")
            if flags.value & 1:
                _release(sample)
                raise WMFError("Media Foundation reported a source reader error.")
            if flags.value & 0x20:
                _release(sample)
                raise WMFError("Media Foundation changed the audio output format during playback.")
            self._at_eof = bool(flags.value & 2)
            if sample.value:
                buffer = ctypes.c_void_p()
                try:
                    convert = _method(sample, 41, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))
                    _check(convert(sample, ctypes.byref(buffer)), "Getting sample buffer")
                    data = ctypes.c_void_p()
                    size = wintypes.DWORD()
                    lock = _method(buffer, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p),
                                   ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD))
                    _check(lock(buffer, ctypes.byref(data), None, ctypes.byref(size)), "Locking sample")
                    try:
                        chunk = ctypes.string_at(data, size.value)
                    finally:
                        _check(_method(buffer, 4, ctypes.c_long)(buffer), "Unlocking sample")
                finally:
                    _release(buffer)
                    _release(sample)

                frame_bytes = self.channels * 4
                frame_count = len(chunk) // frame_bytes
                self._last_timestamp_hns = timestamp.value
                if (not self._fallback_mode and not self._fallback_checked and
                        self._suffix in (".aac", ".adts") and
                        abs(timestamp.value - self._seek_target_hns) > 250_000):
                    self._reset_and_advance(self._seek_target_hns)
                    continue
                if self._fallback_mode:
                    if self._discard_frames:
                        skip = min(self._discard_frames, frame_count)
                        chunk = chunk[skip * frame_bytes:]
                        self._discard_frames -= skip
                    if chunk:
                        emitted = len(chunk) // frame_bytes
                        if self._fallback_initial_chunk:
                            self._fallback_initial_chunk = False
                        else:
                            self._played_hns += int(round(emitted / self.sample_rate * 10_000_000))
                        return chunk
                else:
                    target_hns = self._seek_target_hns
                    sample_start = timestamp.value
                    sample_duration = int(round(frame_count / self.sample_rate * 10_000_000))
                    sample_end = sample_start + sample_duration

                    if sample_end <= target_hns:
                        continue
                    leading_frames = 0
                    if sample_start < target_hns < sample_end:
                        leading_frames = int(round((target_hns - sample_start) / 10_000_000 * self.sample_rate))
                        leading_frames = max(0, min(frame_count, leading_frames))
                    if leading_frames:
                        chunk = chunk[leading_frames * frame_bytes:]
                    if chunk:
                        emitted = len(chunk) // frame_bytes
                        if leading_frames:
                            self._played_hns = target_hns
                        elif sample_start >= target_hns:
                            self._played_hns = sample_start
                        else:
                            self._played_hns = target_hns
                        return chunk
            if self._at_eof:
                return b""

    def close(self) -> None:
        if threading.get_ident() != self._thread:
            raise WMFError("WMFReader must be closed on its creating thread.")
        _release(self._reader)
        if self._started:
            self._mf.MFShutdown()
            self._started = False
        if self._initialized:
            self._ole.CoUninitialize()
            self._initialized = False

    def __enter__(self) -> WMFReader:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


class WMFWorker:
    """Own a reader on one worker thread and expose a bounded nonblocking PCM queue."""

    def __init__(self, path: str | Path, data: bytes | None, sample_rate: int,
                 channels: int, seek_sec: float = 0.0) -> None:
        self._path, self._data = path, data
        self._rate, self._channels = sample_rate, channels
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._chunks: queue.Queue[tuple[int, bytes]] = queue.Queue(maxsize=8)
        self._generation = 0
        self._seek = max(0.0, seek_sec)
        self._duration = 0.0
        self._error = ""
        self._eof = False
        self._thread = threading.Thread(target=self._run, name="WMF decoder", daemon=True)
        self._thread.start()

    def seek(self, seconds: float) -> None:
        with self._lock:
            self._generation += 1
            self._seek = max(0.0, seconds)
            self._error = ""
            self._eof = False
            while True:
                try:
                    self._chunks.get_nowait()
                except queue.Empty:
                    break
        self._wake.set()

    def read_nowait(self) -> tuple[bytes | None, bool, str, float]:
        with self._lock:
            while True:
                try:
                    generation, data = self._chunks.get_nowait()
                except queue.Empty:
                    return None, self._eof, self._error, self._duration
                if generation == self._generation:
                    self._wake.set()
                    return data, False, "", self._duration

    def status(self) -> tuple[str, float]:
        with self._lock:
            return self._error, self._duration

    def close(self) -> None:
        self._stop.set()
        self._wake.set()

    @staticmethod
    def _error_message(exc: Exception) -> str:
        return (
            f"Windows Media Foundation could not decode this audio: {exc}. "
            "Check the file and Windows media codecs (Media Feature Pack on Windows N)."
        )

    def _run(self) -> None:
        try:
            with WMFReader(self._path, self._data, self._rate, self._channels) as reader:
                try:
                    duration = reader.duration()
                except WMFError:
                    duration = 0.0
                with self._lock:
                    self._duration = duration
                while not self._stop.is_set():
                    with self._lock:
                        generation, seek = self._generation, self._seek
                        self._seek = None
                        eof = self._eof
                    def interrupted() -> bool:
                        with self._lock:
                            return self._stop.is_set() or generation != self._generation

                    try:
                        if seek is not None:
                            if seek > 0:
                                reader.seek(seek)
                            elif generation:
                                reader.seek(0)
                        elif eof:
                            self._wake.wait(0.1)
                            self._wake.clear()
                            continue
                        data = reader.read(interrupted)
                    except Exception as exc:
                        with self._lock:
                            if self._stop.is_set() or generation != self._generation:
                                continue
                            self._error = self._error_message(exc)
                        return
                    if not data:
                        with self._lock:
                            if generation == self._generation:
                                self._eof = True
                        continue
                    chunk_bytes = 4096 * self._channels * 4
                    for start in range(0, len(data), chunk_bytes):
                        chunk = data[start:start + chunk_bytes]
                        while not self._stop.is_set():
                            with self._lock:
                                if generation != self._generation:
                                    break
                                try:
                                    self._chunks.put_nowait((generation, chunk))
                                    break
                                except queue.Full:
                                    pass
                            self._wake.wait(0.02)
                            self._wake.clear()
                        else:
                            break
                        with self._lock:
                            if generation != self._generation:
                                break
        except Exception as exc:
            with self._lock:
                if not self._stop.is_set():
                    self._error = self._error_message(exc)
