"""Thread-safe PCM ring buffer and dual-FFT (Hz / Notes / Chromagram) DSP engine."""

from __future__ import annotations

from collections import deque
import threading
import time
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from app.state import AppState

TEST_SIGNAL_MODES: list[str] = [
    "sweep",
    "bass_sweep",
    "sub_50",
    "ref_1k",
    "pink",
]

TEST_SIGNAL_LABELS: dict[str, str] = {
    "sweep": "Full Sweep (32 Hz – 14 kHz)",
    "bass_sweep": "Bass Pulse + Sweep",
    "sub_50": "Sub-Bass (50 Hz)",
    "ref_1k": "Reference (1 kHz)",
    "pink": "Pink Noise (Full Spectrum)",
}


class TestSignalGenerator:
    """Phase-continuous internal signal generator for accurate dvLED wall testing."""

    def __init__(self, sample_rate: int = 48000) -> None:
        self.sample_rate = max(8000, int(sample_rate))
        self._sweep_phase = 0.0
        self._tone_phase = 0.0
        self._kick_phase = 0.0
        self._time = 0.0
        self._sweep_period_sec = 8.0
        self._rng = np.random.default_rng(1337)
        self._pink_b = np.zeros(7, dtype=np.float64)

    def reset(self) -> None:
        self._sweep_phase = 0.0
        self._tone_phase = 0.0
        self._kick_phase = 0.0
        self._time = 0.0
        self._pink_b.fill(0.0)

    def _next_sine_phase(self, freqs: np.ndarray, cur_phase: float) -> tuple[np.ndarray, float]:
        dphi = (2.0 * np.pi / float(self.sample_rate)) * freqs
        phi = cur_phase + np.cumsum(dphi, dtype=np.float64)
        next_phase = float(phi[-1] % (2.0 * np.pi))
        return phi, next_phase

    def generate(
        self,
        num_samples: int,
        mode: str = "sweep",
        min_hz: float = 32.0,
        max_hz: float = 14000.0,
    ) -> np.ndarray:
        n = max(1, int(num_samples))
        sr = float(self.sample_rate)
        t = self._time + np.arange(n, dtype=np.float64) / sr
        self._time = float(self._time + n / sr)

        if mode == "sub_50":
            freqs = np.full(n, 50.0, dtype=np.float64)
            phi, self._tone_phase = self._next_sine_phase(freqs, self._tone_phase)
            return (0.70 * np.sin(phi)).astype(np.float32)

        if mode == "ref_1k":
            freqs = np.full(n, 1000.0, dtype=np.float64)
            phi, self._tone_phase = self._next_sine_phase(freqs, self._tone_phase)
            return (0.65 * np.sin(phi)).astype(np.float32)

        if mode == "pink":
            white = self._rng.standard_normal(n).astype(np.float64)
            out = np.empty(n, dtype=np.float64)
            b0, b1, b2, b3, b4, b5, b6 = self._pink_b
            for i in range(n):
                w = white[i]
                b0 = 0.99886 * b0 + w * 0.0555179
                b1 = 0.99332 * b1 + w * 0.0750759
                b2 = 0.96900 * b2 + w * 0.1538520
                b3 = 0.86650 * b3 + w * 0.3104856
                b4 = 0.55000 * b4 + w * 0.5329522
                b5 = -0.7616 * b5 - w * 0.0168980
                out[i] = b0 + b1 + b2 + b3 + b4 + b5 + b6 + w * 0.5362
                b6 = w * 0.115926
            self._pink_b[:] = (b0, b1, b2, b3, b4, b5, b6)
            return np.clip(out * 0.11, -0.95, 0.95).astype(np.float32)

        # Log triangle sweep covering sub-bass (<=32 Hz) through treble (>=14 kHz)
        f_lo = min(32.0, max(20.0, float(min_hz)))
        f_hi = min(sr * 0.45, max(float(max_hz), 4000.0))
        cycle = np.mod(t / self._sweep_period_sec, 1.0)
        u = np.where(cycle < 0.5, cycle * 2.0, (1.0 - cycle) * 2.0)
        sweep_freqs = f_lo * np.power(f_hi / f_lo, u)
        sweep_phi, self._sweep_phase = self._next_sine_phase(sweep_freqs, self._sweep_phase)
        sweep_sig = 0.65 * np.sin(sweep_phi)

        if mode == "bass_sweep":
            beat_phase = np.mod(t, 0.5)
            kick_env = np.exp(-beat_phase * 11.0)
            kick_freqs = 42.0 + 53.0 * np.exp(-beat_phase * 22.0)
            kick_phi, self._kick_phase = self._next_sine_phase(kick_freqs, self._kick_phase)
            kick_sig = 0.50 * kick_env * np.sin(kick_phi)
            return np.clip(kick_sig + 0.50 * sweep_sig, -0.95, 0.95).astype(np.float32)

        return sweep_sig.astype(np.float32)


