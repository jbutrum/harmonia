"""Centralized portable loader and cache for Harmonia's verified Mythic Asset Pack."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap

ICO_SIZES: tuple[tuple[int, int], ...] = (
    (16, 16),
    (24, 24),
    (32, 32),
    (48, 48),
    (64, 64),
    (128, 128),
    (256, 256),
)

ASSET_ROLE_DESCRIPTIONS: dict[str, tuple[str, str]] = {
    "emblem": (
        "App / Window / Taskbar / Tray / .exe icon, Header badge, About hero",
        "Optional Standby / Idle Emblem (dvLED-safe #000000 or alpha)",
    ),
    "stage_1": (
        "Mythic Stage I (Ismenia) chip, About pillar 1 (Hesiod)",
        "None by default (native 60 fps QPainter raw waveform)",
    ),
    "stage_2": (
        "Mythic Stage II (Five Sparti) chip, Easy Mood 1, Pro Visualizer badge, About pillar 2",
        "None by default (native 60 fps QPainter 5 pillars)",
    ),
    "stage_3": (
        "Mythic Stage III (Concord) chip, Easy Mood 3, Pro dvLED/Display badge, About pillar 3",
        "None by default (native 60 fps QPainter mirrored curves)",
    ),
    "stage_4": (
        "Mythic Stage IV (Amphisbaena) chip, Easy Mood 4, About pillar 4",
        "None by default (native 60 fps QPainter overload ring)",
    ),
    "stage_5": (
        "Mythic Stage V (Elysium) chip, Easy Mood 2, About pillar 5",
        "None by default (native 60 fps QPainter twin coils)",
    ),
}


def get_assets_root(app_root: Path | None = None) -> Path:
    """Resolve Harmonia's read-only assets/ directory in both frozen PyInstaller and source runs."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            cand = Path(meipass) / "assets"
            if cand.is_dir():
                return cand
        return Path(sys.executable).resolve().parent / "_internal" / "assets"
    root = app_root if app_root is not None else Path(__file__).resolve().parent.parent
    return Path(root) / "assets"


