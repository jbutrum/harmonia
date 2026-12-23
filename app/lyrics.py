"""100% offline lyric parser, sidecar/tag loader, and binary-search lookup engine."""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from typing import Any

from PySide6.QtCore import QThread, Signal

from app.library import extract_unc_host, probe_tcp_445
from app.state import is_unc_path

try:
    from tinytag import TinyTag  # type: ignore

    HAS_TINYTAG = True
except Exception:
    TinyTag = None  # type: ignore
    HAS_TINYTAG = False


_TS_RE = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_INLINE_TS_RE = re.compile(r"<(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?>")
_OFFSET_RE = re.compile(r"^\s*\[offset:\s*([+-]?\d+)\s*\]\s*$", re.IGNORECASE)
_META_TAG_RE = re.compile(r"^\s*\[[a-zA-Z]{1,6}:.*\]\s*$")


def _parse_ts_parts(mins_s: str, secs_s: str, frac_s: str | None) -> float:
    mins = int(mins_s)
    secs = int(secs_s)
    if not frac_s:
        frac = 0.0
    elif len(frac_s) == 1:
        frac = int(frac_s) / 10.0
    elif len(frac_s) == 2:
        frac = int(frac_s) / 100.0
    else:
        frac = int(frac_s[:3]) / 1000.0
    return max(0.0, mins * 60.0 + secs + frac)


