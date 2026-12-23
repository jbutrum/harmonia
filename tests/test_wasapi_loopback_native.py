import sys
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from app.audio_loopback import (
    LoopbackUnavailableError,
    WasapiLoopbackCapture,
    list_wasapi_loopback_devices,
)
import app.audio_loopback as audio_loopback


class WasapiLoopbackCaptureMockTests(unittest.TestCase):
    def test_silence_watchdog_emits_zero_float32_frames(self):
        received = []
        capture = WasapiLoopbackCapture(lambda pcm, rate: received.append((pcm, rate)), silence_timeout_sec=0.05)
        capture._frames_per_buffer = 256
        capture._last_packet_ts = time.monotonic() - 0.2
        capture._silence_sent = False
        capture._watchdog = threading.Thread(target=capture._silence_watchdog_loop, daemon=True)
        capture._watchdog.start()
        capture._stop.wait(0.12)
        capture.stop()
        self.assertTrue(received)
        pcm, rate = received[0]
        self.assertEqual(pcm.dtype, np.float32)
        self.assertEqual(pcm.shape, (256, 2))
        self.assertTrue(np.all(pcm == 0.0))

    def test_missing_module_and_empty_device_list_are_plain_errors(self):
        with patch.dict(sys.modules, {"pyaudiowpatch": None}):
            audio_loopback.pyaudio = None
            with self.assertRaises(LoopbackUnavailableError):
                list_wasapi_loopback_devices()

        fake = type("FakePA", (), {})
        fake.PyAudio = lambda: type("P", (), {
            "get_loopback_device_info_generator": lambda self: [],
            "terminate": lambda self: None,
        })()
        with patch("app.audio_loopback._load_pyaudio", return_value=fake):
            with self.assertRaises(LoopbackUnavailableError):
                list_wasapi_loopback_devices()

    def test_saved_device_missing_falls_back_to_default(self):
        module = type("Module", (), {})
        pa = type("PA", (), {})()
        pa.get_loopback_device_info_generator = lambda: [
            {"index": 3, "name": "Speakers [Loopback]", "maxInputChannels": 2, "defaultSampleRate": 48000},
            {"index": 7, "name": "SPDIF [Loopback]", "maxInputChannels": 2, "defaultSampleRate": 48000},
        ]
        pa.get_default_wasapi_loopback = lambda: {"index": 7, "name": "SPDIF [Loopback]", "maxInputChannels": 2, "defaultSampleRate": 48000}

        with patch("app.audio_loopback.pyaudio", module), patch("app.audio_loopback._load_pyaudio", return_value=module):
            engine = __import__("app.audio_loopback", fromlist=["LoopbackEngine"]).LoopbackEngine
            loopback = engine(None)
            loopback._pa = pa
            resolved = loopback._resolve_device_locked("pinned_loopback", "CABLE Output")
            self.assertEqual(resolved["name"], "SPDIF [Loopback]")

    def test_float_open_error_falls_back_to_int16(self):
        calls = []
        class Stream:
            def start_stream(self): pass
            def stop_stream(self): pass
            def close(self): pass
            def is_active(self): return True
        class PA:
            def get_loopback_device_info_generator(self):
                return [{"index": 4, "name": "Speakers [Loopback]", "maxInputChannels": 2, "defaultSampleRate": 48000}]
            def get_default_wasapi_loopback(self):
                return {"index": 4, "name": "Speakers [Loopback]", "maxInputChannels": 2, "defaultSampleRate": 48000}
            def open(self, **kwargs):
                calls.append(kwargs["format"])
                if len(calls) == 1:
                    raise OSError("Exclusive Mode")
                return Stream()
            def terminate(self): pass
        module = type("Module", (), {"PyAudio": PA, "paFloat32": 1, "paInt16": 8, "paContinue": 0})
        capture = WasapiLoopbackCapture(lambda pcm, rate: None)
        with patch("app.audio_loopback._load_pyaudio", return_value=module):
            capture.start()
        capture.stop()
        self.assertEqual(calls, [1, 8])

    def test_int16_callback_scales_to_float_range(self):
        module = type("Module", (), {"paContinue": 0})
        capture = WasapiLoopbackCapture(lambda pcm, rate: setattr(capture, "last_pcm", pcm), "", 1024)
        capture.channels = 2
        capture.sample_rate = 48000
        capture._stop.clear()
        with patch("app.audio_loopback._load_pyaudio", return_value=module):
            cb = capture._callback(False)
            raw = (np.array([-32768, 32767, 16384, -16384], dtype=np.int16)).tobytes()
            cb(raw, 2, {}, 0)
        pcm = capture.last_pcm
        self.assertEqual(pcm.dtype, np.float32)
        self.assertLessEqual(float(np.max(pcm)), 1.001)
        self.assertGreaterEqual(float(np.min(pcm)), -1.001)


if __name__ == "__main__":
    unittest.main()
