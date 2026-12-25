"""Optional secondary mpv + yt-dlp web/video backend via subprocess & JSON IPC.

Completely isolated from Harmonia's core local-file engine (miniaudio / WMF).
Zero extra Python dependencies and zero automatic downloads: drop ``mpv.exe``
and ``yt-dlp.exe`` into ``.\\bin\\`` (or ``tools\\mpv\\``) or add them to ``PATH``.
"""

from __future__ import annotations

import atexit
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any

from app.platform_paths import (
    MAC_PROGRAM_DIRS,
    executable_name,
    helper_folder_label,
    helper_roots,
)


VIDEO_FILE_EXTS: tuple[str, ...] = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v")


def is_web_url(target: str) -> bool:
    s = str(target or "").strip().lower()
    return s.startswith("http://") or s.startswith("https://")


def discover_mpv_binaries(
    app_root: Path | None, platform: str | None = None
) -> tuple[Path | None, Path | None]:
    """Check bin/, bin/MPV/, tools/mpv/, then PATH (and Homebrew on a Mac)."""
    platform = platform or sys.platform

    def find(name: str) -> Path | None:
        exe = executable_name(name, platform)
        if app_root is not None:
            for root in helper_roots(app_root, platform):
                for cand in (
                    root / "bin" / exe,
                    root / "bin" / "MPV" / exe,
                    root / "tools" / "mpv" / exe,
                    root / exe,
                ):
                    if cand.is_file():
                        return cand
        found = shutil.which(name)
        if found:
            return Path(found)
        if platform == "darwin":
            for folder in MAC_PROGRAM_DIRS:
                if (Path(folder) / exe).is_file():
                    return Path(folder) / exe
        return None

    return find("mpv"), find("yt-dlp")


