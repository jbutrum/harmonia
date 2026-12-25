"""Optional, isolated libprojectM-4.1.8 MilkDrop (.milk) backend via ctypes + OpenGL."""

from __future__ import annotations

import ctypes
from pathlib import Path
import random
import shutil
import sys
from typing import Any

import numpy as np
from PySide6.QtCore import QTimer, Qt
from PySide6.QtOpenGL import QOpenGLWindow

from app.platform_paths import MAC_LIBRARY_DIRS, helper_folder_label, helper_roots, projectm_library_names

PROJECTM_MONO = 1
PROJECTM_STEREO = 2


def discover_projectm_dll(app_root: Path | None = None, platform: str | None = None) -> Path | None:
    """Locate the projectM library in bin/, bin/libprojectM-4.1.8/** or PATH (and Homebrew on a Mac)."""
    platform = platform or sys.platform
    names = projectm_library_names(platform)
    candidates: list[Path] = []
    if app_root is not None:
        for root in helper_roots(app_root, platform):
            candidates.extend(root / "bin" / name for name in names)
            pm_dir = root / "bin" / "libprojectM-4.1.8"
            candidates.extend(pm_dir / name for name in names)
            if pm_dir.is_dir():
                for name in names:
                    candidates.extend(pm_dir.rglob(name))
    for cand in candidates:
        if cand.is_file():
            return cand
    for name in names:
        which = shutil.which(name)
        if which:
            return Path(which)
    if platform == "darwin":
        for folder in MAC_LIBRARY_DIRS:
            for name in names:
                if (Path(folder) / name).is_file():
                    return Path(folder) / name
    return None


def discover_default_milk_folder(app_root: Path | None = None) -> Path | None:
    """Find a bundled .milk preset folder if present in .\\bin\\libprojectM-4.1.8\\presets."""
    if app_root is None:
        return None
    root = Path(app_root)
    for cand in (
        root / "bin" / "libprojectM-4.1.8" / "presets" / "presets-milkdrop-original-master" / "Milkdrop-Original",
        root / "bin" / "libprojectM-4.1.8" / "presets",
        root / "presets" / "milkdrop",
    ):
        if cand.is_dir():
            return cand
    return None


def scan_milk_presets(folder: str | Path | None) -> list[Path]:
    """Recursively scan a folder for .milk preset files."""
    if not folder:
        return []
    p = Path(folder)
    if not p.is_dir():
        return []
    try:
        items = [f for f in p.rglob("*.milk") if f.is_file()]
    except OSError:
        return []
    items.sort(key=lambda f: f.name.lower())
    return items


class ProjectMApi:
    """Lazy ctypes binding to libprojectM-4.1.8 C API."""

    def __init__(self, dll_path: Path) -> None:
        self.dll_path = Path(dll_path)
        if hasattr(ctypes, "CDLL"):
            try:
                import os
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(str(self.dll_path.parent))
            except Exception:
                pass
        lib = ctypes.CDLL(str(self.dll_path))
        self.lib = lib

        # projectM leaves GLEW setup to its host. A build linked to glew32.dll needs
        # glewInit() on the current GL context before projectm_create().
        glew_path = self.dll_path.parent / "glew32.dll"
        self.glew = ctypes.CDLL(str(glew_path)) if glew_path.is_file() else None

        lib.projectm_create.argtypes = []
        lib.projectm_create.restype = ctypes.c_void_p

        lib.projectm_destroy.argtypes = [ctypes.c_void_p]
        lib.projectm_destroy.restype = None

        lib.projectm_load_preset_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool]
        lib.projectm_load_preset_file.restype = None

        lib.projectm_pcm_add_float.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_uint,
            ctypes.c_int,
        ]
        lib.projectm_pcm_add_float.restype = None

        lib.projectm_opengl_render_frame.argtypes = [ctypes.c_void_p]
        lib.projectm_opengl_render_frame.restype = None

        lib.projectm_set_window_size.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
        lib.projectm_set_window_size.restype = None

        lib.projectm_set_soft_cut_duration.argtypes = [ctypes.c_void_p, ctypes.c_double]
        lib.projectm_set_soft_cut_duration.restype = None

        lib.projectm_set_preset_locked.argtypes = [ctypes.c_void_p, ctypes.c_bool]
        lib.projectm_set_preset_locked.restype = None

        lib.projectm_set_fps.argtypes = [ctypes.c_void_p, ctypes.c_int32]
        lib.projectm_set_fps.restype = None

    def init_gl(self) -> bool:
        """Initialize GLEW for the current GL context."""
        if self.glew is None:
            return True
        ctypes.c_ubyte.in_dll(self.glew, "glewExperimental").value = 1
        return self.glew.glewInit() == 0


