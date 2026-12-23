"""Verify the bundled synthetic fixtures decode without PyAV."""

import math
from pathlib import Path
import unittest

import miniaudio


FIXTURES = Path(__file__).parent / "fixtures" / "audio"


class NativeAudioFixtureTests(unittest.TestCase):
    def test_native_formats_decode_to_non_silent_pcm(self):
        for extension in ("wav", "flac", "mp3", "ogg"):
            with self.subTest(extension=extension):
                decoded = miniaudio.decode_file(
                    str(FIXTURES / f"tones.{extension}"),
                    output_format=miniaudio.SampleFormat.FLOAT32,
                    nchannels=2,
                    sample_rate=48000,
                )
                self.assertEqual(decoded.sample_rate, 48000)
                self.assertEqual(decoded.nchannels, 2)
                self.assertAlmostEqual(decoded.num_frames / 48000, 4.0, delta=0.1)
                first_second = decoded.samples[:96000]
                rms = math.sqrt(sum(x * x for x in first_second) / len(first_second))
                self.assertGreater(rms, 0.1)


if __name__ == "__main__":
    unittest.main()
