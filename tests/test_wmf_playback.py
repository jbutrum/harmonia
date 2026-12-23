"""Windows Media Foundation decoding and nonblocking player integration."""

import os
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from app.audio_player import LocalAudioPlayer, is_extension_playable
from app.dsp import AudioRingBuffer
from app.library import MusicLibrary, _ext_is_supported
from app.state import WMF_AUDIO_EXTS
from app.wmf_prototype import WMFReader, WMFWorker


FIXTURES = Path(__file__).parent / "fixtures" / "wmf"


def wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.005)
    raise AssertionError("Timed out waiting for decoder")


class CapabilityTests(unittest.TestCase):
    def test_scanner_matches_player_and_never_advertises_pyav(self):
        for ext in WMF_AUDIO_EXTS | {".opus", ".aiff", ".aif", ".mp3"}:
            with self.subTest(ext=ext):
                self.assertEqual(_ext_is_supported(ext, True), is_extension_playable(ext))
                self.assertEqual(_ext_is_supported(ext, False), is_extension_playable(ext))
        self.assertFalse(is_extension_playable(".opus"))

    def test_existing_index_refreshes_codec_support_without_rescan(self):
        with tempfile.TemporaryDirectory() as root:
            library = MusicLibrary(Path(root))
            with closing(sqlite3.connect(library.db_path)) as conn:
                for name in ("song.m4a", "song.opus"):
                    conn.execute(
                        "INSERT INTO tracks (path, root_path, title, artist, album, supported) "
                        "VALUES (?, 'media', ?, '', '', ?)",
                        (name, name, int(not is_extension_playable(Path(name).suffix))),
                    )
                conn.commit()
            library = MusicLibrary(Path(root))
            records = {record.path: record.supported for record in library.query_tracks()}
            for name in ("song.m4a", "song.opus"):
                self.assertEqual(records[name], is_extension_playable(Path(name).suffix))


@unittest.skipUnless(os.name == "nt", "Windows Media Foundation is Windows-only")
class WMFReaderTests(unittest.TestCase):
    def test_formats_memory_and_sample_exact_seek(self):
        for ext in sorted(WMF_AUDIO_EXTS):
            path = FIXTURES / ("sample" + ext)
            for memory in (False, True):
                with self.subTest(ext=ext, memory=memory):
                    with WMFReader(path, path.read_bytes() if memory else None,
                                   sample_rate=48000, channels=2) as reader:
                        self.assertEqual((reader.sample_rate, reader.channels), (48000, 2))
                        self.assertGreater(reader.duration(), 2.0)
                        chunks = []
                        while chunk := reader.read():
                            chunks.append(chunk)
                        pcm = b"".join(chunks)
                        self.assertGreater(len(pcm), 48000 * 2 * 4 * 2)
                        reader.seek(1.0)
                        after = reader.read()
                        self.assertTrue(after)
                        self.assertLess(abs(reader.position_sec() - 1.0), 0.15)

    def test_bad_file_reports_error_once_without_track_end(self):
        player = LocalAudioPlayer(AudioRingBuffer())
        try:
            player.load(FIXTURES / "missing.m4a", preloaded_bytes=b"not audio")
            error = wait_for(player.consume_playback_error)
            self.assertIn("Media Foundation", error)
            self.assertIn("Media Feature Pack", error)
            player.get_duration_sec()
            self.assertEqual(player.consume_playback_error(), "")
            player.pull_frames_for_test(128)
            self.assertFalse(player.consume_track_ended())
        finally:
            player.close()

    def test_player_preloaded_pcm_seek_and_duration(self):
        path = FIXTURES / "sample.m4a"
        player = LocalAudioPlayer(AudioRingBuffer())
        try:
            player.load(path, preloaded_bytes=path.read_bytes())
            wait_for(lambda: player.get_duration_sec() > 2)
            block, = wait_for(lambda: ((x,) if np.any(x := player.pull_frames_for_test(1024)) else None))
            self.assertEqual(block.shape, (1024, 2))
            player.seek(1.0)
            wait_for(lambda: np.any(player.pull_frames_for_test(1024)))
            self.assertGreaterEqual(player.get_position_sec(), 1.0)
            self.assertEqual(player.consume_playback_error(), "")
        finally:
            player.close()


class WorkerTests(unittest.TestCase):
    def test_seek_and_close_interrupt_discard_work(self):
        started = threading.Event()
        closed = threading.Event()

        class SlowReader:
            def __init__(self, path, data, sample_rate, channels):
                self.position = 0

            def __enter__(self):
                return self

            def __exit__(self, *args):
                closed.set()

            def duration(self):
                return 100.0

            def seek(self, seconds):
                self.position = seconds

            def read(self, interrupted=None):
                if self.position == 30:
                    started.set()
                    while not interrupted():
                        time.sleep(0.001)
                    return b""
                return np.full((1, 2), self.position, np.float32).tobytes()

        with patch("app.wmf_prototype.WMFReader", SlowReader):
            worker = WMFWorker("example.m4a", None, 48000, 2, 30)
            try:
                self.assertTrue(started.wait(2))
                worker.seek(7)
                data = wait_for(lambda: worker.read_nowait()[0])
                self.assertEqual(np.frombuffer(data, np.float32)[0], 7)
                started.clear()
                worker.seek(30)
                self.assertTrue(started.wait(2))
            finally:
                worker.close()
            self.assertTrue(closed.wait(2))

    def test_thread_affinity_bounded_queue_and_seek(self):
        calls = []

        class FakeReader:
            def __init__(self, path, data, sample_rate, channels):
                self.thread = threading.get_ident()
                calls.append(("open", self.thread))
                self.index = 0

            def __enter__(self):
                return self

            def __exit__(self, *args):
                calls.append(("close", threading.get_ident()))

            def duration(self):
                return 100.0

            def seek(self, seconds):
                calls.append(("seek", threading.get_ident()))
                self.index = int(seconds)

            def read(self, interrupted=None):
                self.index += 1
                return np.full((4096, 2), self.index, np.float32).tobytes()

        with patch("app.wmf_prototype.WMFReader", FakeReader):
            worker = WMFWorker("example.m4a", None, 48000, 2)
            try:
                wait_for(lambda: worker._chunks.full())
                self.assertLessEqual(worker._chunks.qsize(), 8)
                worker.seek(7)
                def next_chunk():
                    data, _, error, _ = worker.read_nowait()
                    self.assertFalse(error)
                    return data
                data = wait_for(next_chunk)
                self.assertEqual(np.frombuffer(data, np.float32)[0], 8)
            finally:
                worker.close()
            wait_for(lambda: any(call[0] == "close" for call in calls))
        threads = {thread for _, thread in calls}
        self.assertEqual(len(threads), 1)
        self.assertNotEqual(next(iter(threads)), threading.get_ident())


if __name__ == "__main__":
    unittest.main()