class ProjectMBackdropWindow(QOpenGLWindow):
    """Borderless OpenGL window rendering libprojectM behind Harmonia's transparent overlay.

    A QOpenGLWindow, not a QOpenGLWidget: projectM 4.1 draws to framebuffer 0,
    which a widget never shows.
    """

    def __init__(self, api: ProjectMApi) -> None:
        super().__init__()
        self._api = api
        self._handle: int | None = None
        self._pending_preset: str | None = None
        self._soft_cut_sec: float = 3.0
        self._fps: int = 60
        self._locked: bool = False
        self.setFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setTitle("Harmonia MilkDrop Backdrop")

    def _pixels(self, w: int, h: int) -> tuple[int, int]:
        ratio = self.devicePixelRatio()
        return max(16, round(w * ratio)), max(16, round(h * ratio))

    def initializeGL(self) -> None:
        if not self._api.init_gl():
            return
        self._handle = self._api.lib.projectm_create()
        if self._handle:
            self._api.lib.projectm_set_window_size(self._handle, *self._pixels(self.width(), self.height()))
            self._api.lib.projectm_set_soft_cut_duration(self._handle, float(self._soft_cut_sec))
            self._api.lib.projectm_set_fps(self._handle, int(self._fps))
            self._api.lib.projectm_set_preset_locked(self._handle, bool(self._locked))
            if self._pending_preset:
                self._api.lib.projectm_load_preset_file(
                    self._handle, self._pending_preset.encode("utf-8"), True
                )

    def resizeGL(self, w: int, h: int) -> None:
        if self._handle:
            self._api.lib.projectm_set_window_size(self._handle, *self._pixels(int(w), int(h)))

    def paintGL(self) -> None:
        if self._handle:
            self._api.lib.projectm_opengl_render_frame(self._handle)

    def load_preset(self, path: str, smooth: bool = True) -> None:
        self._pending_preset = path
        if self._handle:
            self._api.lib.projectm_load_preset_file(self._handle, path.encode("utf-8"), bool(smooth))

    def set_soft_cut(self, sec: float) -> None:
        self._soft_cut_sec = max(0.0, float(sec))
        if self._handle:
            self._api.lib.projectm_set_soft_cut_duration(self._handle, self._soft_cut_sec)

    def set_fps(self, fps: int) -> None:
        self._fps = max(15, int(fps))
        if self._handle:
            self._api.lib.projectm_set_fps(self._handle, self._fps)

    def set_locked(self, locked: bool) -> None:
        self._locked = bool(locked)
        if self._handle:
            self._api.lib.projectm_set_preset_locked(self._handle, self._locked)

    def feed_pcm(self, samples: np.ndarray) -> None:
        if not self._handle or samples is None or samples.size == 0:
            return
        arr = np.ascontiguousarray(np.clip(samples, -1.0, 1.0), dtype=np.float32)
        ptr = arr.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        self._api.lib.projectm_pcm_add_float(self._handle, ptr, int(arr.size), PROJECTM_MONO)

    def cleanup(self) -> None:
        if self._handle:
            try:
                self.makeCurrent()
                self._api.lib.projectm_destroy(self._handle)
                self.doneCurrent()
            except Exception:
                pass
            self._handle = None
        self.close()


