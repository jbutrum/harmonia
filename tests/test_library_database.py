"""Focused migration, metadata-scanning, and playback-history tests."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app.library as library_module
from app.library import METADATA_VERSION, MusicLibrary


class MusicLibraryDatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app_root = Path(self.temp_dir.name)
        (self.app_root / "media").mkdir()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_existing_database_migrates_in_place_and_preserves_rows(self) -> None:
        config_dir = self.app_root / "config"
        config_dir.mkdir()
        db_path = config_dir / "library.db"
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                """
                CREATE TABLE tracks (
                    id INTEGER PRIMARY KEY,
                    path TEXT UNIQUE NOT NULL,
                    root_path TEXT NOT NULL,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    album TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO tracks (id, path, root_path, title, artist, album) "
                "VALUES (41, 'Artist/Album/song.mp3', 'media', 'Song', 'Artist', 'Album')"
            )
            conn.execute("CREATE INDEX idx_tracks_custom ON tracks(path)")
            conn.commit()
        finally:
            conn.close()

        library = MusicLibrary(self.app_root)
        record = library.query_tracks()[0]
        self.assertEqual(
            (record.id, record.path, record.title, record.artist, record.album),
            (41, "Artist/Album/song.mp3", "Song", "Artist", "Album"),
        )
        self.assertEqual(record.track_no, 0)
        self.assertEqual(record.album_artist, "")
        self.assertEqual(record.play_count, 0)
        self.assertIsNone(record.last_played)

        conn = sqlite3.connect(db_path)
        try:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(tracks)")}
            indexes = {row[1] for row in conn.execute("PRAGMA index_list(tracks)")}
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            self.assertTrue(
                {
                    "album_artist",
                    "disc_no",
                    "year",
                    "composer",
                    "has_lyrics",
                    "play_count",
                    "last_played",
                    "metadata_version",
                }.issubset(columns)
            )
            self.assertTrue(
                {
                    "idx_tracks_root",
                    "idx_tracks_artist_album",
                    "idx_tracks_album_artist",
                    "idx_tracks_title",
                    "idx_tracks_genre",
                    "idx_tracks_year",
                    "idx_tracks_availability",
                    "idx_tracks_play_count",
                    "idx_tracks_custom",
                }.issubset(indexes)
            )
            self.assertIn("play_history", tables)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        finally:
            conn.close()

        MusicLibrary(self.app_root)
        self.assertEqual(len(library.query_tracks()), 1)

    def test_metadata_parsing_and_scan_refresh_legacy_metadata(self) -> None:
        album_dir = self.app_root / "media" / "Fallback Artist" / "Fallback Album"
        album_dir.mkdir(parents=True)
        audio_path = album_dir / "09 - Filename Title.mp3"
        audio_path.write_bytes(b"audio")
        fake_tags = SimpleNamespace(
            title="Tagged Title",
            artist="Performer",
            albumartist="Album Performer",
            album="Tagged Album",
            track="03/12",
            disc="2/2",
            year="1998-06-10",
            composer="Composer",
            genre="Jazz",
            duration=123.5,
            samplerate=44100,
            bitrate=320.4,
        )
        library = MusicLibrary(self.app_root)
        with (
            patch.object(library_module, "HAS_TINYTAG", True),
            patch.object(library_module, "TinyTag") as tiny_tag,
            patch.object(library_module, "is_root_reachable", return_value=True),
        ):
            tiny_tag.get.return_value = fake_tags
            summary = library.scan_roots(["media"])

        self.assertEqual(summary["updated"], 1)
        record = library.query_tracks()[0]
        self.assertEqual(
            (
                record.title,
                record.artist,
                record.album_artist,
                record.album,
                record.track_no,
                record.disc_no,
                record.year,
                record.composer,
                record.genre,
            ),
            (
                "Tagged Title",
                "Performer",
                "Album Performer",
                "Tagged Album",
                3,
                2,
                1998,
                "Composer",
                "Jazz",
            ),
        )
        self.assertEqual(record.duration_sec, 123.5)
        self.assertEqual(record.sample_rate, 44100)
        self.assertEqual(record.bitrate, 320)
        self.assertEqual(record.path, "Fallback Artist/Fallback Album/09 - Filename Title.mp3")

        conn = sqlite3.connect(library.db_path)
        try:
            conn.execute(
                """
                UPDATE tracks
                SET metadata_version = 0, album_artist = '', year = 0, composer = ''
                """
            )
            conn.commit()
        finally:
            conn.close()

        with (
            patch.object(library_module, "HAS_TINYTAG", True),
            patch.object(library_module, "TinyTag") as tiny_tag,
            patch.object(library_module, "is_root_reachable", return_value=True),
        ):
            tiny_tag.get.return_value = fake_tags
            migrated_scan = library.scan_roots(["media"])
        self.assertEqual(migrated_scan["updated"], 1)
        refreshed = library.query_tracks()[0]
        self.assertEqual(refreshed.album_artist, "Album Performer")
        self.assertEqual(refreshed.year, 1998)
        self.assertEqual(refreshed.composer, "Composer")
        self.assertEqual(METADATA_VERSION, 1)

    def test_filename_and_folder_metadata_fallback_survives_tag_read_failure(self) -> None:
        album_dir = self.app_root / "media" / "Fallback Artist" / "Fallback Album"
        album_dir.mkdir(parents=True)
        audio_path = album_dir / "12 - Filename Title.flac"
        audio_path.write_bytes(b"audio")
        with (
            patch.object(library_module, "HAS_TINYTAG", True),
            patch.object(library_module, "TinyTag") as tiny_tag,
        ):
            tiny_tag.get.side_effect = OSError("file is still being copied")
            metadata = MusicLibrary.read_tags(
                str(audio_path),
                str(self.app_root / "media"),
            )

        self.assertEqual(metadata["title"], "Filename Title")
        self.assertEqual(metadata["track_no"], 12)
        self.assertEqual(metadata["artist"], "Fallback Artist")
        self.assertEqual(metadata["album_artist"], "Fallback Artist")
        self.assertEqual(metadata["album"], "Fallback Album")
        self.assertEqual(metadata["format"], "FLAC")

    def test_lrc_sidecar_changes_are_scanned_without_audio_mtime_change(self) -> None:
        folder = self.app_root / "media"
        audio_path = folder / "Song.mp3"
        audio_path.write_bytes(b"audio")
        library = MusicLibrary(self.app_root)
        with patch.object(library_module, "is_root_reachable", return_value=True):
            library.scan_roots(["media"])
            self.assertFalse(library.query_tracks()[0].has_lyrics)

            (folder / "song.LRC").write_text("[00:00.00]Lyrics\n", encoding="utf-8")
            refreshed = library.scan_roots(["media"])
            self.assertEqual(refreshed["updated"], 1)
            self.assertTrue(library.query_tracks()[0].has_lyrics)

            unchanged = library.scan_roots(["media"])
        self.assertEqual(unchanged["skipped"], 1)

    def test_play_history_updates_aggregates_and_keeps_repeated_plays(self) -> None:
        folder = self.app_root / "media"
        audio_path = folder / "Song.mp3"
        audio_path.write_bytes(b"audio")
        library = MusicLibrary(self.app_root)
        record = library.upsert_single_file(audio_path, "media")
        self.assertIsNotNone(record)
        assert record is not None

        first = library.record_play(record, played_at=100.0)
        second = library.record_play(record.id, played_at=200.0)
        self.assertEqual(first.track_id, record.id)
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(
            [(item.played_at, item.track.title) for item in library.get_play_history()],
            [(200.0, "Song"), (100.0, "Song")],
        )
        updated = library.query_tracks()[0]
        self.assertEqual(updated.play_count, 2)
        self.assertEqual(updated.last_played, 200.0)
        self.assertEqual(library.get_recently_played()[0].id, record.id)
        self.assertEqual(library.get_most_played()[0].play_count, 2)
        self.assertEqual(len(library.get_play_history(limit=1, offset=1)), 1)

        with self.assertRaises(sqlite3.IntegrityError):
            library.record_play(999_999, played_at=300.0)
        with self.assertRaises(ValueError):
            library.record_play(record.id, played_at=float("nan"))
        with self.assertRaises(ValueError):
            library.get_play_history(limit=0)


if __name__ == "__main__":
    unittest.main()