class MpvBackend:
    """Isolated mpv + yt-dlp transport adapter with JSON IPC (named pipe on Windows, socket elsewhere)."""

    def __init__(self, app_root: Path | None = None, platform: str | None = None) -> None:
        self._platform = platform or sys.platform
        self.app_root = Path(app_root) if app_root is not None else None
        self.mpv_path, self.ytdlp_path = discover_mpv_binaries(self.app_root)
        self._proc: subprocess.Popen[bytes] | None = None
        if self._platform == "win32":
            self._pipe_name = rf"\\.\pipe\harmonia-mpv-{os.getpid()}"
        else:
            self._pipe_name = os.path.join(tempfile.gettempdir(), f"harmonia-mpv-{os.getpid()}.sock")
        self._current_target: str = ""
        self._audio_only: bool = False
        self._paused: bool = False
        self._muted: bool = False
        self._volume_pct: float = 85.0
        self._loudnorm: bool = False
        self._speed: float = 1.0
        self._ab_state: str = "off"
        self._loop_playlist: bool = False
        self._last_geo: tuple[int, int, int, int] = (0, 0, 640, 360)
        self._req_id: int = 0
        atexit.register(self.cleanup)

    def refresh_binaries(self) -> tuple[Path | None, Path | None]:
        self.mpv_path, self.ytdlp_path = discover_mpv_binaries(self.app_root)
        return self.mpv_path, self.ytdlp_path

    def is_available(self) -> bool:
        return self.mpv_path is not None and self.mpv_path.is_file()

    def ytdlp_available(self) -> bool:
        return self.ytdlp_path is not None and self.ytdlp_path.is_file()

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def is_playing(self) -> bool:
        return self.is_running() and bool(self._current_target) and not self._paused

    def is_paused(self) -> bool:
        return self.is_running() and self._paused

    def status_summary(self) -> str:
        if not self.is_available():
            return f"Web streaming requires mpv + yt-dlp in {helper_folder_label()} or PATH"
        if self.is_running() and self._current_target:
            state = "Paused" if self._paused else "Playing"
            mode = "Audio" if self._audio_only else "Video"
            name = (
                self._current_target
                if len(self._current_target) <= 42
                else self._current_target[:39] + "..."
            )
            return f"{state} ({mode}): {name}"
        if self.ytdlp_available():
            return "Ready (mpv + yt-dlp)"
        return f"mpv ready (add {executable_name('yt-dlp')} in {helper_folder_label()} for web URLs)"

    def _build_launch_args(
        self,
        target: str,
        x: int,
        y: int,
        w: int,
        h: int,
        audio_only: bool = False,
    ) -> list[str]:
        assert self.mpv_path is not None
        args = [
            str(self.mpv_path),
            "--keep-open=yes",
            "--idle=yes",
            f"--volume={max(0, min(100, int(round(self._volume_pct))))}",
            f"--input-ipc-server={self._pipe_name}",
        ]
        if self.ytdlp_path is not None and self.ytdlp_path.is_file():
            args.append(f"--script-opts=ytdl_hook-ytdl_path={self.ytdlp_path}")
        if self._loudnorm:
            args.append("--af=loudnorm")
        if abs(self._speed - 1.0) > 1e-4:
            args.append(f"--speed={self._speed:.2f}")
        if self._loop_playlist:
            args.append("--loop-playlist=inf")
        if audio_only:
            args.extend(["--no-video", "--force-window=no"])
        else:
            args.extend(
                [
                    "--no-border",
                    "--no-osc",
                    "--no-osd-bar",
                    "--force-window=yes",
                    f"--geometry={max(16, int(w))}x{max(16, int(h))}+{int(x)}+{int(y)}",
                    "--title=Harmonia Video Backdrop",
                ]
            )
        if is_web_url(target):
            args.append("--ytdl=yes")
            if self.ytdlp_path is not None:
                args.append(f"--script-opts=ytdl_hook-ytdl_path={self.ytdlp_path}")
        else:
            args.append("--ytdl=no")
        if target:
            args.append(target)
        return args

    def _open_ipc(self, timeout_sec: float) -> Any:
        """A binary file object connected to mpv's JSON IPC endpoint."""
        if self._platform == "win32":
            return open(self._pipe_name, "r+b", buffering=0)
        conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            conn.settimeout(timeout_sec)
            conn.connect(self._pipe_name)
            return conn.makefile("rwb", buffering=0)
        finally:
            conn.close()  # the socket stays open until the file object closes

    def _send_ipc(
        self,
        command: list[Any],
        timeout_sec: float = 0.5,
        expect_reply: bool = False,
    ) -> Any:
        if not self.is_running():
            return None if expect_reply else False
        self._req_id += 1
        req_id = self._req_id
        payload = (json.dumps({"command": command, "request_id": req_id}) + "\n").encode("utf-8")
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            try:
                with self._open_ipc(timeout_sec) as pipe:
                    pipe.write(payload)
                    if not expect_reply:
                        return True
                    # Read lines until matching request_id or EOF
                    for _ in range(12):
                        line = pipe.readline()
                        if not line:
                            break
                        try:
                            msg = json.loads(line.decode("utf-8", errors="ignore"))
                        except ValueError:
                            continue
                        if msg.get("request_id") == req_id:
                            if msg.get("error") == "success":
                                return msg.get("data")
                            return None
                return None if expect_reply else True
            except OSError:
                time.sleep(0.04)
        return None if expect_reply else False

    def load(
        self,
        url: str,
        audio_only: bool = False,
        x: int = 0,
        y: int = 0,
        w: int = 640,
        h: int = 360,
    ) -> tuple[bool, str]:
        clean = str(url or "").strip()
        if not clean:
            return False, "Enter a video/audio URL or choose a local video file."
        self.refresh_binaries()
        if not self.is_available():
            return False, f"Web streaming requires mpv + yt-dlp in {helper_folder_label()} or PATH."
        if is_web_url(clean) and not self.ytdlp_available():
            return False, f"Web streaming requires {executable_name('yt-dlp')} in {helper_folder_label()} or PATH."

        geo_changed = bool(audio_only) != bool(self._audio_only)
        self._audio_only = bool(audio_only)
        self._last_geo = (int(x), int(y), max(16, int(w)), max(16, int(h)))
        self._current_target = clean
        self._paused = False
        self._ab_state = "off"

        if self.is_running() and not geo_changed:
            if self._send_ipc(["loadfile", clean, "replace"]):
                self._send_ipc(["set_property", "pause", False], timeout_sec=0.25)
                if not self._audio_only:
                    self.sync_geometry(x, y, w, h)
                return True, f"Loaded: {clean}"
            self.cleanup()
        elif self.is_running() and geo_changed:
            self.cleanup()

        args = self._build_launch_args(clean, x, y, w, h, audio_only=self._audio_only)
        env = os.environ.copy()
        extra_dirs = [str(self.mpv_path.parent)]
        if self.ytdlp_path is not None and self.ytdlp_path.parent != self.mpv_path.parent:
            extra_dirs.append(str(self.ytdlp_path.parent))
        env["PATH"] = os.pathsep.join(extra_dirs) + os.pathsep + env.get("PATH", "")
        kwargs: dict[str, Any] = {
            "cwd": str(self.mpv_path.parent),
            "env": env,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **kwargs,
            )
            return True, f"Streaming via mpv: {clean}"
        except OSError as exc:
            self._proc = None
            return False, f"Failed to launch mpv: {exc}"

    # Backwards-compatible alias
    load_and_play = load

    def play(self) -> None:
        if self.is_running():
            self._paused = False
            self._send_ipc(["set_property", "pause", False], timeout_sec=0.25)

    def pause(self) -> None:
        if self.is_running():
            self._paused = True
            self._send_ipc(["set_property", "pause", True], timeout_sec=0.25)

    def toggle_pause(self) -> bool:
        if not self.is_running():
            return False
        if self._paused:
            self.play()
        else:
            self.pause()
        return self._paused

    def stop(self) -> None:
        self.cleanup()

    def seek(self, sec: float) -> None:
        if self.is_running():
            self._send_ipc(["seek", max(0.0, float(sec)), "absolute"], timeout_sec=0.25)

    def set_volume(self, vol: float) -> None:
        """Accept 0.0..1.0 (or 0..100 if > 1.0) and forward to mpv."""
        v = float(vol)
        pct = v * 100.0 if v <= 1.0 else v
        self._volume_pct = max(0.0, min(100.0, pct))
        if self.is_running():
            self._send_ipc(["set_property", "volume", self._volume_pct], timeout_sec=0.2)

    def set_mute(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self.is_running():
            self._send_ipc(["set_property", "mute", self._muted], timeout_sec=0.2)

    def set_loudnorm(self, enabled: bool) -> bool:
        """Toggle mpv's built-in loudnorm audio filter (--af=loudnorm) via IPC."""
        self._loudnorm = bool(enabled)
        if self.is_running():
            self._send_ipc(
                ["set_property", "af", "loudnorm" if self._loudnorm else ""],
                timeout_sec=0.25,
            )
        return self._loudnorm

    def set_speed(self, speed: float) -> float:
        """Set mpv playback speed (0.25x .. 4.0x) via IPC."""
        self._speed = max(0.25, min(4.0, float(speed)))
        if self.is_running():
            self._send_ipc(["set_property", "speed", self._speed], timeout_sec=0.25)
        return self._speed

    def ab_loop_state(self) -> str:
        return self._ab_state

    def cycle_ab_loop(self) -> str:
        """Cycle mpv A-B loop state: off -> a (Set A) -> ab (Set B) -> off (Clear)."""
        if not self.is_running():
            self._ab_state = "off"
            return self._ab_state
        ok = self._send_ipc(["ab-loop"], timeout_sec=0.25)
        if ok:
            if self._ab_state == "off":
                self._ab_state = "a"
            elif self._ab_state == "a":
                self._ab_state = "ab"
            else:
                self._ab_state = "off"
        return self._ab_state

    def clear_ab_loop(self) -> None:
        self._ab_state = "off"
        if self.is_running():
            self._send_ipc(["set_property", "ab-loop-a", "no"], timeout_sec=0.2)
            self._send_ipc(["set_property", "ab-loop-b", "no"], timeout_sec=0.2)

    # --- Queue & .m3u Playlist Builder IPC ---

    def append(
        self,
        url: str,
        audio_only: bool = False,
        x: int = 0,
        y: int = 0,
        w: int = 640,
        h: int = 360,
    ) -> tuple[bool, str]:
        """Append a URL or file to the live mpv queue, or start mpv if idle."""
        clean = str(url or "").strip()
        if not clean:
            return False, "Enter a video/audio URL or choose a file to queue."
        if not self.is_running():
            return self.load(clean, audio_only=audio_only, x=x, y=y, w=w, h=h)
        ok = bool(self._send_ipc(["loadfile", clean, "append-play"], timeout_sec=0.5))
        if ok:
            return True, f"Queued: {clean}"
        return False, "Failed to append item to mpv queue."

    def get_playlist(self) -> list[dict[str, Any]]:
        """Query mpv's active playlist via JSON IPC."""
        if not self.is_running():
            return []
        raw = self._send_ipc(["get_property", "playlist"], timeout_sec=0.35, expect_reply=True)
        if not isinstance(raw, list):
            return []
        out: list[dict[str, Any]] = []
        for idx, item in enumerate(raw):
            if not isinstance(item, dict):
                continue
            fn = str(item.get("filename") or "")
            title = str(item.get("title") or "").strip()
            out.append(
                {
                    "index": idx,
                    "filename": fn,
                    "title": title or Path(fn).name or fn,
                    "current": bool(item.get("current", False)),
                    "playing": bool(item.get("playing", False)),
                }
            )
        return out

    def playlist_play_index(self, index: int) -> bool:
        if not self.is_running():
            return False
        ok = bool(self._send_ipc(["set_property", "playlist-pos", int(index)], timeout_sec=0.3))
        if ok:
            self._paused = False
            self._send_ipc(["set_property", "pause", False], timeout_sec=0.2)
        return ok

    def playlist_move_up(self, index: int) -> bool:
        if not self.is_running() or index <= 0:
            return False
        return bool(self._send_ipc(["playlist-move", int(index), int(index) - 1], timeout_sec=0.3))

    def playlist_move_down(self, index: int, total_count: int) -> bool:
        if not self.is_running() or index < 0 or index >= total_count - 1:
            return False
        return bool(self._send_ipc(["playlist-move", int(index), int(index) + 2], timeout_sec=0.3))

    def playlist_remove(self, index: int) -> bool:
        if not self.is_running() or index < 0:
            return False
        return bool(self._send_ipc(["playlist-remove", int(index)], timeout_sec=0.3))

    def playlist_shuffle(self) -> bool:
        if not self.is_running():
            return False
        return bool(self._send_ipc(["playlist-shuffle"], timeout_sec=0.3))

    def playlist_clear(self) -> bool:
        if not self.is_running():
            return False
        return bool(self._send_ipc(["playlist-clear"], timeout_sec=0.3))

    def set_loop_playlist(self, enabled: bool) -> bool:
        self._loop_playlist = bool(enabled)
        if self.is_running():
            self._send_ipc(
                ["set_property", "loop-playlist", "inf" if self._loop_playlist else "no"],
                timeout_sec=0.25,
            )
        return self._loop_playlist

    def save_m3u(self, path: Path, items: list[str] | None = None) -> tuple[bool, str]:
        """Export current mpv queue (or explicit list) to a portable .m3u file."""
        entries = list(items) if items is not None else [it["filename"] for it in self.get_playlist() if it.get("filename")]
        if not entries:
            return False, "Queue is empty — nothing to save."
        target_path = Path(path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        lines = ["#EXTM3U"]
        media_dir = (self.app_root / "media").resolve() if self.app_root is not None else None
        for entry in entries:
            s = str(entry).strip()
            if not s:
                continue
            if not is_web_url(s) and media_dir is not None:
                try:
                    rel = Path(s).resolve().relative_to(media_dir)
                    s = (Path("media") / rel).as_posix()
                except Exception:
                    pass
            lines.append(s)
        try:
            target_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return True, f"Saved {len(lines) - 1} item(s) to {target_path.name}"
        except OSError as exc:
            return False, f"Failed saving playlist: {exc}"

    def load_m3u(
        self,
        path: Path,
        audio_only: bool = False,
        x: int = 0,
        y: int = 0,
        w: int = 640,
        h: int = 360,
    ) -> tuple[bool, str]:
        """Load a .m3u / .m3u8 playlist into mpv."""
        src = Path(path)
        if not src.is_file():
            return False, f"Playlist not found: {src.name}"
        entries: list[str] = []
        try:
            raw_lines = src.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError as exc:
            return False, f"Failed reading playlist: {exc}"
        for line in raw_lines:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if not is_web_url(s):
                p = Path(s)
                if not p.is_absolute():
                    if self.app_root is not None and (self.app_root / p).exists():
                        s = str((self.app_root / p).resolve())
                    elif (src.parent / p).exists():
                        s = str((src.parent / p).resolve())
            entries.append(s)
        if not entries:
            return False, f"No playable entries in {src.name}"

        ok, msg = self.load(entries[0], audio_only=audio_only, x=x, y=y, w=w, h=h)
        if not ok:
            return False, msg
        for idx, entry in enumerate(entries[1:]):
            self._send_ipc(
                ["loadfile", entry, "append-play"],
                timeout_sec=1.5 if idx == 0 else 0.4,
            )
        return True, f"Loaded {len(entries)} item(s) from {src.name}"

    def get_position(self) -> float:
        if not self.is_running():
            return 0.0
        val = self._send_ipc(["get_property", "time-pos"], timeout_sec=0.12, expect_reply=True)
        try:
            return max(0.0, float(val)) if val is not None else 0.0
        except (TypeError, ValueError):
            return 0.0

    def get_duration(self) -> float:
        if not self.is_running():
            return 0.0
        val = self._send_ipc(["get_property", "duration"], timeout_sec=0.12, expect_reply=True)
        try:
            return max(0.0, float(val)) if val is not None else 0.0
        except (TypeError, ValueError):
            return 0.0

    def sync_geometry(self, x: int, y: int, w: int, h: int) -> None:
        self._last_geo = (int(x), int(y), max(16, int(w)), max(16, int(h)))
        if self.is_running() and not self._audio_only:
            gx, gy, gw, gh = self._last_geo
            self._send_ipc(["set_property", "geometry", f"{gw}x{gh}+{gx}+{gy}"], timeout_sec=0.2)

    def cleanup(self) -> None:
        proc = self._proc
        if proc is None:
            return
        if proc.poll() is None:
            self._send_ipc(["quit"], timeout_sec=0.25)
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if self._platform != "win32":
            try:
                os.unlink(self._pipe_name)
            except OSError:
                pass
        self._proc = None
        self._paused = False
        self._ab_state = "off"
        self._current_target = ""

    close = cleanup