class AudioRingBuffer:
    """Lock-protected circular buffer storing recent mono float32 PCM samples."""

    def __init__(self, capacity: int = 32768, default_sample_rate: int = 48000) -> None:
        self._capacity = max(16384, int(capacity))
        self._buffer = np.zeros(self._capacity, dtype=np.float32)
        self._write_pos = 0
        self._sample_rate = max(8000, int(default_sample_rate))
        self._last_audio_time = 0.0
        self._lock = threading.Lock()

    def write(self, samples: np.ndarray, sample_rate: int, timestamp: float | None = None) -> None:
        """Append mono float32 samples into the ring buffer."""
        if samples is None:
            return
        mono = np.asarray(samples, dtype=np.float32).reshape(-1)
        n = mono.shape[0]
        if n == 0:
            return

        now = time.monotonic() if timestamp is None else float(timestamp)
        with self._lock:
            self._sample_rate = max(8000, int(sample_rate))
            self._last_audio_time = now
            if n >= self._capacity:
                self._buffer[:] = mono[-self._capacity:]
                self._write_pos = 0
            else:
                end = self._write_pos + n
                if end <= self._capacity:
                    self._buffer[self._write_pos:end] = mono
                else:
                    first = self._capacity - self._write_pos
                    self._buffer[self._write_pos:] = mono[:first]
                    self._buffer[: n - first] = mono[first:]
                self._write_pos = end % self._capacity

    def read_latest(self, n: int = 4096) -> tuple[np.ndarray, int, float]:
        """Return the most recent n samples in chronological order."""
        count = min(max(1, int(n)), self._capacity)
        with self._lock:
            end = self._write_pos
            start = (end - count) % self._capacity
            if start < end:
                out = self._buffer[start:end].copy()
            else:
                out = np.concatenate((self._buffer[start:], self._buffer[:end])).copy()
            return out, self._sample_rate, self._last_audio_time

    def clear(self) -> None:
        """Zero the buffer and reset the audio activity timestamp."""
        with self._lock:
            self._buffer.fill(0.0)
            self._write_pos = 0
            self._last_audio_time = 0.0


def _extract_triggered_waveform(samples: np.ndarray, out_points: int) -> np.ndarray:
    """Extract a rising zero-crossing phase-locked slice for a steady oscilloscope wave."""
    if samples.shape[0] >= 2048:
        search = samples[-2048:]
        # Look for first rising zero-crossing in the first half so a full 1024-sample window fits
        half = search[:1024]
        crossings = np.where((half[:-1] <= 0.0) & (half[1:] > 0.0))[0]
        if crossings.size > 0:
            start = int(crossings[0]) + 1
            window = search[start: start + 1024]
        else:
            window = search[-1024:]
    else:
        window = samples[-min(1024, samples.shape[0]):]

    src_x = np.linspace(0.0, 1.0, window.shape[0], dtype=np.float32)
    dst_x = np.linspace(0.0, 1.0, out_points, dtype=np.float32)
    return np.interp(dst_x, src_x, window).astype(np.float32)


