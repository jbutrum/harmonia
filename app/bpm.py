"""Lightweight BPM Clock with Tap Tempo, Auto-Detect, and Beat/Bar phase."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import time


@dataclass
class BpmSnapshot:
    bpm: float = 120.0
    beat_phase: float = 0.0
    bar_phase: float = 0.0
    beat_pulse: float = 0.0
    auto_detect: bool = False


class BpmClock:
    """Maintains BPM, beat_phase (0..1), and bar_phase (0..1) for layers and FX."""

    def __init__(self, initial_bpm: float = 120.0) -> None:
        self._bpm: float = max(20.0, min(300.0, float(initial_bpm)))
        self._auto_detect: bool = False
        self._beat_phase: float = 0.0
        self._beat_count: int = 0
        self._beat_pulse: float = 0.0
        self._taps: deque[float] = deque(maxlen=8)
        self._onsets: deque[float] = deque(maxlen=12)
        self._last_onset_t: float = 0.0
        self._prev_energy: float = 0.0

    @property
    def bpm(self) -> float:
        return self._bpm

    @property
    def auto_detect(self) -> bool:
        return self._auto_detect

    def set_bpm(self, bpm: float) -> float:
        self._bpm = max(20.0, min(300.0, float(bpm)))
        return self._bpm

    def set_auto_detect(self, enabled: bool) -> bool:
        self._auto_detect = bool(enabled)
        return self._auto_detect

    def half_time(self) -> float:
        return self.set_bpm(self._bpm * 0.5)

    def double_time(self) -> float:
        return self.set_bpm(self._bpm * 2.0)

    def resync(self) -> None:
        self._beat_phase = 0.0
        self._beat_count = 0
        self._beat_pulse = 1.0

    def tap(self, now: float | None = None) -> float:
        t = time.monotonic() if now is None else float(now)
        if self._taps and (t - self._taps[-1]) > 2.2:
            self._taps.clear()
        self._taps.append(t)
        if len(self._taps) >= 2:
            intervals = [
                self._taps[i] - self._taps[i - 1]
                for i in range(1, len(self._taps))
                if 0.18 <= (self._taps[i] - self._taps[i - 1]) <= 2.2
            ]
            if intervals:
                avg_dt = sum(intervals) / len(intervals)
                self._bpm = max(20.0, min(300.0, 60.0 / avg_dt))
        self.resync()
        return self._bpm

    def tick(self, dt: float, beat_energy: float = 0.0, now: float | None = None) -> BpmSnapshot:
        dt_clamped = max(0.0, min(0.2, float(dt)))
        cur_t = time.monotonic() if now is None else float(now)

        # Optional lightweight onset-based auto BPM
        e = float(beat_energy)
        if self._auto_detect:
            if e > 0.52 and self._prev_energy <= 0.52 and (cur_t - self._last_onset_t) >= 0.28:
                self._last_onset_t = cur_t
                if self._onsets and (cur_t - self._onsets[-1]) > 2.0:
                    self._onsets.clear()
                self._onsets.append(cur_t)
                if len(self._onsets) >= 4:
                    ivs = sorted(
                        self._onsets[i] - self._onsets[i - 1]
                        for i in range(1, len(self._onsets))
                        if 0.28 <= (self._onsets[i] - self._onsets[i - 1]) <= 1.5
                    )
                    if ivs:
                        med = ivs[len(ivs) // 2]
                        est = 60.0 / med
                        while est < 75.0:
                            est *= 2.0
                        while est > 165.0:
                            est *= 0.5
                        self._bpm = max(20.0, min(300.0, self._bpm * 0.75 + est * 0.25))
        self._prev_energy = e

        beats_per_sec = self._bpm / 60.0
        prev_phase = self._beat_phase
        self._beat_phase = (self._beat_phase + dt_clamped * beats_per_sec) % 1.0
        if self._beat_phase < prev_phase:
            self._beat_count = (self._beat_count + 1) % 4
            self._beat_pulse = 1.0
        else:
            self._beat_pulse = max(0.0, self._beat_pulse - dt_clamped * 3.5)

        bar_phase = (self._beat_count + self._beat_phase) / 4.0
        return BpmSnapshot(
            bpm=self._bpm,
            beat_phase=self._beat_phase,
            bar_phase=bar_phase,
            beat_pulse=self._beat_pulse,
            auto_detect=self._auto_detect,
        )

    def snapshot(self) -> BpmSnapshot:
        bar_phase = (self._beat_count + self._beat_phase) / 4.0
        return BpmSnapshot(
            bpm=self._bpm,
            beat_phase=self._beat_phase,
            bar_phase=bar_phase,
            beat_pulse=self._beat_pulse,
            auto_detect=self._auto_detect,
        )