class ProjectMController:
    """High-level optional MilkDrop (.milk) preset manager & OpenGL lifecycle controller."""

    def __init__(self, app_root: Path | None = None) -> None:
        self.app_root = Path(app_root) if app_root is not None else None
        self._api: ProjectMApi | None = None
        self._window: ProjectMBackdropWindow | None = None
        self.presets: list[Path] = []
        self.current_index: int = 0
        self.active: bool = False
        self._last_error: str = ""
        self._timer = QTimer()
        self._timer.timeout.connect(self._on_render_tick)
        self._auto_timer = QTimer()
        self._auto_timer.timeout.connect(self.next_preset)
        self._fps: int = 60

    def refresh_presets(self, folder: str | Path | None) -> list[Path]:
        target = Path(folder) if folder else discover_default_milk_folder(self.app_root)
        self.presets = scan_milk_presets(target)
        if self.current_index >= len(self.presets):
            self.current_index = 0
        return self.presets

    def dll_path(self) -> Path | None:
        return discover_projectm_dll(self.app_root)

    def status_summary(self) -> str:
        dll = self.dll_path()
        n = len(self.presets)
        if dll is None:
            where = f"{helper_folder_label()}libprojectM-4.1.8"
            return f"{projectm_library_names()[0]} not found in {where} ({n} .milk presets indexed)"
        if n == 0:
            return f"projectM-4 ready ({dll.name}) — choose a .milk preset folder"
        cur = self.presets[self.current_index].name if 0 <= self.current_index < n else ""
        state = "Active" if self.active else "Ready"
        return f"{state}: {cur} ({self.current_index + 1}/{n})"

    def ensure_started(self, x: int, y: int, w: int, h: int, fps: int = 60, soft_cut: float = 3.0, locked: bool = False) -> tuple[bool, str]:
        dll = self.dll_path()
        if dll is None:
            self._last_error = (
                f"{projectm_library_names()[0]} not found in {helper_folder_label()}libprojectM-4.1.8 or PATH."
            )
            return False, self._last_error
        try:
            if self._api is None:
                self._api = ProjectMApi(dll)
            if self._window is None:
                self._window = ProjectMBackdropWindow(self._api)
            self._window.set_soft_cut(soft_cut)
            self._window.set_fps(fps)
            self._window.set_locked(locked)
            self._window.setGeometry(int(x), int(y), max(64, int(w)), max(64, int(h)))
            self._window.show()
            self.active = True
            self._fps = max(15, int(fps))
            self._timer.start(max(8, int(round(1000.0 / self._fps))))
            if self.presets:
                self._window.load_preset(str(self.presets[self.current_index]), smooth=True)
            return True, self.status_summary()
        except Exception as exc:
            self._last_error = f"Failed starting projectM: {exc}"
            self.cleanup()
            return False, self._last_error

    def sync_bounds(self, x: int, y: int, w: int, h: int) -> None:
        if self._window is not None:
            self._window.setGeometry(int(x), int(y), max(64, int(w)), max(64, int(h)))

    def select_preset(self, index: int) -> str:
        if not self.presets:
            return ""
        self.current_index = int(index) % len(self.presets)
        p = self.presets[self.current_index]
        if self._window is not None:
            self._window.load_preset(str(p), smooth=True)
        return p.name

    def next_preset(self) -> str:
        return self.select_preset(self.current_index + 1)

    def prev_preset(self) -> str:
        return self.select_preset(self.current_index - 1)

    def random_preset(self) -> str:
        if len(self.presets) <= 1:
            return self.select_preset(0)
        return self.select_preset(random.randrange(len(self.presets)))

    def set_locked(self, locked: bool) -> None:
        if self._window is not None:
            self._window.set_locked(locked)

    def set_soft_cut(self, sec: float) -> None:
        if self._window is not None:
            self._window.set_soft_cut(sec)

    def set_fps(self, fps: int) -> None:
        self._fps = max(15, int(fps))
        if self._window is not None:
            self._window.set_fps(self._fps)
        if self._timer.isActive():
            self._timer.start(max(8, int(round(1000.0 / self._fps))))

    def set_auto_advance(self, sec: int) -> None:
        if int(sec) > 0:
            self._auto_timer.start(int(sec) * 1000)
        else:
            self._auto_timer.stop()

    def feed_pcm(self, samples: np.ndarray) -> None:
        if self.active and self._window is not None:
            self._window.feed_pcm(samples)

    def _on_render_tick(self) -> None:
        if self.active and self._window is not None:
            self._window.update()

    def cleanup(self) -> None:
        self._timer.stop()
        self._auto_timer.stop()
        self.active = False
        if self._window is not None:
            self._window.cleanup()
            self._window = None

    close = cleanup
