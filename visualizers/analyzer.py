"""Shared ~60 Hz AudioFrame analyzer and scrolling spectrogram ring buffer."""

from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np


@dataclass
class AudioFrame:
    """Single immutable-per-tick audio analysis snapshot consumed by all presets."""

    spectrum: np.ndarray
    peaks: np.ndarray
    waveform: np.ndarray
    raw_waveform: np.ndarray
    smooth_waveform: np.ndarray
    bands: dict[str, float] = field(
        default_factory=lambda: {"sub": 0.0, "bass": 0.0, "mid": 0.0, "high": 0.0}
    )
    beat: float = 0.0
    overload: float = 0.0
    spectrogram_ring: np.ndarray = field(
        default_factory=lambda: np.zeros((96, 64), dtype=np.float32)
    )
    phase: float = 0.0
    dt: float = 1.0 / 60.0
    audio_active: bool = False
    rms_db: float = -60.0
    peak_db: float = -60.0
    session_peak_db: float = -60.0
    vu_norm: float = 0.0
    vu_peak_norm: float = 0.0
    vu_session_norm: float = 0.0
    span_data: dict | None = None


def _resample_1d(arr: np.ndarray, target_len: int) -> np.ndarray:
    if arr.size == 0:
        return np.zeros(target_len, dtype=np.float32)
    if arr.size == target_len:
        return arr.astype(np.float32, copy=False)
    src_x = np.linspace(0.0, 1.0, arr.size, dtype=np.float32)
    dst_x = np.linspace(0.0, 1.0, target_len, dtype=np.float32)
    return np.interp(dst_x, src_x, arr).astype(np.float32)


class AudioFrameAnalyzer:
    """Maintains a fixed-size 2D spectrogram ring buffer and emits AudioFrame objects."""

    def __init__(self, history_rows: int = 96, spec_bins: int = 64) -> None:
        self.history_rows = max(16, int(history_rows))
        self.spec_bins = max(16, int(spec_bins))
        self._ring = np.zeros((self.history_rows, self.spec_bins), dtype=np.float32)
        self._ordered = np.zeros((self.history_rows, self.spec_bins), dtype=np.float32)
        self._write_idx = 0
        self._vu_rms_db = -60.0
        self._vu_peak_db = -60.0
        self._session_peak_db = -60.0

    def reset(self) -> None:
        self._ring.fill(0.0)
        self._ordered.fill(0.0)
        self._write_idx = 0
        self._vu_rms_db = -60.0
        self._vu_peak_db = -60.0
        self._session_peak_db = -60.0

    def reset_session_peak(self) -> None:
        self._session_peak_db = -60.0

    def build_frame(
        self,
        spectrum: np.ndarray,
        peaks: np.ndarray,
        waveform: np.ndarray,
        bass_energy: float = 0.0,
        band_energies: tuple[float, float, float] | None = None,
        beat_pulse: float = 0.0,
        overload_energy: float = 0.0,
        raw_waveform: np.ndarray | None = None,
        smooth_waveform: np.ndarray | None = None,
        phase: float = 0.0,
        dt: float = 1.0 / 60.0,
        audio_active: bool = False,
        freeze: bool = False,
        vu_cal_db: float = 0.0,
    ) -> AudioFrame:
        spec = np.asarray(spectrum, dtype=np.float32)
        pk = np.asarray(peaks, dtype=np.float32)
        wf = np.asarray(waveform, dtype=np.float32)
        raw_wf = np.asarray(raw_waveform, dtype=np.float32) if raw_waveform is not None else wf
        sm_wf = np.asarray(smooth_waveform, dtype=np.float32) if smooth_waveform is not None else wf

        if not freeze:
            row = np.clip(_resample_1d(spec, self.spec_bins), 0.0, 1.0)
            self._ring[self._write_idx, :] = row
            self._write_idx = (self._write_idx + 1) % self.history_rows
            if self._write_idx == 0:
                self._ordered[:] = self._ring
            else:
                tail = self.history_rows - self._write_idx
                self._ordered[:tail, :] = self._ring[self._write_idx :, :]
                self._ordered[tail:, :] = self._ring[: self._write_idx, :]

        sub = float(np.mean(spec[: max(1, spec.size // 8)])) if spec.size else 0.0
        if band_energies is not None and len(band_energies) >= 3:
            b_bass = float(band_energies[0])
            b_mid = float(band_energies[1])
            b_high = float(band_energies[2])
        else:
            b_bass = float(bass_energy)
            b_mid = float(np.mean(spec[spec.size // 4 : (3 * spec.size) // 4])) if spec.size >= 4 else b_bass
            b_high = float(np.mean(spec[(3 * spec.size) // 4 :])) if spec.size >= 4 else b_bass

        bands = {
            "sub": max(0.0, min(1.0, sub)),
            "bass": max(0.0, min(1.0, b_bass)),
            "mid": max(0.0, min(1.0, b_mid)),
            "high": max(0.0, min(1.0, b_high)),
        }

        if not freeze:
            if raw_wf.size > 0:
                rms_lin = float(np.sqrt(np.mean(np.square(raw_wf))))
                pk_lin = float(np.max(np.abs(raw_wf)))
            else:
                rms_lin = float(np.mean(spec)) if spec.size else 0.0
                pk_lin = float(np.max(spec)) if spec.size else 0.0
            cur_rms_db = 20.0 * float(np.log10(max(rms_lin, 1e-3))) + float(vu_cal_db)
            cur_peak_db = 20.0 * float(np.log10(max(pk_lin, 1e-3))) + float(vu_cal_db)
            cur_rms_db = max(-60.0, min(6.0, cur_rms_db))
            cur_peak_db = max(-60.0, min(6.0, cur_peak_db))
            # Smooth ballistic damping for needle/meter readability
            if cur_rms_db >= self._vu_rms_db:
                self._vu_rms_db += (cur_rms_db - self._vu_rms_db) * min(1.0, dt * 16.0)
            else:
                self._vu_rms_db += (cur_rms_db - self._vu_rms_db) * min(1.0, dt * 6.0)
            if cur_peak_db >= self._vu_peak_db:
                self._vu_peak_db = cur_peak_db
            else:
                self._vu_peak_db = max(cur_peak_db, self._vu_peak_db - dt * 14.0)
            if cur_peak_db > self._session_peak_db:
                self._session_peak_db = cur_peak_db

        def _db_to_norm(db_val: float) -> float:
            # Map -40 dB .. +3 dB -> 0.0 .. 1.0 (0 dB = ~0.93, -3 dB = ~0.86)
            return max(0.0, min(1.0, (db_val + 40.0) / 43.0))

        return AudioFrame(
            spectrum=spec,
            peaks=pk,
            waveform=wf,
            raw_waveform=raw_wf,
            smooth_waveform=sm_wf,
            bands=bands,
            beat=max(0.0, min(1.0, float(beat_pulse))),
            overload=max(0.0, min(1.0, float(overload_energy))),
            spectrogram_ring=self._ordered,
            phase=float(phase),
            dt=max(0.0, float(dt)),
            audio_active=bool(audio_active),
            rms_db=self._vu_rms_db,
            peak_db=self._vu_peak_db,
            session_peak_db=self._session_peak_db,
            vu_norm=_db_to_norm(self._vu_rms_db),
            vu_peak_norm=_db_to_norm(self._vu_peak_db),
            vu_session_norm=_db_to_norm(self._session_peak_db),
        )
