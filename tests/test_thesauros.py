"""Default background art from a drive's Thesauros (made-up rows only)."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from app.thesauros import extract_art


class ThesaurosArtTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "Data"
        self.data.mkdir()
        self.out = Path(tmp.name) / "cache"
        files = sqlite3.connect(self.data / "local-files.sqlite")
        files.execute("CREATE TABLE files(bucket TEXT, key TEXT, value BLOB, type TEXT)")
        for name in ("kept", "redacted", "archived"):
            files.execute(
                "INSERT INTO files VALUES ('thesauros-library', ?, ?, 'image/png')", (f"tsa/muse/{name}.png", b"x")
            )
        files.execute("INSERT INTO files VALUES ('other-bucket', 'private.png', ?, 'image/png')", (b"x",))
        files.commit()
        files.close()
        records = sqlite3.connect(self.data / "thesauros-records.sqlite")
        records.executescript(
            """
            CREATE TABLE art_versions(tsa_number TEXT, version_n INTEGER, storage_key TEXT);
            CREATE TABLE art_redactions(tsa_number TEXT, version_n INTEGER);
            CREATE TABLE art_archive(seq INTEGER, tsa_number TEXT, archived INTEGER);
            INSERT INTO art_versions VALUES ('R', 1, 'tsa/muse/redacted.png'), ('A', 1, 'tsa/muse/archived.png');
            INSERT INTO art_redactions VALUES ('R', 1);
            INSERT INTO art_archive VALUES (1, 'A', 1);
            """
        )
        records.commit()
        records.close()

    def test_only_usable_thesauros_art_is_copied(self) -> None:
        self.out.mkdir()
        (self.out / "stale.png").write_bytes(b"old")
        self.assertEqual([p.name for p in extract_art(self.data, self.out)], ["kept.png"])
        self.assertEqual([p.name for p in self.out.iterdir()], ["kept.png"])


if __name__ == "__main__":
    unittest.main()
