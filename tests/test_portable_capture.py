from array import array
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.audio_capture_portable import PortableCaptureEngine, make_capture_engine
from app.audio_loopback import LoopbackEngine
from app.dsp import AudioRingBuffer


class FakeMiniaudio:
    SampleFormat = SimpleNamespace(FLOAT32=1)

    def __init__(self, names):
        self.names = list(names)
        self.opened = []
        self.generator = None

    def Devices(self):
        return SimpleNamespace(get_captures=lambda: [{"name": n, "id": n} for n in self.names])

    def CaptureDevice(self, **kwargs):
        self.opened.append(kwargs["device_id"])
        return SimpleNamespace(start=lambda gen: setattr(self, "generator", gen), close=lambda: None)


class PortableCaptureTests(unittest.TestCase):
    def engine(self, *names):
        self.fake = FakeMiniaudio(names)
        patcher = patch("app.audio_capture_portable.miniaudio", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return PortableCaptureEngine(AudioRingBuffer(capacity=32768))

    def test_windows_keeps_wasapi(self):
        ring = AudioRingBuffer()
        self.assertIsInstance(make_capture_engine(ring, "win32"), LoopbackEngine)
        self.assertIsInstance(make_capture_engine(ring, "darwin"), PortableCaptureEngine)

    def test_system_audio_and_inputs_are_kept_apart(self):
        engine = self.engine("MacBook Microphone", "BlackHole 2ch", "USB Mixer")
        self.assertEqual([d["name"] for d in engine.list_devices("pinned_loopback")], ["BlackHole 2ch"])
        self.assertEqual([d["name"] for d in engine.list_devices("line_in")], ["MacBook Microphone", "USB Mixer"])
        self.assertTrue(engine.start("default_loopback")[0])
        self.assertTrue(engine.start("microphone", "USB Mixer")[0])
        self.assertEqual(self.fake.opened, ["BlackHole 2ch", "USB Mixer"])

    def test_missing_system_audio_device_says_what_to_install(self):
        engine = self.engine("MacBook Microphone")
        ok, message = engine.start("default_loopback")
        self.assertFalse(ok)
        self.assertIn("BlackHole", message)
        self.assertEqual(self.fake.opened, [])

    def test_captured_audio_reaches_the_levels(self):
        engine = self.engine("Mic")
        engine.start("microphone")
        self.fake.generator.send(array("f", [0.5, 0.5] * 480))
        diagnostics = engine.get_diagnostics()
        self.assertAlmostEqual(engine.get_input_level_rms(), 0.5, places=3)
        self.assertAlmostEqual(diagnostics["peak_dbfs"], -6.02, places=1)
        engine.stop()
        self.assertEqual(engine.get_input_level_rms(), 0.0)
        self.assertFalse(engine.get_diagnostics()["stream_alive"])

    def test_watchdog_reopens_only_when_buffers_stop(self):
        engine = self.engine("Mic")
        engine.start("microphone")
        self.assertFalse(engine.poll_watchdog("microphone")[0])
        with patch("app.audio_capture_portable.time.monotonic", return_value=engine._started_at + 10):
            self.assertTrue(engine.poll_watchdog("microphone")[0])
        self.assertEqual(len(self.fake.opened), 2)


if __name__ == "__main__":
    unittest.main()