def _strip_enhanced_tags(text: str) -> tuple[str, tuple[tuple[float, str], ...]]:
    """Strip Enhanced-LRC inline `<mm:ss.xx>` tags while optionally capturing word timings."""
    matches = list(_INLINE_TS_RE.finditer(text))
    if not matches:
        return text.strip(), ()
    words: list[tuple[float, str]] = []
    for idx, m in enumerate(matches):
        t = _parse_ts_parts(m.group(1), m.group(2), m.group(3))
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        seg = text[m.end() : end]
        if seg:
            words.append((t, seg))
    cleaned = _INLINE_TS_RE.sub("", text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned, tuple(words)


@dataclass(frozen=True)
class LyricLine:
    time_sec: float
    text: str
    words: tuple[tuple[float, str], ...] = ()


@dataclass(frozen=True)
class LyricSnapshot:
    has_lyrics: bool
    timed: bool
    active_index: int
    prev_text: str
    active_text: str
    next_text: str
    line_progress: float
    window_lines: tuple[tuple[int, str], ...] = ()
    source_label: str = ""
    active_words: tuple[tuple[float, str], ...] = ()
    effective_time_sec: float = 0.0


_EMPTY_SNAPSHOT = LyricSnapshot(
    has_lyrics=False,
    timed=True,
    active_index=-1,
    prev_text="",
    active_text="",
    next_text="",
    line_progress=0.0,
    window_lines=(),
    source_label="",
    active_words=(),
    effective_time_sec=0.0,
)


@dataclass
class LyricDocument:
    lines: list[LyricLine] = field(default_factory=list)
    timed: bool = True
    source_type: str = "lrc"  # "lrc" | "embedded_synced" | "manual_lrc" | "txt" | "embedded_unsynced" | "sample"
    source_label: str = ""
    offset_ms: int = 0
    _times: list[float] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        self._times = [ln.time_sec for ln in self.lines]

    @property
    def is_empty(self) -> bool:
        return len(self.lines) == 0

    def lookup(self, pos_sec: float, user_offset_ms: int = 0) -> LyricSnapshot:
        """Return active/neighbor lines at pos_sec in O(log N) via bisect."""
        n = len(self.lines)
        if n == 0:
            return _EMPTY_SNAPSHOT

        if not self.timed:
            win = tuple((i, self.lines[i].text) for i in range(min(5, n)))
            return LyricSnapshot(
                has_lyrics=True,
                timed=False,
                active_index=0,
                prev_text="",
                active_text=self.lines[0].text,
                next_text=self.lines[1].text if n > 1 else "",
                line_progress=0.0,
                window_lines=win,
                source_label=self.source_label,
            )

        t = float(pos_sec) + (self.offset_ms + int(user_offset_ms)) / 1000.0
        idx = bisect.bisect_right(self._times, t) - 1
        if idx < 0:
            nxt = self.lines[0].text
            win = tuple((i, self.lines[i].text) for i in range(min(3, n)))
            return LyricSnapshot(
                has_lyrics=True,
                timed=True,
                active_index=-1,
                prev_text="",
                active_text="",
                next_text=nxt,
                line_progress=0.0,
                window_lines=win,
                source_label=self.source_label,
            )

        active = self.lines[idx].text
        prev_txt = self.lines[idx - 1].text if idx > 0 else ""
        next_txt = self.lines[idx + 1].text if idx + 1 < n else ""

        if idx + 1 < n:
            span = self._times[idx + 1] - self._times[idx]
            progress = max(0.0, min(1.0, (t - self._times[idx]) / span)) if span > 1e-4 else 1.0
        else:
            progress = 1.0

        lo = max(0, idx - 2)
        hi = min(n, idx + 3)
        win = tuple((i - idx, self.lines[i].text) for i in range(lo, hi))
        return LyricSnapshot(
            has_lyrics=True,
            timed=True,
            active_index=idx,
            prev_text=prev_txt,
            active_text=active,
            next_text=next_txt,
            line_progress=progress,
            window_lines=win,
            source_label=self.source_label,
            active_words=self.lines[idx].words,
            effective_time_sec=t,
        )


def parse_lrc(raw_text: str, source_label: str = "LRC", source_type: str = "lrc") -> LyricDocument:
    """Parse standard, millisecond, multi-timestamp, and Enhanced LRC text safely."""
    if not raw_text:
        return LyricDocument(lines=[], timed=True, source_type=source_type, source_label=source_label)

    text = raw_text.lstrip("\ufeff")
    offset_ms = 0
    entries: list[tuple[float, int, str, tuple[tuple[float, str], ...]]] = []
    order = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        off_m = _OFFSET_RE.match(line)
        if off_m:
            try:
                offset_ms = max(-30000, min(30000, int(off_m.group(1))))
            except ValueError:
                pass
            continue

        ts_matches = list(_TS_RE.finditer(line))
        if not ts_matches:
            # Skip metadata headers ([ar:...], [ti:...], etc.) and malformed lines safely
            if _META_TAG_RE.match(line):
                continue
            continue

        body_raw = _TS_RE.sub("", line)
        cleaned, words = _strip_enhanced_tags(body_raw)
        for m in ts_matches:
            t_sec = _parse_ts_parts(m.group(1), m.group(2), m.group(3))
            entries.append((t_sec, order, cleaned, words))
            order += 1

    if not entries:
        return LyricDocument(
            lines=[],
            timed=True,
            source_type=source_type,
            source_label=source_label,
            offset_ms=offset_ms,
        )

    entries.sort(key=lambda e: (e[0], e[1]))
    lines = [LyricLine(time_sec=e[0], text=e[2], words=e[3]) for e in entries]
    return LyricDocument(
        lines=lines,
        timed=True,
        source_type=source_type,
        source_label=source_label,
        offset_ms=offset_ms,
    )


def parse_plain_text(
    raw_text: str,
    source_label: str = "Untimed .txt",
    source_type: str = "txt",
) -> LyricDocument:
    """Parse unsynced plain-text lyrics (flagged timed=False)."""
    if not raw_text:
        return LyricDocument(lines=[], timed=False, source_type=source_type, source_label=source_label)
    cleaned_lines = [ln.strip() for ln in raw_text.lstrip("\ufeff").splitlines() if ln.strip()]
    return LyricDocument(
        lines=[LyricLine(time_sec=0.0, text=txt) for txt in cleaned_lines],
        timed=False,
        source_type=source_type,
        source_label=source_label,
    )


def _read_text_safe(path: str) -> str | None:
    """Read local or UNC text file trying UTF-8-BOM, UTF-8, then CP1252/Latin-1."""
    try:
        raw_bytes = Path(path).read_bytes()
    except OSError:
        return None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def find_sidecar_lyric(
    audio_path: str,
    timeout: float = 1.0,
    allow_plain_txt: bool = False,
) -> tuple[str | None, str]:
    """Find case-insensitive `<stem>.lrc` (or `.txt` if allowed) beside audio_path.

    Returns (lyric_path_or_None, kind) where kind is 'lrc' | 'txt' | ''.
    """
    if not audio_path:
        return None, ""
    if is_unc_path(audio_path):
        host = extract_unc_host(audio_path)
        if not host or not probe_tcp_445(host, timeout=timeout):
            return None, ""

    p = Path(audio_path)
    parent = str(p.parent)
    stem_low = p.stem.lower()
    want_lrc = f"{stem_low}.lrc"
    want_txt = f"{stem_low}.txt"
    found_txt: str | None = None

    try:
        with os.scandir(parent) as it:
            for entry in it:
                try:
                    if not entry.is_file():
                        continue
                except OSError:
                    continue
                name_low = entry.name.lower()
                if name_low == want_lrc:
                    return entry.path, "lrc"
                if allow_plain_txt and name_low == want_txt and found_txt is None:
                    found_txt = entry.path
    except OSError:
        return None, ""

    if found_txt is not None:
        return found_txt, "txt"
    return None, ""


def _extract_tinytag_lyric_text(tag: Any) -> list[str]:
    out: list[str] = []
    other = getattr(tag, "other", None)
    if not isinstance(other, dict):
        return out
    keys = ("lyrics", "unsyncedlyrics", "uslt", "sylt", "©lyr", "lyric", "text")
    for k, vals in other.items():
        kl = str(k).lower()
        if kl in keys or kl.startswith("uslt") or kl.startswith("sylt") or "lyric" in kl:
            if isinstance(vals, (list, tuple)):
                for v in vals:
                    s = str(v).strip()
                    if s:
                        out.append(s)
            elif vals:
                s = str(vals).strip()
                if s:
                    out.append(s)
    return out


def _try_load_mutagen_lyrics(audio_path: str, allow_unsynced: bool) -> LyricDocument | None:
    """Strictly optional runtime fallback if user has GPL `mutagen` installed locally.

    Never imported statically or bundled into Harmonia-Portable.
    """
    try:
        import mutagen  # type: ignore
    except ImportError:
        return None
    try:
        mf = mutagen.File(audio_path)
    except Exception:
        return None
    if mf is None or getattr(mf, "tags", None) is None:
        return None

    tags = mf.tags
    # 1) ID3 SYLT (format 2 = ms, type 1 = lyrics)
    for key in list(tags.keys()):
        if str(key).startswith("SYLT"):
            frame = tags.get(key)
            if frame is None:
                continue
            fmt = int(getattr(frame, "format", 0) or 0)
            ctype = int(getattr(frame, "type", 0) or 0)
            text_pairs = getattr(frame, "text", None)
            if fmt == 2 and ctype in (0, 1) and isinstance(text_pairs, list) and text_pairs:
                entries: list[LyricLine] = []
                for item in text_pairs:
                    if isinstance(item, (list, tuple)) and len(item) >= 2:
                        txt_s = str(item[0]).strip()
                        ms_val = float(item[1]) / 1000.0
                        entries.append(LyricLine(time_sec=max(0.0, ms_val), text=txt_s))
                if entries:
                    entries.sort(key=lambda ln: ln.time_sec)
                    return LyricDocument(
                        lines=entries,
                        timed=True,
                        source_type="embedded_synced",
                        source_label="Embedded SYLT",
                    )

    # 2) Vorbis/FLAC LYRICS & MP4 ©lyr & ID3 USLT
    candidates: list[str] = []
    for key in list(tags.keys()):
        ks = str(key)
        kl = ks.lower()
        if kl in ("lyrics", "syncedlyrics", "unsyncedlyrics") or ks == "\xa9lyr" or ks.startswith("USLT"):
            val = tags.get(key)
            if val is None:
                continue
            if hasattr(val, "text"):
                txt_attr = val.text
                if isinstance(txt_attr, list):
                    candidates.extend(str(x) for x in txt_attr if str(x).strip())
                elif str(txt_attr).strip():
                    candidates.append(str(txt_attr))
            elif isinstance(val, list):
                candidates.extend(str(x) for x in val if str(x).strip())
            elif str(val).strip():
                candidates.append(str(val))

    for raw in candidates:
        if _TS_RE.search(raw):
            doc = parse_lrc(raw, source_label="Embedded Synced Tag", source_type="embedded_synced")
            if not doc.is_empty:
                return doc
    if allow_unsynced:
        for raw in candidates:
            doc = parse_plain_text(raw, source_label="Embedded Tag (Untimed)", source_type="embedded_unsynced")
            if not doc.is_empty:
                return doc
    return None


def load_embedded_lyrics(audio_path: str, allow_unsynced: bool = False) -> LyricDocument | None:
    """Load embedded lyrics via tinytag (>=2.2.1) first, then optional mutagen if installed."""
    if not audio_path:
        return None
    if HAS_TINYTAG and TinyTag is not None:
        try:
            tag = TinyTag.get(audio_path)
            raw_list = _extract_tinytag_lyric_text(tag)
            for raw in raw_list:
                if _TS_RE.search(raw):
                    doc = parse_lrc(raw, source_label="Embedded Synced Tag", source_type="embedded_synced")
                    if not doc.is_empty:
                        return doc
            if allow_unsynced:
                for raw in raw_list:
                    doc = parse_plain_text(
                        raw, source_label="Embedded Tag (Untimed)", source_type="embedded_unsynced"
                    )
                    if not doc.is_empty:
                        return doc
        except Exception:
            pass

    return _try_load_mutagen_lyrics(audio_path, allow_unsynced=allow_unsynced)


def load_lyrics_for_track(
    audio_path: str,
    timeout: float = 1.0,
    allow_plain_txt: bool = False,
) -> LyricDocument | None:
    """Priority: 1) sidecar .lrc, 2) embedded synced tags, 3) optional .txt / unsynced tag."""
    if not audio_path:
        return None
    if is_unc_path(audio_path):
        host = extract_unc_host(audio_path)
        if not host or not probe_tcp_445(host, timeout=timeout):
            return None

    sidecar_path, kind = find_sidecar_lyric(audio_path, timeout=timeout, allow_plain_txt=allow_plain_txt)
    if sidecar_path and kind == "lrc":
        raw = _read_text_safe(sidecar_path)
        if raw is not None:
            doc = parse_lrc(raw, source_label=f"Sidecar: {Path(sidecar_path).name}", source_type="lrc")
            if not doc.is_empty:
                return doc

    emb_synced = load_embedded_lyrics(audio_path, allow_unsynced=False)
    if emb_synced is not None and not emb_synced.is_empty:
        return emb_synced

    if allow_plain_txt:
        if sidecar_path and kind == "txt":
            raw = _read_text_safe(sidecar_path)
            if raw is not None:
                doc = parse_plain_text(raw, source_label=f"Untimed: {Path(sidecar_path).name}", source_type="txt")
                if not doc.is_empty:
                    return doc
        emb_unsynced = load_embedded_lyrics(audio_path, allow_unsynced=True)
        if emb_unsynced is not None and not emb_unsynced.is_empty:
            return emb_unsynced

    return None


def load_manual_lyric_file(file_path: str) -> LyricDocument | None:
    """Load a user-selected `.lrc` or `.txt` file manually."""
    if not file_path:
        return None
    raw = _read_text_safe(file_path)
    if raw is None:
        return None
    p = Path(file_path)
    if p.suffix.lower() == ".txt":
        doc = parse_plain_text(raw, source_label=f"Manual (.txt): {p.name}", source_type="txt")
        return doc if not doc.is_empty else None
    doc = parse_lrc(raw, source_label=f"Manual: {p.name}", source_type="manual_lrc")
    if not doc.is_empty:
        return doc
    # Fallback to untimed text if user manually dropped a plain lyric file renamed as .lrc
    txt_doc = parse_plain_text(raw, source_label=f"Manual (Untimed): {p.name}", source_type="txt")
    return txt_doc if not txt_doc.is_empty else None


class LyricLoadWorker(QThread):
    """Background lyric loader keeping SMB/UNC probes and file reads off the Qt GUI thread."""

    loaded = Signal(int, str, object)  # (generation, audio_path, LyricDocument | None)

    def __init__(
        self,
        generation: int,
        audio_path: str,
        timeout: float = 1.0,
        allow_plain_txt: bool = False,
    ) -> None:
        super().__init__()
        self._generation = int(generation)
        self._audio_path = str(audio_path)
        self._timeout = float(timeout)
        self._allow_plain_txt = bool(allow_plain_txt)

    def run(self) -> None:
        doc = load_lyrics_for_track(
            self._audio_path,
            timeout=self._timeout,
            allow_plain_txt=self._allow_plain_txt,
        )
        self.loaded.emit(self._generation, self._audio_path, doc)


# Generic copyright-free placeholder lines with Enhanced-LRC word timings for Studio Mode preview
SAMPLE_LYRICS_DOC = parse_lrc(
    "[00:00.00]<00:00.00>Harmonia <00:00.55>Studio <00:01.10>— <00:01.35>Sample <00:02.00>line <00:02.55>one\n"
    "[00:03.50]<00:03.50>Harmonia <00:04.05>Studio <00:04.60>— <00:04.85>Sample <00:05.50>line <00:06.05>two\n"
    "[00:07.00]<00:07.00>Harmonia <00:07.55>Studio <00:08.10>— <00:08.35>Sample <00:09.00>line <00:09.55>three\n",
    source_label="Sample Preview",
    source_type="sample",
)


def get_sample_snapshot(now: float) -> LyricSnapshot:
    """Cycle gently through the 3 generic sample lines for offline layout tuning."""
    cycle = float(now) % 10.5
    return SAMPLE_LYRICS_DOC.lookup(cycle, user_offset_ms=0)