class DspEngine:
    """Dual-resolution Hann rFFT analyzer supporting Frequency, Notes, and Chromagram."""

    def __init__(
        self,
        fft_size: int = 4096,
        low_fft_size: int = 16384,
        waveform_points: int = 256,
        silence_timeout_sec: float = 0.50,
    ) -> None:
        self.fft_size = int(fft_size)
        self.low_fft_size = max(self.fft_size, int(low_fft_size))
        self.waveform_points = int(waveform_points)
        self.silence_timeout_sec = float(silence_timeout_sec)

        self._window = np.hanning(self.fft_size).astype(np.float32)
        self._coherent_gain = float(np.sum(self._window) * 0.5)

        self._low_window = np.hanning(self.low_fft_size).astype(np.float32)
        self._low_coherent_gain = float(np.sum(self._low_window) * 0.5)

        self._num_bands = 0
        self.levels = np.zeros(0, dtype=np.float32)
        self.levels_slow = np.zeros(0, dtype=np.float32)
        self.peaks = np.zeros(0, dtype=np.float32)
        self.peak_alpha = np.ones(0, dtype=np.float32)
        self.peak_trails = np.zeros((3, 0), dtype=np.float32)
        self._trail_accum = 0.0
        self._peak_hold = np.zeros(0, dtype=np.float32)
        self._peak_vel = np.zeros(0, dtype=np.float32)
        self.audio_active = False
        self.bass_energy = 0.0
        self.band_energies: tuple[float, float, float] = (0.0, 0.0, 0.0)
        self.beat_pulse = 0.0
        self.overload_energy = 0.0
        self.waveform = np.zeros(self.waveform_points, dtype=np.float32)
        self.raw_waveform = np.zeros(self.waveform_points, dtype=np.float32)
        self.smooth_waveform = np.zeros(self.waveform_points, dtype=np.float32)
        self._spatial_hann7 = np.hanning(9)[1:-1].astype(np.float32)
        self._spatial_hann7 /= float(np.sum(self._spatial_hann7))

        self._agc_peak_db = -18.0
        self._gate_open = False
        self.input_rms_db = -120.0
        self._flux_mask = np.zeros(0, dtype=bool)
        self._prev_flux_mag: np.ndarray | None = None
        self._flux_history: deque[float] = deque(maxlen=43)
        self._last_beat_time = 0.0

        self._cached_key: tuple[str, int, int, int, int] | None = None
        self._band_tilt = np.zeros(0, dtype=np.float32)
        self._band_log2_ratio = np.zeros(0, dtype=np.float32)
        self._freq_slices: list[tuple[int, int, float]] = []
        self._note_bins: list[tuple[bool, int, int, float]] = []
        self._chroma_bins: list[list[tuple[bool, int, int, float]]] = []
        self._freqs = np.zeros(0, dtype=np.float32)
        self._low_freqs = np.zeros(0, dtype=np.float32)
        self._bass_mask = np.zeros(0, dtype=bool)
        self._mid_mask = np.zeros(0, dtype=bool)
        self._high_mask = np.zeros(0, dtype=bool)
        self._sub_overload_mask = np.zeros(0, dtype=bool)
        self._harsh_overload_mask = np.zeros(0, dtype=bool)

        self._ensure_bands(32)

    def _ensure_bands(self, num_bands: int) -> None:
        count = max(5, min(128, int(num_bands)))
        if count == self._num_bands:
            return
        self._num_bands = count
        self.levels = np.zeros(count, dtype=np.float32)
        self.levels_slow = np.zeros(count, dtype=np.float32)
        self.peaks = np.zeros(count, dtype=np.float32)
        self.peak_alpha = np.ones(count, dtype=np.float32)
        self.peak_trails = np.zeros((3, count), dtype=np.float32)
        self._trail_accum = 0.0
        self._peak_hold = np.zeros(count, dtype=np.float32)
        self._peak_vel = np.zeros(count, dtype=np.float32)
        self._cached_key = None

    def _prepare_maps(
        self,
        scale_mode: str,
        num_bands: int,
        sample_rate: int,
        min_hz: float,
        max_hz: float,
        tilt_db_oct: float,
    ) -> None:
        min_i = int(round(min_hz))
        max_i = int(round(max_hz))
        key = (scale_mode, num_bands, int(sample_rate), min_i, max_i)
        if self._cached_key != key:
            freqs = np.fft.rfftfreq(self.fft_size, d=1.0 / float(sample_rate))
            low_freqs = np.fft.rfftfreq(self.low_fft_size, d=1.0 / float(sample_rate))
            self._freqs = freqs
            self._low_freqs = low_freqs

            self._bass_mask = (freqs >= 40.0) & (freqs <= 140.0)
            self._mid_mask = (freqs > 250.0) & (freqs <= 2500.0)
            self._high_mask = (freqs > 2500.0) & (freqs <= min(14000.0, sample_rate * 0.48))
            self._sub_overload_mask = (freqs >= 20.0) & (freqs <= 120.0)
            self._harsh_overload_mask = (freqs >= 4000.0) & (freqs <= min(12000.0, sample_rate * 0.48))
            self._flux_mask = (freqs >= 40.0) & (freqs <= 1800.0)
            self._prev_flux_mag = None

            centers = np.zeros(num_bands, dtype=np.float32)
            half_semitone = 2.0 ** (0.5 / 12.0)

            if scale_mode == "frequency":
                f_min = max(20.0, float(min_hz))
                f_max = min(float(max_hz), float(sample_rate) * 0.48)
                if f_max <= f_min + 50.0:
                    f_max = min(float(sample_rate) * 0.48, f_min + 500.0)
                edges = np.geomspace(f_min, f_max, num_bands + 1)
                slices: list[tuple[int, int, float]] = []
                for i in range(num_bands):
                    lo_f = float(edges[i])
                    hi_f = float(edges[i + 1])
                    centers[i] = float(np.sqrt(lo_f * hi_f))
                    lo_idx = int(np.searchsorted(freqs, lo_f, side="left"))
                    hi_idx = int(np.searchsorted(freqs, hi_f, side="right"))
                    slices.append((lo_idx, hi_idx, centers[i]))
                self._freq_slices = slices

            elif scale_mode == "notes":
                # Start at C2 (MIDI 36) for compact <=36-band walls so A2..A3..G4 are visible;
                # start at C1 (MIDI 24) when >= 37 bands are configured.
                start_midi = 36 if num_bands <= 36 else 24
                note_bins: list[tuple[bool, int, int, float]] = []
                nyq = float(sample_rate) * 0.48
                for i in range(num_bands):
                    midi = start_midi + i
                    f_c = float(440.0 * (2.0 ** ((midi - 69) / 12.0)))
                    if f_c > nyq:
                        f_c = nyq
                    lo_f = f_c / half_semitone
                    hi_f = min(nyq, f_c * half_semitone)
                    centers[i] = f_c
                    use_low = f_c < 400.0
                    f_axis = low_freqs if use_low else freqs
                    lo_idx = int(np.searchsorted(f_axis, lo_f, side="left"))
                    hi_idx = int(np.searchsorted(f_axis, hi_f, side="right"))
                    note_bins.append((use_low, lo_idx, hi_idx, f_c))
                self._note_bins = note_bins

            else:
                # 12-note chromagram (C..B), folding octaves C1 (MIDI 24) .. B6 (MIDI 95)
                chroma_bins: list[list[tuple[bool, int, int, float]]] = [[] for _ in range(12)]
                nyq = float(sample_rate) * 0.48
                for midi in range(24, 96):
                    f_c = float(440.0 * (2.0 ** ((midi - 69) / 12.0)))
                    if f_c > nyq:
                        break
                    lo_f = f_c / half_semitone
                    hi_f = min(nyq, f_c * half_semitone)
                    use_low = f_c < 400.0
                    f_axis = low_freqs if use_low else freqs
                    lo_idx = int(np.searchsorted(f_axis, lo_f, side="left"))
                    hi_idx = int(np.searchsorted(f_axis, hi_f, side="right"))
                    chroma_bins[midi % 12].append((use_low, lo_idx, hi_idx, f_c))
                self._chroma_bins = chroma_bins
                centers[:] = 1000.0  # Flat tilt across folded pitch classes

            self._band_log2_ratio = np.log2(np.maximum(centers, 1.0) / 1000.0).astype(np.float32)
            self._cached_key = key

        if scale_mode == "chroma":
            self._band_tilt = np.zeros(num_bands, dtype=np.float32)
        else:
            self._band_tilt = (self._band_log2_ratio * float(tilt_db_oct)).astype(np.float32)

    def reset(self) -> None:
        """Immediately clear all spectrum levels, peaks, energies, and waveform."""
        self.levels.fill(0.0)
        self.levels_slow.fill(0.0)
        self.peaks.fill(0.0)
        self.peak_alpha.fill(1.0)
        self.peak_trails.fill(0.0)
        self._trail_accum = 0.0
        self._peak_hold.fill(0.0)
        self._peak_vel.fill(0.0)
        self.audio_active = False
        self.bass_energy = 0.0
        self.band_energies = (0.0, 0.0, 0.0)
        self.beat_pulse = 0.0
        self.overload_energy = 0.0
        self.waveform.fill(0.0)
        self.raw_waveform.fill(0.0)
        self.smooth_waveform.fill(0.0)
        self._agc_peak_db = -18.0
        self._gate_open = False
        self.input_rms_db = -120.0
        self._prev_flux_mag = None
        self._flux_history.clear()
        self._last_beat_time = 0.0

    def _compute_band_energy(self, mag: np.ndarray, mask: np.ndarray, fallback_hz: float) -> float:
        if np.any(mask):
            return float(np.sqrt(np.mean(np.square(mag[mask]))))
        return float(np.interp(fallback_hz, self._freqs, mag))

    def update(
        self,
        ring_buffer: AudioRingBuffer,
        state: AppState,
        dt: float,
        now: float | None = None,
    ) -> None:
        """Advance FFT analysis and ballistics by dt seconds."""
        scale_mode = state.scale_mode if state.scale_mode in ("frequency", "notes", "chroma") else "frequency"
        effective_bands = 12 if scale_mode == "chroma" else max(5, min(128, int(state.bands)))
        self._ensure_bands(effective_bands)
        if state.freeze:
            return

        dt_clamped = max(0.001, min(0.1, float(dt)))
        cur_time = time.monotonic() if now is None else float(now)

        need_samples = self.low_fft_size if scale_mode in ("notes", "chroma") else self.fft_size
        samples_full, sample_rate, last_audio_time = ring_buffer.read_latest(need_samples)
        is_silent = last_audio_time <= 0.0 or (cur_time - last_audio_time) > self.silence_timeout_sec

        overload_target = 0.0
        if is_silent:
            self._gate_open = False
            self.input_rms_db = -120.0
            targets = np.zeros(self._num_bands, dtype=np.float32)
            bass_target = 0.0
            mid_target = 0.0
            high_target = 0.0
            wave_target = np.zeros(self.waveform_points, dtype=np.float32)
        else:
            # Remove DC bias present on some USB mics and Line-In interfaces
            samples_full = samples_full - float(np.mean(samples_full))
            if state.input_mode == "microphone":
                if state.mic_highpass and samples_full.size > 64:
                    # Fast ~80 Hz zero-phase boxcar-subtraction high-pass removes HVAC/desk rumble
                    win = max(16, int(round(float(sample_rate) / 160.0)))
                    if win < samples_full.size // 2:
                        padded = np.pad(samples_full, (win // 2, win - 1 - win // 2), mode="edge")
                        cs = np.concatenate(([0.0], np.cumsum(padded, dtype=np.float64)))
                        low_est = ((cs[win:] - cs[:-win]) / float(win)).astype(np.float32)
                        samples_full = samples_full - low_est
                boost_db = max(0.0, min(24.0, float(state.mic_boost_db)))
                if boost_db > 0.01:
                    samples_full = samples_full * float(10.0 ** (boost_db / 20.0))
            samples = samples_full[-self.fft_size:]

            frame_rms = float(np.sqrt(np.mean(np.square(samples))))
            frame_rms_db = 20.0 * float(np.log10(max(frame_rms, 1e-9)))
            self.input_rms_db = frame_rms_db
            noise_gate_db = float(
                state.mic_gate_db if state.input_mode == "microphone" else state.noise_gate_db
            )
            gate_thresh = (noise_gate_db - 2.5) if self._gate_open else noise_gate_db
            self._gate_open = frame_rms_db >= gate_thresh

            if not self._gate_open:
                targets = np.zeros(self._num_bands, dtype=np.float32)
                bass_target = 0.0
                mid_target = 0.0
                high_target = 0.0
                wave_target = np.zeros(self.waveform_points, dtype=np.float32)
            else:
                self._prepare_maps(
                    scale_mode,
                    self._num_bands,
                    sample_rate,
                    state.min_hz,
                    state.max_hz,
                    state.tilt_db_oct,
                )

                mag = (
                    np.abs(np.fft.rfft(samples * self._window)).astype(np.float32)
                    / self._coherent_gain
                )

                # Spectral-flux beat/onset detector (40–1800 Hz, adaptive threshold, 160 ms refractory)
                if np.any(self._flux_mask):
                    flux_mag = mag[self._flux_mask]
                    flux_norm = float(np.mean(flux_mag)) + 1e-5
                    norm_vec = flux_mag / flux_norm
                    if self._prev_flux_mag is not None and self._prev_flux_mag.shape == norm_vec.shape:
                        diff = norm_vec - self._prev_flux_mag
                        flux_val = float(np.mean(np.maximum(0.0, diff)))
                        if len(self._flux_history) >= 6:
                            hist = np.asarray(self._flux_history, dtype=np.float32)
                            thresh = max(0.08, float(np.mean(hist) + 1.65 * np.std(hist)))
                            if flux_val > thresh and (cur_time - self._last_beat_time) >= 0.16:
                                strength = min(1.0, (flux_val - thresh) / max(0.08, thresh * 0.9) + 0.55)
                                if strength > self.beat_pulse:
                                    self.beat_pulse = float(strength)
                                self._last_beat_time = cur_time
                        self._flux_history.append(flux_val)
                    self._prev_flux_mag = norm_vec.copy()

                raw_bands = np.zeros(self._num_bands, dtype=np.float32)
                if scale_mode == "frequency":
                    for i, (lo_idx, hi_idx, f_center) in enumerate(self._freq_slices):
                        if hi_idx > lo_idx:
                            raw_bands[i] = float(np.max(mag[lo_idx:hi_idx]))
                        else:
                            raw_bands[i] = float(np.interp(f_center, self._freqs, mag))
                else:
                    low_mag = (
                        np.abs(np.fft.rfft(samples_full * self._low_window)).astype(np.float32)
                        / self._low_coherent_gain
                    )
                    if scale_mode == "notes":
                        for i, (use_low, lo_idx, hi_idx, f_c) in enumerate(self._note_bins):
                            m_arr = low_mag if use_low else mag
                            f_arr = self._low_freqs if use_low else self._freqs
                            if hi_idx > lo_idx:
                                raw_bands[i] = float(np.max(m_arr[lo_idx:hi_idx]))
                            else:
                                raw_bands[i] = float(np.interp(f_c, f_arr, m_arr))
                    else:
                        for pc in range(12):
                            acc = 0.0
                            for use_low, lo_idx, hi_idx, f_c in self._chroma_bins[pc]:
                                m_arr = low_mag if use_low else mag
                                f_arr = self._low_freqs if use_low else self._freqs
                                if hi_idx > lo_idx:
                                    val = float(np.max(m_arr[lo_idx:hi_idx]))
                                else:
                                    val = float(np.interp(f_c, f_arr, m_arr))
                                if val > acc:
                                    acc = val
                            raw_bands[pc] = acc

                floor_db = float(state.floor_db)
                dyn_range = max(12.0, -floor_db)
                band_db_raw = 20.0 * np.log10(np.maximum(raw_bands, 1e-9)) + self._band_tilt

                if state.auto_gain:
                    frame_peak_db = float(np.max(band_db_raw))
                    min_peak = min(-6.0, noise_gate_db + 6.0)
                    clamped_peak = max(min_peak, min(0.0, frame_peak_db))
                    if clamped_peak >= self._agc_peak_db:
                        agc_alpha = 1.0 - float(np.exp(-dt_clamped / 0.15))
                    else:
                        agc_alpha = 1.0 - float(np.exp(-dt_clamped / 2.5))
                    self._agc_peak_db += (clamped_peak - self._agc_peak_db) * agc_alpha
                    self._agc_peak_db = max(min_peak, min(0.0, self._agc_peak_db))
                    target_peak_db = -0.12 * dyn_range
                    agc_offset_db = float(np.clip(target_peak_db - self._agc_peak_db, -18.0, 26.0))
                else:
                    agc_offset_db = 0.0

                total_gain_db = agc_offset_db + float(state.gain_db)
                db = band_db_raw + total_gain_db
                targets = np.clip((db - floor_db) / dyn_range, 0.0, 1.0).astype(np.float32)

                bass_mag = self._compute_band_energy(mag, self._bass_mask, 80.0)
                mid_mag = self._compute_band_energy(mag, self._mid_mask, 800.0)
                high_mag = self._compute_band_energy(mag, self._high_mask, 6000.0)

                bass_target = float(
                    np.clip((20.0 * np.log10(max(bass_mag, 1e-9)) + total_gain_db - floor_db) / dyn_range, 0.0, 1.0)
                )
                mid_target = float(
                    np.clip((20.0 * np.log10(max(mid_mag, 1e-9)) + total_gain_db - floor_db) / dyn_range, 0.0, 1.0)
                )
                high_target = float(
                    np.clip((20.0 * np.log10(max(high_mag, 1e-9)) + total_gain_db - floor_db) / dyn_range, 0.0, 1.0)
                )

                # Stage IV Amphisbaena threshold-gated overload detector (20-120 Hz bass OR 4-12 kHz harsh treble)
                sub_ov = self._compute_band_energy(mag, self._sub_overload_mask, 60.0)
                harsh_ov = self._compute_band_energy(mag, self._harsh_overload_mask, 6000.0)
                sub_norm = float(
                    np.clip((20.0 * np.log10(max(sub_ov, 1e-9)) + total_gain_db - floor_db) / dyn_range, 0.0, 1.0)
                )
                harsh_norm = float(
                    np.clip((20.0 * np.log10(max(harsh_ov, 1e-9)) + total_gain_db - floor_db) / dyn_range, 0.0, 1.0)
                )
                peak_ov = max(sub_norm, harsh_norm)
                ov_thresh = float(getattr(state, "overload_threshold", 0.72))
                if peak_ov > ov_thresh:
                    overload_target = float(min(1.0, (peak_ov - ov_thresh) / max(0.05, 1.0 - ov_thresh)))
                else:
                    overload_target = 0.0

                wave_target = np.clip(_extract_triggered_waveform(samples, self.waveform_points), -1.0, 1.0)

        # Frame-rate-independent smoothing anchored to a 60 fps reference step
        step_scale = dt_clamped * 60.0
        attack_alpha = float(1.0 - (1.0 - min(0.99, max(0.05, state.attack))) ** step_scale)
        decay_alpha = float(1.0 - (1.0 - min(0.99, max(0.02, state.decay))) ** step_scale)

        rising = targets >= self.levels
        alpha = np.where(rising, attack_alpha, decay_alpha).astype(np.float32)
        self.levels = self.levels + (targets - self.levels) * alpha
        self.levels[self.levels < 1e-4] = 0.0

        # Secondary slower foundation envelope (~0.35 attack / ~0.08 decay) for Stage III Concord tension
        slow_att = float(1.0 - (1.0 - 0.35) ** step_scale)
        slow_dec = float(1.0 - (1.0 - 0.08) ** step_scale)
        slow_a = np.where(targets >= self.levels_slow, slow_att, slow_dec).astype(np.float32)
        self.levels_slow = self.levels_slow + (targets - self.levels_slow) * slow_a
        self.levels_slow[self.levels_slow < 1e-4] = 0.0

        def _smooth_scalar(cur: float, tgt: float) -> float:
            a = attack_alpha if tgt >= cur else decay_alpha
            nxt = cur + (tgt - cur) * a
            return 0.0 if nxt < 1e-4 else float(nxt)

        b_e = _smooth_scalar(self.band_energies[0], bass_target)
        m_e = _smooth_scalar(self.band_energies[1], mid_target)
        h_e = _smooth_scalar(self.band_energies[2], high_target)
        self.band_energies = (b_e, m_e, h_e)
        self.bass_energy = b_e

        # Smooth exponential beat-pulse decay (~140 ms time constant)
        self.beat_pulse = float(self.beat_pulse * np.exp(-dt_clamped / 0.14))
        if self.beat_pulse < 1e-3:
            self.beat_pulse = 0.0

        # Threshold-gated overload energy: crisp rise, ~220 ms smooth decay
        if overload_target > self.overload_energy:
            ov_a = float(1.0 - np.exp(-dt_clamped / 0.04))
            self.overload_energy = float(self.overload_energy + (overload_target - self.overload_energy) * ov_a)
        else:
            self.overload_energy = float(self.overload_energy * np.exp(-dt_clamped / 0.22))
        if self.overload_energy < 1e-3:
            self.overload_energy = 0.0

        # Stage I raw unsmoothed transient waveform (0.0 smoothing)
        self.raw_waveform = wave_target.astype(np.float32, copy=True)

        wave_alpha = float(1.0 - (1.0 - 0.55) ** step_scale)
        self.waveform = self.waveform + (wave_target - self.waveform) * wave_alpha
        self.waveform[np.abs(self.waveform) < 1e-4] = 0.0

        # Stage V heavily smoothed waveform (temporal smoothing ~0.82 + 7-tap Hann spatial smoothing)
        spat = np.convolve(np.pad(wave_target, (3, 3), mode="edge"), self._spatial_hann7, mode="valid").astype(np.float32)
        sm_alpha = float(1.0 - (0.82 ** step_scale))
        self.smooth_waveform = self.smooth_waveform + (spat - self.smooth_waveform) * sm_alpha
        self.smooth_waveform[np.abs(self.smooth_waveform) < 1e-4] = 0.0

        # Track whether real audio above the noise gate is currently driving the analyzer
        self.audio_active = bool((not is_silent) and self._gate_open)

        # 9 peak / float effects
        effect = getattr(state, "peak_effect", "classic")
        if effect == "off":
            self.peaks.fill(0.0)
            self.peak_alpha.fill(0.0)
            self.peak_trails.fill(0.0)
            self._peak_hold.fill(0.0)
            self._peak_vel.fill(0.0)
        elif effect == "slow_drift":
            hold_s = 1.50 if getattr(state, "mode", "") == "Five Sparti" else 0.70
            new_peak = self.levels >= self.peaks
            self.peaks = np.where(new_peak, self.levels, self.peaks)
            self._peak_hold = np.where(new_peak, hold_s, np.maximum(0.0, self._peak_hold - dt_clamped))
            self._peak_vel.fill(0.0)
            falling = (~new_peak) & (self._peak_hold <= 0.0) & (self.peaks > 0.0)
            self.peaks = np.where(falling, np.maximum(0.0, self.peaks - 0.16 * dt_clamped), self.peaks)
            self.peaks[self.peaks < 1e-4] = 0.0
            self.peak_alpha = np.where(self.peaks > 0.002, 1.0, 0.0).astype(np.float32)
            self.peak_trails.fill(0.0)
        elif effect == "float_up":
            new_peak = (self.levels >= self.peaks) | (self.peak_alpha <= 0.05)
            self.peaks = np.where(new_peak, self.levels, self.peaks + 0.42 * dt_clamped)
            self.peak_alpha = np.where(
                new_peak,
                np.where(self.levels > 0.02, 1.0, 0.0),
                np.maximum(0.0, self.peak_alpha - 1.15 * dt_clamped),
            ).astype(np.float32)
            self.peaks = np.where(self.peak_alpha <= 0.01, self.levels, np.minimum(1.06, self.peaks))
            self._peak_hold.fill(0.0)
            self._peak_vel.fill(0.0)
            self.peak_trails.fill(0.0)
        elif effect == "bounce":
            new_peak = self.levels >= self.peaks
            self.peaks = np.where(new_peak, self.levels, self.peaks)
            self._peak_hold = np.where(new_peak, 0.06, np.maximum(0.0, self._peak_hold - dt_clamped))
            self._peak_vel = np.where(new_peak, 0.0, self._peak_vel)
            falling = (~new_peak) & (self._peak_hold <= 0.0) & (self.peaks > 0.0)
            self._peak_vel = np.where(falling, self._peak_vel + 2.40 * dt_clamped, self._peak_vel)
            nxt_p = np.where(falling, self.peaks - self._peak_vel * dt_clamped, self.peaks)
            hit_floor = falling & (nxt_p <= np.maximum(0.0, self.levels))
            # Reflect velocity upward once per bounce until energy decays
            nxt_p = np.where(hit_floor, np.maximum(0.0, self.levels), nxt_p)
            bounced_v = np.where(np.abs(self._peak_vel) > 0.18, -np.abs(self._peak_vel) * 0.56, 0.0)
            self._peak_vel = np.where(hit_floor, bounced_v, self._peak_vel)
            self.peaks = np.clip(nxt_p, 0.0, 1.0).astype(np.float32)
            self.peaks[self.peaks < 1e-4] = 0.0
            self.peak_alpha = np.where(self.peaks > 0.002, 1.0, 0.0).astype(np.float32)
            self.peak_trails.fill(0.0)
        elif effect == "spark_trail":
            new_peak = self.levels >= self.peaks
            self.peaks = np.where(new_peak, self.levels, self.peaks)
            self._peak_hold = np.where(new_peak, 0.14, np.maximum(0.0, self._peak_hold - dt_clamped))
            self._peak_vel = np.where(new_peak, 0.0, self._peak_vel)
            falling = (~new_peak) & (self._peak_hold <= 0.0) & (self.peaks > 0.0)
            self._peak_vel = np.where(falling, self._peak_vel + 1.35 * dt_clamped, self._peak_vel)
            self.peaks = np.where(falling, np.maximum(0.0, self.peaks - self._peak_vel * dt_clamped), self.peaks)
            self.peaks[self.peaks < 1e-4] = 0.0
            self._trail_accum += dt_clamped
            if self._trail_accum >= 0.032:
                self._trail_accum = 0.0
                self.peak_trails[2] = self.peak_trails[1]
                self.peak_trails[1] = self.peak_trails[0]
                self.peak_trails[0] = self.peaks
            self.peak_alpha = np.where(self.peaks > 0.002, 1.0, 0.0).astype(np.float32)
        elif effect == "ceiling_drop":
            # Caps sit at ceiling (1.0) on quiet and plunge toward active tops on sound
            target_ceil = np.where(self.levels > 0.04, self.levels, 1.0).astype(np.float32)
            pull_down = target_ceil < self.peaks
            self.peaks = np.where(
                pull_down,
                self.peaks + (target_ceil - self.peaks) * min(1.0, dt_clamped * 10.0),
                np.minimum(1.0, np.maximum(self.levels, self.peaks + 0.55 * dt_clamped)),
            ).astype(np.float32)
            self.peak_alpha = np.ones(self._num_bands, dtype=np.float32)
            self._peak_hold.fill(0.0)
            self._peak_vel.fill(0.0)
            self.peak_trails.fill(0.0)
        elif effect == "double_split":
            new_peak = self.levels >= self.peaks
            self.peaks = np.where(new_peak, self.levels, self.peaks)
            self._peak_hold = np.where(new_peak, 0.18, np.maximum(0.0, self._peak_hold - dt_clamped))
            self._peak_vel = np.where(new_peak, 0.0, self._peak_vel)
            falling = (~new_peak) & (self._peak_hold <= 0.0) & (self.peaks > 0.0)
            self._peak_vel = np.where(falling, self._peak_vel + 1.25 * dt_clamped, self._peak_vel)
            self.peaks = np.where(falling, np.maximum(0.0, self.peaks - self._peak_vel * dt_clamped), self.peaks)
            self.peaks[self.peaks < 1e-4] = 0.0
            self.peak_alpha = np.where(self.peaks > 0.002, 1.0, 0.0).astype(np.float32)
            self.peak_trails.fill(0.0)
        elif effect == "envelope_hold":
            new_peak = self.levels >= self.peaks
            self.peaks = np.where(new_peak, self.levels, self.peaks)
            self._peak_hold = np.where(new_peak, 0.35, np.maximum(0.0, self._peak_hold - dt_clamped))
            self._peak_vel.fill(0.0)
            falling = (~new_peak) & (self._peak_hold <= 0.0) & (self.peaks > 0.0)
            self.peaks = np.where(falling, np.maximum(0.0, self.peaks - 0.30 * dt_clamped), self.peaks)
            self.peaks[self.peaks < 1e-4] = 0.0
            self.peak_alpha = np.where(self.peaks > 0.002, 1.0, 0.0).astype(np.float32)
            self.peak_trails.fill(0.0)
        else:
            # "classic" falling peak caps with brief hold time and gravity
            new_peak = self.levels >= self.peaks
            self.peaks = np.where(new_peak, self.levels, self.peaks)
            self._peak_hold = np.where(new_peak, 0.20, np.maximum(0.0, self._peak_hold - dt_clamped))
            self._peak_vel = np.where(new_peak, 0.0, self._peak_vel)
            falling = (~new_peak) & (self._peak_hold <= 0.0) & (self.peaks > 0.0)
            self._peak_vel = np.where(falling, self._peak_vel + 1.45 * dt_clamped, self._peak_vel)
            self.peaks = np.where(falling, np.maximum(0.0, self.peaks - self._peak_vel * dt_clamped), self.peaks)
            self.peaks[self.peaks < 1e-4] = 0.0
            self.peak_alpha = np.where(self.peaks > 0.002, 1.0, 0.0).astype(np.float32)
            self.peak_trails.fill(0.0)


_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def hz_to_note_name(hz: float) -> str:
    """Convert frequency in Hz to nearest musical note name (e.g. 440 -> A4)."""
    if hz <= 15.0:
        return "--"
    midi = int(round(69.0 + 12.0 * np.log2(hz / 440.0)))
    note = _NOTE_NAMES[midi % 12]
    octave = (midi // 12) - 1
    return f"{note}{octave}"


class PrecisionSpectrumProcessor:
    """High-resolution SPAN-style FFT analyzer (1024..16384, Hann/Blackman-Harris, slope, M/S, holds)."""

    def __init__(self, num_points: int = 256) -> None:
        self.num_points = max(64, int(num_points))
        self.freqs_hz = np.geomspace(20.0, 20000.0, self.num_points, dtype=np.float32)
        self._window_cache: dict[tuple[int, str], np.ndarray] = {}
        self.rms_primary_db = np.full(self.num_points, -90.0, dtype=np.float32)
        self.rms_secondary_db = np.full(self.num_points, -90.0, dtype=np.float32)
        self.peak_hold_db = np.full(self.num_points, -90.0, dtype=np.float32)
        self.avg_ref_db = np.full(self.num_points, -90.0, dtype=np.float32)
        self._avg_count = 0

    def reset_peak_hold(self) -> None:
        self.peak_hold_db.fill(-90.0)
        self.avg_ref_db.fill(-90.0)
        self._avg_count = 0

    def _get_window(self, fft_size: int, kind: str) -> np.ndarray:
        key = (fft_size, kind)
        win = self._window_cache.get(key)
        if win is None:
            if kind == "blackman_harris":
                n = np.arange(fft_size, dtype=np.float64)
                a0, a1, a2, a3 = 0.35875, 0.48829, 0.14128, 0.01168
                p = 2.0 * np.pi * n / float(max(1, fft_size - 1))
                w = a0 - a1 * np.cos(p) + a2 * np.cos(2.0 * p) - a3 * np.cos(3.0 * p)
            else:
                w = np.hanning(fft_size)
            norm = float(np.sum(w)) * 0.5
            win = (w / max(1e-9, norm)).astype(np.float32)
            self._window_cache[key] = win
        return win

    def _compute_log_db(self, sig: np.ndarray, sample_rate: int, fft_size: int, window_kind: str, slope_db: float) -> np.ndarray:
        if sig.size < fft_size:
            buf = np.zeros(fft_size, dtype=np.float32)
            if sig.size > 0:
                buf[-sig.size:] = sig
        else:
            buf = sig[-fft_size:]
        win = self._get_window(fft_size, window_kind)
        mag = np.abs(np.fft.rfft(buf * win))
        bin_freqs = np.fft.rfftfreq(fft_size, d=1.0 / float(max(8000, sample_rate)))
        interp_mag = np.interp(self.freqs_hz, bin_freqs, mag, left=1e-7, right=1e-7)
        db = 20.0 * np.log10(np.maximum(1e-6, interp_mag))
        if abs(slope_db) > 1e-4:
            db = db + float(slope_db) * np.log2(self.freqs_hz / 1000.0)
        return np.clip(db, -90.0, 0.0).astype(np.float32)

    def process(
        self,
        mono_or_l: np.ndarray,
        sample_rate: int,
        dt: float,
        fft_size: int = 4096,
        window_kind: str = "hann",
        slope_db: float = 4.5,
        channel_mode: str = "Sum",
        smoothing: float = 0.65,
        avg_window: str = "5s",
        right_ch: np.ndarray | None = None,
    ) -> dict:
        n_fft = fft_size if fft_size in (1024, 2048, 4096, 8192, 16384) else 4096
        ch_l = np.asarray(mono_or_l, dtype=np.float32).reshape(-1)
        ch_r = ch_l if right_ch is None else np.asarray(right_ch, dtype=np.float32).reshape(-1)

        if channel_mode == "L/R":
            raw_p = self._compute_log_db(ch_l, sample_rate, n_fft, window_kind, slope_db)
            raw_s = self._compute_log_db(ch_r, sample_rate, n_fft, window_kind, slope_db)
        elif channel_mode == "M/S":
            mid = 0.5 * (ch_l + ch_r)
            side = 0.5 * (ch_l - ch_r)
            raw_p = self._compute_log_db(mid, sample_rate, n_fft, window_kind, slope_db)
            raw_s = self._compute_log_db(side, sample_rate, n_fft, window_kind, slope_db)
        else:
            sum_sig = 0.5 * (ch_l + ch_r)
            raw_p = self._compute_log_db(sum_sig, sample_rate, n_fft, window_kind, slope_db)
            raw_s = None

        alpha = max(0.0, min(0.95, float(smoothing)))
        self.rms_primary_db = (alpha * self.rms_primary_db + (1.0 - alpha) * raw_p).astype(np.float32)
        if raw_s is not None:
            self.rms_secondary_db = (alpha * self.rms_secondary_db + (1.0 - alpha) * raw_s).astype(np.float32)
        else:
            self.rms_secondary_db.fill(-90.0)

        self.peak_hold_db = np.maximum(self.peak_hold_db, self.rms_primary_db)

        if avg_window == "Inf":
            self._avg_count += 1
            w_avg = 1.0 / float(self._avg_count)
            self.avg_ref_db = ((1.0 - w_avg) * self.avg_ref_db + w_avg * self.rms_primary_db).astype(np.float32)
        else:
            tau = 2.0 if avg_window == "2s" else 5.0
            a_avg = float(np.exp(-max(0.001, dt) / tau))
            self.avg_ref_db = (a_avg * self.avg_ref_db + (1.0 - a_avg) * self.rms_primary_db).astype(np.float32)

        pk_idx = int(np.argmax(self.rms_primary_db))
        pk_hz = float(self.freqs_hz[pk_idx])
        pk_db = float(self.rms_primary_db[pk_idx])

        return {
            "freqs_hz": self.freqs_hz,
            "primary_db": self.rms_primary_db.copy(),
            "secondary_db": self.rms_secondary_db.copy() if raw_s is not None else None,
            "peak_hold_db": self.peak_hold_db.copy(),
            "avg_ref_db": self.avg_ref_db.copy(),
            "channel_mode": channel_mode,
            "peak_hz": pk_hz,
            "peak_note": hz_to_note_name(pk_hz),
            "peak_db": pk_db,
        }
