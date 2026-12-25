from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PySide6.QtWidgets import QApplication

from app.platform_paths import executable_name
from app.command_bus import CommandBus
from app.smpte import LtcDecoder, TimecodeCueScheduler, seconds_to_smpte, smpte_to_seconds
from app.state import AppState
from app.ui.export_dialog import ExportVideoDialog
from backends.ffmpeg_export import discover_ffmpeg


def _encode_ltc_frame_pcm(hh: int, mm: int, ss: int, ff: int, sr: int = 48000, fps: int = 30) -> np.ndarray:
    """Synthesize a clean 80-bit bi-phase-mark SMPTE LTC frame at 48 kHz."""
    bits = [0] * 80

    def set_bcd(start: int, val: int, width: int) -> None:
        for i in range(width):
            bits[start + i] = (val >> i) & 1

    set_bcd(0, ff % 10, 4)
    set_bcd(8, ff // 10, 2)
    set_bcd(16, ss % 10, 4)
    set_bcd(24, ss // 10, 3)
    set_bcd(32, mm % 10, 4)
    set_bcd(40, mm // 10, 3)
    set_bcd(48, hh % 10, 4)
    set_bcd(56, hh // 10, 2)
    sync = 0xBFFC  # 0011 1111 1111 1101 LSB-first -> 0xBFFC
    for i in range(16):
        bits[64 + i] = (sync >> i) & 1

    samples_per_bit = sr // (80 * fps)  # 20 samples/bit at 48 kHz / 30 fps
    half = samples_per_bit // 2
    out: list[float] = []
    level = 0.6
    for b in bits:
        level = -level
        out.extend([level] * half)
        if b == 1:
            level = -level
        out.extend([level] * (samples_per_bit - half))
    return np.asarray(out, dtype=np.float32)


class TestSmpteAndExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_smpte_formatting_and_drop_frame(self) -> None:
        self.assertEqual(seconds_to_smpte(3661.5, "30"), "01:01:01:15")
        self.assertAlmostEqual(smpte_to_seconds("01:01:01:15", "30"), 3661.5, delta=0.05)
        df = seconds_to_smpte(60.0, "29.97 DF")
        self.assertIn(";", df)

    def test_ltc_decoder_lock_and_fallback(self) -> None:
        dec = LtcDecoder(sample_rate=48000)
        pcm = _encode_ltc_frame_pcm(1, 2, 3, 4)
        # Feed two consecutive frames so edge detector locks cleanly
        locked = dec.feed(np.concatenate([pcm, pcm]), 48000, now=10.0)
        self.assertTrue(locked)
        self.assertEqual(dec.current_timecode, "01:02:03:04")
        # Signal lost after timeout -> falls back
        self.assertFalse(dec.is_locked(now=11.0, timeout_sec=0.5))

    def test_timecode_cue_scheduler(self) -> None:
        bus = CommandBus()
        fired: list[object] = []
        bus.register("column.trigger", lambda v: fired.append(v))
        sched = TimecodeCueScheduler(bus)
        sched.add_cue(5.0, "column.trigger", 2)
        sched.evaluate(4.0)
        self.assertEqual(fired, [])
        sched.evaluate(5.1)
        self.assertEqual(fired, [2])
        # Rewind resets cue
        sched.evaluate(2.0)
        sched.evaluate(5.2)
        self.assertEqual(fired, [2, 2])

    def test_missing_ffmpeg_graceful_disable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("backends.ffmpeg_export.shutil.which", return_value=None):
                self.assertIsNone(discover_ffmpeg(Path(tmp)))
                dlg = ExportVideoDialog(AppState(), app_root=Path(tmp))
                self.assertFalse(dlg.btn_export.isEnabled())
                self.assertIn(executable_name("ffmpeg"), dlg.lbl_status.text())
                dlg.close()


if __name__ == "__main__":
    unittest.main()
