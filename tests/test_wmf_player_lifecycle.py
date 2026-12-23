"""WMF player lifecycle and missing Windows media library coverage."""

import ctypes
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from app.audio_player import LocalAudioPlayer
from app.dsp import AudioRingBuffer
from app.state import WMF_AUDIO_EXTS


FIXTURES = Path(__file__).parent / "fixtures" / "audio"


def wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("Timed out waiting for player")


@unittest.skipUnless(os.name == "nt", "Windows Media Foundation is Windows-only")
class WMFPlayerLifecycleTests(unittest.TestCase):
    def test_missing_dll_errors_are_visible_once(self):
        path = FIXTURES / "tones.m4a"
        original = ctypes.WinDLL
        for missing in ("ole32", "mfplat", "mfreadwrite", "shlwapi"):
            with self.subTest(dll=missing):
                def load_library(name, *args, **kwargs):
                    if name == missing:
                        raise OSError(f"simulated missing {missing}")
                    return original(name, *args, **kwargs)

                player = LocalAudioPlayer(AudioRingBuffer())
                worker = None
                try:
                    with patch("app.wmf_prototype.ctypes.WinDLL", side_effect=load_library):
                        player.load(path, preloaded_bytes=path.read_bytes())
                        worker = player._wmf
                        error = ""

                        def get_error():
                            nonlocal error
                            error = player.consume_playback_error()
                            return bool(error)

                        wait_for(get_error)
                        self.assertIn(f"simulated missing {missing}", error)
                        self.assertIn("Media Foundation", error)
                        self.assertIn("Media Feature Pack", error)
                        self.assertEqual(player.consume_playback_error(), "")
                        self.assertFalse(player.consume_track_ended())
                finally:
                    player.close()
                    if worker is not None:
                        worker._thread.join(timeout=5)
                        self.assertFalse(worker._thread.is_alive())

    @unittest.skipUnless(os.environ.get("HARMONIA_TEST_AUDIO_DEVICE") == "1",
                         "Requires an explicitly enabled real output device")
    def test_real_device_play_pause_resume_stop_all_formats(self):
        for ext in sorted(WMF_AUDIO_EXTS):
            with self.subTest(ext=ext):
                player = LocalAudioPlayer(AudioRingBuffer())
                worker = None
                try:
                    player.set_volume(0.0)
                    player.load(FIXTURES / ("tones" + ext))
                    worker = player._wmf
                    ok, error = player.play()
                    self.assertTrue(ok, error)
                    wait_for(lambda: player.get_position_sec() > 0.05)
                    self.assertTrue(player.is_playing())
                    player.pause()
                    position = player.get_position_sec()
                    self.assertTrue(player.is_paused())
                    self.assertFalse(player.is_playing())
                    time.sleep(0.2)
                    self.assertEqual(player.get_position_sec(), position)
                    ok, error = player.play()
                    self.assertTrue(ok, error)
                    wait_for(lambda: player.get_position_sec() > position + 0.05)
                    player.stop()
                    self.assertFalse(player.is_playing())
                    self.assertFalse(player.is_paused())
                    self.assertEqual(player.get_position_sec(), 0.0)
                    time.sleep(0.2)
                    self.assertEqual(player.get_position_sec(), 0.0)
                    self.assertEqual(player.consume_playback_error(), "")
                    self.assertFalse(player.consume_track_ended())
                finally:
                    player.close()
                    if worker is not None:
                        worker._thread.join(timeout=5)
                        self.assertFalse(worker._thread.is_alive())
