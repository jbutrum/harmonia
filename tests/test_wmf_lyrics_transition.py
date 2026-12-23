"""Verify Studio's lyric selection across local tracks and live input."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from app.lyrics import load_lyrics_for_track
from app.ui.studio_panel import StudioPanelMixin


class WMFLyricsTransitionTests(unittest.TestCase):
    def test_track_changes_and_line_in_hide_previous_lyrics(self):
        studio = StudioPanelMixin()
        studio._lyric_load_gen = 0
        studio._lyric_manual_override = False
        studio._preview_sample_lyrics = False
        studio._lyric_doc = None
        studio._refresh_lyric_status_ui = MagicMock()
        studio.player = MagicMock()
        studio.player.get_position_sec.return_value = 1.5
        studio.state = SimpleNamespace(
            input_mode="local_player",
            nas_probe_timeout_sec=1.0,
            lyrics=SimpleNamespace(enabled=True, sync_offset_ms=0, allow_plain_txt=False),
        )
        with TemporaryDirectory() as temp:
            track = Path(temp) / "tones.m4a"
            track.touch()
            track.with_suffix(".lrc").write_text(
                "[00:00.00]First\n[00:01.00]Second\n[00:02.00]Third\n",
                encoding="utf-8",
            )
            document = load_lyrics_for_track(str(track))
            self.assertIsNotNone(document)
            with patch("app.ui.studio_panel.LyricLoadWorker"):
                studio._start_lyric_load(str(track))
                studio._on_lyric_loaded(1, str(track), document)
                snapshot, visible = studio.get_lyric_frame(0.0)
                self.assertTrue(visible)
                self.assertEqual(snapshot.active_text, "Second")
                studio.state.input_mode = "line_in"
                self.assertEqual(studio.get_lyric_frame(0.0), (None, False))
                studio.state.input_mode = "local_player"
                other = str(Path(temp) / "other.wma")
                studio._start_lyric_load(other)
                self.assertEqual(studio.get_lyric_frame(0.0), (None, False))
                studio._on_lyric_loaded(1, str(track), document)
                self.assertEqual(studio.get_lyric_frame(0.0), (None, False))
                studio._on_lyric_loaded(2, other, None)
                self.assertEqual(studio.get_lyric_frame(0.0), (None, False))


if __name__ == "__main__":
    unittest.main()
