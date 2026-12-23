"""Verify sample-accurate WMF seeking against four distinct fixture tones."""

import os
from pathlib import Path
import time
import unittest

import numpy as np

from app.audio_player import LocalAudioPlayer
from app.dsp import AudioRingBuffer
from app.state import WMF_AUDIO_EXTS
from app.wmf_prototype import WMFReader


FIXTURES = Path(__file__).parent / "fixtures" / "audio"
RATE = 48000
FRAME_BYTES = 2 * np.dtype(np.float32).itemsize


def read_frames(reader: WMFReader, frames: int) -> bytes:
    parts = []
    length = 0
    while length < frames * FRAME_BYTES:
        part = reader.read()
        if not part:
            break
        parts.append(part)
        length += len(part)
    return b"".join(parts)[:frames * FRAME_BYTES]


@unittest.skipUnless(os.name == "nt", "Windows Media Foundation is Windows-only")
class WMFToneSeekTests(unittest.TestCase):
    def test_seek_matches_sequential_pcm_and_expected_tones(self):
        for ext in sorted(WMF_AUDIO_EXTS):
            path = FIXTURES / ("tones" + ext)
            for memory in (False, True):
                with self.subTest(ext=ext, memory=memory):
                    with WMFReader(path, path.read_bytes() if memory else None,
                                   sample_rate=RATE, channels=2) as reader:
                        baseline = read_frames(reader, 4 * RATE)
                        self.assertGreaterEqual(len(baseline), int(3.9 * RATE) * FRAME_BYTES)
                        # Non-monotonic targets exercise backward seeks too; the
                        # transition targets expose errors near codec packet boundaries.
                        for seconds in (2.25, 0.25, 1.25, 3.25, 0.0):
                            with self.subTest(seconds=seconds):
                                reader.seek(seconds)
                                actual = read_frames(reader, 4800)
                                self.assertGreaterEqual(len(actual), 3000 * FRAME_BYTES)
                                samples = np.frombuffer(actual, np.float32).reshape(-1, 2).mean(axis=1)
                                spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
                                frequency = np.fft.rfftfreq(len(samples), 1 / RATE)[int(np.argmax(spectrum))]
                                expected = 400 if seconds < 1.0 else 600 if seconds < 2.0 else 800 if seconds < 3.0 else 1000
                                self.assertAlmostEqual(frequency, expected, delta=15)
                                self.assertLess(abs(reader.position_sec() - seconds), 0.15)

    def test_player_seeks_discard_queued_audio(self):
        for ext in sorted(WMF_AUDIO_EXTS):
            with self.subTest(ext=ext):
                path = FIXTURES / ("tones" + ext)
                with WMFReader(path, sample_rate=RATE, channels=2) as reader:
                    baseline = read_frames(reader, 4 * RATE)
                player = LocalAudioPlayer(AudioRingBuffer())
                try:
                    player.set_volume(1.0)
                    player.load(path)
                    for seconds in (2.25, 0.25, 1.25, 3.25, 0.0):
                        with self.subTest(seconds=seconds):
                            player.seek(seconds)
                            deadline = time.monotonic() + 5.0
                            while True:
                                block = player.pull_frames_for_test(4096)
                                if np.any(block):
                                    break
                                self.assertLess(time.monotonic(), deadline, "Timed out waiting for PCM")
                                time.sleep(0.005)
                            samples = block.mean(axis=1)
                            spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
                            frequency = np.fft.rfftfreq(len(samples), 1 / RATE)[int(np.argmax(spectrum))]
                            expected = 400 if seconds < 1.0 else 600 if seconds < 2.0 else 800 if seconds < 3.0 else 1000
                            self.assertAlmostEqual(frequency, expected, delta=25)
                            self.assertLess(abs(player.get_position_sec() - seconds), 0.15)
                            self.assertEqual(player.consume_playback_error(), "")
                finally:
                    player.close()
