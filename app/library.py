"""Portable SQLite music library indexer with non-blocking SMB/UNC probing."""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
import socket
import sqlite3
import threading
import time
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from app.state import (
    LIBRARY_AUDIO_EXTS,
    is_unc_path,
    is_extension_playable,
    normalize_track_path,
    to_portable_track_path,
)

try:
    from tinytag import TinyTag  # type: ignore

    HAS_TINYTAG = True
except Exception:
    TinyTag = None  # type: ignore
    HAS_TINYTAG = False


METADATA_VERSION = 1


def _tag_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _tag_number(value: Any) -> int:
    match = re.match(r"\s*(\d+)", str(value or ""))
    return int(match.group(1)) if match else 0


def _tag_year(value: Any) -> int:
    match = re.search(r"\b(?:19|20)\d{2}\b", str(value or ""))
    return int(match.group(0)) if match else 0


def _has_sidecar_lyrics(path: str) -> bool:
    lyrics_path = Path(path).with_suffix(".lrc")
    if lyrics_path.is_file():
        return True
    parent = lyrics_path.parent
    stem = lyrics_path.stem.casefold()
    try:
        with os.scandir(parent) as entries:
            return any(
                entry.is_file()
                and Path(entry.name).suffix.casefold() == ".lrc"
                and Path(entry.name).stem.casefold() == stem
                for entry in entries
            )
    except OSError:
        return False


def extract_unc_host(path: str) -> str:
    """Extract the server hostname from a Windows UNC path (\\\\HOST\\share\\...)."""
    s = str(path).strip().replace("/", "\\")
    if not s.startswith("\\\\"):
        return ""
    parts = [p for p in s.lstrip("\\").split("\\") if p]
    return parts[0] if parts else ""


def probe_tcp_445(host: str, timeout: float = 1.0) -> bool:
    """Non-blocking TCP port 445 probe capped strictly at `timeout` seconds.

    Runs DNS/connect inside a short-lived daemon thread so Windows NetBIOS/LLMNR
    timeouts on unreachable hosts cannot stall the caller for 20-30 seconds.
    """
    host = str(host or "").strip()
    if not host:
        return False
    safe_timeout = max(0.15, min(5.0, float(timeout)))
    result = {"ok": False}

    def _connect() -> None:
        sock = None
        try:
            sock = socket.create_connection((host, 445), timeout=safe_timeout)
            result["ok"] = True
        except OSError:
            result["ok"] = False
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    t = threading.Thread(target=_connect, daemon=True)
    t.start()
    t.join(timeout=safe_timeout)
    return bool(result["ok"])


def resolve_root_path(root: str, app_root: Path) -> str:
    """Resolve a configured library root to a local or normalized UNC path string."""
    rs = str(root).strip()
    if is_unc_path(rs):
        return normalize_track_path(rs).rstrip("\\")
    if os.path.isabs(rs):
        return os.path.normpath(rs)
    return os.path.normpath(str(app_root / rs))


def is_root_reachable(root: str, app_root: Path, timeout: float = 1.0) -> bool:
    """Return True if a local or UNC library root is currently accessible."""
    rs = str(root).strip()
    if not rs:
        return False
    if is_unc_path(rs):
        host = extract_unc_host(rs)
        if not host or not probe_tcp_445(host, timeout=timeout):
            return False
        unc = normalize_track_path(rs)
        try:
            return os.path.isdir(unc)
        except OSError:
            return False
    try:
        return os.path.isdir(resolve_root_path(rs, app_root))
    except OSError:
        return False


def _ext_is_supported(ext: str, has_pyav: bool) -> bool:
    return is_extension_playable(ext)


@dataclass
class TrackRecord:
    """Indexed audio track row stored in config/library.db."""

    id: int
    path: str
    root_path: str
    title: str
    artist: str
    album: str
    track_no: int
    genre: str
    duration_sec: float
    format: str
    sample_rate: int
    bitrate: int
    size_bytes: int
    mtime: float
    available: bool
    supported: bool
    album_artist: str = ""
    disc_no: int = 0
    year: int = 0
    composer: str = ""
    has_lyrics: bool = False
    play_count: int = 0
    last_played: float | None = None

    def full_path(self, media_dir: Path) -> str:
        """Resolve stored path back to a playable filesystem/UNC path string."""
        if is_unc_path(self.path):
            return normalize_track_path(self.path)
        if os.path.isabs(self.path):
            return os.path.normpath(self.path)
        return os.path.normpath(str(media_dir / self.path))

    def display_label(self) -> str:
        """Compact 'Artist — Title' label for Now Playing and Up Next queue."""
        artist = self.artist.strip()
        title = self.title.strip() or Path(self.path).stem
        if artist and artist.lower() != "unknown artist":
            return f"{artist} — {title}"
        return title

    def folder_label(self) -> str:
        """Display name of the immediate parent folder for Folder filtering."""
        if is_unc_path(self.path):
            parts = self.path.replace("/", "\\").split("\\")
            return parts[-2] if len(parts) >= 2 else self.root_path
        parent = Path(self.path).parent.name
        return parent if parent else self.root_path


