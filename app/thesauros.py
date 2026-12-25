"""Default background art from the Thesauros: the one on Harmonia's own drive, else the portable's on J.

The portable Thesauros keeps its pictures as blobs in SQLite. They are read (never written) and copied into
config/cover_cache/thesauros, which the build, the deploy and Git all leave out.
"""

from __future__ import annotations

from pathlib import Path
import sqlite3
import string

# Where a drive keeps the Thesauros data: the portable, then the plain mirror.
DATA_FOLDERS = (("ARK", "Talaria Spark Portable", "Data"), ("TS", "Data"))
BUCKET = "thesauros-library"

_cache: dict[Path, list[Path]] = {}


def find_data_folder(app_root: Path) -> Path | None:
    """The Thesauros data folder on app_root's own drive, else on another mounted drive."""
    own_drive = Path(Path(app_root).resolve().anchor)
    candidates = [own_drive.joinpath(*parts) for parts in DATA_FOLDERS]
    for letter in string.ascii_uppercase:
        drv = Path(f"{letter}:\\")
        if drv != own_drive and drv.exists():
            for parts in DATA_FOLDERS:
                candidates.append(drv.joinpath(*parts))
    for folder in candidates:
        if (folder / "local-files.sqlite").is_file():
            return folder
    return None


def _open(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)


def _withdrawn_keys(records: Path) -> set[str]:
    """Storage keys of art that was redacted, or archived and not restored."""
    if not records.is_file():
        return set()
    db = _open(records)
    try:
        redacted = db.execute(
            "SELECT v.storage_key FROM art_versions v JOIN art_redactions r USING (tsa_number, version_n)"
        ).fetchall()
        archived = db.execute(
            "SELECT v.storage_key FROM art_versions v JOIN art_archive a USING (tsa_number) "
            "WHERE a.archived = 1 AND a.seq = (SELECT MAX(seq) FROM art_archive WHERE tsa_number = a.tsa_number)"
        ).fetchall()
    finally:
        db.close()
    return {row[0] for row in redacted + archived}


def extract_art(data_folder: Path, out: Path) -> list[Path]:
    """Copy every usable picture into out, and drop cached ones the Thesauros no longer offers."""
    # A record that cannot be read raises, so withdrawn art is never shown by mistake.
    withdrawn = _withdrawn_keys(data_folder / "thesauros-records.sqlite")
    out.mkdir(parents=True, exist_ok=True)
    wanted: list[Path] = []
    db = _open(data_folder / "local-files.sqlite")
    try:
        rows = db.execute("SELECT key FROM files WHERE bucket = ? AND type = 'image/png' ORDER BY key", (BUCKET,))
        for (key,) in rows.fetchall():
            if key in withdrawn:
                continue
            target = out / Path(key).name  # named by content hash, so an existing file is current
            if not target.is_file():
                blob = db.execute("SELECT value FROM files WHERE bucket = ? AND key = ?", (BUCKET, key)).fetchone()[0]
                part = target.with_suffix(".part")
                part.write_bytes(blob)
                part.replace(target)
            wanted.append(target)
    finally:
        db.close()
    keep = set(wanted)
    for old in out.glob("*.png"):
        if old not in keep:
            old.unlink()
    return wanted


def thesauros_images(app_root: Path | None) -> list[Path]:
    """This drive's Thesauros art, read once per run. Empty when the drive has none or it cannot be read."""
    if app_root is None:
        return []
    root = Path(app_root)
    if root not in _cache:
        folder = find_data_folder(root)
        try:
            _cache[root] = extract_art(folder, root / "config" / "cover_cache" / "thesauros") if folder else []
        except (OSError, sqlite3.Error):
            _cache[root] = []
    return _cache[root]
