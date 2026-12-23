"""Playback history is recorded only after the audio device starts."""

import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.ui.library_panel import LibraryPanelMixin


class LibraryPlayHistoryTests(unittest.TestCase):
    def setUp(self):
        self.panel = LibraryPanelMixin()
        self.panel.player = MagicMock()
        self.panel.player.load.return_value = {"format": "MP3"}
        self.panel.library = MagicMock()
        self.panel.lbl_now_playing = MagicMock()
        self.panel.btn_play = MagicMock()
        self.panel.state = SimpleNamespace(volume=0.5, pre_fader=False)
        self.panel._start_lyric_load = MagicMock()
        self.panel._update_audio_source_ui = MagicMock()
        self.track = MagicMock(duration_sec=30, title="Example", format="MP3")

    def test_records_successful_playback(self):
        self.panel.player.play.return_value = (True, "")
        self.panel._finish_load_and_play(self.track, "example.mp3", None)
        self.panel.library.record_play.assert_called_once_with(self.track)

    def test_does_not_record_failed_playback(self):
        self.panel.player.play.return_value = (False, "device unavailable")
        self.panel._finish_load_and_play(self.track, "example.mp3", None)
        self.panel.library.record_play.assert_not_called()

    def test_history_failure_is_reported_without_stopping_playback(self):
        self.panel.player.play.return_value = (True, "")
        self.panel.library.record_play.side_effect = sqlite3.OperationalError("locked")
        self.panel._finish_load_and_play(self.track, "example.mp3", None)
        self.assertIn("locked", self.panel._last_playback_notice)
        self.panel.btn_play.setText.assert_called_with("Pause")