def ensure_runtime_manifest(pack_dir: Path) -> Path:
    """Write a clean, relative-path runtime_manifest.json with zero raw_candidates or drive paths."""
    src_manifest = pack_dir / "manifest.json"
    out_manifest = pack_dir / "runtime_manifest.json"

    assets_out: list[dict[str, Any]] = []
    palette: dict[str, str] = {
        "gold": "#D4AF37",
        "crimson": "#C83E3B",
        "emerald": "#2E8B57",
        "slate": "#CBD5E1",
    }
    dvled_floor = "#000000"

    if src_manifest.is_file():
        try:
            raw = json.loads(src_manifest.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                if isinstance(raw.get("palette"), dict):
                    palette = {str(k): str(v) for k, v in raw["palette"].items()}
                dvled_floor = str(raw.get("dvled_floor") or "#000000")
                for item in raw.get("assets", []):
                    if not isinstance(item, dict):
                        continue
                    sid = item.get("stage_id")
                    logical = "emblem" if sid is None else f"stage_{int(sid)}"
                    alpha_name = Path(str(item.get("ui_alpha_path") or "").replace("\\", "/")).name
                    black_name = Path(str(item.get("dvled_black_path") or "").replace("\\", "/")).name
                    dims = item.get("dimensions")
                    entry: dict[str, Any] = {
                        "key": logical,
                        "stage_id": None if sid is None else int(sid),
                        "source_slide": item.get("source_slide"),
                        "ui_alpha_file": alpha_name,
                        "dvled_black_file": black_name,
                    }
                    if isinstance(dims, list) and len(dims) == 2:
                        entry["dimensions"] = [int(dims[0]), int(dims[1])]
                    assets_out.append(entry)
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            pass

    payload: dict[str, Any] = {
        "version": 1,
        "path_base": "manifest directory",
        "dvled_floor": dvled_floor,
        "palette": palette,
        "ico_file": "harmonia.ico",
        "assets": assets_out,
    }
    out_manifest.parent.mkdir(parents=True, exist_ok=True)
    out_manifest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return out_manifest


def generate_emblem_ico(pack_dir: Path, force: bool = False) -> Path | None:
    """Generate a multi-size harmonia.ico (16..256 px) from slide 10's emblem PNG via Pillow."""
    ico_path = pack_dir / "harmonia.ico"
    if ico_path.is_file() and not force:
        return ico_path
    src_png = pack_dir / "harmonia_emblem_alpha.png"
    if not src_png.is_file():
        return None
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(src_png) as im:
            rgba = im.convert("RGBA")
            # Keep crisp square canvas with zero stretch
            w, h = rgba.size
            side = max(w, h)
            if w != h:
                sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
                sq.paste(rgba, ((side - w) // 2, (side - h) // 2))
                rgba = sq
            rgba.save(ico_path, format="ICO", sizes=list(ICO_SIZES))
        return ico_path if ico_path.is_file() else None
    except Exception:
        return None


class MythicAssetLoader:
    """Cached, portable loader for the 12 verified delivery PNGs + multi-size harmonia.ico."""

    def __init__(self, app_root: Path | None = None, pack_dir: Path | None = None) -> None:
        self.assets_root = get_assets_root(app_root)
        self.pack_dir = Path(pack_dir) if pack_dir is not None else (self.assets_root / "mythic_pack")
        self._entries: dict[str, dict[str, Any]] = {}
        self._ico_file: str = "harmonia.ico"
        self._raw_img_cache: dict[str, QImage] = {}
        self._scaled_pix_cache: dict[tuple[str, str, int], QPixmap] = {}
        self._icon_cache: dict[tuple[str, str], QIcon] = {}
        self._load_manifest()

    def _load_manifest(self) -> None:
        self._entries.clear()
        rt_path = self.pack_dir / "runtime_manifest.json"
        fb_path = self.pack_dir / "manifest.json"
        target = rt_path if rt_path.is_file() else fb_path
        if not target.is_file():
            return
        try:
            raw = json.loads(target.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        self._ico_file = Path(str(raw.get("ico_file") or "harmonia.ico").replace("\\", "/")).name
        for item in raw.get("assets", []):
            if not isinstance(item, dict):
                continue
            sid = item.get("stage_id")
            key = str(item.get("key") or ("emblem" if sid is None else f"stage_{int(sid)}"))
            a_raw = item.get("ui_alpha_file") or item.get("ui_alpha_path") or ""
            b_raw = item.get("dvled_black_file") or item.get("dvled_black_path") or ""
            a_name = Path(str(a_raw).replace("\\", "/")).name
            b_name = Path(str(b_raw).replace("\\", "/")).name
            self._entries[key] = {
                "key": key,
                "stage_id": None if sid is None else int(sid),
                "source_slide": item.get("source_slide"),
                "alpha_name": a_name,
                "black_name": b_name,
                "alpha_path": (self.pack_dir / a_name) if a_name else None,
                "black_path": (self.pack_dir / b_name) if b_name else None,
            }

    def ico_path(self) -> Path | None:
        """Return multi-size harmonia.ico path if present, else fallback assets/harmonia.ico."""
        cand = self.pack_dir / self._ico_file
        if cand.is_file():
            return cand
        legacy = self.assets_root / "harmonia.ico"
        return legacy if legacy.is_file() else None

    def get_path(self, key: str, variant: str = "alpha") -> Path | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        p = entry.get("black_path" if variant == "black" else "alpha_path")
        if p is not None and Path(p).is_file():
            return Path(p)
        return None

    def get_image(self, key: str, variant: str = "alpha") -> QImage | None:
        p = self.get_path(key, variant)
        if p is None:
            return None
        sp = str(p)
        if sp not in self._raw_img_cache:
            img = QImage(sp)
            if img.isNull():
                return None
            self._raw_img_cache[sp] = img
        return self._raw_img_cache[sp]

    def get_pixmap(self, key: str, size_px: int | None = None, variant: str = "alpha") -> QPixmap:
        px = max(0, int(size_px or 0))
        cache_key = (key, variant, px)
        if cache_key in self._scaled_pix_cache:
            return self._scaled_pix_cache[cache_key]
        img = self.get_image(key, variant)
        if img is None or img.isNull():
            return QPixmap()
        pm = QPixmap.fromImage(img)
        if px > 0 and (pm.width() != px or pm.height() != px):
            pm = pm.scaled(
                px,
                px,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self._scaled_pix_cache[cache_key] = pm
        return pm

    def get_icon(self, key: str, variant: str = "alpha") -> QIcon:
        cache_key = (key, variant)
        if cache_key in self._icon_cache:
            return self._icon_cache[cache_key]
        pm = self.get_pixmap(key, size_px=0, variant=variant)
        if pm.isNull():
            return QIcon()
        ico = QIcon(pm)
        self._icon_cache[cache_key] = ico
        return ico

    def as_legacy_pack_dict(self) -> dict[str, Any]:
        """Return dict shape compatible with legacy mythic_pack callers."""
        stages: dict[int, dict[str, Path | None]] = {}
        for sid in range(1, 6):
            stages[sid] = {
                "alpha": self.get_path(f"stage_{sid}", "alpha"),
                "black": self.get_path(f"stage_{sid}", "black"),
            }
        return {
            "emblem_alpha": self.get_path("emblem", "alpha"),
            "emblem_black": self.get_path("emblem", "black"),
            "stages": stages,
        }

    def mapping_table(self) -> list[dict[str, str]]:
        """Return exact filename -> UI / OutputWindow role mapping derived from manifest."""
        rows: list[dict[str, str]] = []
        for key in ("emblem", "stage_1", "stage_2", "stage_3", "stage_4", "stage_5"):
            entry = self._entries.get(key)
            if not entry:
                continue
            ui_role, out_role = ASSET_ROLE_DESCRIPTIONS.get(key, ("UI accent", "None by default"))
            rows.append(
                {
                    "key": key,
                    "slide": str(entry.get("source_slide") or ""),
                    "alpha_file": entry["alpha_name"],
                    "black_file": entry["black_name"],
                    "ui_role": ui_role,
                    "output_role": out_role,
                }
            )
        return rows


_SINGLETON_LOADER: MythicAssetLoader | None = None


def get_asset_loader(app_root: Path | None = None) -> MythicAssetLoader:
    """Return the process-wide cached MythicAssetLoader."""
    global _SINGLETON_LOADER
    if _SINGLETON_LOADER is None:
        _SINGLETON_LOADER = MythicAssetLoader(app_root=app_root)
    return _SINGLETON_LOADER
