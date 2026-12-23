"""Headless diagnostic probe for Windows WASAPI loopback / input devices."""

from __future__ import annotations

import argparse
import time

import numpy as np
import pyaudiowpatch as pyaudio


def _find_target_device(pa: pyaudio.PyAudio, query: str) -> dict:
    if not query:
        return dict(pa.get_default_wasapi_loopback())
    q = query.lower()
    for dev in pa.get_loopback_device_info_generator():
        if q in str(dev.get("name", "")).lower():
            return dict(dev)
    for dev in pa.get_device_info_generator():
        if q in str(dev.get("name", "")).lower() and int(dev.get("maxInputChannels", 0)) > 0:
            return dict(dev)
    raise RuntimeError(f"No matching audio device found for '{query}'.")


def probe_device(dev: dict, seconds: float, frames_per_buffer: int) -> None:
    ch = max(1, int(dev["maxInputChannels"]))
    sr = int(round(float(dev["defaultSampleRate"])))

    pa = pyaudio.PyAudio()
    try:
        formats = (
            ("paFloat32", pyaudio.paFloat32, np.float32, 1.0),
            ("paInt32", pyaudio.paInt32, np.int32, 2147483648.0),
            ("paInt16", pyaudio.paInt16, np.int16, 32768.0),
        )
        cb_times: list[float] = []
        frame_counts: list[int] = []
        status_nonzero = 0
        raw_min = 0.0
        raw_max = 0.0
        peak_max = 0.0
        rms_max = 0.0
        fmt_used = None
        last_err: Exception | None = None

        for fmt_name, fmt_const, np_dtype, scale in formats:
            stream = None
            try:
                def _cb(
                    in_data,
                    frame_count,
                    time_info,
                    status_flags,
                    _dt=np_dtype,
                    _sc=scale,
                ):
                    nonlocal status_nonzero, raw_min, raw_max, peak_max, rms_max
                    cb_times.append(time.monotonic())
                    frame_counts.append(int(frame_count))
                    if status_flags:
                        status_nonzero += 1
                    if in_data:
                        arr = np.frombuffer(in_data, dtype=_dt)
                        if _dt != np.float32:
                            arr = arr.astype(np.float32) / _sc
                        if arr.size > 0:
                            a_min = float(arr.min())
                            a_max = float(arr.max())
                            if a_min < raw_min:
                                raw_min = a_min
                            if a_max > raw_max:
                                raw_max = a_max
                            pk = max(abs(a_min), abs(a_max))
                            if pk > peak_max:
                                peak_max = pk
                            usable = (arr.size // ch) * ch
                            if usable > 0:
                                mono = (
                                    arr[:usable].reshape(-1, ch).mean(axis=1)
                                    if ch > 1
                                    else arr[:usable]
                                )
                                r = float(np.sqrt(np.mean(np.square(mono))))
                                if r > rms_max:
                                    rms_max = r
                    return (None, pyaudio.paContinue)

                stream = pa.open(
                    format=fmt_const,
                    channels=ch,
                    rate=sr,
                    input=True,
                    input_device_index=int(dev["index"]),
                    frames_per_buffer=frames_per_buffer,
                    stream_callback=_cb,
                )
                fmt_used = fmt_name
                stream.start_stream()
                time.sleep(seconds)
                stream.stop_stream()
                stream.close()
                break
            except Exception as exc:
                last_err = exc
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass

        gaps_ms = [(cb_times[i] - cb_times[i - 1]) * 1000.0 for i in range(1, len(cb_times))]
        max_gap = max(gaps_ms) if gaps_ms else 0.0
        avg_gap = (sum(gaps_ms) / len(gaps_ms)) if gaps_ms else 0.0
        cb_per_sec = len(cb_times) / max(seconds, 0.1)
        peak_db = 20.0 * float(np.log10(max(peak_max, 1e-9)))
        rms_db = 20.0 * float(np.log10(max(rms_max, 1e-9)))
        flags = []
        if raw_min < -1.5 or raw_max > 1.5:
            flags.append("OUT_OF_RANGE_SAMPLES")
        if len(cb_times) == 0:
            flags.append("NO_CALLBACKS (idle/silent or Exclusive Mode)")
        elif peak_max <= 1e-6:
            flags.append("ALL_ZERO_SILENCE")
        flag_str = " | FLAG: " + ", ".join(flags) if flags else ""
        fc_set = sorted(set(frame_counts))[:6]

        print(
            f"  fpb={frames_per_buffer:4d} fmt={fmt_used} cb/s={cb_per_sec:5.1f} "
            f"avg_gap={avg_gap:5.1f}ms max_gap={max_gap:6.1f}ms "
            f"status_flags={status_nonzero} peak={peak_db:6.1f}dBFS "
            f"rms_max={rms_db:6.1f}dBFS min/max=[{raw_min:.5f},{raw_max:.5f}] "
            f"frames={fc_set} err={last_err}{flag_str}"
        )
    finally:
        pa.terminate()


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe Windows WASAPI audio callbacks.")
    parser.add_argument("--device", default="", help="Substring match for device name.")
    parser.add_argument("--seconds", type=float, default=5.0, help="Capture duration per buffer mode.")
    args = parser.parse_args()

    pa = pyaudio.PyAudio()
    try:
        dev = _find_target_device(pa, args.device)
        host = pa.get_host_api_info_by_index(int(dev["hostApi"]))
        print(f"Device: {dev['name']}")
        print(
            f"  index={dev['index']}, hostApi={dev['hostApi']} ({host.get('name', '?')}), "
            f"maxInputChannels={dev['maxInputChannels']}, defaultSampleRate={dev['defaultSampleRate']}"
        )
    finally:
        pa.terminate()

    for fpb in (0, 1024):
        probe_device(dev, max(0.5, float(args.seconds)), fpb)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
