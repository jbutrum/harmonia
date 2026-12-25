"""Pure-Python SMPTE Timecode engine, LTC audio decoder, and Command Bus cue scheduler."""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any

import numpy as np

from app.command_bus import CommandBus

SMPTE_RATES: dict[str, tuple[float, bool]] = {
    "24": (24.0, False),
    "25": (25.0, False),
    "29.97 NDF": (30000.0 / 1001.0, False),
    "29.97 DF": (30000.0 / 1001.0, True),
    "30": (30.0, False),
    "60": (60.0, False),
}


def seconds_to_smpte(sec: float, rate_key: str = "30") -> str:
    """Convert seconds to HH:MM:SS:FF (or HH:MM:SS;FF for 29.97 DF)."""
    fps, drop = SMPTE_RATES.get(rate_key, (30.0, False))
    s = max(0.0, float(sec))
    total_frames = int(round(s * fps)) if drop else int(s * fps)

    if drop:
        # Standard SMPTE 29.97 Drop-Frame (drop 2 frames per minute except every 10th minute)
        d = total_frames // 17982
        m = total_frames % 17982
        total_frames += 18 * d + 2 * max(0, (m - 2) // 1798)
        nominal = 30
        ff = total_frames % nominal
        ss = (total_frames // nominal) % 60
        mm = (total_frames // (nominal * 60)) % 60
        hh = (total_frames // (nominal * 3600)) % 24
        return f"{hh:02d}:{mm:02d}:{ss:02d};{ff:02d}"

    nominal = max(1, int(round(fps)))
    ff = total_frames % nominal
    ss = (total_frames // nominal) % 60
    mm = (total_frames // (nominal * 60)) % 60
    hh = (total_frames // (nominal * 3600)) % 24
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def smpte_to_seconds(tc: str, rate_key: str = "30") -> float:
    """Parse HH:MM:SS:FF (or HH:MM:SS;FF) into seconds."""
    clean = str(tc or "").strip().replace(";", ":")
    parts = clean.split(":")
    if len(parts) != 4:
        return 0.0
    try:
        hh, mm, ss, ff = (int(p) for p in parts)
    except ValueError:
        return 0.0
    fps, drop = SMPTE_RATES.get(rate_key, (30.0, False))
    nominal = 30 if drop else max(1, int(round(fps)))
    total_frames = ((hh * 3600) + (mm * 60) + ss) * nominal + ff
    if drop:
        total_mins = hh * 60 + mm
        dropped = 2 * (total_mins - total_mins // 10)
        total_frames = max(0, total_frames - dropped)
    return total_frames / fps


class LtcDecoder:
    """Pure-Python bi-phase mark (Manchester) SMPTE LTC audio decoder."""

    SYNC_WORD = 0xBFFC  # 0x3FFD bit-reversed for LSB-first stream shift

    def __init__(self, sample_rate: int = 48000) -> None:
        self.sample_rate = max(8000, int(sample_rate))
        self._last_sign = 1
        self._samples_since_edge = 0
        self._half_pending = False
        self._bit_est_samples = float(self.sample_rate) / (80.0 * 30.0)
        self._bits: list[int] = []
        self._current_tc_sec: float = 0.0
        self._current_tc_str: str = "00:00:00:00"
        self._last_valid_t: float = 0.0

    def is_locked(self, now: float | None = None, timeout_sec: float = 0.6) -> bool:
        t = time.monotonic() if now is None else float(now)
        return self._last_valid_t > 0.0 and (t - self._last_valid_t) <= timeout_sec

    @property
    def current_seconds(self) -> float:
        return self._current_tc_sec

    @property
    def current_timecode(self) -> str:
        return self._current_tc_str

    def _push_bit(self, bit: int, now: float) -> None:
        self._bits.append(bit)
        if len(self._bits) > 160:
            self._bits = self._bits[-80:]
        if len(self._bits) < 80:
            return
        # Check trailing 16-bit sync word (0011 1111 1111 1101 LSB-first -> 0x3FFD)
        tail = self._bits[-16:]
        sync = 0
        for i, b in enumerate(tail):
            if b:
                sync |= 1 << i
        if sync == 0xBFFC or sync == 0x3FFD:
            frame_bits = self._bits[-80:]
            self._decode_80_bits(frame_bits, now)
            self._bits.clear()

    def _decode_80_bits(self, bits: list[int], now: float) -> None:
        def bcd(start: int, width: int) -> int:
            val = 0
            for i in range(width):
                if bits[start + i]:
                    val |= 1 << i
            return val

        ff = bcd(0, 4) + 10 * bcd(8, 2)
        ss = bcd(16, 4) + 10 * bcd(24, 3)
        mm = bcd(32, 4) + 10 * bcd(40, 3)
        hh = bcd(48, 4) + 10 * bcd(56, 2)
        drop = bool(bits[10])
        if hh < 24 and mm < 60 and ss < 60 and ff < 60:
            sep = ";" if drop else ":"
            self._current_tc_str = f"{hh:02d}:{mm:02d}:{ss:02d}{sep}{ff:02d}"
            self._current_tc_sec = smpte_to_seconds(self._current_tc_str, "29.97 DF" if drop else "30")
            self._last_valid_t = now

    def feed(self, samples: np.ndarray, sample_rate: int | None = None, now: float | None = None) -> bool:
        if sample_rate is not None and sample_rate > 0:
            self.sample_rate = int(sample_rate)
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if arr.size == 0:
            return self.is_locked(now)
        cur_t = time.monotonic() if now is None else float(now)

        # Hysteresis zero-crossing detection
        thresh = 0.02
        for s in arr:
            self._samples_since_edge += 1
            sign = self._last_sign
            if s > thresh:
                sign = 1
            elif s < -thresh:
                sign = -1
            if sign != self._last_sign:
                dist = self._samples_since_edge
                self._samples_since_edge = 0
                self._last_sign = sign
                # Adaptive bit-period estimate
                if 4 <= dist <= self.sample_rate // 400:
                    if dist < self._bit_est_samples * 0.72:
                        # Half-bit transition (1)
                        if self._half_pending:
                            self._push_bit(1, cur_t)
                            self._half_pending = False
                            self._bit_est_samples = 0.9 * self._bit_est_samples + 0.1 * (dist * 2.0)
                        else:
                            self._half_pending = True
                    else:
                        # Full-bit transition (0)
                        self._half_pending = False
                        self._push_bit(0, cur_t)
                        self._bit_est_samples = 0.9 * self._bit_est_samples + 0.1 * float(dist)
        return self.is_locked(cur_t)


@dataclass
class TimecodeCue:
    timecode_sec: float
    action_id: str
    value: Any = None
    label: str = ""
    fired: bool = False


class TimecodeCueScheduler:
    """Fires registered CommandBus actions when playback/LTC crosses cue timestamps."""

    def __init__(self, command_bus: CommandBus) -> None:
        self.command_bus = command_bus
        self.cues: list[TimecodeCue] = []
        self._last_sec: float = 0.0

    def add_cue(self, timecode_sec: float, action_id: str, value: Any = None, label: str = "") -> TimecodeCue:
        cue = TimecodeCue(timecode_sec=max(0.0, float(timecode_sec)), action_id=action_id, value=value, label=label)
        self.cues.append(cue)
        self.cues.sort(key=lambda c: c.timecode_sec)
        return cue

    def reset(self) -> None:
        for c in self.cues:
            c.fired = False
        self._last_sec = 0.0

    def evaluate(self, cur_sec: float) -> list[TimecodeCue]:
        s = max(0.0, float(cur_sec))
        if s + 0.25 < self._last_sec:
            # Rewound: un-fire cues ahead of new position
            for c in self.cues:
                if c.timecode_sec > s:
                    c.fired = False
        fired_now: list[TimecodeCue] = []
        for c in self.cues:
            if (not c.fired) and self._last_sec <= c.timecode_sec <= s:
                c.fired = True
                self.command_bus.dispatch(c.action_id, c.value)
                fired_now.append(c)
        self._last_sec = s
        return fired_now