@dataclass(frozen=True)
class PlayHistoryRecord:
    """A successfully-started track play and its current track metadata."""

    id: int
    track_id: int
    played_at: float
    track: TrackRecord


class MusicLibrary:
    """Thread-safe SQLite music library index stored at <app_root>/config/library.db."""

    def __init__(self, app_root: Path) -> None:
        self.app_root = Path(app_root)
        self.media_dir = self.app_root / "media"
        self.config_dir = self.app_root / "config"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.config_dir / "library.db"
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tracks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        path TEXT UNIQUE NOT NULL,
                        root_path TEXT NOT NULL,
                        title TEXT NOT NULL,
                        artist TEXT NOT NULL,
                        album TEXT NOT NULL,
                        track_no INTEGER NOT NULL DEFAULT 0,
                        genre TEXT NOT NULL DEFAULT '',
                        duration_sec REAL NOT NULL DEFAULT 0.0,
                        format TEXT NOT NULL DEFAULT '',
                        sample_rate INTEGER NOT NULL DEFAULT 0,
                        bitrate INTEGER NOT NULL DEFAULT 0,
                        size_bytes INTEGER NOT NULL DEFAULT 0,
                        mtime REAL NOT NULL DEFAULT 0.0,
                        available INTEGER NOT NULL DEFAULT 1,
                        supported INTEGER NOT NULL DEFAULT 1,
                        album_artist TEXT NOT NULL DEFAULT '',
                        disc_no INTEGER NOT NULL DEFAULT 0,
                        year INTEGER NOT NULL DEFAULT 0,
                        composer TEXT NOT NULL DEFAULT '',
                        has_lyrics INTEGER NOT NULL DEFAULT 0,
                        play_count INTEGER NOT NULL DEFAULT 0,
                        last_played REAL,
                        metadata_version INTEGER NOT NULL DEFAULT 0
                    )
                    """
                )
                cols = {
                    str(r["name"])
                    for r in conn.execute("PRAGMA table_info(tracks)").fetchall()
                }
                migrations = {
                    "track_no": "INTEGER NOT NULL DEFAULT 0",
                    "genre": "TEXT NOT NULL DEFAULT ''",
                    "duration_sec": "REAL NOT NULL DEFAULT 0.0",
                    "format": "TEXT NOT NULL DEFAULT ''",
                    "sample_rate": "INTEGER NOT NULL DEFAULT 0",
                    "bitrate": "INTEGER NOT NULL DEFAULT 0",
                    "size_bytes": "INTEGER NOT NULL DEFAULT 0",
                    "mtime": "REAL NOT NULL DEFAULT 0.0",
                    "available": "INTEGER NOT NULL DEFAULT 1",
                    "supported": "INTEGER NOT NULL DEFAULT 1",
                    "album_artist": "TEXT NOT NULL DEFAULT ''",
                    "disc_no": "INTEGER NOT NULL DEFAULT 0",
                    "year": "INTEGER NOT NULL DEFAULT 0",
                    "composer": "TEXT NOT NULL DEFAULT ''",
                    "has_lyrics": "INTEGER NOT NULL DEFAULT 0",
                    "play_count": "INTEGER NOT NULL DEFAULT 0",
                    "last_played": "REAL",
                    "metadata_version": "INTEGER NOT NULL DEFAULT 0",
                }
                for col_name, col_def in migrations.items():
                    if col_name not in cols:
                        conn.execute(f"ALTER TABLE tracks ADD COLUMN {col_name} {col_def}")
                # Codec availability can change between application versions or platforms.
                updates = []
                for row in conn.execute("SELECT id, path, supported FROM tracks"):
                    supported = int(is_extension_playable(Path(row["path"]).suffix))
                    if supported != int(row["supported"]):
                        updates.append((supported, row["id"]))
                conn.executemany("UPDATE tracks SET supported = ? WHERE id = ?", updates)
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS play_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        track_id INTEGER NOT NULL
                            REFERENCES tracks(id) ON DELETE CASCADE,
                        played_at REAL NOT NULL
                    )
                    """
                )
                indexes = (
                    "CREATE INDEX IF NOT EXISTS idx_tracks_root ON tracks(root_path)",
                    (
                        "CREATE INDEX IF NOT EXISTS idx_tracks_artist_album "
                        "ON tracks(artist, album, disc_no, track_no)"
                    ),
                    (
                        "CREATE INDEX IF NOT EXISTS idx_tracks_album_artist "
                        "ON tracks(album_artist, album, disc_no, track_no)"
                    ),
                    "CREATE INDEX IF NOT EXISTS idx_tracks_title ON tracks(title)",
                    "CREATE INDEX IF NOT EXISTS idx_tracks_genre ON tracks(genre)",
                    "CREATE INDEX IF NOT EXISTS idx_tracks_year ON tracks(year)",
                    (
                        "CREATE INDEX IF NOT EXISTS idx_tracks_availability "
                        "ON tracks(available, supported)"
                    ),
                    (
                        "CREATE INDEX IF NOT EXISTS idx_tracks_play_count "
                        "ON tracks(play_count DESC, last_played DESC)"
                    ),
                    (
                        "CREATE INDEX IF NOT EXISTS idx_play_history_played_at "
                        "ON play_history(played_at DESC)"
                    ),
                    (
                        "CREATE INDEX IF NOT EXISTS idx_play_history_track "
                        "ON play_history(track_id, played_at DESC)"
                    ),
                )
                for statement in indexes:
                    conn.execute(statement)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> TrackRecord:
        return TrackRecord(
            id=int(row["id"]),
            path=str(row["path"]),
            root_path=str(row["root_path"]),
            title=str(row["title"]),
            artist=str(row["artist"]),
            album=str(row["album"]),
            track_no=int(row["track_no"] or 0),
            genre=str(row["genre"] or ""),
            duration_sec=float(row["duration_sec"] or 0.0),
            format=str(row["format"] or ""),
            sample_rate=int(row["sample_rate"] or 0),
            bitrate=int(row["bitrate"] or 0),
            size_bytes=int(row["size_bytes"] or 0),
            mtime=float(row["mtime"] or 0.0),
            available=bool(row["available"]),
            supported=bool(row["supported"]),
            album_artist=str(row["album_artist"] or ""),
            disc_no=int(row["disc_no"] or 0),
            year=int(row["year"] or 0),
            composer=str(row["composer"] or ""),
            has_lyrics=bool(row["has_lyrics"]),
            play_count=int(row["play_count"] or 0),
            last_played=(
                float(row["last_played"]) if row["last_played"] is not None else None
            ),
        )

    @staticmethod
    def read_tags(full_path: str, root_full: str) -> dict[str, Any]:
        """Read metadata via tinytag with graceful fallback to filename/folder parsing."""
        p = Path(full_path)
        root_norm = os.path.normpath(root_full).rstrip("\\/").lower()
        parent = p.parent
        parent_norm = os.path.normpath(str(parent)).rstrip("\\/").lower()
        grand = parent.parent
        grand_norm = os.path.normpath(str(grand)).rstrip("\\/").lower()

        fb_title = p.stem or p.name
        fb_album = parent.name if parent_norm != root_norm and parent.name else ""
        fb_artist = (
            grand.name
            if (fb_album and grand_norm != root_norm and grand.name and len(grand.name) > 1)
            else "Unknown Artist"
        )
        fmt = p.suffix.lstrip(".").upper() or "AUDIO"

        title = fb_title
        artist = fb_artist
        album = fb_album
        filename_track = re.match(r"^\s*(\d{1,3})(?:\s*[-_.]\s*|\s+)", fb_title)
        track_no = int(filename_track.group(1)) if filename_track else 0
        if filename_track:
            title = fb_title[filename_track.end() :].strip() or fb_title
        album_artist = fb_artist
        disc_no = 0
        year = 0
        composer = ""
        genre = ""
        duration_sec = 0.0
        sample_rate = 0
        bitrate = 0

        if HAS_TINYTAG and TinyTag is not None:
            try:
                tag = TinyTag.get(full_path, image=False)
                if tag is not None:
                    title = _tag_text(getattr(tag, "title", None)) or title
                    tagged_artist = _tag_text(getattr(tag, "artist", None))
                    tagged_album_artist = _tag_text(
                        getattr(tag, "albumartist", None)
                    )
                    artist = tagged_artist or tagged_album_artist or artist
                    album_artist = tagged_album_artist or tagged_artist or album_artist
                    album = _tag_text(getattr(tag, "album", None)) or album
                    genre = _tag_text(getattr(tag, "genre", None))
                    composer = _tag_text(getattr(tag, "composer", None))
                    track_no = _tag_number(getattr(tag, "track", None)) or track_no
                    disc_no = _tag_number(
                        getattr(tag, "disc", None)
                        or getattr(tag, "discnumber", None)
                    )
                    year = _tag_year(getattr(tag, "year", None))
                    raw_duration = getattr(tag, "duration", None)
                    if raw_duration is not None:
                        duration = float(raw_duration)
                        duration_sec = max(0.0, duration) if math.isfinite(duration) else 0.0
                    raw_sample_rate = getattr(tag, "samplerate", None)
                    if raw_sample_rate is not None:
                        sample_rate = max(0, _tag_number(raw_sample_rate))
                    raw_bitrate = getattr(tag, "bitrate", None)
                    if raw_bitrate is not None:
                        parsed_bitrate = float(raw_bitrate)
                        bitrate = (
                            max(0, int(round(parsed_bitrate)))
                            if math.isfinite(parsed_bitrate)
                            else 0
                        )
            except Exception:
                # Corrupt, mid-copy, or locked file: fall back to filename/folder
                pass

        return {
            "title": title,
            "artist": artist,
            "album": album,
            "album_artist": album_artist,
            "disc_no": disc_no,
            "track_no": track_no,
            "year": year,
            "composer": composer,
            "genre": genre,
            "duration_sec": duration_sec,
            "format": fmt,
            "sample_rate": sample_rate,
            "bitrate": bitrate,
            "has_lyrics": _has_sidecar_lyrics(full_path),
        }

    def query_tracks(
        self,
        search: str = "",
        filter_mode: str = "all",
        filter_value: str = "",
        sort_by: str = "artist_album",
    ) -> list[TrackRecord]:
        clauses: list[str] = []
        params: list[Any] = []

        q = str(search or "").strip()
        if q:
            like = f"%{q}%"
            clauses.append(
                "(title LIKE ? OR artist LIKE ? OR album_artist LIKE ? "
                "OR album LIKE ? OR genre LIKE ? OR composer LIKE ? OR path LIKE ?)"
            )
            params.extend([like] * 7)

        fv = str(filter_value or "").strip()
        fm = str(filter_mode or "all").lower()
        if fv and fv != "(All)":
            if fm == "artist":
                clauses.append("artist = ?")
                params.append(fv)
            elif fm == "album_artist":
                clauses.append("album_artist = ?")
                params.append(fv)
            elif fm == "album":
                clauses.append("album = ?")
                params.append(fv)
            elif fm == "genre":
                clauses.append("genre = ?")
                params.append(fv)
            elif fm == "folder":
                # Match stored root_path or subfolder prefix cleanly
                clauses.append("(root_path = ? OR path LIKE ?)")
                params.extend([fv, f"%{fv}%"])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        if sort_by == "title":
            order_sql = (
                "ORDER BY CASE "
                "WHEN title COLLATE NOCASE LIKE 'the %' THEN substr(title, 5) "
                "WHEN title COLLATE NOCASE LIKE 'an %' THEN substr(title, 4) "
                "WHEN title COLLATE NOCASE LIKE 'a %' THEN substr(title, 3) "
                "ELSE title END COLLATE NOCASE ASC, artist COLLATE NOCASE ASC"
            )
        elif sort_by == "duration":
            order_sql = "ORDER BY duration_sec DESC, title COLLATE NOCASE ASC"
        elif sort_by == "most_played":
            order_sql = (
                "ORDER BY play_count DESC, last_played DESC, "
                "title COLLATE NOCASE ASC"
            )
        elif sort_by == "recently_played":
            order_sql = "ORDER BY last_played DESC, title COLLATE NOCASE ASC"
        else:
            order_sql = (
                "ORDER BY album_artist COLLATE NOCASE ASC, artist COLLATE NOCASE ASC, "
                "album COLLATE NOCASE ASC, disc_no ASC, track_no ASC, "
                "title COLLATE NOCASE ASC"
            )

        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    f"SELECT * FROM tracks {where_sql} {order_sql}",
                    params,
                ).fetchall()
                return [self._row_to_record(r) for r in rows]
            finally:
                conn.close()

    def list_filter_values(self, filter_mode: str) -> list[str]:
        fm = str(filter_mode or "all").lower()
        if fm == "all":
            return []
        with self._lock:
            conn = self._connect()
            try:
                if fm == "artist":
                    rows = conn.execute(
                        "SELECT DISTINCT artist FROM tracks WHERE artist != '' ORDER BY artist COLLATE NOCASE ASC"
                    ).fetchall()
                    return [str(r[0]) for r in rows]
                if fm == "album_artist":
                    rows = conn.execute(
                        "SELECT DISTINCT album_artist FROM tracks "
                        "WHERE album_artist != '' ORDER BY album_artist COLLATE NOCASE ASC"
                    ).fetchall()
                    return [str(r[0]) for r in rows]
                if fm == "album":
                    rows = conn.execute(
                        "SELECT DISTINCT album FROM tracks WHERE album != '' ORDER BY album COLLATE NOCASE ASC"
                    ).fetchall()
                    return [str(r[0]) for r in rows]
                if fm == "genre":
                    rows = conn.execute(
                        "SELECT DISTINCT genre FROM tracks "
                        "WHERE genre != '' ORDER BY genre COLLATE NOCASE ASC"
                    ).fetchall()
                    return [str(r[0]) for r in rows]
                if fm == "folder":
                    rows = conn.execute(
                        "SELECT DISTINCT root_path FROM tracks WHERE root_path != '' ORDER BY root_path COLLATE NOCASE ASC"
                    ).fetchall()
                    return [str(r[0]) for r in rows]
            finally:
                conn.close()
        return []

    @staticmethod
    def _pagination(limit: int, offset: int = 0) -> tuple[int, int]:
        safe_limit = int(limit)
        safe_offset = int(offset)
        if safe_limit < 1 or safe_limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        if safe_offset < 0:
            raise ValueError("offset must be non-negative")
        return safe_limit, safe_offset

    def record_play(
        self,
        track: int | TrackRecord,
        played_at: float | None = None,
    ) -> PlayHistoryRecord:
        """Record a track after playback starts; return the persisted history entry."""
        track_id = track.id if isinstance(track, TrackRecord) else int(track)
        timestamp = time.time() if played_at is None else float(played_at)
        if not math.isfinite(timestamp):
            raise ValueError("played_at must be a finite Unix timestamp")

        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                cursor = conn.execute(
                    "INSERT INTO play_history (track_id, played_at) VALUES (?, ?)",
                    (track_id, timestamp),
                )
                conn.execute(
                    """
                    UPDATE tracks
                    SET play_count = play_count + 1, last_played = ?
                    WHERE id = ?
                    """,
                    (timestamp, track_id),
                )
                row = conn.execute(
                    """
                    SELECT h.id AS history_id, h.track_id, h.played_at, t.*
                    FROM play_history AS h
                    JOIN tracks AS t ON t.id = h.track_id
                    WHERE h.id = ?
                    """,
                    (cursor.lastrowid,),
                ).fetchone()
                if row is None:
                    raise sqlite3.DatabaseError("Inserted play history row could not be read")
                result = PlayHistoryRecord(
                    id=int(row["history_id"]),
                    track_id=int(row["track_id"]),
                    played_at=float(row["played_at"]),
                    track=self._row_to_record(row),
                )
                conn.commit()
                return result
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def get_play_history(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> list[PlayHistoryRecord]:
        """Return plays newest-first, retaining repeat plays as separate events."""
        safe_limit, safe_offset = self._pagination(limit, offset)
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT h.id AS history_id, h.track_id, h.played_at, t.*
                    FROM play_history AS h
                    JOIN tracks AS t ON t.id = h.track_id
                    ORDER BY h.played_at DESC, h.id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (safe_limit, safe_offset),
                ).fetchall()
                return [
                    PlayHistoryRecord(
                        id=int(row["history_id"]),
                        track_id=int(row["track_id"]),
                        played_at=float(row["played_at"]),
                        track=self._row_to_record(row),
                    )
                    for row in rows
                ]
            finally:
                conn.close()

    def get_recently_played(self, limit: int = 100) -> list[TrackRecord]:
        """Return distinct tracks ordered by their most recent successful play."""
        safe_limit, _ = self._pagination(limit)
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT * FROM tracks
                    WHERE last_played IS NOT NULL
                    ORDER BY last_played DESC, id DESC
                    LIMIT ?
                    """,
                    (safe_limit,),
                ).fetchall()
                return [self._row_to_record(row) for row in rows]
            finally:
                conn.close()

    def get_most_played(self, limit: int = 100) -> list[TrackRecord]:
        """Return distinct tracks ordered by successful play count, then recency."""
        safe_limit, _ = self._pagination(limit)
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT * FROM tracks
                    WHERE play_count > 0
                    ORDER BY play_count DESC, last_played DESC, id ASC
                    LIMIT ?
                    """,
                    (safe_limit,),
                ).fetchall()
                return [self._row_to_record(row) for row in rows]
            finally:
                conn.close()

    def count_stats(self) -> dict[str, int]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total,
                        SUM(CASE WHEN available = 1 THEN 1 ELSE 0 END) AS avail,
                        SUM(CASE WHEN available = 0 THEN 1 ELSE 0 END) AS offline,
                        SUM(CASE WHEN supported = 0 THEN 1 ELSE 0 END) AS unsup
                    FROM tracks
                    """
                ).fetchone()
                return {
                    "total": int(row["total"] or 0),
                    "available": int(row["avail"] or 0),
                    "offline": int(row["offline"] or 0),
                    "unsupported": int(row["unsup"] or 0),
                }
            finally:
                conn.close()

    def mark_root_availability(self, root_path: str, available: bool) -> int:
        val = 1 if available else 0
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE tracks SET available = ? WHERE root_path = ? AND available != ?",
                    (val, str(root_path), val),
                )
                conn.commit()
                return int(cur.rowcount or 0)
            finally:
                conn.close()

    def mark_track_unavailable(self, stored_path: str) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("UPDATE tracks SET available = 0 WHERE path = ?", (str(stored_path),))
                conn.commit()
            finally:
                conn.close()

    def upsert_single_file(
        self,
        full_path: Path | str,
        root_label: str,
        has_pyav: bool = False,
    ) -> TrackRecord | None:
        raw_str = str(full_path).strip()
        if not raw_str:
            return None
        p = Path(raw_str)
        ext = p.suffix.lower()
        if ext not in LIBRARY_AUDIO_EXTS:
            return None
        try:
            st = os.stat(raw_str)
        except OSError:
            return None

        root_full = resolve_root_path(root_label, self.app_root)
        stored_path = to_portable_track_path(raw_str, self.media_dir)
        meta = self.read_tags(raw_str, root_full)
        supported = 1 if _ext_is_supported(ext, has_pyav) else 0

        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO tracks (
                        path, root_path, title, artist, album, album_artist, disc_no,
                        track_no, year, composer, genre, duration_sec, format,
                        sample_rate, bitrate, size_bytes, mtime, available,
                        supported, has_lyrics, metadata_version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    ON CONFLICT(path) DO UPDATE SET
                        root_path=excluded.root_path,
                        title=excluded.title,
                        artist=excluded.artist,
                        album=excluded.album,
                        album_artist=excluded.album_artist,
                        disc_no=excluded.disc_no,
                        track_no=excluded.track_no,
                        year=excluded.year,
                        composer=excluded.composer,
                        genre=excluded.genre,
                        duration_sec=excluded.duration_sec,
                        format=excluded.format,
                        sample_rate=excluded.sample_rate,
                        bitrate=excluded.bitrate,
                        size_bytes=excluded.size_bytes,
                        mtime=excluded.mtime,
                        available=1,
                        supported=excluded.supported,
                        has_lyrics=excluded.has_lyrics,
                        metadata_version=excluded.metadata_version
                    """,
                    (
                        stored_path,
                        str(root_label),
                        meta["title"],
                        meta["artist"],
                        meta["album"],
                        meta["album_artist"],
                        meta["disc_no"],
                        meta["track_no"],
                        meta["year"],
                        meta["composer"],
                        meta["genre"],
                        meta["duration_sec"],
                        meta["format"],
                        meta["sample_rate"],
                        meta["bitrate"],
                        int(st.st_size),
                        float(st.st_mtime),
                        supported,
                        int(meta["has_lyrics"]),
                        METADATA_VERSION,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM tracks WHERE path = ?", (stored_path,)).fetchone()
                return self._row_to_record(row) if row else None
            finally:
                conn.close()

    def scan_roots(
        self,
        roots: list[str],
        timeout: float = 1.0,
        has_pyav: bool = False,
        on_progress: Callable[[int, str], None] | None = None,
        on_root_status: Callable[[str, bool, str], None] | None = None,
        cancel_flag: threading.Event | None = None,
    ) -> dict[str, Any]:
        """Incrementally scan all configured roots via recursive os.scandir()."""
        scanned_total = 0
        added_or_updated = 0
        skipped_unchanged = 0
        removed_stale = 0
        offline_roots: list[str] = []
        online_roots: list[str] = []

        for root in roots:
            if cancel_flag is not None and cancel_flag.is_set():
                break

            rs = str(root).strip()
            if not rs:
                continue

            host_label = extract_unc_host(rs) if is_unc_path(rs) else Path(rs).name or rs
            reachable = is_root_reachable(rs, self.app_root, timeout=timeout)
            if on_root_status is not None:
                on_root_status(rs, reachable, host_label)

            if not reachable:
                offline_roots.append(rs)
                # Preserve cached tracks offline instead of deleting them
                self.mark_root_availability(rs, False)
                continue

            online_roots.append(rs)
            root_full = resolve_root_path(rs, self.app_root)

            # Snapshot existing rows for this reachable root
            with self._lock:
                conn = self._connect()
                try:
                    rows = conn.execute(
                        """
                        SELECT path, size_bytes, mtime, available, supported,
                               metadata_version, has_lyrics
                        FROM tracks WHERE root_path = ?
                        """,
                        (rs,),
                    ).fetchall()
                    existing: dict[str, tuple[int, float, int, int, int, int]] = {
                        str(r["path"]): (
                            int(r["size_bytes"] or 0),
                            float(r["mtime"] or 0.0),
                            int(r["available"] or 0),
                            int(r["supported"] or 0),
                            int(r["metadata_version"] or 0),
                            int(r["has_lyrics"] or 0),
                        )
                        for r in rows
                    }
                finally:
                    conn.close()

            seen_paths: set[str] = set()
            pending_upserts: list[tuple[Any, ...]] = []
            pending_reactivate: list[str] = []

            # Iterative os.scandir() walk minimizes SMB round-trips vs Path.rglob()
            stack: list[str] = [root_full]
            while stack:
                if cancel_flag is not None and cancel_flag.is_set():
                    break
                cur_dir = stack.pop()
                try:
                    with os.scandir(cur_dir) as it:
                        entries = list(it)
                except (OSError, PermissionError):
                    continue

                for entry in entries:
                    if cancel_flag is not None and cancel_flag.is_set():
                        break
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        ext = os.path.splitext(entry.name)[1].lower()
                        if ext not in LIBRARY_AUDIO_EXTS:
                            continue
                        st = entry.stat(follow_symlinks=False)
                    except (OSError, PermissionError):
                        continue

                    stored_path = to_portable_track_path(entry.path, self.media_dir)
                    seen_paths.add(stored_path)
                    scanned_total += 1
                    size_b = int(st.st_size)
                    mtime_f = float(st.st_mtime)
                    supported = 1 if _ext_is_supported(ext, has_pyav) else 0

                    prev = existing.get(stored_path)
                    current_has_lyrics = _has_sidecar_lyrics(entry.path)
                    if (
                        prev is not None
                        and prev[0] == size_b
                        and abs(prev[1] - mtime_f) < 0.01
                        and prev[3] == supported
                        and prev[4] == METADATA_VERSION
                        and prev[5] == int(current_has_lyrics)
                    ):
                        skipped_unchanged += 1
                        if prev[2] == 0:
                            pending_reactivate.append(stored_path)
                    else:
                        meta = self.read_tags(entry.path, root_full)
                        pending_upserts.append(
                            (
                                stored_path,
                                rs,
                                meta["title"],
                                meta["artist"],
                                meta["album"],
                                meta["album_artist"],
                                meta["disc_no"],
                                meta["track_no"],
                                meta["year"],
                                meta["composer"],
                                meta["genre"],
                                meta["duration_sec"],
                                meta["format"],
                                meta["sample_rate"],
                                meta["bitrate"],
                                size_b,
                                mtime_f,
                                supported,
                                int(meta["has_lyrics"]),
                                METADATA_VERSION,
                            )
                        )
                        added_or_updated += 1

                    if (len(pending_upserts) + len(pending_reactivate)) >= 100:
                        self._flush_batch(pending_upserts, pending_reactivate)
                        pending_upserts.clear()
                        pending_reactivate.clear()
                    if on_progress is not None and (scanned_total % 25 == 0):
                        on_progress(scanned_total, rs)

            if pending_upserts or pending_reactivate:
                self._flush_batch(pending_upserts, pending_reactivate)

            # Remove stale entries ONLY when walk finished without cancel
            if cancel_flag is None or not cancel_flag.is_set():
                stale = [p for p in existing.keys() if p not in seen_paths]
                if stale:
                    with self._lock:
                        conn = self._connect()
                        try:
                            for i in range(0, len(stale), 250):
                                chunk = stale[i : i + 250]
                                qmarks = ",".join("?" for _ in chunk)
                                conn.execute(
                                    f"DELETE FROM tracks WHERE path IN ({qmarks})",
                                    chunk,
                                )
                            conn.commit()
                        finally:
                            conn.close()
                    removed_stale += len(stale)

            if on_progress is not None:
                on_progress(scanned_total, rs)

        return {
            "scanned": scanned_total,
            "updated": added_or_updated,
            "skipped": skipped_unchanged,
            "removed": removed_stale,
            "online_roots": online_roots,
            "offline_roots": offline_roots,
            "cancelled": bool(cancel_flag is not None and cancel_flag.is_set()),
        }

    def _flush_batch(
        self,
        upserts: list[tuple[Any, ...]],
        reactivates: list[str],
    ) -> None:
        with self._lock:
            conn = self._connect()
            try:
                if upserts:
                    conn.executemany(
                        """
                        INSERT INTO tracks (
                            path, root_path, title, artist, album, album_artist,
                            disc_no, track_no, year, composer, genre, duration_sec,
                            format, sample_rate, bitrate, size_bytes, mtime,
                            available, supported, has_lyrics, metadata_version
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                        ON CONFLICT(path) DO UPDATE SET
                            root_path=excluded.root_path,
                            title=excluded.title,
                            artist=excluded.artist,
                            album=excluded.album,
                            album_artist=excluded.album_artist,
                            disc_no=excluded.disc_no,
                            track_no=excluded.track_no,
                            year=excluded.year,
                            composer=excluded.composer,
                            genre=excluded.genre,
                            duration_sec=excluded.duration_sec,
                            format=excluded.format,
                            sample_rate=excluded.sample_rate,
                            bitrate=excluded.bitrate,
                            size_bytes=excluded.size_bytes,
                            mtime=excluded.mtime,
                            available=1,
                            supported=excluded.supported,
                            has_lyrics=excluded.has_lyrics,
                            metadata_version=excluded.metadata_version
                        """,
                        upserts,
                    )
                if reactivates:
                    for i in range(0, len(reactivates), 250):
                        chunk = reactivates[i : i + 250]
                        qmarks = ",".join("?" for _ in chunk)
                        conn.execute(
                            f"UPDATE tracks SET available = 1 WHERE path IN ({qmarks})",
                            chunk,
                        )
                conn.commit()
            finally:
                conn.close()


def extract_cover_art_bytes(track: TrackRecord, media_dir: Path) -> bytes | None:
    """Offline cover-art lookup: embedded tag art first, then local folder cover image."""
    if not getattr(track, "available", True):
        return None
    full = track.full_path(media_dir)
    if TinyTag is not None:
        try:
            tag = TinyTag.get(full, image=True)
            imgs = getattr(tag, "images", None)
            any_img = getattr(imgs, "any", None) if imgs is not None else None
            data = getattr(any_img, "data", None) if any_img is not None else None
            if isinstance(data, (bytes, bytearray)) and len(data) > 0:
                return bytes(data)
        except Exception:
            pass
    try:
        parent = Path(full).parent
        if parent.is_dir():
            for name in ("cover.jpg", "cover.png", "folder.jpg", "folder.png", "front.jpg", "album.jpg"):
                cand = parent / name
                if cand.is_file():
                    return cand.read_bytes()
    except OSError:
        pass
    return None


class LyricsSyncWorker(QThread):
    """Fast background worker that scans directories once per folder for .lrc sidecars."""

    finished_sync = Signal(int)

    def __init__(self, library: MusicLibrary, parent=None) -> None:
        super().__init__(parent)
        self.library = library
        self._cancel = False

    def request_cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        updated = 0
        try:
            tracks = self.library.query_tracks()
            dir_lrc_stems: dict[str, set[str]] = {}
            updates: list[tuple[int, int]] = []
            for tr in tracks:
                if self._cancel:
                    return
                if not tr.available:
                    continue
                full = tr.full_path(self.library.media_dir)
                p = Path(full)
                parent_s = str(p.parent)
                if parent_s not in dir_lrc_stems:
                    stems: set[str] = set()
                    try:
                        with os.scandir(parent_s) as entries:
                            for e in entries:
                                if e.is_file() and Path(e.name).suffix.casefold() == ".lrc":
                                    stems.add(Path(e.name).stem.casefold())
                    except OSError:
                        pass
                    dir_lrc_stems[parent_s] = stems
                has_lrc = 1 if p.stem.casefold() in dir_lrc_stems[parent_s] else 0
                if has_lrc != int(tr.has_lyrics):
                    updates.append((has_lrc, tr.id))
            if updates and not self._cancel:
                with self.library._lock:
                    conn = self.library._connect()
                    try:
                        conn.executemany("UPDATE tracks SET has_lyrics = ? WHERE id = ?", updates)
                        conn.commit()
                        updated = len(updates)
                    finally:
                        conn.close()
        except Exception:
            updated = 0
        if not self._cancel:
            self.finished_sync.emit(updated)


class NasProbeWorker(QThread):
    """Lightweight startup probe checking root reachability off the GUI thread."""

    root_status = Signal(str, bool, str)
    probe_done = Signal(dict)

    def __init__(self, library: MusicLibrary, roots: list[str], timeout: float = 1.0) -> None:
        super().__init__()
        self._library = library
        self._roots = list(roots)
        self._timeout = float(timeout)
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        results: dict[str, bool] = {}
        for root in self._roots:
            if self._cancel.is_set():
                break
            rs = str(root).strip()
            if not rs:
                continue
            host_label = extract_unc_host(rs) if is_unc_path(rs) else Path(rs).name or rs
            online = is_root_reachable(rs, self._library.app_root, timeout=self._timeout)
            results[rs] = online
            self._library.mark_root_availability(rs, online)
            self.root_status.emit(rs, online, host_label)
        self.probe_done.emit(results)


class LibraryScanWorker(QThread):
    """Background incremental library scanner keeping the Qt GUI responsive."""

    progress = Signal(int, str)
    root_status = Signal(str, bool, str)
    finished_scan = Signal(dict)

    def __init__(
        self,
        library: MusicLibrary,
        roots: list[str],
        timeout: float = 1.0,
        has_pyav: bool = False,
    ) -> None:
        super().__init__()
        self._library = library
        self._roots = list(roots)
        self._timeout = float(timeout)
        self._has_pyav = bool(has_pyav)
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        summary = self._library.scan_roots(
            self._roots,
            timeout=self._timeout,
            has_pyav=self._has_pyav,
            on_progress=lambda n, r: self.progress.emit(int(n), str(r)),
            on_root_status=lambda r, ok, h: self.root_status.emit(str(r), bool(ok), str(h)),
            cancel_flag=self._cancel,
        )
        self.finished_scan.emit(summary)
