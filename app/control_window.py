"""Live Audio VJ Console with pixel-exact dvLED preview and tabbed slider controls."""

from __future__ import annotations

import math
import os
from pathlib import Path
import random
import textwrap
import time
from typing import Any, Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.assets import MythicAssetLoader, get_asset_loader
from app.audio_loopback import LoopbackEngine, evaluate_signal_hint
from app.audio_player import LocalAudioPlayer, TrackPreloadWorker, has_pyav_support
from app.dsp import TEST_SIGNAL_LABELS, TEST_SIGNAL_MODES
from app.library import (
    LibraryScanWorker,
    MusicLibrary,
    NasProbeWorker,
    TrackRecord,
    extract_unc_host,
)
from app.lyrics import (
    LyricDocument,
    LyricLoadWorker,
    LyricSnapshot,
    get_sample_snapshot,
    load_manual_lyric_file,
)
from app.ontology import (
    CONTROL_LABELS,
    CONTROL_TOOLTIPS,
    HEADER_SUBTITLES,
    HEADER_TITLES,
    HEADER_TOOLTIP,
    HERO_SUBTITLE,
    HERO_TAGLINE,
    HESIOD_FOOTER,
    ONE_PAGER_CARDS,
    SECTIONS,
    STARTER_PRESET_META,
    TAB_TITLES,
    UI_LABEL_STYLES,
    UI_LABEL_STYLE_NAMES,
    WINDOW_TITLES,
    normalize_style,
    palette_display_name,
)
from app.output_window import (
    BlackCurtainWindow,
    OutputWindow,
    SimulatorWindow,
    recommended_max_bands,
)
from app.palettes import PALETTE_NAMES, palette_anchor_hexes, palette_anchor_hexes_7
from app.setup_wizard import QuickSetupWizard
from app.state import (
    BAR_SHAPES,
    BG_IMAGE_FITS,
    BG_IMAGE_FIT_LABELS,
    BG_MODES,
    BLACKOUT_MODES,
    BLACKOUT_MODE_LABELS,
    CLOCK_BEHAVIORS,
    CLOCK_BEHAVIOR_LABELS,
    CLOCK_STYLES,
    CLOCK_STYLE_LABELS,
    DEFAULT_DISPLAY_PROFILES,
    DEFAULT_LIBRARY_ROOTS,
    DVLED_PROFILES,
    FREQ_RANGE_PRESETS,
    INPUT_MODES,
    INPUT_MODE_LABELS,
    LIBRARY_AUDIO_EXTS,
    LYRIC_ANCHORS,
    LYRIC_BOX_MODES,
    LYRIC_CASES,
    LYRIC_DISPLAY_MODES,
    LYRIC_DISPLAY_MODE_LABELS,
    LYRIC_ROTATIONS,
    LYRIC_TRANSITIONS,
    LYRIC_WEIGHTS,
    RESPONSE_DIRECTIONS,
    RESPONSE_DIRECTION_LABELS,
    MYTHIC_STAGES,
    PEAK_EFFECTS,
    PEAK_EFFECT_LABELS,
    SCALE_MODES,
    STARTER_LOOKS,
    SUPPORTED_AUDIO_EXTS,
    UI_SCALE_LABELS,
    UI_SCALE_PRESETS,
    VISUAL_MODES,
    AppState,
    active_noise_gate_db,
    clamp_state,
    is_unc_path,
    load_mythic_pack_manifest,
    load_playlist,
    load_preset,
    normalize_track_path,
    list_bg_slideshow_images,
    read_preset_meta,
    save_playlist,
    save_preset,
    to_portable_asset_path,
    to_portable_track_path,
)



from app.ui.library_panel import LibraryPanelMixin
from app.ui.fader_window import FaderWindow
from app.ui.studio_panel import StudioPanelMixin
from app.ui.theme import _build_scaled_qss, _format_time, _paint_poster_art, _ui_metrics
from app.ui_skins import UI_SKIN_NAMES
from app.ui.widgets import (
    FlowLayout,
    LedPreviewWidget,
    LibraryFoldersDialog,
    LibraryTable,
    PlaylistTable,
    PosterArtCanvas,
    PresetCardWidget,
)
from backends.mpv_backend import MpvBackend, is_web_url
from visualizers.presets import PRESET_CATEGORIES


class ControlWindow(QWidget, StudioPanelMixin, LibraryPanelMixin):
    """Compact tabbed VJ console designed to sit outside the dvLED capture box."""

    def __init__(
        self,
        state: AppState,
        app_root: Path,
        player: LocalAudioPlayer,
        loopback: LoopbackEngine,
        output_window: OutputWindow,
        on_quit: Callable[[], None],
        library: MusicLibrary | None = None,
        logo_path: Path | None = None,
        black_curtain_window: BlackCurtainWindow | None = None,
        simulator_window: SimulatorWindow | None = None,
        mythic_pack: dict[str, Any] | None = None,
        asset_loader: MythicAssetLoader | None = None,
    ) -> None:
        super().__init__(None)
        self.state = state
        self.app_root = app_root
        self.media_dir = app_root / "media"
        self.playlists_dir = app_root / "playlists"
        self.presets_dir = app_root / "presets"
        self._asset_loader = asset_loader if asset_loader is not None else get_asset_loader(app_root)
        self._mythic_pack = (
            mythic_pack
            if mythic_pack is not None
            else self._asset_loader.as_legacy_pack_dict()
        )
        emblem_alpha = self._asset_loader.get_path("emblem", "alpha")
        default_logo = (
            emblem_alpha
            if (emblem_alpha is not None and emblem_alpha.exists())
            else (app_root / "assets" / "harmonia_logo.png")
        )
        self._logo_path = logo_path if logo_path is not None else default_logo

        self.player = player
        self.loopback = loopback
        self.output_window = output_window
        self.black_curtain_window = black_curtain_window
        self.simulator_window = simulator_window
        self.library = library if library is not None else MusicLibrary(app_root)
        self._on_quit = on_quit

        self._library_rows: list[TrackRecord] = []
        self._play_context: list[TrackRecord] = []
        self._current_track: TrackRecord | None = None
        self._current_index: int = -1
        self._queue: list[TrackRecord] = []
        self._tracks: list[Path] = []
        self._nas_statuses: dict[str, tuple[bool, str]] = {}

        self._scan_worker: LibraryScanWorker | None = None
        self._probe_worker: NasProbeWorker | None = None
        self._preload_worker: TrackPreloadWorker | None = None
        self._preload_gen: int = 0
        self._pending_track: TrackRecord | None = None
        self._prebuffer_worker: TrackPreloadWorker | None = None
        self._prebuffer_path: str = ""
        self._prebuffer_bytes: bytes | None = None
        self._prebuffer_requested_for: str = ""
        self._buffering: bool = False
        self._last_playback_notice: str = ""

        # Offline lyric engine state (Studio Mode)
        self._lyric_doc: LyricDocument | None = None
        self._lyric_manual_override: bool = False
        self._lyric_load_gen: int = 0
        self._lyric_worker: LyricLoadWorker | None = None
        self._preview_sample_lyrics: bool = False
        self._classic_browser: Any = None
        self._cover_art_cache: dict[str, Any] = {}
        self.video_backend = MpvBackend(app_root=app_root)
        self._active_playback_backend: str = "local"

        self._seeking: bool = False
        self._updating_ui: bool = False
        self._force_quit: bool = False
        self._last_above_gate_time: float = 0.0
        self._meter_db_smooth: float = -60.0
        self._active_preset_slot: int | None = None
        self._mic_cal_samples: list[float] = []
        self._mic_cal_timer: QTimer | None = None

        self._mode_buttons: dict[str, QPushButton] = {}
        self._mythic_stage_btns: dict[int, QPushButton] = {}
        self._active_mythic_slot: int = 0
        self._stage_cycle_last_t: float = time.monotonic()
        self._shape_buttons: dict[str, QPushButton] = {}
        self._color_swatch_btns: dict[str, QPushButton] = {}
        self._scale_buttons: dict[str, QPushButton] = {}
        self._preset_recall_btns: dict[int, QPushButton] = {}
        self._preset_cards: dict[int, PresetCardWidget] = {}
        self._easy_mood_cards: dict[int, PresetCardWidget] = {}
        self._easy_mood_btns: dict[int, QPushButton] = {}
        self._audio_expanded: bool = not bool(self.state.setup_completed)
        self._easy_shape_btns: dict[str, QPushButton] = {}
        self._easy_swatch_btns: dict[str, QPushButton] = {}
        self._st_anchor_btns: dict[str, QPushButton] = {}
        self._st_rot_btns: dict[int, QPushButton] = {}
        self._st_color_btns: dict[str, QPushButton] = {}
        self._slider_label_widgets: list[QLabel] = []
        self._slider_val_widgets: list[QLabel] = []
        self._band_quick_btns: list[QPushButton] = []
        self._metrics: dict[str, int] = _ui_metrics(self.state.ui_scale)
        self._fader_window: FaderWindow | None = None

        self.setWindowTitle(WINDOW_TITLES[normalize_style(state.ui_label_style)])
        self.setMinimumSize(680, 560)
        self.setAcceptDrops(True)
        self._apply_theme()
        self._build_ui()
        self._sync_controls_from_state()
        self.apply_ui_scale(self.state.ui_scale, resize_window=False)
        self.apply_ui_label_style(self.state.ui_label_style)
        self.apply_experience_mode(self.state.ui_experience_mode)
        self.refresh_audio_devices(refresh_pa=False)
        self.refresh_playback_devices()
        self.refresh_presets()
        self.refresh_display_profiles()
        self.refresh_monitors()
        self._sync_black_curtain()
        self.refresh_library_filters()
        self.refresh_library_view()
        self._update_nas_pill()
        self._position_below_output()
        self._update_audio_source_ui()

    def _apply_theme(self) -> None:
        self._metrics = _ui_metrics(self.state.ui_scale)
        self.setStyleSheet(_build_scaled_qss(self._metrics, self.state.ui_skin))
        if getattr(self, "_classic_browser", None) is not None:
            self._classic_browser.setStyleSheet(self.styleSheet())

    def _position_below_output(self) -> None:
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None
        s = float(self.state.ui_scale)
        if self.state.control_w > 0 and self.state.control_h > 0:
            win_w = self.state.control_w
            win_h = self.state.control_h
        else:
            win_w = int(round(980 * s))
            win_h = int(round(920 * s))
        if avail is not None:
            win_w = max(680, min(win_w, avail.width() - 32))
            win_h = max(560, min(win_h, avail.height() - 48))
        target_x = max(16, self.state.output_x + 24)
        target_y = max(self.state.output_y + self.state.output_h + 48, 40)
        if avail is not None:
            target_x = max(avail.left() + 12, min(target_x, avail.right() - win_w - 12))
            target_y = max(avail.top() + 12, min(target_y, avail.bottom() - win_h - 12))
        self._updating_ui = True
        try:
            self.setGeometry(int(target_x), int(target_y), int(win_w), int(win_h))
        finally:
            self._updating_ui = False

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self.isVisible() and not self._updating_ui:
            self.state.control_w = int(self.width())
            self.state.control_h = int(self.height())

    def apply_ui_scale(self, scale: float, resize_window: bool = True) -> None:
        """Dynamically rescale ControlWindow, Music Library, and dialogs without touching OutputWindow."""
        snapped = min(UI_SCALE_PRESETS, key=lambda p: abs(p - float(scale)))
        self.state.ui_scale = snapped
        m = _ui_metrics(snapped)
        self._metrics = m
        self.setStyleSheet(_build_scaled_qss(m, self.state.ui_skin))
        if self._fader_window is not None:
            self._fader_window.apply_scale(snapped)

        # Update logo pixmap & frame (via centralized MythicAssetLoader with fallback)
        self.lbl_logo.setFixedSize(m["logo_box"], m["logo_box"])
        emblem_pm = self._asset_loader.get_pixmap("emblem", size_px=m["logo_img"], variant="alpha")
        if emblem_pm.isNull() and self._logo_path.exists():
            raw_pm = QPixmap(str(self._logo_path))
            if not raw_pm.isNull():
                emblem_pm = raw_pm.scaled(
                    m["logo_img"],
                    m["logo_img"],
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
        if not emblem_pm.isNull():
            self.lbl_logo.setPixmap(emblem_pm)

        # Rescale Mythic Stage button icons, Easy mood icons, and subtle section header badges
        btn_icon_px = max(16, min(28, int(round(18 * snapped))))
        for slot, mb in self._mythic_stage_btns.items():
            ic = self._asset_loader.get_icon(f"stage_{slot}", "alpha")
            if not ic.isNull():
                mb.setIcon(ic)
                mb.setIconSize(QSize(btn_icon_px, btn_icon_px))
        mood_icon_px = max(18, min(32, int(round(20 * snapped))))
        mood_map = {1: "stage_2", 2: "stage_5", 3: "stage_3", 4: "stage_4"}
        for slot, mbtn in self._easy_mood_btns.items():
            mk = mood_map.get(slot)
            if mk:
                ic = self._asset_loader.get_icon(mk, "alpha")
                if not ic.isNull():
                    mbtn.setIcon(ic)
                    mbtn.setIconSize(QSize(mood_icon_px, mood_icon_px))
        sec_icon_px = max(16, min(28, int(round(18 * snapped))))
        for lbl_w, asset_k in (
            (self.lbl_viz_icon, "stage_2"),
            (self.lbl_disp_icon, "stage_3"),
        ):
            sp_pm = self._asset_loader.get_pixmap(asset_k, size_px=sec_icon_px, variant="alpha")
            if not sp_pm.isNull():
                lbl_w.setFixedSize(sec_icon_px + 2, sec_icon_px + 2)
                lbl_w.setPixmap(sp_pm)
                lbl_w.setVisible(True)
            else:
                lbl_w.setVisible(False)

        # Header & meter sizing
        self.cmb_ui_scale.setFixedWidth(m["scale_hdr_w"])
        self.cmb_ui_skin.setFixedWidth(int(round(150 * snapped)))
        self.cmb_label_style.setFixedWidth(m["combo_hdr_w"])
        self.btn_about.setFixedWidth(m["about_btn_w"])
        self.btn_quick_setup.setMinimumWidth(int(round(84 * self.state.ui_scale)))
        self.btn_exp_easy.setMinimumWidth(int(round(46 * self.state.ui_scale)))
        self.btn_exp_studio.setMinimumWidth(int(round(54 * self.state.ui_scale)))
        self.btn_exp_pro.setMinimumWidth(int(round(42 * self.state.ui_scale)))
        # --- Shared Live Strip (always visible across Easy, Studio, and Pro) ---
        self.led_preview.set_scale_metrics(max(64, int(round(72 * snapped))), max(84, int(round(94 * snapped))))
        self.signal_meter.setFixedWidth(max(100, int(round(115 * snapped))))
        self.lbl_meter_db.setMinimumWidth(m["db_lbl_w"])
        self.sld_noise_gate.setFixedWidth(m["gate_sld_w"])
        self.lbl_noise_gate.setMinimumWidth(m["gate_lbl_w"])
        self.btn_diag.setMinimumWidth(m["diag_btn_w"])
        self.lbl_time.setMinimumWidth(m["time_lbl_w"])
        self.vol_slider.setFixedWidth(m["vol_sld_w"])
        self.lbl_vol.setMinimumWidth(m["vol_lbl_w"])
        self.easy_lbl_dimmer.setMinimumWidth(m["slider_val_w"])
        self.easy_lbl_opacity.setMinimumWidth(m["slider_val_w"])
        self.easy_lbl_sens.setMinimumWidth(m["slider_val_w"])

        for lbl in self._slider_label_widgets:
            lbl.setFixedWidth(m["slider_lbl_w"])
        for val in self._slider_val_widgets:
            val.setMinimumWidth(m["slider_val_w"])
        for qb in self._band_quick_btns:
            qb.setFixedSize(m["band_btn_w"], m["band_btn_h"])

        # Cards, Library table & queue
        for card in self._preset_cards.values():
            card.apply_scale(m)
        for card in self._easy_mood_cards.values():
            card.apply_scale(m)
        self.library_table.apply_scale(m)
        self.queue_list.setMaximumHeight(m["queue_h"])

        # Keep scale combo synced without recursion
        self._updating_ui = True
        try:
            idx = self.cmb_ui_scale.findData(snapped)
            if idx >= 0:
                self.cmb_ui_scale.setCurrentIndex(idx)
        finally:
            self._updating_ui = False

        # Re-apply dynamic status colors & color swatches at the new font size
        self._update_audio_source_ui()
        self._update_nas_pill()
        self._refresh_color_swatches()

        if resize_window:
            screen = QGuiApplication.primaryScreen()
            avail = screen.availableGeometry() if screen else None
            tw = int(round(980 * snapped))
            th = int(round(920 * snapped))
            if avail is not None:
                tw = max(680, min(tw, avail.width() - 32))
                th = max(560, min(th, avail.height() - 48))
            self._updating_ui = True
            try:
                self.resize(tw, th)
                self.state.control_w = tw
                self.state.control_h = th
            finally:
                self._updating_ui = False

    def _on_ui_scale_combo_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        sc = self.cmb_ui_scale.itemData(idx)
        if sc is not None:
            self.apply_ui_scale(float(sc), resize_window=True)

    def _on_ui_skin_combo_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        skin = self.cmb_ui_skin.itemData(idx)
        if skin in UI_SKIN_NAMES:
            self.state.ui_skin = skin
            self._apply_theme()

    @staticmethod
    def _wrap_scroll(widget: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(widget)
        return sc

    def _add_slider_row(
        self,
        grid: QGridLayout,
        row: int,
        label_text: str,
        min_v: int,
        max_v: int,
        initial_text: str,
        on_change: Callable[[int], None],
    ) -> tuple[QSlider, QLabel]:
        lbl = QLabel(label_text)
        lbl.setFixedWidth(self._metrics["slider_lbl_w"])
        sld = QSlider(Qt.Orientation.Horizontal)
        sld.setRange(min_v, max_v)
        sld.valueChanged.connect(on_change)
        val = QLabel(initial_text)
        val.setObjectName("valReadout")
        val.setMinimumWidth(self._metrics["slider_val_w"])
        val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._slider_label_widgets.append(lbl)
        self._slider_val_widgets.append(val)
        grid.addWidget(lbl, row, 0)
        grid.addWidget(sld, row, 1)
        grid.addWidget(val, row, 2)
        return sld, val

    def _build_ui(self) -> None:
        m = self._metrics
        root = QVBoxLayout(self)
        root.setSpacing(m["row_space"])
        root.setContentsMargins(10, 6, 10, 6)

        # --- Daedalus Poster Header Bar (Logo, Tracked Wordmark, Eyebrow, Scale, Labels, ?) ---
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(2, 0, 2, 4)
        hdr_row.setSpacing(8)

        self.lbl_logo = QLabel()
        self.lbl_logo.setObjectName("logoWell")
        self.lbl_logo.setFixedSize(m["logo_box"], m["logo_box"])
        self.lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if self._logo_path.exists():
            pm = QPixmap(str(self._logo_path))
            if not pm.isNull():
                self.lbl_logo.setPixmap(
                    pm.scaled(
                        m["logo_img"],
                        m["logo_img"],
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        hdr_row.addWidget(self.lbl_logo)

        hdr_text = QVBoxLayout()
        hdr_text.setSpacing(2)
        self.lbl_hero_eyebrow = QLabel(HERO_TAGLINE)
        self.lbl_hero_eyebrow.setObjectName("headerEyebrow")
        self.lbl_hero_eyebrow.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_header_title = QLabel("HARMONIA")
        self.lbl_header_title.setObjectName("headerWordmark")
        self.lbl_header_title.setToolTip(HEADER_TOOLTIP)
        self.lbl_header_sub = QLabel("")
        self.lbl_header_sub.setObjectName("headerSub")
        self.lbl_header_sub.setToolTip(HEADER_TOOLTIP)
        hdr_text.addWidget(self.lbl_hero_eyebrow)
        hdr_text.addWidget(self.lbl_header_title)
        hdr_text.addWidget(self.lbl_header_sub)
        hdr_row.addLayout(hdr_text, 2)

        hdr_ctrl_w = QWidget()
        hdr_ctrl_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        hdr_ctrl = FlowLayout(hdr_ctrl_w, h_spacing=6, v_spacing=4)

        self.btn_quick_setup = QPushButton("Quick Setup")
        self.btn_quick_setup.setObjectName("compactBtn")
        self.btn_quick_setup.setToolTip("Open the 3-step guided setup wizard")
        self.btn_quick_setup.clicked.connect(self.open_quick_setup_wizard)
        hdr_ctrl.addWidget(self.btn_quick_setup)

        self.btn_faders = QPushButton("Faders")
        self.btn_faders.setObjectName("compactBtn")
        self.btn_faders.setToolTip("Open vertical visualizer controls in a separate window")
        self.btn_faders.clicked.connect(self.open_fader_window)
        hdr_ctrl.addWidget(self.btn_faders)

        self.btn_library = QPushButton("Library")
        self.btn_library.setObjectName("compactBtn")
        self.btn_library.setToolTip("Open the music library (Alt+L)")
        self.btn_library.clicked.connect(self.toggle_classic_browser)
        hdr_ctrl.addWidget(self.btn_library)

        exp_grp = QButtonGroup(self)
        exp_grp.setExclusive(True)
        self.btn_exp_easy = QPushButton("Easy")
        self.btn_exp_easy.setObjectName("compactBtn")
        self.btn_exp_easy.setCheckable(True)
        self.btn_exp_easy.setToolTip("Simple plug-and-play controls for schools, venues, and artists")
        self.btn_exp_easy.clicked.connect(lambda: self.apply_experience_mode("easy"))
        self.btn_exp_studio = QPushButton("Studio")
        self.btn_exp_studio.setObjectName("compactBtn")
        self.btn_exp_studio.setCheckable(True)
        self.btn_exp_studio.setToolTip("Studio Mode: offline synced lyric overlay, typography, layout, and preview")
        self.btn_exp_studio.clicked.connect(lambda: self.apply_experience_mode("studio"))
        self.btn_exp_pro = QPushButton("Pro")
        self.btn_exp_pro.setObjectName("compactBtn")
        self.btn_exp_pro.setCheckable(True)
        self.btn_exp_pro.setToolTip("Full engineer console: Hz range, Tilt, Gate, Diagnostics, Music Library, Greek labels")
        self.btn_exp_pro.clicked.connect(lambda: self.apply_experience_mode("pro"))
        exp_grp.addButton(self.btn_exp_easy)
        exp_grp.addButton(self.btn_exp_studio)
        exp_grp.addButton(self.btn_exp_pro)
        hdr_ctrl.addWidget(self.btn_exp_easy)
        hdr_ctrl.addWidget(self.btn_exp_studio)
        hdr_ctrl.addWidget(self.btn_exp_pro)

        lbl_scale_cap = QLabel("Scale:")
        lbl_scale_cap.setObjectName("mutedLabel")
        hdr_ctrl.addWidget(lbl_scale_cap)
        self.cmb_ui_scale = QComboBox()
        for sc in UI_SCALE_PRESETS:
            self.cmb_ui_scale.addItem(UI_SCALE_LABELS[sc], sc)
        self.cmb_ui_scale.setToolTip(
            "Scale ControlWindow UI only (100–175%). OutputWindow always stays 1:1 physical pixels."
        )
        self.cmb_ui_scale.setFixedWidth(m["scale_hdr_w"])
        self.cmb_ui_scale.currentIndexChanged.connect(self._on_ui_scale_combo_changed)
        hdr_ctrl.addWidget(self.cmb_ui_scale)

        lbl_skin_cap = QLabel("Skin:")
        lbl_skin_cap.setObjectName("mutedLabel")
        hdr_ctrl.addWidget(lbl_skin_cap)
        self.cmb_ui_skin = QComboBox()
        for skin, name in UI_SKIN_NAMES.items():
            self.cmb_ui_skin.addItem(name, skin)
        self.cmb_ui_skin.setToolTip("Change the control window appearance without changing the LED output")
        self.cmb_ui_skin.setFixedWidth(int(round(150 * self.state.ui_scale)))
        self.cmb_ui_skin.currentIndexChanged.connect(self._on_ui_skin_combo_changed)
        hdr_ctrl.addWidget(self.cmb_ui_skin)

        self.lbl_style_cap = QLabel("Labels:")
        self.lbl_style_cap.setObjectName("mutedLabel")
        hdr_ctrl.addWidget(self.lbl_style_cap)
        self.cmb_label_style = QComboBox()
        for sk in UI_LABEL_STYLES:
            self.cmb_label_style.addItem(UI_LABEL_STYLE_NAMES[sk], sk)
        self.cmb_label_style.currentIndexChanged.connect(self._on_label_style_combo_changed)
        self.cmb_label_style.setFixedWidth(m["combo_hdr_w"])
        hdr_ctrl.addWidget(self.cmb_label_style)

        self.btn_about = QPushButton("?")
        self.btn_about.setFixedWidth(m["about_btn_w"])
        self.btn_about.setToolTip("About Harmonia — Five Ontological Pillars")
        self.btn_about.clicked.connect(self._show_about_dialog)
        hdr_ctrl.addWidget(self.btn_about)
        hdr_row.addWidget(hdr_ctrl_w, 3)
        root.addLayout(hdr_row)

        # Hairline divider below header
        hdr_line = QFrame()
        hdr_line.setObjectName("hairline")
        hdr_line.setFrameShape(QFrame.Shape.HLine)
        root.addWidget(hdr_line)

        # --- Shared Live Strip (always visible in Easy, Studio, and Pro) ---
        self.live_strip = QFrame()
        self.live_strip.setObjectName("nowPlayingBar")
        self.live_strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ls_hbox = QHBoxLayout(self.live_strip)
        ls_hbox.setContentsMargins(8, 4, 8, 4)
        ls_hbox.setSpacing(10)

        pv_col = QVBoxLayout()
        pv_col.setSpacing(2)
        self.led_preview = LedPreviewWidget(self.output_window, draggable_lyrics=True)
        self.led_preview.setMinimumWidth(160)
        self.led_preview.offsetDragged.connect(self._on_studio_drag_offset)
        self.lbl_preview_info = QLabel("128 x 32 @ (0, 0)")
        self.lbl_preview_info.setObjectName("valReadout")
        self.lbl_preview_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pv_col.addWidget(self.led_preview)
        pv_col.addWidget(self.lbl_preview_info)
        ls_hbox.addLayout(pv_col, 3)

        ctrl_col = QVBoxLayout()
        ctrl_col.setSpacing(6)

        # Line 1: Live Signal Meter + Status + Collapsible Audio Setup button
        aud_line = QHBoxLayout()
        aud_line.setSpacing(8)
        self.signal_meter = QProgressBar()
        self.signal_meter.setObjectName("signalMeter")
        self.signal_meter.setRange(0, 100)
        self.signal_meter.setValue(0)
        self.signal_meter.setTextVisible(False)
        self.signal_meter.setMinimumWidth(68)
        self.signal_meter.setMaximumWidth(115)

        self.lbl_meter_db = QLabel("-inf dB")
        self.lbl_meter_db.setObjectName("valReadout")
        self.lbl_meter_db.setMinimumWidth(max(62, m["db_lbl_w"]))

        self.lbl_audio_status = QLabel("Idle")
        self.lbl_audio_status.setObjectName("statusBadge")
        self.lbl_audio_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.btn_stream_url = QPushButton("Stream URL...")
        self.btn_stream_url.setObjectName("compactBtn")
        self.btn_stream_url.setToolTip("Play a YouTube/web URL or video via mpv (or press Ctrl+V anytime)")
        self.btn_stream_url.clicked.connect(self._on_open_stream_url_dialog)

        self.btn_audio_expand = QPushButton("Audio Setup ▾" if not self._audio_expanded else "Audio Setup ▴")
        self.btn_audio_expand.setObjectName("compactBtn")
        self.btn_audio_expand.setCheckable(True)
        self.btn_audio_expand.setChecked(self._audio_expanded)
        self.btn_audio_expand.setToolTip("Show or collapse full audio input & noise gate settings")
        self.btn_audio_expand.toggled.connect(self._on_audio_expand_toggled)

        aud_line.addWidget(self.signal_meter)
        aud_line.addWidget(self.lbl_meter_db)
        aud_line.addWidget(self.lbl_audio_status, 1)
        aud_line.addWidget(self.btn_stream_url)
        aud_line.addWidget(self.btn_audio_expand)
        ctrl_col.addLayout(aud_line)

        # Line 2: Shared Show Safety Strip (Blackout, Freeze, Align Grid, Test Signal)
        fx_row = FlowLayout(h_spacing=6, v_spacing=4)
        self.btn_blackout = QPushButton("■ BLACKOUT")
        self.btn_blackout.setObjectName("blackoutBtn")
        self.btn_blackout.setCheckable(True)
        self.btn_blackout.setToolTip("Stop visuals [Space] — Fade Out (default) or Hard Cut; Ctrl+Shift+B = Instant E-Stop")
        self.btn_blackout.toggled.connect(self._on_blackout_toggled)

        self.btn_freeze = QPushButton("Freeze")
        self.btn_freeze.setObjectName("freezeBtn")
        self.btn_freeze.setCheckable(True)
        self.btn_freeze.setToolTip("Freeze / unfreeze visuals [F]")
        self.btn_freeze.toggled.connect(self._on_freeze_toggled)

        self.btn_align = QPushButton("Align Grid")
        self.btn_align.setObjectName("alignBtn")
        self.btn_align.setCheckable(True)
        self.btn_align.setToolTip("Toggle pixel alignment guide on the output wall")
        self.btn_align.toggled.connect(self._on_align_toggled)

        self.btn_redeploy_output = QPushButton("Redeploy Output")
        self.btn_redeploy_output.setObjectName("compactBtn")
        self.btn_redeploy_output.setToolTip(
            "Re-open and raise the visualizer output window at its saved (X, Y, W, H) without resetting calibration or Blackout"
        )
        self.btn_redeploy_output.clicked.connect(self.redeploy_output_window)

        self.btn_test_signal = QPushButton("Test")
        self.btn_test_signal.setObjectName("testBtn")
        self.btn_test_signal.setCheckable(True)
        self.btn_test_signal.setToolTip("Play a silent visual test signal to verify output framing")
        self.btn_test_signal.toggled.connect(self._on_pro_test_toggled)

        self.cmb_test_mode = QComboBox()
        for key in TEST_SIGNAL_MODES:
            self.cmb_test_mode.addItem(TEST_SIGNAL_LABELS[key], key)

        fx_row.addWidget(self.btn_blackout)
        fx_row.addWidget(self.btn_freeze)
        fx_row.addWidget(self.btn_align)
        fx_row.addWidget(self.btn_redeploy_output)
        fx_row.addWidget(self.btn_test_signal)
        fx_row.addWidget(self.cmb_test_mode)
        ctrl_col.addLayout(fx_row)

        # Line 3: shown only while the clock is covering the visuals (see _update_clock_warning)
        self.btn_clock_warning = QPushButton("")
        self.btn_clock_warning.setStyleSheet(
            "QPushButton { color: #F2B94B; background: #261E0F; border: 1px solid #F2B94B;"
            " border-radius: 6px; padding: 5px 10px; font-weight: 700; }"
            "QPushButton:hover, QPushButton:focus { background: #3A2D14; }"
        )
        self.btn_clock_warning.setToolTip("Set Clock to Off so the visuals show again")
        self.btn_clock_warning.clicked.connect(lambda: self._on_clock_behavior_changed("off"))
        self.btn_clock_warning.setVisible(False)
        ctrl_col.addWidget(self.btn_clock_warning)
        ls_hbox.addLayout(ctrl_col, 7)
        root.addWidget(self.live_strip)

        # Compatibility aliases so all mode panels & tests share the single live strip
        self.st_preview = self.led_preview
        self.st_lbl_preview_info = self.lbl_preview_info
        self.easy_meter = self.signal_meter
        self.easy_lbl_db = self.lbl_meter_db
        self.easy_btn_blackout = self.btn_blackout
        self.st_btn_blackout = self.btn_blackout
        self.easy_btn_freeze = self.btn_freeze
        self.st_btn_freeze = self.btn_freeze
        self.easy_btn_align = self.btn_align
        self.st_btn_align = self.btn_align
        self.easy_btn_test = self.btn_test_signal

        # Collapsible Audio Setup Panel (hidden after Quick Setup until expanded)
        self.src_group = QGroupBox("Live Audio Input")
        src_group = self.src_group
        src_vbox = QVBoxLayout(src_group)
        src_vbox.setContentsMargins(10, 6, 10, 6)
        src_vbox.setSpacing(5)
        self.lbl_sub_audio = QLabel("")
        self.lbl_sub_audio.setObjectName("sectionSub")
        self.lbl_sub_audio.setVisible(False)
        src_vbox.addWidget(self.lbl_sub_audio)

        src_row1 = QHBoxLayout()
        src_row1.setSpacing(8)
        self.cmb_input_mode = QComboBox()
        for mode_key in INPUT_MODES:
            self.cmb_input_mode.addItem(INPUT_MODE_LABELS[mode_key], mode_key)
        self.cmb_input_mode.currentIndexChanged.connect(self._on_input_mode_combo_changed)

        self.cmb_device = QComboBox()
        self.cmb_device.setMinimumWidth(180)
        self.cmb_device.currentTextChanged.connect(self._on_device_changed)

        self.btn_refresh_audio = QPushButton("Refresh")
        self.btn_refresh_audio.clicked.connect(lambda: self.refresh_audio_devices(refresh_pa=True))

        src_row1.addWidget(QLabel("Input:"))
        src_row1.addWidget(self.cmb_input_mode)
        src_row1.addWidget(self.cmb_device, 1)
        src_row1.addWidget(self.btn_refresh_audio)
        src_vbox.addLayout(src_row1)

        src_row2 = QHBoxLayout()
        src_row2.setSpacing(10)
        self.chk_auto_gain = QCheckBox("Auto-Gain")
        self.chk_auto_gain.toggled.connect(self._on_auto_gain_toggled)

        self.sld_noise_gate = QSlider(Qt.Orientation.Horizontal)
        self.sld_noise_gate.setRange(-90, -20)
        self.sld_noise_gate.setFixedWidth(m["gate_sld_w"])
        self.sld_noise_gate.valueChanged.connect(self._on_noise_gate_changed)
        self.lbl_noise_gate = QLabel("-60 dB")
        self.lbl_noise_gate.setObjectName("valReadout")
        self.lbl_noise_gate.setMinimumWidth(m["gate_lbl_w"])

        self.btn_diag = QPushButton("Diag")
        self.btn_diag.setObjectName("compactBtn")
        self.btn_diag.setCheckable(True)
        self.btn_diag.setMinimumWidth(m["diag_btn_w"])
        self.btn_diag.toggled.connect(self._on_diag_toggled)

        src_row2.addWidget(self.chk_auto_gain)
        self.lbl_gate_title = QLabel("Gate:")
        src_row2.addWidget(self.lbl_gate_title)
        src_row2.addWidget(self.sld_noise_gate)
        src_row2.addWidget(self.lbl_noise_gate)
        src_row2.addStretch(1)
        src_row2.addWidget(self.btn_diag)
        src_vbox.addLayout(src_row2)

        # Compact Mic Controls row (visible only in Microphone mode)
        self.pro_mic_row = QWidget()
        pmr = QHBoxLayout(self.pro_mic_row)
        pmr.setContentsMargins(0, 2, 0, 0)
        pmr.setSpacing(8)
        pmr.addWidget(QLabel("Mic Boost:"))
        self.pro_sld_mic_boost = QSlider(Qt.Orientation.Horizontal)
        self.pro_sld_mic_boost.setRange(0, 24)
        self.pro_sld_mic_boost.setFixedWidth(130)
        self.pro_sld_mic_boost.valueChanged.connect(self._on_mic_boost_changed)
        self.pro_lbl_mic_boost = QLabel("+12 dB")
        self.pro_lbl_mic_boost.setObjectName("valReadout")
        self.pro_chk_mic_hp = QCheckBox("Rumble Filter (80 Hz)")
        self.pro_chk_mic_hp.setToolTip("High-pass filter removes HVAC hum, footsteps, and desk rumble")
        self.pro_chk_mic_hp.toggled.connect(self._on_mic_highpass_toggled)
        self.pro_btn_cal_room = QPushButton("Calibrate Room")
        self.pro_btn_cal_room.setObjectName("compactBtn")
        self.pro_btn_cal_room.setToolTip("Sample 1 second of ambient room noise to auto-set the Gate")
        self.pro_btn_cal_room.clicked.connect(self._start_room_calibration)
        pmr.addWidget(self.pro_sld_mic_boost)
        pmr.addWidget(self.pro_lbl_mic_boost)
        pmr.addWidget(self.pro_chk_mic_hp)
        pmr.addWidget(self.pro_btn_cal_room)
        pmr.addStretch(1)
        self.pro_mic_row.setVisible(False)
        src_vbox.addWidget(self.pro_mic_row)

        self.lbl_diag = QLabel("cb/s: 0.0 | max gap: 0.0 ms | peak: -inf dB | -- | reason: Startup")
        self.lbl_diag.setObjectName("diagBanner")
        self.lbl_diag.setWordWrap(True)
        self.lbl_diag.setVisible(False)
        src_vbox.addWidget(self.lbl_diag)
        src_group.setVisible(self._audio_expanded)
        self._root_layout = root
        self._src_root_index = root.count()
        root.addWidget(src_group)

        # Experience mode stack: Page 0 = Easy Mode, Page 1 = Studio Mode, Page 2 = Pro Mode
        self.exp_stack = QStackedWidget()
        root.addWidget(self.exp_stack, 1)

        # --- Pro Mode Container ---
        self.pro_page = QWidget()
        pro_vbox = QVBoxLayout(self.pro_page)
        pro_vbox.setContentsMargins(0, 0, 0, 0)
        pro_vbox.setSpacing(m["row_space"])

        # --- Compact Always-Visible Now Playing & Transport Bar (shared below exp_stack) ---
        self.np_bar = QFrame()
        self.np_bar.setObjectName("nowPlayingBar")
        self.np_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        np_vbox = QVBoxLayout(self.np_bar)
        np_vbox.setContentsMargins(10, 5, 10, 5)
        np_vbox.setSpacing(4)

        np_row1 = QHBoxLayout()
        np_row1.setSpacing(6)
        self.lbl_now_playing = QLabel("Library ready — pick a track or open Music Library")
        self.lbl_now_playing.setObjectName("nowPlayingTitle")
        self.lbl_now_playing.setMinimumWidth(160)

        self.btn_prev = QPushButton("Prev")
        self.btn_play = QPushButton("Play")
        self.btn_stop = QPushButton("Stop")
        self.btn_next = QPushButton("Next")
        self.btn_shuffle = QPushButton("Shuf")
        self.btn_shuffle.setCheckable(True)
        self.btn_repeat = QPushButton("Rpt: All")
        self.btn_lib_drawer = QPushButton("Library")
        self.btn_lib_drawer.setCheckable(True)
        self.btn_lib_drawer.setToolTip("Toggle Music Library tab")
        self.np_btn_browser = QPushButton("Browser")
        self.np_btn_browser.setToolTip("Open Classic Library Browser (Genre / Artist / Album / Cover Art)")
        self.btn_np_mpv_mode = QPushButton("Video")
        self.btn_np_mpv_mode.setCheckable(True)
        self.btn_np_mpv_mode.setToolTip("Toggle mpv mode: Video (borderless behind overlay) vs Audio Only (--no-video)")
        self.btn_np_mpv_mode.setVisible(False)

        for b in (self.btn_prev, self.btn_play, self.btn_stop, self.btn_next, self.btn_shuffle, self.btn_repeat, self.btn_lib_drawer, self.np_btn_browser, self.btn_np_mpv_mode):
            b.setObjectName("compactBtn")

        self.btn_prev.clicked.connect(self.prev_track)
        self.btn_play.clicked.connect(self.toggle_play_pause)
        self.btn_stop.clicked.connect(self.stop_track)
        self.btn_next.clicked.connect(self.next_track)
        self.btn_shuffle.toggled.connect(self._on_shuffle_toggled)
        self.btn_repeat.clicked.connect(self._cycle_repeat_mode)
        self.btn_lib_drawer.clicked.connect(self._on_toggle_library_drawer)
        self.np_btn_browser.clicked.connect(self.toggle_classic_browser)
        self.btn_np_mpv_mode.clicked.connect(lambda checked: self._on_toggle_mpv_audio_only(bool(checked)))

        np_row1.addWidget(self.lbl_now_playing, 1)
        for b in (self.btn_prev, self.btn_play, self.btn_stop, self.btn_next, self.btn_shuffle, self.btn_repeat, self.btn_lib_drawer, self.np_btn_browser, self.btn_np_mpv_mode):
            np_row1.addWidget(b)
        np_vbox.addLayout(np_row1)

        np_row2 = QHBoxLayout()
        np_row2.setSpacing(10)
        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 1000)
        self.seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        self.lbl_time = QLabel("00:00 / 00:00")
        self.lbl_time.setObjectName("valReadout")
        self.lbl_time.setMinimumWidth(m["time_lbl_w"])

        vol_lbl = QLabel("Vol:")
        vol_lbl.setObjectName("mutedLabel")
        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setFixedWidth(m["vol_sld_w"])
        self.vol_slider.valueChanged.connect(self._on_volume_changed)
        self.lbl_vol = QLabel("85%")
        self.lbl_vol.setObjectName("valReadout")
        self.lbl_vol.setMinimumWidth(m["vol_lbl_w"])

        self.chk_pre_fader = QCheckBox("Pre-Fader EQ")
        self.chk_pre_fader.setToolTip("Keep spectrum bouncing even when lowering playback volume")
        self.chk_pre_fader.toggled.connect(self._on_pre_fader_toggled)

        np_row2.addWidget(self.seek_slider, 1)
        np_row2.addWidget(self.lbl_time)
        np_row2.addWidget(vol_lbl)
        np_row2.addWidget(self.vol_slider)
        np_row2.addWidget(self.lbl_vol)
        np_row2.addWidget(self.chk_pre_fader)
        np_vbox.addLayout(np_row2)

        # --- Top-Level 2-Tab Console (Pro): VJ Console | Music Library ---
        self.main_tabs = QTabWidget()
        pro_vbox.addWidget(self.main_tabs, 1)

        # Tab 0: VJ Console (Flash strip + Inner Visualizer/Display/Presets Tabs; Live Preview is in shared strip)
        vj_tab = QWidget()
        vj_layout = QVBoxLayout(vj_tab)
        vj_layout.setContentsMargins(6, 4, 6, 4)
        vj_layout.setSpacing(6)

        pro_fx_bar = QHBoxLayout()
        pro_fx_bar.setSpacing(8)
        self.btn_flash = QPushButton("Flash (Pro)")
        self.btn_flash.setObjectName("flashBtn")
        self.btn_flash.setToolTip(
            "Optional manual strobe/flash trigger [S]. Keep off for photosensitive audiences."
        )
        self.btn_flash.clicked.connect(self.trigger_flash)
        pro_fx_bar.addWidget(self.btn_flash)
        pro_fx_bar.addStretch(1)
        vj_layout.addLayout(pro_fx_bar)

        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(380)
        vj_layout.addWidget(self.tabs, 1)

        self.viz_tab_index = self.tabs.addTab(self._wrap_scroll(self._build_visualizer_tab()), "Visualizer")
        self.display_tab_index = self.tabs.addTab(self._wrap_scroll(self._build_display_tab()), "dvLED && Display")
        self.presets_tab_index = self.tabs.addTab(self._wrap_scroll(self._build_presets_tab()), "Presets")
        self.audio_tab_index = self.tabs.addTab(self._wrap_scroll(self._build_audio_tab()), "Audio Source")

        self.vj_tab_index = self.main_tabs.addTab(vj_tab, "VJ Console")
        self.library_tab_index = self.main_tabs.addTab(self._build_library_tab(), "Music Library")
        self.player_tab_index = self.library_tab_index
        self.main_tabs.currentChanged.connect(self._on_main_tab_changed)

        self.easy_page = self._wrap_scroll(self._build_easy_page())
        self.studio_page = self._wrap_scroll(self._build_studio_page())
        self.pro_scroll = self._wrap_scroll(self.pro_page)
        self.exp_stack.addWidget(self.easy_page)    # index 0
        self.exp_stack.addWidget(self.studio_page)  # index 1
        self.exp_stack.addWidget(self.pro_scroll)   # index 2

        # Music Transport bar: hidden unless Built-In Music is the active source
        self.np_bar.setVisible(self.state.input_mode == "local_player")
        root.addWidget(self.np_bar)
        self._apply_accessible_names()

    def _build_easy_page(self) -> QWidget:
        """Clean, plain-English, responsive plug-and-play view with wrapping controls."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(10)

        # --- Card 1: Sound ---
        snd_grp = QGroupBox("1. Sound Source")
        snd_v = QVBoxLayout(snd_grp)
        snd_v.setSpacing(8)

        snd_row1 = FlowLayout(h_spacing=8, v_spacing=6)
        self.easy_cmb_input = QComboBox()
        self.easy_cmb_input.addItem("Existing Audio on This PC", "default_loopback")
        self.easy_cmb_input.addItem("Microphone (Live Room)", "microphone")
        self.easy_cmb_input.addItem("Specific Output (Loopback)", "pinned_loopback")
        self.easy_cmb_input.addItem("Line-In / Audio Rig / USB", "line_in")
        self.easy_cmb_input.addItem("Built-In Music Files", "local_player")
        self.easy_cmb_input.currentIndexChanged.connect(self._on_easy_input_mode_changed)

        self.easy_cmb_device = QComboBox()
        self.easy_cmb_device.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.easy_cmb_device.setMinimumContentsLength(16)
        self.easy_cmb_device.setMinimumWidth(140)
        self.easy_cmb_device.currentTextChanged.connect(self._on_easy_device_changed)

        self.easy_btn_refresh = QPushButton("Refresh")
        self.easy_btn_refresh.clicked.connect(lambda: self.refresh_audio_devices(refresh_pa=True))

        snd_row1.addWidget(self.easy_cmb_input)
        snd_row1.addWidget(self.easy_cmb_device)
        snd_row1.addWidget(self.easy_btn_refresh)
        snd_v.addLayout(snd_row1)

        self.easy_lbl_hint = QLabel("Connected — waiting for audio to play")
        self.easy_lbl_hint.setWordWrap(True)
        self.easy_lbl_hint.setStyleSheet(
            "color: #93c5fd; background: #0E1522; border: 1px solid #253042; border-radius: 6px; padding: 6px 10px;"
        )
        snd_v.addWidget(self.easy_lbl_hint)

        snd_row3 = FlowLayout(h_spacing=10, v_spacing=6)
        self.easy_chk_auto_gain = QCheckBox("Auto Sensitivity")
        self.easy_chk_auto_gain.toggled.connect(self._on_auto_gain_toggled)
        snd_row3.addWidget(self.easy_chk_auto_gain)
        self.easy_btn_browser = QPushButton("Classic Browser")
        self.easy_btn_browser.setObjectName("compactBtn")
        self.easy_btn_browser.setToolTip("Open Classic Library Browser (Genre / Artist / Album)")
        self.easy_btn_browser.clicked.connect(self.toggle_classic_browser)
        self.easy_btn_browser.setVisible(self.state.input_mode == "local_player")
        snd_row3.addWidget(self.easy_btn_browser)

        snd_v.addLayout(snd_row3)
        sensitivity_row = QVBoxLayout()
        sensitivity_row.addWidget(QLabel("Sensitivity:"))
        sensitivity_controls = QHBoxLayout()
        self.easy_sld_sens = QSlider(Qt.Orientation.Horizontal)
        self.easy_sld_sens.setRange(-12, 48)  # -6..+24 dB in 0.5 dB steps
        self.easy_sld_sens.valueChanged.connect(self._on_easy_sens_changed)
        self.easy_lbl_sens = QLabel("+6.0 dB")
        self.easy_lbl_sens.setObjectName("valReadout")
        self.easy_lbl_sens.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        sensitivity_controls.addWidget(self.easy_sld_sens, 1)
        sensitivity_controls.addWidget(self.easy_lbl_sens)
        sensitivity_row.addLayout(sensitivity_controls)
        snd_v.addLayout(sensitivity_row)

        # Compact Easy Mic Controls row (visible only in Microphone mode)
        self.easy_mic_row = QWidget()
        emr = QVBoxLayout(self.easy_mic_row)
        emr.setContentsMargins(0, 2, 0, 0)
        emr.setSpacing(8)
        emr.addWidget(QLabel("Mic Boost:"))
        mic_boost_row = QHBoxLayout()
        self.easy_sld_mic_boost = QSlider(Qt.Orientation.Horizontal)
        self.easy_sld_mic_boost.setRange(0, 24)
        self.easy_sld_mic_boost.valueChanged.connect(self._on_mic_boost_changed)
        self.easy_lbl_mic_boost = QLabel("+12 dB")
        self.easy_lbl_mic_boost.setObjectName("valReadout")
        self.easy_chk_mic_hp = QCheckBox("Rumble Filter (80 Hz)")
        self.easy_chk_mic_hp.setToolTip("Cuts low AC hum and desk bumps so bars react cleanly to voice & music")
        self.easy_chk_mic_hp.toggled.connect(self._on_mic_highpass_toggled)
        self.easy_btn_cal_room = QPushButton("Calibrate Room")
        self.easy_btn_cal_room.setObjectName("compactBtn")
        self.easy_btn_cal_room.setToolTip("Stay quiet for 1 second while Harmonia sets your room noise gate")
        self.easy_btn_cal_room.clicked.connect(self._start_room_calibration)
        mic_boost_row.addWidget(self.easy_sld_mic_boost, 1)
        mic_boost_row.addWidget(self.easy_lbl_mic_boost)
        emr.addLayout(mic_boost_row)
        mic_actions = FlowLayout(h_spacing=8, v_spacing=6)
        mic_actions.addWidget(self.easy_chk_mic_hp)
        mic_actions.addWidget(self.easy_btn_cal_room)
        emr.addLayout(mic_actions)
        self.easy_mic_row.setVisible(False)
        snd_v.addWidget(self.easy_mic_row)

        layout.addWidget(snd_grp)

        # --- Card 2: Display & Safety ---
        disp_grp = QGroupBox("2. Display && Safety")
        disp_v = QVBoxLayout(disp_grp)
        disp_v.setContentsMargins(10, 8, 10, 8)
        disp_v.setSpacing(6)

        d_row1 = FlowLayout(h_spacing=8, v_spacing=6)
        d_row1.addWidget(QLabel("Target:"))
        self.easy_cmb_profile = QComboBox()
        self.easy_cmb_profile.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.easy_cmb_profile.setMinimumContentsLength(18)
        d_row1.addWidget(self.easy_cmb_profile)
        self.easy_btn_apply_profile = QPushButton("Apply")
        self.easy_btn_apply_profile.clicked.connect(self._on_easy_apply_profile)
        d_row1.addWidget(self.easy_btn_apply_profile)
        disp_v.addLayout(d_row1)

        d_flow = FlowLayout(h_spacing=8, v_spacing=6)
        d_flow.addWidget(QLabel("Blackout:"))
        self.easy_cmb_blackout_mode = QComboBox()
        for bm in BLACKOUT_MODES:
            self.easy_cmb_blackout_mode.addItem(BLACKOUT_MODE_LABELS[bm], bm)
        self.easy_cmb_blackout_mode.setToolTip("Fade Out smoothly dims visuals to off (default). Hard Cut stops immediately.")
        self.easy_cmb_blackout_mode.currentIndexChanged.connect(
            lambda idx: self._on_blackout_mode_changed(self.easy_cmb_blackout_mode.itemData(idx))
        )
        d_flow.addWidget(self.easy_cmb_blackout_mode)
        self.easy_btn_sim = QPushButton("Simulate Size...")
        self.easy_btn_sim.clicked.connect(self.open_simulator)

        self.easy_btn_reset_safe = QPushButton("Reset Safe Window")
        self.easy_btn_reset_safe.setToolTip("Moves the output back to a small transparent window (leaves Blackout untouched)")
        self.easy_btn_reset_safe.clicked.connect(self.reset_safe_output_window)

        self.easy_chk_show_lyrics = QCheckBox("Show Lyrics")
        self.easy_chk_show_lyrics.setToolTip("Toggle local synced lyrics for the active track")
        self.easy_chk_show_lyrics.setVisible(False)
        self.easy_chk_show_lyrics.toggled.connect(self._on_lyric_enabled_toggled)

        for b in (self.easy_btn_sim, self.easy_btn_reset_safe, self.easy_chk_show_lyrics):
            d_flow.addWidget(b)
        disp_v.addLayout(d_flow)
        layout.addWidget(disp_grp)

        # --- Card 3: Visual Look & Starter Moods (Unified Artwork Cards) ---
        look_grp = QGroupBox("3. Visual Look")
        look_v = QVBoxLayout(look_grp)
        look_v.setContentsMargins(8, 8, 8, 8)
        look_v.setSpacing(6)
        look_v.addWidget(QLabel("Starter Moods"))

        mood_grid = QVBoxLayout()
        mood_grid.setSpacing(6)
        for look in STARTER_LOOKS[:4]:
            slot = int(look["slot"])
            card = PresetCardWidget(
                slot=slot,
                on_recall=self.recall_preset_slot,
                on_save=self.save_preset_slot,
                metrics=self._metrics,
            )
            card.btn_save.setVisible(False)
            card.btn_recall.setText(textwrap.fill(f"{slot} · {look['name']}", width=18).replace("&", "&&"))
            card.lbl_desc.setText(str(look["note"]))
            self._easy_mood_cards[slot] = card
            self._easy_mood_btns[slot] = card.btn_recall
            mood_grid.addWidget(card)
        look_v.addLayout(mood_grid)

        l_row1 = FlowLayout(h_spacing=8, v_spacing=6)
        l_row1.addWidget(QLabel("Style:"))
        self.easy_cmb_mode = QComboBox()
        self.easy_cmb_mode.addItems(VISUAL_MODES)
        self.easy_cmb_mode.currentTextChanged.connect(self._on_mode_clicked)
        l_row1.addWidget(self.easy_cmb_mode)

        l_row1.addWidget(QLabel("Background:"))
        self.easy_cmb_bg = QComboBox()
        self.easy_cmb_bg.addItems(BG_MODES)
        self.easy_cmb_bg.currentTextChanged.connect(self._on_bg_mode_changed)
        l_row1.addWidget(self.easy_cmb_bg)
        self.easy_btn_bg_img = QPushButton("Image...")
        self.easy_btn_bg_img.setObjectName("compactBtn")
        self.easy_btn_bg_img.setToolTip("Choose a custom background image (PNG/JPG/WEBP/BMP)")
        self.easy_btn_bg_img.clicked.connect(self._on_choose_bg_image)
        self.easy_btn_bg_img.setVisible(self.state.bg_mode == "Image")
        l_row1.addWidget(self.easy_btn_bg_img)
        self.easy_btn_bg_folder = QPushButton("Folder...")
        self.easy_btn_bg_folder.setObjectName("compactBtn")
        self.easy_btn_bg_folder.setToolTip("Choose a folder of images for a background slideshow")
        self.easy_btn_bg_folder.clicked.connect(self._on_choose_bg_folder)
        self.easy_btn_bg_folder.setVisible(self.state.bg_mode == "Image")
        l_row1.addWidget(self.easy_btn_bg_folder)
        look_v.addLayout(l_row1)

        sh_flow = FlowLayout(h_spacing=6, v_spacing=6)
        sh_lbl = QLabel("Shape:")
        sh_flow.addWidget(sh_lbl)
        self._easy_shape_group = QButtonGroup(self)
        self._easy_shape_group.setExclusive(True)
        for sh in BAR_SHAPES:
            sb = QPushButton(sh)
            sb.setObjectName("compactBtn")
            sb.setCheckable(True)
            sb.clicked.connect(lambda _c=False, s=sh: self._on_bar_shape_clicked(s))
            self._easy_shape_group.addButton(sb)
            self._easy_shape_btns[sh] = sb
            sh_flow.addWidget(sb)
        look_v.addLayout(sh_flow)

        p_flow = FlowLayout(h_spacing=6, v_spacing=6)
        p_flow.addWidget(QLabel("Colors:"))
        self.easy_cmb_palette = QComboBox()
        self.easy_cmb_palette.setMinimumWidth(200)
        for pal_key in PALETTE_NAMES:
            self.easy_cmb_palette.addItem(pal_key, pal_key)
        self.easy_cmb_palette.currentIndexChanged.connect(self._on_easy_palette_combo_changed)
        p_flow.addWidget(self.easy_cmb_palette)
        for role, caption in (
            ("low", "Low"),
            ("c2", "C2"),
            ("c3", "C3"),
            ("mid", "Mid"),
            ("c5", "C5"),
            ("c6", "C6"),
            ("high", "High"),
            ("peak", "Peak"),
        ):
            sw = QPushButton(caption)
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.clicked.connect(lambda _c=False, r=role: self._on_pick_color(r))
            self._easy_swatch_btns[role] = sw
            p_flow.addWidget(sw)
        look_v.addLayout(p_flow)

        sl_grid = QVBoxLayout()

        sl_grid.addWidget(QLabel("Brightness (LED Dimmer):"))
        self.easy_sld_dimmer = QSlider(Qt.Orientation.Horizontal)
        self.easy_sld_dimmer.setRange(5, 100)
        self.easy_sld_dimmer.valueChanged.connect(self._on_dimmer_changed)
        self.easy_lbl_dimmer = QLabel("100%")
        self.easy_lbl_dimmer.setObjectName("valReadout")
        self.easy_lbl_dimmer.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        dimmer_row = QHBoxLayout()
        dimmer_row.addWidget(self.easy_sld_dimmer, 1)
        dimmer_row.addWidget(self.easy_lbl_dimmer)
        sl_grid.addLayout(dimmer_row)

        sl_grid.addWidget(QLabel("See-Through (Opacity):"))
        self.easy_sld_opacity = QSlider(Qt.Orientation.Horizontal)
        self.easy_sld_opacity.setRange(10, 100)
        self.easy_sld_opacity.valueChanged.connect(self._on_opacity_changed)
        self.easy_lbl_opacity = QLabel("100%")
        self.easy_lbl_opacity.setObjectName("valReadout")
        self.easy_lbl_opacity.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(self.easy_sld_opacity, 1)
        opacity_row.addWidget(self.easy_lbl_opacity)
        sl_grid.addLayout(opacity_row)
        look_v.addLayout(sl_grid)

        fx_row = FlowLayout(h_spacing=6, v_spacing=6)
        fx_row.addWidget(QLabel("Direction:"))
        self.easy_cmb_direction = QComboBox()
        for dk in RESPONSE_DIRECTIONS:
            label = "Flip Horizontal" if dk == "reverse" else RESPONSE_DIRECTION_LABELS[dk]
            self.easy_cmb_direction.addItem(label, dk)
        self.easy_cmb_direction.setToolTip("Choose which direction the visualizer response moves")
        self.easy_cmb_direction.currentIndexChanged.connect(
            lambda idx: self._on_direction_changed(self.easy_cmb_direction.itemData(idx))
        )
        fx_row.addWidget(self.easy_cmb_direction)

        fx_row.addWidget(QLabel("Float:"))
        self.easy_cmb_peak_effect = QComboBox()
        for eff_key in PEAK_EFFECTS:
            self.easy_cmb_peak_effect.addItem(PEAK_EFFECT_LABELS[eff_key], eff_key)
        self.easy_cmb_peak_effect.currentIndexChanged.connect(
            lambda idx: self._on_peak_effect_changed(self.easy_cmb_peak_effect.itemData(idx))
        )
        fx_row.addWidget(self.easy_cmb_peak_effect)

        fx_row.addWidget(QLabel("Clock:"))
        self.easy_cmb_clock_beh = QComboBox()
        for bk in CLOCK_BEHAVIORS:
            self.easy_cmb_clock_beh.addItem(CLOCK_BEHAVIOR_LABELS[bk], bk)
        self.easy_cmb_clock_beh.currentIndexChanged.connect(
            lambda idx: self._on_clock_behavior_changed(self.easy_cmb_clock_beh.itemData(idx))
        )
        fx_row.addWidget(self.easy_cmb_clock_beh)

        self.easy_cmb_clock_style = QComboBox()
        for sk in CLOCK_STYLES:
            self.easy_cmb_clock_style.addItem(CLOCK_STYLE_LABELS[sk], sk)
        self.easy_cmb_clock_style.currentIndexChanged.connect(
            lambda idx: self._on_clock_style_changed(self.easy_cmb_clock_style.itemData(idx))
        )
        fx_row.addWidget(self.easy_cmb_clock_style)
        look_v.addLayout(fx_row)

        layout.addWidget(look_grp)
        layout.addStretch(1)
        return page

    def _build_audio_tab(self) -> QWidget:
        """4th Pro VJ Console tab hosting full audio input, gate, mic, and diagnostics controls."""
        tab = QWidget()
        self.pro_audio_tab_layout = QVBoxLayout(tab)
        self.pro_audio_tab_layout.setContentsMargins(8, 8, 8, 8)
        self.pro_audio_tab_layout.setSpacing(8)
        self.pro_audio_tab_layout.addStretch(1)
        return tab

    def _build_visualizer_tab(self) -> QWidget:
        """2-column Arithmos layout: Modes + Scale/Palette left, 9 sliders right."""
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(8, 4, 8, 4)
        outer.setSpacing(4)

        self.lbl_viz_icon = QLabel()
        self.lbl_viz_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_viz_header = QLabel("")
        self.lbl_viz_header.setObjectName("sectionTitle")
        viz_hdr_row = QHBoxLayout()
        viz_hdr_row.setContentsMargins(0, 0, 0, 0)
        viz_hdr_row.setSpacing(6)
        viz_hdr_row.addWidget(self.lbl_viz_icon)
        viz_hdr_row.addWidget(self.lbl_viz_header, 1)
        self.lbl_sub_viz = QLabel("")
        self.lbl_sub_viz.setObjectName("sectionSub")
        self.lbl_sub_viz.setVisible(False)
        outer.addLayout(viz_hdr_row)
        outer.addWidget(self.lbl_sub_viz)

        cols = QHBoxLayout()
        cols.setSpacing(16)
        left_col = QVBoxLayout()
        left_col.setSpacing(5)
        right_col = QVBoxLayout()
        right_col.setSpacing(5)

        # Left Column: 4x3 core visual mode button grid (12 core modes)
        mode_grid = QGridLayout()
        mode_grid.setSpacing(4)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        for idx, mode_name in enumerate(VISUAL_MODES[:12]):
            btn = QPushButton(mode_name)
            btn.setObjectName("compactBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, m=mode_name: self._on_mode_clicked(m))
            self._mode_group.addButton(btn)
            self._mode_buttons[mode_name] = btn
            mode_grid.addWidget(btn, idx // 3, idx % 3)
        left_col.addLayout(mode_grid)

        # Modular 20+ Preset Gallery picker + Prev/Next ([ / ])
        gallery_row = QHBoxLayout()
        gallery_row.setSpacing(4)
        gal_lbl = QLabel("Gallery:")
        gal_lbl.setObjectName("mutedLabel")
        self.btn_preset_prev = QPushButton("[")
        self.btn_preset_prev.setObjectName("compactBtn")
        self.btn_preset_prev.setToolTip("Previous visualizer preset ([)")
        self.btn_preset_prev.clicked.connect(lambda: self.step_visualizer_preset(-1))
        self.cmb_preset_gallery = QComboBox()
        self.cmb_preset_gallery.setToolTip("Browse 20+ modular BeatBox & SpectroVizard presets by category")
        for cat_name, names in PRESET_CATEGORIES.items():
            for pname in names:
                self.cmb_preset_gallery.addItem(f"{cat_name}: {pname}", pname)
        self.cmb_preset_gallery.currentIndexChanged.connect(self._on_gallery_preset_changed)
        self.btn_preset_next = QPushButton("]")
        self.btn_preset_next.setObjectName("compactBtn")
        self.btn_preset_next.setToolTip("Next visualizer preset (])")
        self.btn_preset_next.clicked.connect(lambda: self.step_visualizer_preset(1))
        gallery_row.addWidget(gal_lbl)
        gallery_row.addWidget(self.btn_preset_prev)
        gallery_row.addWidget(self.cmb_preset_gallery, 1)
        gallery_row.addWidget(self.btn_preset_next)
        left_col.addLayout(gallery_row)

        # Dedicated Element Shape row (5 shapes) — inline label saves vertical height
        shape_row = QHBoxLayout()
        shape_row.setSpacing(4)
        shape_lbl = QLabel("Shape:")
        shape_lbl.setObjectName("mutedLabel")
        shape_row.addWidget(shape_lbl)
        self._shape_group = QButtonGroup(self)
        self._shape_group.setExclusive(True)
        for sh in BAR_SHAPES:
            sbtn = QPushButton(sh)
            sbtn.setObjectName("compactBtn")
            sbtn.setCheckable(True)
            sbtn.setToolTip(f"Geometry for bars, segments, dots, rings, pulses, and starburst rays: {sh}")
            sbtn.clicked.connect(lambda _checked=False, s=sh: self._on_bar_shape_clicked(s))
            self._shape_group.addButton(sbtn)
            self._shape_buttons[sh] = sbtn
            shape_row.addWidget(sbtn, 1)
        left_col.addLayout(shape_row)

        # Dedicated Scale row — inline label saves vertical height
        scale_row = QHBoxLayout()
        scale_row.setSpacing(4)
        scale_lbl = QLabel("Scale:")
        scale_lbl.setObjectName("mutedLabel")
        scale_row.addWidget(scale_lbl)
        self._scale_group = QButtonGroup(self)
        self._scale_group.setExclusive(True)
        pill_labels = {
            "frequency": "Frequency (Hz)",
            "notes": "Musical Notes",
            "chroma": "12-Note Chroma",
        }
        for sk in SCALE_MODES:
            btn = QPushButton(pill_labels[sk])
            btn.setObjectName("compactBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, s=sk: self._on_scale_clicked(s))
            self._scale_group.addButton(btn)
            self._scale_buttons[sk] = btn
            scale_row.addWidget(btn, 1)
        left_col.addLayout(scale_row)

        # Dedicated Palette + 4 live color picker swatches (zero truncation)
        pal_row = QHBoxLayout()
        pal_row.setSpacing(6)
        pal_lbl = QLabel("Palette:")
        pal_lbl.setObjectName("mutedLabel")
        pal_row.addWidget(pal_lbl)
        self.cmb_palette = QComboBox()
        for pal_key in PALETTE_NAMES:
            self.cmb_palette.addItem(pal_key, pal_key)
        self.cmb_palette.currentIndexChanged.connect(self._on_palette_combo_changed)
        pal_row.addWidget(self.cmb_palette, 1)
        left_col.addLayout(pal_row)

        # 8 interactive color picker swatches: Low / C2 / C3 / Mid / C5 / C6 / High / Peak
        swatch_grid = QGridLayout()
        swatch_grid.setSpacing(5)
        for idx, (role, caption, tip) in enumerate((
            ("low", "Low", "Click to pick gradient stop 1 (Low)"),
            ("c2", "C2", "Click to pick gradient stop 2 (Warm/Low-Mid)"),
            ("c3", "C3", "Click to pick gradient stop 3 (Mid-Low)"),
            ("mid", "Mid", "Click to pick gradient stop 4 (Mid)"),
            ("c5", "C5", "Click to pick gradient stop 5 (Mid-High)"),
            ("c6", "C6", "Click to pick gradient stop 6 (High)"),
            ("high", "High", "Click to pick gradient stop 7 (Top/Air)"),
            ("peak", "Peak", "Click to pick Peak Cap / Accent color (applies across all palettes)"),
        )):
            cbtn = QPushButton(caption)
            cbtn.setCursor(Qt.CursorShape.PointingHandCursor)
            cbtn.setToolTip(tip)
            cbtn.clicked.connect(lambda _c=False, r=role: self._on_pick_color(r))
            self._color_swatch_btns[role] = cbtn
            swatch_grid.addWidget(cbtn, idx // 4, idx % 4)
        left_col.addLayout(swatch_grid)

        # Mythic 5-Stage Suite (Alt+1..5, N for Next) + Crossfade / Auto-Cycle
        mythic_grp = QGroupBox("Mythic 5-Stage Suite (Alt+1–5 · N = Next)")
        mythic_v = QVBoxLayout(mythic_grp)
        mythic_v.setContentsMargins(8, 6, 8, 6)
        mythic_v.setSpacing(4)
        m_grid = QGridLayout()
        m_grid.setSpacing(4)
        stage_assets = self._mythic_pack.get("stages", {}) if isinstance(self._mythic_pack, dict) else {}
        icon_px = max(18, min(26, int(round(18 * float(self.state.ui_scale)))))
        for idx, stg in enumerate(MYTHIC_STAGES):
            slot = int(stg["slot"])
            mb = QPushButton(stg["short"])
            mb.setObjectName("compactBtn")
            mb.setCheckable(True)
            mb.setToolTip(f"{stg['name']} (Alt+{slot})\n{stg['note']}")
            s_entry = stage_assets.get(slot)
            if isinstance(s_entry, dict):
                a_path = s_entry.get("alpha")
                if a_path is not None and Path(a_path).is_file():
                    pm = QPixmap(str(a_path))
                    if not pm.isNull():
                        mb.setIcon(QIcon(pm))
                        mb.setIconSize(QSize(icon_px, icon_px))
            mb.clicked.connect(lambda _c=False, s=slot: self.activate_mythic_stage(s))
            self._mythic_stage_btns[slot] = mb
            m_grid.addWidget(mb, 0 if idx < 3 else 1, idx if idx < 3 else idx - 3)
        mythic_v.addLayout(m_grid)

        m_row2 = QHBoxLayout()
        m_row2.setSpacing(6)
        self.chk_stage_cycle = QCheckBox("Auto")
        self.chk_stage_cycle.setMinimumWidth(68)
        self.chk_stage_cycle.setToolTip("Automatically cycle Mythic Stages I → V")
        self.chk_stage_cycle.toggled.connect(self._on_stage_cycle_toggled)
        self.spn_stage_cycle = QSpinBox()
        self.spn_stage_cycle.setRange(5, 300)
        self.spn_stage_cycle.setSuffix(" s")
        self.spn_stage_cycle.setMaximumWidth(88)
        self.spn_stage_cycle.valueChanged.connect(self._on_stage_cycle_sec_changed)
        self.spn_stage_xfade = QDoubleSpinBox()
        self.spn_stage_xfade.setRange(0.0, 3.0)
        self.spn_stage_xfade.setSingleStep(0.1)
        self.spn_stage_xfade.setDecimals(1)
        self.spn_stage_xfade.setSuffix(" s")
        self.spn_stage_xfade.setMaximumWidth(88)
        self.spn_stage_xfade.valueChanged.connect(self._on_stage_xfade_changed)
        m_row2.addWidget(self.chk_stage_cycle)
        m_row2.addWidget(self.spn_stage_cycle)
        m_row2.addStretch(1)
        m_row2.addWidget(QLabel("Xfade:"))
        m_row2.addWidget(self.spn_stage_xfade)
        mythic_v.addLayout(m_row2)

        m_row3 = QHBoxLayout()
        m_row3.setSpacing(6)
        m_row3.addWidget(QLabel("Overload:"))
        self.sld_overload = QSlider(Qt.Orientation.Horizontal)
        self.sld_overload.setRange(35, 98)
        self.sld_overload.setToolTip("Threshold for Stage IV Amphisbaena crimson shift, glitch & sparks")
        self.sld_overload.valueChanged.connect(self._on_overload_slider)
        self.lbl_overload = QLabel("72%")
        self.lbl_overload.setObjectName("valReadout")
        self.lbl_overload.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        m_row3.addWidget(self.sld_overload, 1)
        m_row3.addWidget(self.lbl_overload)
        mythic_v.addLayout(m_row3)

        left_col.addWidget(mythic_grp)
        left_col.addStretch(1)

        # Right Column: all 9 generous tuning sliders + Min/Max Hz + checkboxes + Reset Defaults
        sld_grid = QGridLayout()
        sld_grid.setHorizontalSpacing(10)
        sld_grid.setVerticalSpacing(4)
        sld_grid.setColumnStretch(1, 1)

        bands_lbl = QLabel("Bands")
        bands_lbl.setFixedWidth(self._metrics["slider_lbl_w"])
        self._slider_label_widgets.append(bands_lbl)
        bands_box = QHBoxLayout()
        bands_box.setSpacing(6)
        self.sld_bands = QSlider(Qt.Orientation.Horizontal)
        self.sld_bands.setRange(5, 128)
        self.sld_bands.valueChanged.connect(self._on_bands_changed)
        bands_box.addWidget(self.sld_bands, 1)
        for preset_b in (5, 12, 16, 32, 64):
            qbtn = QPushButton(str(preset_b))
            qbtn.setObjectName("bandQuickBtn")
            qbtn.setFixedSize(self._metrics["band_btn_w"], self._metrics["band_btn_h"])
            qbtn.clicked.connect(lambda _c=False, b=preset_b: self.sld_bands.setValue(b))
            self._band_quick_btns.append(qbtn)
            bands_box.addWidget(qbtn)
        self.lbl_bands = QLabel("32")
        self.lbl_bands.setObjectName("valReadout")
        self.lbl_bands.setMinimumWidth(self._metrics["slider_val_w"])
        self.lbl_bands.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._slider_val_widgets.append(self.lbl_bands)
        sld_grid.addWidget(bands_lbl, 0, 0)
        sld_grid.addLayout(bands_box, 0, 1)
        sld_grid.addWidget(self.lbl_bands, 0, 2)

        self.lbl_band_hint = QLabel("")
        self.lbl_band_hint.setStyleSheet("color: #F2B94B;")
        self.lbl_band_hint.setVisible(False)
        left_col.addWidget(self.lbl_band_hint)

        self.sld_gain, self.lbl_gain = self._add_slider_row(
            sld_grid, 1, "Gain / Trim", -48, 72, "+6.0 dB", self._on_gain_slider
        )
        self.sld_floor, self.lbl_floor = self._add_slider_row(
            sld_grid, 2, "Floor (Range)", -84, -24, "-60 dB", self._on_floor_slider
        )
        self.sld_tilt, self.lbl_tilt = self._add_slider_row(
            sld_grid, 3, "High Tilt", -12, 24, "+3.0 dB/o", self._on_tilt_slider
        )
        self.sld_attack, self.lbl_attack = self._add_slider_row(
            sld_grid, 4, "Attack (Snap)", 5, 100, "78%", self._on_attack_slider
        )
        self.sld_decay, self.lbl_decay = self._add_slider_row(
            sld_grid, 5, "Decay (Smooth)", 2, 95, "22%", self._on_decay_slider
        )
        self.sld_dimmer, self.lbl_dimmer = self._add_slider_row(
            sld_grid, 6, "LED Dimmer", 5, 100, "100%", self._on_dimmer_changed
        )
        self.sld_opacity, self.lbl_opacity = self._add_slider_row(
            sld_grid, 7, "EQ Opacity", 10, 100, "100%", self._on_opacity_changed
        )
        self.sld_bar_gap, self.lbl_bar_gap = self._add_slider_row(
            sld_grid, 8, "Bar Gap", 0, 4, "1 px", self._on_bar_gap_changed
        )
        right_col.addLayout(sld_grid)

        # Min / Max Hz row moved cleanly under sliders to balance columns
        opt_row = QHBoxLayout()
        opt_row.setSpacing(8)
        self.spn_min_hz = QSpinBox()
        self.spn_min_hz.setRange(20, 500)
        self.spn_min_hz.setSuffix(" Hz")
        self.spn_min_hz.valueChanged.connect(self._on_min_hz_changed)

        self.spn_max_hz = QSpinBox()
        self.spn_max_hz.setRange(1000, 20000)
        self.spn_max_hz.setSingleStep(500)
        self.spn_max_hz.setSuffix(" Hz")
        self.spn_max_hz.valueChanged.connect(self._on_max_hz_changed)

        opt_row.addWidget(QLabel("Min:"))
        opt_row.addWidget(self.spn_min_hz, 1)
        opt_row.addWidget(QLabel("Max:"))
        opt_row.addWidget(self.spn_max_hz, 1)
        right_col.addLayout(opt_row)

        freq_preset_row = QHBoxLayout()
        freq_preset_row.setSpacing(6)
        freq_preset_row.addWidget(QLabel("Range:"))
        self._freq_preset_btns: dict[str, QPushButton] = {}
        short_labels = {"full": "Full", "music": "Music", "bass": "Bass", "vocal": "Vocal"}
        for key, tooltip, lo_hz, hi_hz in FREQ_RANGE_PRESETS:
            fb = QPushButton(short_labels.get(key, key.title()))
            fb.setObjectName("compactBtn")
            fb.setToolTip(tooltip)
            fb.clicked.connect(
                lambda _c=False, lo=lo_hz, hi=hi_hz: self._on_apply_freq_preset(lo, hi)
            )
            self._freq_preset_btns[key] = fb
            freq_preset_row.addWidget(fb, 1)
        right_col.addLayout(freq_preset_row)

        peak_fx_row = QHBoxLayout()
        peak_fx_row.setSpacing(6)
        peak_fx_row.addWidget(QLabel("Peak / Float:"))
        self.cmb_peak_effect = QComboBox()
        for eff_key in PEAK_EFFECTS:
            self.cmb_peak_effect.addItem(PEAK_EFFECT_LABELS[eff_key], eff_key)
        self.cmb_peak_effect.currentIndexChanged.connect(
            lambda idx: self._on_peak_effect_changed(self.cmb_peak_effect.itemData(idx))
        )
        peak_fx_row.addWidget(self.cmb_peak_effect, 1)
        peak_fx_row.addWidget(QLabel("Direction:"))
        self.cmb_direction = QComboBox()
        for dk in RESPONSE_DIRECTIONS:
            self.cmb_direction.addItem(RESPONSE_DIRECTION_LABELS[dk], dk)
        self.cmb_direction.setToolTip("Choose which direction the visualizer response moves")
        self.cmb_direction.currentIndexChanged.connect(
            lambda idx: self._on_direction_changed(self.cmb_direction.itemData(idx))
        )
        peak_fx_row.addWidget(self.cmb_direction, 1)
        right_col.addLayout(peak_fx_row)

        chk_row = QHBoxLayout()
        chk_row.setSpacing(12)
        self.chk_symmetry = QCheckBox("Bass Symmetry")
        self.chk_symmetry.toggled.connect(self._on_symmetry_toggled)
        self.chk_peaks = QCheckBox("Peak Caps")
        self.chk_peaks.toggled.connect(self._on_peaks_toggled)
        self.chk_flip_v = QCheckBox("Flip Vertical")
        self.chk_flip_v.toggled.connect(self._on_flip_v_toggled)
        btn_reset = QPushButton("Reset Defaults")
        btn_reset.setObjectName("compactBtn")
        btn_reset.clicked.connect(self._on_reset_visual_defaults)
        chk_row.addWidget(self.chk_symmetry)
        chk_row.addWidget(self.chk_peaks)
        chk_row.addWidget(self.chk_flip_v)
        chk_row.addStretch(1)
        chk_row.addWidget(btn_reset)
        right_col.addLayout(chk_row)
        right_col.addStretch(1)

        cols.addLayout(left_col, 48)
        cols.addLayout(right_col, 52)
        outer.addLayout(cols, 1)
        return tab

    def _build_display_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)
        self.lbl_disp_icon = QLabel()
        self.lbl_disp_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_disp_header = QLabel("")
        self.lbl_disp_header.setObjectName("sectionTitle")
        disp_hdr_row = QHBoxLayout()
        disp_hdr_row.setContentsMargins(0, 0, 0, 0)
        disp_hdr_row.setSpacing(6)
        disp_hdr_row.addWidget(self.lbl_disp_icon)
        disp_hdr_row.addWidget(self.lbl_disp_header, 1)
        self.lbl_sub_disp = QLabel("")
        self.lbl_sub_disp.setObjectName("sectionSub")
        self.lbl_sub_disp.setVisible(False)
        layout.addLayout(disp_hdr_row)
        layout.addWidget(self.lbl_sub_disp)
        out_grid = QGridLayout()
        out_grid.setHorizontalSpacing(10)
        out_grid.setVerticalSpacing(6)

        self.cmb_profile = QComboBox()
        self.btn_apply_profile = QPushButton("Apply")
        self.btn_apply_profile.clicked.connect(self._on_apply_profile)
        self.btn_save_profile = QPushButton("Save...")
        self.btn_save_profile.clicked.connect(self._on_save_display_profile)
        self.btn_del_profile = QPushButton("Delete")
        self.btn_del_profile.clicked.connect(self._on_delete_display_profile)
        prof_btn_row = QHBoxLayout()
        prof_btn_row.setSpacing(6)
        prof_btn_row.addWidget(self.btn_apply_profile)
        prof_btn_row.addWidget(self.btn_save_profile)
        prof_btn_row.addWidget(self.btn_del_profile)
        out_grid.addWidget(QLabel("Profile:"), 0, 0)
        out_grid.addWidget(self.cmb_profile, 0, 1, 1, 2)
        out_grid.addLayout(prof_btn_row, 0, 3)

        self.spn_x = QSpinBox()
        self.spn_y = QSpinBox()
        self.spn_w = QSpinBox()
        self.spn_h = QSpinBox()
        for spn in (self.spn_x, self.spn_y):
            spn.setRange(-16000, 16000)
        for spn in (self.spn_w, self.spn_h):
            spn.setRange(16, 16384)

        xywh_row = QHBoxLayout()
        xywh_row.setSpacing(6)
        for lbl_t, spn in (("X:", self.spn_x), ("Y:", self.spn_y), ("W:", self.spn_w), ("H:", self.spn_h)):
            xywh_row.addWidget(QLabel(lbl_t))
            xywh_row.addWidget(spn, 1)
        out_grid.addLayout(xywh_row, 1, 0, 1, 3)

        self.btn_apply_geo = QPushButton("Apply Geometry")
        self.btn_apply_geo.clicked.connect(self._apply_geometry_from_ui)
        out_grid.addWidget(self.btn_apply_geo, 1, 3)

        self.cmb_monitor = QComboBox()
        self.btn_snap_monitor = QPushButton("Snap Screen")
        self.btn_snap_monitor.clicked.connect(self._on_snap_monitor)
        out_grid.addWidget(QLabel("Screen:"), 2, 0)
        out_grid.addWidget(self.cmb_monitor, 2, 1, 1, 2)
        out_grid.addWidget(self.btn_snap_monitor, 2, 3)

        self.cmb_bg_mode = QComboBox()
        self.cmb_bg_mode.addItems(BG_MODES)
        self.cmb_bg_mode.currentTextChanged.connect(self._on_bg_mode_changed)
        out_grid.addWidget(QLabel("Background:"), 3, 0)
        out_grid.addWidget(self.cmb_bg_mode, 3, 1, 1, 3)

        # Optional custom/default Background Image controls (used when Background == Image)
        img_row = QHBoxLayout()
        img_row.setSpacing(6)
        self.lbl_bg_img_name = QLabel("Default (built-in)")
        self.lbl_bg_img_name.setObjectName("sectionSub")
        self.btn_bg_img_choose = QPushButton("Choose Image...")
        self.btn_bg_img_choose.setObjectName("compactBtn")
        self.btn_bg_img_choose.clicked.connect(self._on_choose_bg_image)
        self.btn_bg_folder_choose = QPushButton("Choose Folder...")
        self.btn_bg_folder_choose.setObjectName("compactBtn")
        self.btn_bg_folder_choose.setToolTip("Choose a folder of images to play as a slideshow")
        self.btn_bg_folder_choose.clicked.connect(self._on_choose_bg_folder)
        self.btn_bg_img_reset = QPushButton("Default")
        self.btn_bg_img_reset.setObjectName("compactBtn")
        self.btn_bg_img_reset.clicked.connect(self._on_reset_bg_image)
        self.cmb_bg_fit = QComboBox()
        for fk in BG_IMAGE_FITS:
            self.cmb_bg_fit.addItem(BG_IMAGE_FIT_LABELS[fk], fk)
        self.cmb_bg_fit.currentIndexChanged.connect(self._on_bg_fit_changed)
        img_row.addWidget(self.lbl_bg_img_name, 1)
        img_row.addWidget(self.btn_bg_img_choose)
        img_row.addWidget(self.btn_bg_folder_choose)
        img_row.addWidget(self.btn_bg_img_reset)
        img_row.addWidget(self.cmb_bg_fit)
        out_grid.addWidget(QLabel("BG Image:"), 4, 0)
        out_grid.addLayout(img_row, 4, 1, 1, 3)

        slide_row = QHBoxLayout()
        slide_row.setSpacing(8)
        slide_row.addWidget(QLabel("Interval:"))
        self.spn_bg_slide_sec = QSpinBox()
        self.spn_bg_slide_sec.setRange(2, 300)
        self.spn_bg_slide_sec.setSuffix(" s")
        self.spn_bg_slide_sec.setToolTip("Seconds per image when playing a background folder slideshow")
        self.spn_bg_slide_sec.valueChanged.connect(self._on_bg_slide_sec_changed)
        slide_row.addWidget(self.spn_bg_slide_sec)
        self.chk_bg_slide_shuffle = QCheckBox("Shuffle")
        self.chk_bg_slide_shuffle.setToolTip("Shuffle image order when playing a folder slideshow")
        self.chk_bg_slide_shuffle.toggled.connect(self._on_bg_slide_shuffle_toggled)
        slide_row.addWidget(self.chk_bg_slide_shuffle)
        self.btn_bg_slide_next = QPushButton("Next Slide")
        self.btn_bg_slide_next.setObjectName("compactBtn")
        self.btn_bg_slide_next.setToolTip("Advance immediately to the next slideshow image")
        self.btn_bg_slide_next.clicked.connect(self._on_bg_slide_next)
        slide_row.addWidget(self.btn_bg_slide_next)
        slide_row.addStretch(1)
        out_grid.addWidget(QLabel("Slideshow:"), 5, 0)
        out_grid.addLayout(slide_row, 5, 1, 1, 3)
        layout.addLayout(out_grid)

        disp_sld = QGridLayout()
        disp_sld.setColumnStretch(1, 1)
        self.sld_edge_pad, self.lbl_edge_pad = self._add_slider_row(
            disp_sld, 0, "Edge Pad", 0, 64, "0 px", self._on_edge_pad_changed
        )
        self.sld_gamma, self.lbl_gamma = self._add_slider_row(
            disp_sld, 1, "LED Gamma", 10, 26, "1.0", self._on_gamma_slider
        )
        self.sld_bg_dim, self.lbl_bg_dim = self._add_slider_row(
            disp_sld, 2, "BG Image Dim", 5, 100, "65%", self._on_bg_dim_slider
        )
        layout.addLayout(disp_sld)

        self.chk_click_through = QCheckBox("Click-Through Overlay")
        self.chk_click_through.setToolTip("Passes mouse clicks straight through to windows behind the EQ")
        self.chk_click_through.toggled.connect(self._on_click_through_toggled)
        self.chk_allow_fullscreen_overlay = QCheckBox("Allow fullscreen overlay over Control screen")
        self.chk_allow_fullscreen_overlay.setToolTip("OFF: keep same-screen output behind Controls and non-blocking")
        self.chk_allow_fullscreen_overlay.toggled.connect(self._on_allow_fullscreen_overlay_toggled)
        self.chk_blackout_bg = QCheckBox("Blackout kills to solid #000000")
        self.chk_blackout_bg.toggled.connect(self._on_blackout_bg_toggled)
        self.chk_align = QCheckBox("Alignment Grid overlay")
        self.chk_align.toggled.connect(self._on_align_toggled)
        self.chk_black_curtain = QCheckBox("Black Curtain (hides wallpaper/taskbar)")
        self.chk_black_curtain.toggled.connect(self._on_black_curtain_toggled)
        self.chk_standby_emblem = QCheckBox("Standby / Idle Emblem (dvLED-safe)")
        self.chk_standby_emblem.setToolTip("Optional slide-10 emblem watermark on OutputWindow (uses #000000 floor on Black, alpha on Transparent)")
        self.chk_standby_emblem.toggled.connect(self._on_standby_emblem_toggled)
        chk_grid = QGridLayout()
        chk_grid.setHorizontalSpacing(14)
        chk_grid.setVerticalSpacing(4)
        chk_grid.addWidget(self.chk_click_through, 0, 0)
        chk_grid.addWidget(self.chk_allow_fullscreen_overlay, 0, 1)
        chk_grid.addWidget(self.chk_blackout_bg, 1, 0)
        chk_grid.addWidget(self.chk_align, 1, 1)
        chk_grid.addWidget(self.chk_black_curtain, 2, 0)
        chk_grid.addWidget(self.chk_standby_emblem, 2, 1)
        layout.addLayout(chk_grid)

        bo_row = QHBoxLayout()
        bo_row.setSpacing(8)
        bo_row.addWidget(QLabel("Blackout Mode:"))
        self.cmb_blackout_mode = QComboBox()
        for bm in BLACKOUT_MODES:
            self.cmb_blackout_mode.addItem(BLACKOUT_MODE_LABELS[bm], bm)
        self.cmb_blackout_mode.currentIndexChanged.connect(
            lambda idx: self._on_blackout_mode_changed(self.cmb_blackout_mode.itemData(idx))
        )
        bo_row.addWidget(self.cmb_blackout_mode)
        bo_row.addWidget(QLabel("Fade:"))
        self.spn_blackout_fade = QDoubleSpinBox()
        self.spn_blackout_fade.setRange(0.2, 4.0)
        self.spn_blackout_fade.setSingleStep(0.1)
        self.spn_blackout_fade.setDecimals(1)
        self.spn_blackout_fade.setSuffix(" s")
        self.spn_blackout_fade.setMaximumWidth(96)
        self.spn_blackout_fade.valueChanged.connect(self._on_blackout_fade_changed)
        bo_row.addWidget(self.spn_blackout_fade)
        bo_row.addStretch(1)
        layout.addLayout(bo_row)

        vid_grp = QGroupBox("Video Backdrop (Optional mpv + yt-dlp)")
        vid_v = QVBoxLayout(vid_grp)
        vid_v.setContentsMargins(10, 8, 10, 8)
        vid_v.setSpacing(6)
        vid_r1 = QHBoxLayout()
        vid_r1.setSpacing(6)
        self.txt_video_url = QLineEdit()
        self.txt_video_url.setPlaceholderText("Paste web video URL or choose local .mp4 / .mkv / .webm...")
        self.txt_video_url.setClearButtonEnabled(True)
        self.txt_video_url.returnPressed.connect(self._on_play_video_backdrop)
        self.btn_video_browse = QPushButton("File...")
        self.btn_video_browse.setObjectName("compactBtn")
        self.btn_video_browse.clicked.connect(self._on_browse_video_backdrop)
        self.btn_video_play = QPushButton("Load && Play")
        self.btn_video_play.setObjectName("compactBtn")
        self.btn_video_play.setToolTip("Launch mpv behind Transparent OutputWindow (audio feeds visualizer via loopback)")
        self.btn_video_play.clicked.connect(self._on_play_video_backdrop)
        vid_r1.addWidget(self.txt_video_url, 1)
        vid_r1.addWidget(self.btn_video_browse)
        vid_r1.addWidget(self.btn_video_play)
        vid_v.addLayout(vid_r1)

        vid_r2 = QHBoxLayout()
        vid_r2.setSpacing(6)
        self.btn_video_pause = QPushButton("Pause/Resume")
        self.btn_video_pause.setObjectName("compactBtn")
        self.btn_video_pause.clicked.connect(self._on_pause_video_backdrop)
        self.btn_video_stop = QPushButton("Stop Video")
        self.btn_video_stop.setObjectName("compactBtn")
        self.btn_video_stop.clicked.connect(self._on_stop_video_backdrop)
        self.chk_video_mute = QCheckBox("Mute Video")
        self.chk_video_mute.toggled.connect(self._on_mute_video_backdrop)
        self.chk_video_audio_only = QCheckBox("Audio Only")
        self.chk_video_audio_only.setToolTip("Stream audio only (--no-video) with no video window")
        self.chk_video_audio_only.clicked.connect(lambda checked: self._on_toggle_mpv_audio_only(bool(checked)))
        self.btn_video_sync = QPushButton("Sync Bounds")
        self.btn_video_sync.setObjectName("compactBtn")
        self.btn_video_sync.setToolTip("Align mpv backdrop to OutputWindow (X, Y, W, H)")
        self.btn_video_sync.clicked.connect(self._on_sync_video_backdrop)
        self.lbl_video_status = QLabel(self.video_backend.status_summary())
        self.lbl_video_status.setObjectName("sectionSub")
        vid_r2.addWidget(self.btn_video_pause)
        vid_r2.addWidget(self.btn_video_stop)
        vid_r2.addWidget(self.chk_video_mute)
        vid_r2.addWidget(self.chk_video_audio_only)
        vid_r2.addWidget(self.btn_video_sync)
        vid_r2.addWidget(self.lbl_video_status, 1)
        vid_v.addLayout(vid_r2)
        layout.addWidget(vid_grp)

        tools_row = QHBoxLayout()
        tools_row.setSpacing(8)
        self.btn_open_sim = QPushButton("Simulate Resolution...")
        self.btn_open_sim.clicked.connect(self.open_simulator)
        self.btn_reset_safe = QPushButton("Reset Safe Output Window")
        self.btn_reset_safe.clicked.connect(self.reset_safe_output_window)
        tools_row.addWidget(self.btn_open_sim)
        tools_row.addWidget(self.btn_reset_safe)
        tools_row.addStretch(1)
        layout.addLayout(tools_row)

        clock_grp = QGroupBox("Desktop Clock (Offline · Off by default)")
        clock_v = QVBoxLayout(clock_grp)
        clock_v.setContentsMargins(10, 6, 10, 6)
        clock_v.setSpacing(5)
        ck_row1 = QHBoxLayout()
        ck_row1.setSpacing(6)
        ck_row1.addWidget(QLabel("Mode:"))
        self.cmb_clock_behavior = QComboBox()
        for bk in CLOCK_BEHAVIORS:
            self.cmb_clock_behavior.addItem(CLOCK_BEHAVIOR_LABELS[bk], bk)
        self.cmb_clock_behavior.currentIndexChanged.connect(
            lambda idx: self._on_clock_behavior_changed(self.cmb_clock_behavior.itemData(idx))
        )
        ck_row1.addWidget(self.cmb_clock_behavior, 1)
        ck_row1.addWidget(QLabel("Style:"))
        self.cmb_clock_style = QComboBox()
        for sk in CLOCK_STYLES:
            self.cmb_clock_style.addItem(CLOCK_STYLE_LABELS[sk], sk)
        self.cmb_clock_style.currentIndexChanged.connect(
            lambda idx: self._on_clock_style_changed(self.cmb_clock_style.itemData(idx))
        )
        ck_row1.addWidget(self.cmb_clock_style, 1)
        ck_row1.addWidget(QLabel("Idle:"))
        self.spn_clock_idle = QSpinBox()
        self.spn_clock_idle.setRange(2, 300)
        self.spn_clock_idle.setSuffix(" s")
        self.spn_clock_idle.valueChanged.connect(self._on_clock_idle_changed)
        ck_row1.addWidget(self.spn_clock_idle)
        clock_v.addLayout(ck_row1)

        ck_row2 = QHBoxLayout()
        ck_row2.setSpacing(10)
        self.chk_clock_24h = QCheckBox("24-Hour")
        self.chk_clock_24h.toggled.connect(self._on_clock_24h_toggled)
        self.chk_clock_sec = QCheckBox("Seconds")
        self.chk_clock_sec.toggled.connect(self._on_clock_sec_toggled)
        self.btn_clock_color = QPushButton("Clock Color")
        self.btn_clock_color.setObjectName("compactBtn")
        self.btn_clock_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clock_color.clicked.connect(self._on_pick_clock_color)
        lbl_clk_note = QLabel("OS system clock (100% offline)")
        lbl_clk_note.setObjectName("sectionSub")
        ck_row2.addWidget(self.chk_clock_24h)
        ck_row2.addWidget(self.chk_clock_sec)
        ck_row2.addWidget(self.btn_clock_color)
        ck_row2.addStretch(1)
        ck_row2.addWidget(lbl_clk_note)
        clock_v.addLayout(ck_row2)
        layout.addWidget(clock_grp)

        layout.addStretch(1)
        return tab

    def _build_presets_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        pr_top = QHBoxLayout()
        pr_top.setSpacing(8)
        self.cmb_presets = QComboBox()
        btn_load_p = QPushButton("Load")
        btn_save_p = QPushButton("Save As...")
        btn_ref_p = QPushButton("Refresh")
        btn_load_p.clicked.connect(self._on_load_selected_preset)
        btn_save_p.clicked.connect(self._on_save_preset_as)
        btn_ref_p.clicked.connect(self.refresh_presets)
        pr_top.addWidget(self.cmb_presets, 1)
        pr_top.addWidget(btn_load_p)
        pr_top.addWidget(btn_save_p)
        pr_top.addWidget(btn_ref_p)
        layout.addLayout(pr_top)

        lp_row = QHBoxLayout()
        self.chk_apply_lyric_preset = QCheckBox("Apply Lyric Style when recalling presets (never changes Enable or Sync)")
        self.chk_apply_lyric_preset.toggled.connect(self._on_apply_lyric_preset_toggled)
        btn_open_studio = QPushButton("Open Lyric Studio")
        btn_open_studio.setObjectName("compactBtn")
        btn_open_studio.clicked.connect(lambda: self.apply_experience_mode("studio"))
        lp_row.addWidget(self.chk_apply_lyric_preset)
        lp_row.addStretch(1)
        lp_row.addWidget(btn_open_studio)
        layout.addLayout(lp_row)

        self.slot_group = QGroupBox("Quick-Recall Hotkey Slots (Keys 1–4)")
        slot_layout = QVBoxLayout(self.slot_group)
        slot_layout.setContentsMargins(10, 10, 10, 10)
        slot_layout.setSpacing(8)
        self.lbl_sub_presets = QLabel("")
        self.lbl_sub_presets.setObjectName("sectionSub")
        slot_layout.addWidget(self.lbl_sub_presets)

        cards_grid = QGridLayout()
        cards_grid.setSpacing(10)
        for slot in range(1, 5):
            card = PresetCardWidget(
                slot=slot,
                on_recall=self.recall_preset_slot,
                on_save=self.save_preset_slot,
                metrics=self._metrics,
            )
            self._preset_cards[slot] = card
            self._preset_recall_btns[slot] = card.btn_recall
            cards_grid.addWidget(card, (slot - 1) // 2, (slot - 1) % 2)
        slot_layout.addLayout(cards_grid)
        layout.addWidget(self.slot_group)
        layout.addStretch(1)
        return tab

    def _apply_accessible_names(self) -> None:
        """Assign accessible names & descriptions for keyboard/screen-reader navigation."""
        pairs = [
            (self.btn_exp_easy, "Easy Mode", "Switch to Easy Mode"),
            (self.btn_exp_studio, "Studio Mode", "Switch to Studio Lyric Mode"),
            (self.btn_exp_pro, "Pro Mode", "Switch to Pro Engineer Mode"),
            (self.btn_quick_setup, "Quick Setup Wizard", "Open 3-step setup wizard"),
            (self.cmb_ui_scale, "UI Scale", "Change control window scale"),
            (self.cmb_ui_skin, "UI Skin", "Change control window appearance"),
            (self.cmb_label_style, "Label Style", "Switch Technical, Bilingual, or Classical labels"),
            (self.btn_about, "About Harmonia and Shortcuts", "Open Harmonia info and keyboard shortcuts"),
            (self.signal_meter, "Input Signal Level", "Live audio input dBFS meter"),
            (self.btn_stream_url, "Stream URL via mpv", "Open URL dialog to play web/video stream via mpv"),
            (self.btn_audio_expand, "Audio Setup Toggle", "Expand or collapse full audio input controls"),
            (self.btn_blackout, "Blackout", "Toggle output blackout"),
            (self.btn_freeze, "Freeze", "Freeze or unfreeze visualizer"),
            (self.btn_align, "Alignment Grid", "Toggle pixel alignment guide on output"),
            (self.btn_redeploy_output, "Redeploy Output", "Re-open and raise the visualizer output window at its saved position and size"),
            (self.btn_test_signal, "Test Signal", "Toggle silent visual test signal"),
            (self.cmb_test_mode, "Test Signal Mode", "Choose test signal pattern"),
            (self.cmb_input_mode, "Audio Input Mode", "Select audio input source"),
            (self.cmb_device, "Audio Device", "Select audio input or loopback device"),
            (self.easy_cmb_input, "Easy Sound Source", "Select sound source"),
            (self.easy_cmb_device, "Easy Audio Device", "Select audio device"),
            (self.easy_cmb_profile, "Easy Target Display", "Select target display or LED wall size"),
            (self.easy_cmb_bg, "Easy Background Mode", "Select output background mode"),
            (self.easy_cmb_palette, "Easy Color Palette", "Select visualizer color palette"),
            (self.easy_sld_dimmer, "Brightness Dimmer", "Adjust LED master dimmer"),
            (self.easy_sld_opacity, "See-Through Opacity", "Adjust visualizer opacity"),
            (self.cmb_profile, "Target Display Profile", "Select saved display profile"),
            (self.cmb_bg_mode, "Background Mode", "Select output background mode"),
            (self.cmb_palette, "Color Palette", "Select visualizer color palette"),
            (self.cmb_direction, "Response Direction", "Select direction the visualizer response moves"),
            (self.easy_cmb_direction, "Easy Response Direction", "Select direction the visualizer response moves"),
            (self.sld_bands, "Frequency Bands", "Adjust number of frequency bands"),
            (self.sld_gain, "Input Gain", "Adjust input gain in dB"),
            (self.sld_floor, "Noise Floor", "Adjust noise floor in dB"),
            (self.sld_tilt, "High Frequency Tilt", "Adjust high frequency tilt"),
            (self.sld_attack, "Attack Snap", "Adjust visualizer attack speed"),
            (self.sld_decay, "Decay Smoothness", "Adjust visualizer decay smoothness"),
            (self.sld_dimmer, "LED Master Dimmer", "Adjust LED master dimmer"),
            (self.sld_opacity, "EQ Opacity", "Adjust EQ layer opacity"),
            (self.sld_noise_gate, "Noise Gate", "Adjust silence noise gate threshold"),
            (self.chk_click_through, "Click-Through Overlay", "Pass mouse clicks through output window"),
            (self.chk_blackout_bg, "Blackout Hides Background", "Fill solid black on blackout"),
            (self.chk_auto_gain, "Auto Gain", "Enable automatic gain control"),
            (self.chk_symmetry, "Bass Symmetry", "Mirror spectrum from center"),
            (self.chk_peaks, "Peak Caps", "Show peak hold caps"),
            (self.chk_flip_v, "Flip Vertical", "Flip output vertically"),
            (self.seek_slider, "Track Seek Position", "Scrub playback position"),
            (self.cmb_presets, "Saved Preset File", "Select a saved preset file"),
            (self.cmb_filter_mode, "Library Filter Type", "Filter music library by Artist, Album, or Folder"),
            (self.cmb_filter_val, "Library Filter Value", "Select artist, album, or folder"),
            (self.cmb_sort, "Library Sort Order", "Sort music library tracks"),
            (self.st_cmb_size_mode, "Lyric Font Size Mode", "Choose lyric sizing mode"),
            (self.st_sld_size, "Lyric Font Size", "Adjust lyric text size"),
            (self.st_sld_outline, "Lyric Outline Thickness", "Adjust lyric text outline width"),
            (self.st_spn_pad_x, "Lyric Horizontal Padding", "Adjust lyric horizontal box padding"),
            (self.st_spn_pad_y, "Lyric Vertical Padding", "Adjust lyric vertical box padding"),
            (self.spn_stage_cycle, "Stage Auto-Cycle Interval", "Seconds between automatic Mythic stage transitions"),
            (self.spn_stage_xfade, "Stage Crossfade Duration", "Crossfade duration in seconds when switching stages"),
            (self.spn_min_hz, "Minimum Frequency (Hz)", "Lowest frequency shown on spectrum"),
            (self.spn_max_hz, "Maximum Frequency (Hz)", "Highest frequency shown on spectrum"),
            (self.spn_w, "Output Width (px)", "Output canvas width in physical pixels"),
            (self.spn_h, "Output Height (px)", "Output canvas height in physical pixels"),
            (self.cmb_bg_fit, "Background Image Fit", "Choose how background image scales to output"),
            (self.spn_bg_slide_sec, "Slideshow Interval (Seconds)", "Seconds per image in folder slideshow"),
            (self.chk_bg_slide_shuffle, "Slideshow Shuffle", "Shuffle images in background slideshow"),
            (self.btn_bg_slide_next, "Next Slideshow Image", "Advance to next slideshow image"),
            (self.spn_blackout_fade, "Blackout Fade Duration", "Fade duration in seconds for Blackout"),
            (self.spn_clock_idle, "Clock Auto-Idle Delay", "Seconds of silence before Auto-Idle clock appears"),
            (self.cmb_playback_dev, "Playback Output Device", "Select audio output device for built-in player"),
            (self.st_sld_glow, "Lyric Vocal Glow Intensity", "Adjust lyric vocal glow intensity"),
            (self.st_sld_shadow_op, "Lyric Shadow Opacity", "Adjust lyric drop shadow opacity"),
            (self.st_spn_trans_ms, "Lyric Transition Duration", "Lyric transition duration in milliseconds"),
            (self.st_spn_mx, "Lyric Horizontal Offset", "Adjust lyric horizontal position offset"),
            (self.st_spn_my, "Lyric Vertical Offset", "Adjust lyric vertical position offset"),
            (self.st_spn_min_h, "Lyric Low-Resolution Auto-Hide Height", "Minimum output height in pixels for lyrics"),
            (self.btn_classic_browser, "Open Classic Library Browser", "Open multi-pane library browser"),
            (self.np_btn_browser, "Open Classic Library Browser", "Open multi-pane library browser"),
            (self.easy_btn_browser, "Open Classic Library Browser", "Open multi-pane library browser"),
            (self.txt_video_url, "Video Backdrop URL or File", "Paste web video URL or local video path"),
            (self.btn_video_browse, "Browse Video Backdrop File", "Choose local video file for mpv backdrop"),
            (self.btn_video_play, "Load and Play Video Backdrop", "Start mpv video backdrop behind transparent output"),
            (self.btn_video_pause, "Pause or Resume Video Backdrop", "Toggle mpv playback pause"),
            (self.btn_video_stop, "Stop Video Backdrop", "Stop mpv video backdrop"),
            (self.chk_video_mute, "Mute Video Backdrop", "Mute or unmute mpv video audio"),
            (self.chk_video_audio_only, "Video Backdrop Audio Only", "Stream audio only without opening a video window"),
            (self.btn_video_sync, "Sync Video Backdrop Bounds", "Align mpv window to OutputWindow bounds"),
        ]
        for widget, name, desc in pairs:
            if widget is not None:
                widget.setAccessibleName(name)
                widget.setAccessibleDescription(desc)
        for qb in self._band_quick_btns:
            qb.setAccessibleName(f"Set {qb.text().strip()} Frequency Bands")

        # Ensure 100% of interactive controls have a descriptive accessibleName (zero generic placeholders)
        def _clean_lbl(s: str) -> str:
            return str(s or "").replace("&&", "&").strip().rstrip(":").strip()

        def _is_descriptive_lbl(lbl_widget: QLabel) -> bool:
            if lbl_widget.objectName() in ("valReadout", "statusBadge", "nasPill", "sectionSub"):
                return False
            t = _clean_lbl(lbl_widget.text())
            if not t or t.startswith(("NAS:", "Default (")):
                return False
            return not any(c.isdigit() for c in t.split()[0]) or len(t.split()) > 2

        def _find_layout_label(target: QWidget) -> str:
            par = target.parentWidget()
            if par is None or par.layout() is None:
                return ""
            def _scan_lay(lay) -> str:
                if isinstance(lay, QGridLayout):
                    for r in range(lay.rowCount()):
                        for c in range(lay.columnCount()):
                            it = lay.itemAtPosition(r, c)
                            if it is not None and it.widget() is target:
                                for cc in range(c - 1, -1, -1):
                                    lit = lay.itemAtPosition(r, cc)
                                    if lit is not None and isinstance(lit.widget(), QLabel) and _is_descriptive_lbl(lit.widget()):
                                        return _clean_lbl(lit.widget().text())
                                return ""
                prev_lbl = ""
                for idx in range(lay.count()):
                    it = lay.itemAt(idx)
                    if it is None:
                        continue
                    wid = it.widget()
                    if wid is target:
                        if prev_lbl:
                            return prev_lbl
                    elif isinstance(wid, QLabel) and _is_descriptive_lbl(wid):
                        prev_lbl = _clean_lbl(wid.text())
                    elif it.layout() is not None:
                        found = _scan_lay(it.layout())
                        if found:
                            return found
                return ""
            res = _scan_lay(par.layout())
            if res:
                return res
            gp = par
            while gp is not None:
                if isinstance(gp, QGroupBox) and gp.title().strip():
                    return _clean_lbl(gp.title())
                gp = gp.parentWidget()
            return ""

        for w in self.findChildren(QWidget):
            if not isinstance(w, (QSlider, QComboBox, QSpinBox, QDoubleSpinBox, QCheckBox, QPushButton)):
                continue
            if not w.accessibleName().strip():
                txt = _clean_lbl(w.text()) if hasattr(w, "text") else ""
                tip = str(w.toolTip() or "").strip().splitlines()[0] if w.toolTip() else ""
                lbl_near = _find_layout_label(w)
                obj = str(w.objectName() or "").strip()
                if txt and (
                    not any(c.isdigit() for c in txt.split()[0]) or len(txt.split()) > 2
                ):
                    inferred = txt
                elif lbl_near:
                    inferred = f"{lbl_near} ({txt})" if txt else lbl_near
                elif txt:
                    inferred = txt
                elif tip:
                    inferred = tip[:64]
                elif obj:
                    inferred = obj
                else:
                    inferred = f"{type(w).__name__} control"
                w.setAccessibleName(inferred)
                if tip and not w.accessibleDescription().strip():
                    w.setAccessibleDescription(tip)

    def _sync_controls_from_state(self) -> None:
        self._updating_ui = True
        try:
            if self.state.mode in self._mode_buttons:
                self._mode_buttons[self.state.mode].setChecked(True)
            self.easy_cmb_mode.setCurrentText(self.state.mode)
            for sh, btn in self._shape_buttons.items():
                btn.setChecked(sh == self.state.bar_shape)
            for sh, btn in self._easy_shape_btns.items():
                btn.setChecked(sh == self.state.bar_shape)
            if self.state.scale_mode in self._scale_buttons:
                self._scale_buttons[self.state.scale_mode].setChecked(True)
            pal_idx = self.cmb_palette.findData(self.state.palette)
            if pal_idx >= 0:
                self.cmb_palette.setCurrentIndex(pal_idx)
            epal_idx = self.easy_cmb_palette.findData(self.state.palette)
            if epal_idx >= 0:
                self.easy_cmb_palette.setCurrentIndex(epal_idx)
            self._refresh_color_swatches()
            skin_idx = self.cmb_ui_skin.findData(self.state.ui_skin)
            if skin_idx >= 0:
                self.cmb_ui_skin.setCurrentIndex(skin_idx)
            style_idx = self.cmb_label_style.findData(normalize_style(self.state.ui_label_style))
            if style_idx >= 0:
                self.cmb_label_style.setCurrentIndex(style_idx)

            is_freq = self.state.scale_mode == "frequency"
            self.spn_min_hz.setValue(int(round(self.state.min_hz)))
            self.spn_max_hz.setValue(int(round(self.state.max_hz)))
            self.spn_min_hz.setEnabled(is_freq)
            self.spn_max_hz.setEnabled(is_freq)

            self.sld_bands.setEnabled(self.state.scale_mode != "chroma")
            self.sld_bands.setValue(self.state.bands)
            self.lbl_bands.setText("12*" if self.state.scale_mode == "chroma" else str(self.state.bands))
            self._update_band_hint()

            gain_step = int(round(self.state.gain_db * 2.0))
            self.sld_gain.setValue(gain_step)
            self.lbl_gain.setText(f"{self.state.gain_db:+.1f} dB")
            self.easy_sld_sens.setValue(max(-12, min(48, gain_step)))
            self.easy_lbl_sens.setText(f"{self.state.gain_db:+.1f} dB")

            floor_i = int(round(self.state.floor_db))
            self.sld_floor.setValue(floor_i)
            self.lbl_floor.setText(f"{floor_i} dB")

            tilt_step = int(round(self.state.tilt_db_oct * 2.0))
            self.sld_tilt.setValue(tilt_step)
            self.lbl_tilt.setText(f"{self.state.tilt_db_oct:+.1f} dB/o")

            att_pct = int(round(self.state.attack * 100))
            self.sld_attack.setValue(att_pct)
            self.lbl_attack.setText(f"{att_pct}%")

            dec_pct = int(round(self.state.decay * 100))
            self.sld_decay.setValue(dec_pct)
            self.lbl_decay.setText(f"{dec_pct}%")

            dim_pct = int(round(self.state.dimmer * 100))
            self.sld_dimmer.setValue(dim_pct)
            self.lbl_dimmer.setText(f"{dim_pct}%")
            self.easy_sld_dimmer.setValue(dim_pct)
            self.easy_lbl_dimmer.setText(f"{dim_pct}%")

            opa_pct = int(round(self.state.eq_opacity * 100))
            self.sld_opacity.setValue(opa_pct)
            self.lbl_opacity.setText(f"{opa_pct}%")
            self.easy_sld_opacity.setValue(opa_pct)
            self.easy_lbl_opacity.setText(f"{opa_pct}%")

            self.sld_bar_gap.setValue(self.state.bar_gap)
            self.lbl_bar_gap.setText(f"{self.state.bar_gap} px")

            self.chk_symmetry.setChecked(self.state.symmetry)
            self.chk_peaks.setChecked(self.state.peak_caps)
            pk_idx = self.cmb_peak_effect.findData(self.state.peak_effect)
            if pk_idx >= 0:
                self.cmb_peak_effect.setCurrentIndex(pk_idx)
            epk_idx = self.easy_cmb_peak_effect.findData(self.state.peak_effect)
            if epk_idx >= 0:
                self.easy_cmb_peak_effect.setCurrentIndex(epk_idx)
            cb_idx = self.cmb_clock_behavior.findData(self.state.clock.behavior)
            if cb_idx >= 0:
                self.cmb_clock_behavior.setCurrentIndex(cb_idx)
            ecb_idx = self.easy_cmb_clock_beh.findData(self.state.clock.behavior)
            if ecb_idx >= 0:
                self.easy_cmb_clock_beh.setCurrentIndex(ecb_idx)
            cs_idx = self.cmb_clock_style.findData(self.state.clock.style)
            if cs_idx >= 0:
                self.cmb_clock_style.setCurrentIndex(cs_idx)
            ecs_idx = self.easy_cmb_clock_style.findData(self.state.clock.style)
            if ecs_idx >= 0:
                self.easy_cmb_clock_style.setCurrentIndex(ecs_idx)
            self.spn_clock_idle.setValue(int(self.state.clock.idle_delay_sec))
            self.spn_clock_idle.setEnabled(self.state.clock.behavior == "auto_idle")
            self.chk_clock_24h.setChecked(bool(self.state.clock.use_24h))
            self.chk_clock_sec.setChecked(bool(self.state.clock.show_seconds))
            self._refresh_clock_color_swatch()
            dir_idx = self.cmb_direction.findData(self.state.response_direction)
            if dir_idx >= 0:
                self.cmb_direction.setCurrentIndex(dir_idx)
            edir_idx = self.easy_cmb_direction.findData(self.state.response_direction)
            if edir_idx >= 0:
                self.easy_cmb_direction.setCurrentIndex(edir_idx)
            self.chk_flip_v.setChecked(self.state.flip_vertical)

            self.btn_blackout.setChecked(self.state.blackout)
            self.easy_btn_blackout.setChecked(self.state.blackout)
            self.btn_freeze.setChecked(self.state.freeze)
            self.easy_btn_freeze.setChecked(self.state.freeze)
            self.btn_align.setChecked(self.state.align_grid)
            self.easy_btn_align.setChecked(self.state.align_grid)
            self.chk_align.setChecked(self.state.align_grid)
            self.cmb_bg_mode.setCurrentText(self.state.bg_mode)
            self.easy_cmb_bg.setCurrentText(self.state.bg_mode)
            self.easy_btn_bg_img.setVisible(self.state.bg_mode == "Image")
            self.easy_btn_bg_folder.setVisible(self.state.bg_mode == "Image")
            self._refresh_bg_image_label()
            bf_idx = self.cmb_bg_fit.findData(self.state.bg_image_fit)
            if bf_idx >= 0:
                self.cmb_bg_fit.setCurrentIndex(bf_idx)
            self.spn_bg_slide_sec.setValue(int(self.state.bg_slideshow_interval_sec))
            self.chk_bg_slide_shuffle.setChecked(bool(self.state.bg_slideshow_shuffle))
            bgd_pct = int(round(self.state.bg_image_dim * 100))
            self.sld_bg_dim.setValue(bgd_pct)
            self.lbl_bg_dim.setText(f"{bgd_pct}%")
            self.chk_stage_cycle.setChecked(bool(self.state.stage_auto_cycle))
            self.spn_stage_cycle.setValue(int(self.state.stage_cycle_sec))
            self.spn_stage_xfade.setValue(float(self.state.stage_crossfade_sec))
            ov_pct = int(round(self.state.overload_threshold * 100))
            self.sld_overload.setValue(ov_pct)
            self.lbl_overload.setText(f"{ov_pct}%")
            for s_slot, s_btn in self._mythic_stage_btns.items():
                s_btn.setChecked(s_slot == self._active_mythic_slot)
            self.sld_edge_pad.setValue(self.state.edge_pad)
            self.lbl_edge_pad.setText(f"{self.state.edge_pad} px")
            gam_i = int(round(self.state.led_gamma * 10.0))
            self.sld_gamma.setValue(gam_i)
            self.lbl_gamma.setText(f"{self.state.led_gamma:.1f}")
            self.chk_click_through.setChecked(self.state.click_through)
            self.chk_allow_fullscreen_overlay.setChecked(
                bool(getattr(self.state, "allow_fullscreen_overlay_on_control_screen", False))
            )
            self.chk_blackout_bg.setChecked(self.state.blackout_hides_bg)
            self._update_header_tagline()
            self.refresh_display_profiles()
            self._apply_player_visibility()
            if self.state.setup_completed and self._audio_expanded:
                self._audio_expanded = False
            self.src_group.setVisible(self._audio_expanded)
            self.btn_audio_expand.setChecked(self._audio_expanded)
            self.btn_audio_expand.setText("Audio Setup ▴" if self._audio_expanded else "Audio Setup ▾")
            bm_idx = self.cmb_blackout_mode.findData(self.state.blackout_mode)
            if bm_idx >= 0:
                self.cmb_blackout_mode.setCurrentIndex(bm_idx)
            ebm_idx = self.easy_cmb_blackout_mode.findData(self.state.blackout_mode)
            if ebm_idx >= 0:
                self.easy_cmb_blackout_mode.setCurrentIndex(ebm_idx)
            self.spn_blackout_fade.setValue(float(self.state.blackout_fade_sec))
            self.spn_blackout_fade.setEnabled(self.state.blackout_mode == "fade")
            self._update_blackout_button_labels()
            self.chk_black_curtain.setChecked(self.state.black_curtain)
            self.chk_standby_emblem.setChecked(bool(self.state.show_emblem_watermark))

            self.spn_x.setValue(self.state.output_x)
            self.spn_y.setValue(self.state.output_y)
            self.spn_w.setValue(self.state.output_w)
            self.spn_h.setValue(self.state.output_h)
            self.lbl_preview_info.setText(
                f"{self.state.output_w} x {self.state.output_h} @ ({self.state.output_x}, {self.state.output_y})"
            )

            vol_pct = int(round(self.state.volume * 100))
            self.vol_slider.setValue(vol_pct)
            self.lbl_vol.setText(f"{vol_pct}%")
            self.chk_pre_fader.setChecked(self.state.pre_fader)
            self.btn_shuffle.setChecked(self.state.shuffle)
            self.btn_repeat.setText(f"Rpt: {self.state.repeat_mode.capitalize()}")

            mode_idx = self.cmb_input_mode.findData(self.state.input_mode)
            if mode_idx >= 0:
                self.cmb_input_mode.setCurrentIndex(mode_idx)
            emode_idx = self.easy_cmb_input.findData(self.state.input_mode)
            if emode_idx >= 0:
                self.easy_cmb_input.setCurrentIndex(emode_idx)
            self.chk_auto_gain.setChecked(self.state.auto_gain)
            self.easy_chk_auto_gain.setChecked(self.state.auto_gain)
            gate_val = int(round(active_noise_gate_db(self.state)))
            self.sld_noise_gate.setValue(gate_val)
            self.lbl_noise_gate.setText(f"{gate_val} dB")
            mb_i = int(round(self.state.mic_boost_db))
            self.pro_sld_mic_boost.setValue(mb_i)
            self.easy_sld_mic_boost.setValue(mb_i)
            self.pro_lbl_mic_boost.setText(f"+{mb_i} dB")
            self.easy_lbl_mic_boost.setText(f"+{mb_i} dB")
            self.pro_chk_mic_hp.setChecked(self.state.mic_highpass)
            self.easy_chk_mic_hp.setChecked(self.state.mic_highpass)
            is_mic = self.state.input_mode == "microphone"
            self.pro_mic_row.setVisible(is_mic)
            self.easy_mic_row.setVisible(is_mic)

            # Sync Studio Mode quick EQ + all lyric settings
            self.st_cmb_mode.setCurrentText(self.state.mode)
            spal_idx = self.st_cmb_palette.findData(self.state.palette)
            if spal_idx >= 0:
                self.st_cmb_palette.setCurrentIndex(spal_idx)
            self.st_sld_dimmer.setValue(dim_pct)
            self.st_lbl_dimmer.setText(f"{dim_pct}%")
            self.st_btn_blackout.setChecked(self.state.blackout)
            self.st_btn_freeze.setChecked(self.state.freeze)
            self.st_btn_align.setChecked(self.state.align_grid)
            self.st_lbl_preview_info.setText(
                f"{self.state.output_w} x {self.state.output_h} @ ({self.state.output_x}, {self.state.output_y})"
            )

            ls = self.state.lyrics
            self.st_chk_enabled.setChecked(ls.enabled)
            self.st_chk_auto_show.setChecked(ls.auto_show_when_present)
            self.easy_chk_show_lyrics.setChecked(ls.enabled)
            self.st_chk_only.setChecked(ls.lyrics_only)
            lyr_idx = self.st_cmb_layer.findData(ls.layer_order)
            if lyr_idx >= 0:
                self.st_cmb_layer.setCurrentIndex(lyr_idx)
            self.chk_apply_lyric_preset.setChecked(ls.apply_on_preset)
            self.st_chk_override_lr.setChecked(ls.override_low_res)
            self.st_chk_plain_txt.setChecked(ls.allow_plain_txt)
            self.st_spn_min_h.setValue(ls.auto_hide_below_px)

            dm_idx = self.st_cmb_disp_mode.findData(ls.display_mode)
            if dm_idx >= 0:
                self.st_cmb_disp_mode.setCurrentIndex(dm_idx)
            f_idx = self.st_cmb_font.findText(ls.font_family)
            if f_idx >= 0:
                self.st_cmb_font.setCurrentIndex(f_idx)
            wk_idx = self.st_cmb_weight.findData(ls.font_weight)
            if wk_idx >= 0:
                self.st_cmb_weight.setCurrentIndex(wk_idx)
            cs_idx = self.st_cmb_case.findData(ls.text_case)
            if cs_idx >= 0:
                self.st_cmb_case.setCurrentIndex(cs_idx)
            sm_idx = self.st_cmb_size_mode.findData(ls.font_size_mode)
            if sm_idx >= 0:
                self.st_cmb_size_mode.setCurrentIndex(sm_idx)
            if ls.font_size_mode == "px":
                self.st_sld_size.setRange(8, 280)
                self.st_sld_size.setValue(ls.font_size_px)
                self.st_lbl_size.setText(f"{ls.font_size_px} px")
            else:
                self.st_sld_size.setRange(15, 240)
                self.st_sld_size.setValue(int(round(ls.font_size_pct * 10.0)))
                self.st_lbl_size.setText(f"{ls.font_size_pct:.1f}%")
            self.st_chk_autofit.setChecked(ls.auto_fit)
            self.st_chk_italic.setChecked(ls.italic)
            self.st_chk_wrap.setChecked(ls.word_wrap)
            self.st_sld_letter_sp.setValue(int(round(ls.letter_spacing * 10.0)))
            self.st_lbl_letter_sp.setText(f"{ls.letter_spacing:.1f}")
            self.st_sld_line_sp.setValue(int(round(ls.line_spacing * 100.0)))
            self.st_lbl_line_sp.setText(f"{ls.line_spacing:.2f}x")
            self.st_sld_text_op.setValue(int(round(ls.text_opacity * 100.0)))
            self.st_lbl_text_op.setText(f"{int(round(ls.text_opacity * 100.0))}%")
            self.st_sld_sec_op.setValue(int(round(ls.secondary_opacity * 100.0)))
            self.st_lbl_sec_op.setText(f"{int(round(ls.secondary_opacity * 100.0))}%")
            self.st_sld_sec_sc.setValue(int(round(ls.secondary_scale * 100.0)))
            self.st_lbl_sec_sc.setText(f"{int(round(ls.secondary_scale * 100.0))}%")
            self.st_chk_outline.setChecked(ls.outline_enabled)
            self.st_sld_outline.setValue(int(round(ls.outline_px * 10.0)))
            self.st_lbl_outline.setText(f"{ls.outline_px:.1f}")
            self.st_chk_shadow.setChecked(ls.shadow_enabled)
            self.st_sld_shadow_op.setValue(int(round(ls.shadow_opacity * 100.0)))
            self.st_lbl_shadow_op.setText(f"{int(round(ls.shadow_opacity * 100.0))}%")
            bx_idx = self.st_cmb_box.findData(ls.box_mode)
            if bx_idx >= 0:
                self.st_cmb_box.setCurrentIndex(bx_idx)
            self.st_sld_box_op.setValue(int(round(ls.box_opacity * 100.0)))
            self.st_lbl_box_op.setText(f"{int(round(ls.box_opacity * 100.0))}%")
            self.st_spn_pad_x.setValue(ls.box_pad_x)
            self.st_spn_pad_y.setValue(ls.box_pad_y)
            self.st_spn_radius.setValue(ls.box_radius)

            if ls.anchor in self._st_anchor_btns:
                self._st_anchor_btns[ls.anchor].setChecked(True)
            al_idx = self.st_cmb_align.findData(ls.text_align)
            if al_idx >= 0:
                self.st_cmb_align.setCurrentIndex(al_idx)
            if ls.rotation in self._st_rot_btns:
                self._st_rot_btns[ls.rotation].setChecked(True)
            tr_idx = self.st_cmb_trans.findData(ls.transition)
            if tr_idx >= 0:
                self.st_cmb_trans.setCurrentIndex(tr_idx)
            self.st_spn_trans_ms.setValue(ls.transition_ms)
            self.st_sld_off_x.setValue(int(round(ls.offset_x_pct * 10.0)))
            self.st_sld_off_y.setValue(int(round(ls.offset_y_pct * 10.0)))
            self.st_sld_max_w.setValue(int(round(ls.max_width_pct)))
            self.st_lbl_max_w.setText(f"{int(round(ls.max_width_pct))}%")
            self.st_spn_mx.setValue(int(round(ls.margin_x_pct)))
            self.st_spn_my.setValue(int(round(ls.margin_y_pct)))
            self.st_sld_sync.setValue(ls.sync_offset_ms)
            self.st_lbl_sync.setText(f"{ls.sync_offset_ms:+d} ms" if ls.sync_offset_ms != 0 else "0 ms")
            self._sync_studio_karaoke_glow()
            self._sync_studio_lyric_reactive()
            self._update_lyric_offset_labels()
            self._refresh_studio_color_swatches()
            self._refresh_lyric_status_ui()
        finally:
            self._updating_ui = False

    def _on_diag_toggled(self, checked: bool) -> None:
        self.lbl_diag.setVisible(checked)
        if checked:
            self._update_diag_label()

    def _update_diag_label(self, diag: dict | None = None) -> None:
        if not self.btn_diag.isChecked():
            return
        d = diag if diag is not None else self.loopback.get_diagnostics()
        peak_db = float(d["peak_dbfs"])
        pk_str = "-inf dB" if peak_db <= -100.0 else f"{peak_db:.1f} dB"
        self.lbl_diag.setText(
            f"cb/s: {d['cb_per_sec']:.1f} | max gap: {d['max_gap_ms']:.1f} ms | "
            f"peak: {pk_str} | {d['fmt_name']} / {d['sample_rate']} Hz / {d['channels']} ch | "
            f"flags: {d['status_flags']} | last: {d['last_reconnect_reason']}"
        )

    def _update_audio_source_ui(self, now: float | None = None) -> None:
        mode = self.state.input_mode
        lb_avail = LoopbackEngine.is_available()
        is_live = mode != "local_player"
        self.cmb_device.setEnabled(lb_avail and mode in ("pinned_loopback", "microphone", "line_in"))
        self.easy_cmb_device.setEnabled(lb_avail and mode in ("pinned_loopback", "microphone", "line_in"))
        self.btn_refresh_audio.setEnabled(lb_avail and is_live)
        self.easy_btn_refresh.setEnabled(lb_avail and is_live)

        fs = self._metrics["font_base"]

        def _set_easy_hint(level: str, msg: str) -> None:
            color_map = {
                "ok": ("#6ee7b7", "#14352A"),
                "idle": ("#93c5fd", "#0E1522"),
                "quiet": ("#F2B94B", "#261E0E"),
                "clip": ("#fca5a5", "#2E1216"),
                "warn": ("#fbbf24", "#261E0E"),
            }
            fg, bg = color_map.get(level, ("#93c5fd", "#0E1522"))
            self.easy_lbl_hint.setText(msg)
            self.easy_lbl_hint.setStyleSheet(
                f"color: {fg}; background: {bg}; border: 1px solid #253042; "
                f"border-radius: 6px; padding: 6px 10px; font-size: {fs}px;"
            )

        if self.btn_test_signal.isChecked():
            label = self.cmb_test_mode.currentText()
            self.lbl_audio_status.setText(f"Test: {label}")
            self.lbl_audio_status.setStyleSheet(f"color: #c084fc; font-weight: 600; font-size: {fs}px; background-color: transparent;")
            _set_easy_hint("ok", f"Playing silent visual test ({label}) — turn off when ready for live sound.")
            self._update_diag_label()
            return

        if is_live:
            if not lb_avail:
                self.lbl_audio_status.setText("Audio capture component unavailable — use Built-In Music Files")
                self.lbl_audio_status.setStyleSheet(f"color: #f87171; font-weight: 600; font-size: {fs}px; background-color: transparent;")
                _set_easy_hint("warn", "Live system audio capture is unavailable on this PC — drop files onto the player below.")
                return

            cur_t = time.monotonic() if now is None else float(now)
            d = self.loopback.get_diagnostics()
            name = d["device_name"] or "Device"
            rms_db = float(d["rms_dbfs"])
            peak_db = float(d["peak_dbfs"])
            last_audio = float(d["last_audio_time"])
            age = (cur_t - last_audio) if last_audio > 0.0 else 999.0
            active_gate = active_noise_gate_db(self.state)
            level, hint_msg = evaluate_signal_hint(
                bool(d["stream_alive"]),
                rms_db,
                peak_db,
                age,
                active_gate,
                input_mode=self.state.input_mode,
            )
            if not d["stream_alive"]:
                reason = d["error_reason"] or "Stream inactive"
                self.lbl_audio_status.setText(f"Reconnecting: {reason}")
                self.lbl_audio_status.setStyleSheet(f"color: #fbbf24; font-weight: 600; font-size: {fs}px; background-color: transparent;")
                _set_easy_hint("warn", hint_msg)
            else:
                active_now = (
                    last_audio > 0.0
                    and age <= LoopbackEngine.HOLD_SEC
                    and (rms_db >= active_gate or peak_db >= active_gate + 3.0)
                )
                if active_now:
                    self._last_above_gate_time = cur_t

                if level == "clip":
                    self.lbl_audio_status.setText(f"Input too loud: {name} ({peak_db:.1f} dB)")
                    self.lbl_audio_status.setStyleSheet(f"color: #fca5a5; font-weight: 600; font-size: {fs}px; background-color: transparent;")
                    _set_easy_hint("clip", hint_msg)
                elif self._last_above_gate_time > 0.0 and (cur_t - self._last_above_gate_time) < 1.50:
                    disp_db = rms_db if rms_db > -100.0 else self._meter_db_smooth
                    db_txt = f"{disp_db:.1f} dB" if disp_db > -90.0 else "quiet"
                    self.lbl_audio_status.setText(f"Connected — {name} ({db_txt})")
                    self.lbl_audio_status.setStyleSheet(f"color: #38bdf8; font-weight: 600; font-size: {fs}px; background-color: transparent;")
                    _set_easy_hint("quiet" if level == "quiet" else "ok", hint_msg)
                else:
                    self.lbl_audio_status.setText(f"Connected — waiting for audio ({name})")
                    self.lbl_audio_status.setStyleSheet(f"color: #93c5fd; font-weight: 600; font-size: {fs}px; background-color: transparent;")
                    _set_easy_hint("idle", "Connected — waiting for audio to play.")
            self._update_diag_label(d)
        elif self._buffering:
            lbl = self._pending_track.display_label() if self._pending_track else "track"
            self.lbl_audio_status.setText(f"Buffering: {lbl}...")
            self.lbl_audio_status.setStyleSheet(f"color: #F2B94B; font-weight: 600; font-size: {fs}px; background-color: transparent;")
            _set_easy_hint("idle", f"Loading {lbl}...")
        elif self._last_playback_notice:
            self.lbl_audio_status.setText(self._last_playback_notice)
            self.lbl_audio_status.setStyleSheet(f"color: #fbbf24; font-weight: 600; font-size: {fs}px; background-color: transparent;")
            _set_easy_hint("warn", self._last_playback_notice)
        elif self.player.is_playing():
            lbl = self._current_track.display_label() if self._current_track else "Track"
            self.lbl_audio_status.setText(f"Playing: {lbl}")
            self.lbl_audio_status.setStyleSheet(f"color: #6ee7b7; font-weight: 600; font-size: {fs}px; background-color: transparent;")
            _set_easy_hint("ok", f"Playing local file: {lbl}")
        elif self.player.is_paused():
            lbl = self._current_track.display_label() if self._current_track else "Track"
            self.lbl_audio_status.setText(f"Paused: {lbl}")
            self.lbl_audio_status.setStyleSheet(f"color: #fbbf24; font-weight: 600; font-size: {fs}px; background-color: transparent;")
            _set_easy_hint("idle", f"Paused — press Play to resume {lbl}.")
        else:
            self.lbl_audio_status.setText("Built-In Library Ready")
            self.lbl_audio_status.setStyleSheet(f"color: #00E5FF; font-weight: 600; font-size: {fs}px; background-color: transparent;")
            _set_easy_hint("idle", "Drag and drop MP3/FLAC/WAV/OGG/M4A files onto the bar below, or click Library.")

    def update_live_meter(self) -> None:
        if self.btn_test_signal.isChecked():
            self.signal_meter.setValue(80)
            self.easy_meter.setValue(80)
            self.lbl_meter_db.setText("-12.0 dB")
            self.easy_lbl_db.setText("-12.0 dB")
            self._update_audio_source_ui()
            return
        if self.state.input_mode == "local_player":
            rms_db = float(self.player.get_rms_dbfs()) if self.player.is_playing() else -120.0
            target_db = max(-60.0, min(0.0, rms_db))
            if target_db >= self._meter_db_smooth:
                self._meter_db_smooth += (target_db - self._meter_db_smooth) * 0.65
            else:
                self._meter_db_smooth += (target_db - self._meter_db_smooth) * 0.16
            pct = int(round(max(0.0, min(100.0, (self._meter_db_smooth + 60.0) / 60.0 * 100.0))))
            self.signal_meter.setValue(pct)
            self.easy_meter.setValue(pct)
            txt = "-inf dB" if (rms_db <= -100.0 and self._meter_db_smooth <= -59.5) else f"{self._meter_db_smooth:.1f} dB"
            self.lbl_meter_db.setText(txt)
            self.easy_lbl_db.setText(txt)
            self._update_audio_source_ui()
            return

        now = time.monotonic()
        d = self.loopback.get_diagnostics()
        rms_db = float(d["rms_dbfs"])
        target_db = max(-60.0, min(0.0, rms_db))
        if target_db >= self._meter_db_smooth:
            self._meter_db_smooth += (target_db - self._meter_db_smooth) * 0.60
        else:
            self._meter_db_smooth += (target_db - self._meter_db_smooth) * 0.14

        # Logarithmic dBFS bar: -60 dB = 0%, -24 dB = 60%, 0 dB = 100%
        pct = int(round(max(0.0, min(100.0, (self._meter_db_smooth + 60.0) / 60.0 * 100.0))))
        self.signal_meter.setValue(pct)
        self.easy_meter.setValue(pct)
        txt = "-inf dB" if (rms_db <= -100.0 and self._meter_db_smooth <= -59.5) else f"{self._meter_db_smooth:.1f} dB"
        self.lbl_meter_db.setText(txt)
        self.easy_lbl_db.setText(txt)
        self._update_audio_source_ui(now=now)

    def on_audio_watchdog(self) -> None:
        if self.state.input_mode == "local_player":
            return
        sel_name = (
            self.state.selected_mic_name
            if self.state.input_mode == "microphone"
            else self.state.selected_device_name
        )
        changed, _msg = self.loopback.poll_watchdog(
            mode=self.state.input_mode,
            selected_device_name=sel_name,
            auto_follow_default=self.state.auto_follow_default,
        )
        if changed:
            active = self.loopback.active_device_name()
            if active and self.state.input_mode == "default_loopback":
                self._updating_ui = True
                try:
                    self.cmb_device.clear()
                    self.cmb_device.addItem(f"{active} (Auto)")
                finally:
                    self._updating_ui = False
        self._update_audio_source_ui()

    # --- Live audio input management ---
    def set_audio_source(self, source: str) -> None:
        self.set_input_mode("local_player" if source == "local" else "default_loopback")

    def set_input_mode(self, mode: str, start_stream: bool = True) -> None:
        if mode not in INPUT_MODES:
            mode = "default_loopback"

        if mode != "local_player" and not LoopbackEngine.is_available():
            QMessageBox.information(
                self,
                "Live Audio Unavailable",
                "PyAudioWPatch is not installed in this environment.\n"
                "Switching to Built-In Media Player mode.",
            )
            mode = "local_player"

        self.state.input_mode = mode
        self.state.audio_source = "local" if mode == "local_player" else "loopback"

        self._updating_ui = True
        try:
            idx = self.cmb_input_mode.findData(mode)
            if idx >= 0:
                self.cmb_input_mode.setCurrentIndex(idx)
            eidx = self.easy_cmb_input.findData(mode)
            if eidx >= 0:
                self.easy_cmb_input.setCurrentIndex(eidx)
            is_mic = mode == "microphone"
            self.pro_mic_row.setVisible(is_mic)
            self.easy_mic_row.setVisible(is_mic)
            gv = int(round(active_noise_gate_db(self.state)))
            self.sld_noise_gate.setValue(gv)
            self.lbl_noise_gate.setText(f"{gv} dB")
        finally:
            self._updating_ui = False

        if mode == "local_player":
            self.loopback.stop()
            self.refresh_audio_devices(refresh_pa=False)
        else:
            self.player.pause()
            self.btn_play.setText("Play")
            self._last_playback_notice = ""
            self.refresh_audio_devices(refresh_pa=False)
            if start_stream:
                target = "" if mode == "default_loopback" else self.cmb_device.currentText().strip()
                if target.startswith("("):
                    target = ""
                ok, _msg = self.loopback.start(mode=mode, device_name=target)
                if ok:
                    active = self.loopback.active_device_name()
                    if mode == "microphone" and active:
                        self.state.selected_mic_name = active
                    elif mode in ("pinned_loopback", "line_in") and active:
                        self.state.selected_device_name = active
                    if mode in ("default_loopback", "pinned_loopback") and active:
                        self.state.last_loopback_device = active
                    if mode == "default_loopback" and active:
                        self._updating_ui = True
                        try:
                            self.cmb_device.clear()
                            self.cmb_device.addItem(f"{active} (Auto)")
                            self.easy_cmb_device.clear()
                            self.easy_cmb_device.addItem(f"{active} (Auto)")
                        finally:
                            self._updating_ui = False
        self._refresh_lyric_status_ui()
        self._apply_player_visibility()
        self._update_audio_source_ui()

    def _on_audio_expand_toggled(self, checked: bool) -> None:
        if self.state.ui_experience_mode == "pro":
            self.main_tabs.setCurrentIndex(self.vj_tab_index)
            self.tabs.setCurrentIndex(self.audio_tab_index)
            self.src_group.setVisible(True)
            self._updating_ui = True
            try:
                self.btn_audio_expand.setChecked(True)
                self.btn_audio_expand.setText("Audio Setup ▴")
            finally:
                self._updating_ui = False
            return
        self._audio_expanded = bool(checked)
        self.src_group.setVisible(self._audio_expanded)
        self.btn_audio_expand.setText("Audio Setup ▴" if self._audio_expanded else "Audio Setup ▾")

    def _apply_player_visibility(self) -> None:
        is_local = self.state.input_mode == "local_player"
        is_mpv = getattr(self, "_active_playback_backend", "local") == "mpv"
        self.np_bar.setVisible(is_local or is_mpv)
        if hasattr(self, "btn_np_mpv_mode"):
            self.btn_np_mpv_mode.setVisible(is_mpv)
        if hasattr(self, "easy_btn_browser"):
            self.easy_btn_browser.setVisible(is_local)

    def _on_input_mode_combo_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        mode = self.cmb_input_mode.itemData(idx)
        if isinstance(mode, str):
            self.set_input_mode(mode, start_stream=True)

    def refresh_audio_devices(self, refresh_pa: bool = False) -> None:
        mode = self.state.input_mode
        self._updating_ui = True
        try:
            self.cmb_device.clear()
            self.easy_cmb_device.clear()
            if mode == "local_player":
                self.cmb_device.addItem("(Built-In Library — Direct PCM)")
                self.easy_cmb_device.addItem("(Built-In Music Files)")
                return
            if not LoopbackEngine.is_available():
                self.cmb_device.addItem("(PyAudioWPatch not installed)")
                self.easy_cmb_device.addItem("(Unavailable)")
                return
            if mode == "default_loopback":
                if refresh_pa and not self.loopback.is_running():
                    self.loopback.list_devices("default_loopback", refresh_pa=True)
                active = self.loopback.active_device_name()
                if active:
                    label = f"{active} (Auto)"
                else:
                    default_info = self.loopback.get_default_loopback_info()
                    label = f"{default_info['name']} (Auto)" if default_info else "(No default loopback device)"
                self.cmb_device.addItem(label)
                self.easy_cmb_device.addItem(label)
                return

            devices = self.loopback.list_devices(mode=mode, refresh_pa=refresh_pa)
            if mode == "pinned_loopback":
                devices = [{"name": "Default Playback (Loopback)", "is_default": True}] + devices
            if not devices:
                empty = (
                    "(No microphones detected)"
                    if mode == "microphone"
                    else ("(No Line-In / Rig devices)" if mode == "line_in" else "(No loopback devices)")
                )
                self.cmb_device.addItem(empty)
                self.easy_cmb_device.addItem(empty)
                return
            preferred = (
                self.state.selected_mic_name
                if mode == "microphone"
                else (self.state.selected_device_name or self.state.last_loopback_device)
            )
            selected_idx = 0
            matched_saved_device = False
            for i, dev in enumerate(devices):
                name = dev["name"]
                self.cmb_device.addItem(name)
                self.easy_cmb_device.addItem(name)
                if preferred and name == preferred:
                    selected_idx = i
                    matched_saved_device = True
                elif not preferred and dev.get("is_default"):
                    selected_idx = i
            if preferred and mode == "pinned_loopback" and not matched_saved_device:
                print("Harmonia: saved loopback device is unavailable; using Default Playback (Loopback)")
                self.state.selected_device_name = ""
                self.state.last_loopback_device = ""
            self.cmb_device.setCurrentIndex(selected_idx)
            self.easy_cmb_device.setCurrentIndex(selected_idx)
        finally:
            self._updating_ui = False

        if refresh_pa and mode != "local_player":
            target = "" if mode == "default_loopback" else self.cmb_device.currentText().strip()
            if target.startswith("("):
                target = ""
            self.loopback.start(mode=mode, device_name=target, refresh_pa=True)
            self._update_audio_source_ui()

    def _on_device_changed(self, name: str) -> None:
        if self._updating_ui or not name or name.startswith("("):
            return
        mode = self.state.input_mode
        if mode not in ("pinned_loopback", "microphone", "line_in"):
            return
        if mode == "microphone":
            self.state.selected_mic_name = name
        else:
            self.state.selected_device_name = name
        if mode == "pinned_loopback":
            if name == "Default Playback (Loopback)":
                self.state.last_loopback_device = ""
                name = ""
            else:
                self.state.last_loopback_device = name
        self.loopback.start(mode=mode, device_name=name)
        self._update_audio_source_ui()

    def _on_mic_boost_changed(self, val: int) -> None:
        self.pro_lbl_mic_boost.setText(f"+{val} dB")
        self.easy_lbl_mic_boost.setText(f"+{val} dB")
        if not self._updating_ui:
            self.state.mic_boost_db = float(val)
            self._updating_ui = True
            try:
                self.pro_sld_mic_boost.setValue(val)
                self.easy_sld_mic_boost.setValue(val)
            finally:
                self._updating_ui = False

    def _on_mic_highpass_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.mic_highpass = bool(checked)
            self._updating_ui = True
            try:
                self.pro_chk_mic_hp.setChecked(bool(checked))
                self.easy_chk_mic_hp.setChecked(bool(checked))
            finally:
                self._updating_ui = False

    def _start_room_calibration(self) -> None:
        if self._mic_cal_timer is not None and self._mic_cal_timer.isActive():
            return
        self._mic_cal_samples = []
        self.pro_btn_cal_room.setEnabled(False)
        self.easy_btn_cal_room.setEnabled(False)
        self.pro_btn_cal_room.setText("Listening (1s)...")
        self.easy_btn_cal_room.setText("Listening (1s)...")
        self._mic_cal_timer = QTimer(self)
        self._mic_cal_timer.setInterval(50)
        ticks = {"n": 0}

        def _sample_tick() -> None:
            ticks["n"] += 1
            d = self.loopback.get_diagnostics()
            db = float(d["rms_dbfs"])
            if db > -100.0:
                self._mic_cal_samples.append(db)
            if ticks["n"] >= 20:
                if self._mic_cal_timer is not None:
                    self._mic_cal_timer.stop()
                self._finish_room_calibration()

        self._mic_cal_timer.timeout.connect(_sample_tick)
        self._mic_cal_timer.start()

    def _finish_room_calibration(self) -> None:
        self.pro_btn_cal_room.setEnabled(True)
        self.easy_btn_cal_room.setEnabled(True)
        self.pro_btn_cal_room.setText("Calibrate Room")
        self.easy_btn_cal_room.setText("Calibrate Room")
        if self._mic_cal_samples:
            ordered = sorted(self._mic_cal_samples)
            p90 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.90))]
            new_gate = max(-80, min(-25, int(round(p90 + 6.0))))
        else:
            new_gate = -45
        self.state.mic_gate_db = float(new_gate)
        self._updating_ui = True
        try:
            self.sld_noise_gate.setValue(new_gate)
            self.lbl_noise_gate.setText(f"{new_gate} dB")
        finally:
            self._updating_ui = False
        self.easy_lbl_hint.setText(f"Room floor calibrated: Mic gate set to {new_gate} dB")

    def _on_auto_gain_toggled(self, checked: bool) -> None:
        if self._updating_ui:
            return
        self.state.auto_gain = bool(checked)
        self._updating_ui = True
        try:
            self.chk_auto_gain.setChecked(bool(checked))
            self.easy_chk_auto_gain.setChecked(bool(checked))
        finally:
            self._updating_ui = False

    def _on_easy_input_mode_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        mode = self.easy_cmb_input.itemData(idx)
        if isinstance(mode, str):
            self.set_input_mode(mode, start_stream=True)

    def _on_easy_device_changed(self, name: str) -> None:
        self._on_device_changed(name)

    def _on_easy_sens_changed(self, step: int) -> None:
        db = step / 2.0
        self.easy_lbl_sens.setText(f"{db:+.1f} dB")
        if not self._updating_ui:
            self.state.gain_db = db
            self._updating_ui = True
            try:
                self.sld_gain.setValue(step)
                self.lbl_gain.setText(f"{db:+.1f} dB")
            finally:
                self._updating_ui = False

    def _on_easy_test_toggled(self, checked: bool) -> None:
        if self._updating_ui:
            return
        self._updating_ui = True
        try:
            self.btn_test_signal.setChecked(checked)
            self.easy_btn_test.setChecked(checked)
        finally:
            self._updating_ui = False
        self._update_audio_source_ui()

    def _on_pro_test_toggled(self, checked: bool) -> None:
        if self._updating_ui:
            return
        self._updating_ui = True
        try:
            self.easy_btn_test.setChecked(checked)
        finally:
            self._updating_ui = False
        self._update_audio_source_ui()

    def _on_easy_palette_combo_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        pal_key = self.easy_cmb_palette.itemData(idx)
        if isinstance(pal_key, str) and pal_key in PALETTE_NAMES:
            self.state.palette = pal_key
            self._updating_ui = True
            try:
                p_idx = self.cmb_palette.findData(pal_key)
                if p_idx >= 0:
                    self.cmb_palette.setCurrentIndex(p_idx)
                sp_idx = self.st_cmb_palette.findData(pal_key)
                if sp_idx >= 0:
                    self.st_cmb_palette.setCurrentIndex(sp_idx)
            finally:
                self._updating_ui = False
            self._refresh_color_swatches()
            self.output_window.update()

    def _on_easy_apply_profile(self) -> None:
        data = self.easy_cmb_profile.currentData()
        if not data:
            return
        kind = data[0]
        if kind == "monitor":
            _, mx, my, mw, mh, mname = data
            self.state.output_monitor_name = str(mname)
            self.state.output_rel_x = 0
            self.state.output_rel_y = 0
            self.spn_x.setValue(int(mx))
            self.spn_y.setValue(int(my))
            self.spn_w.setValue(int(mw))
            self.spn_h.setValue(int(mh))
            self._apply_geometry_from_ui()
        elif kind == "profile":
            _, prof = data
            self._apply_display_profile_dict(prof)

    def apply_experience_mode(self, mode: str) -> None:
        """Toggle between Easy Mode, Studio Mode (lyrics), and Pro Mode (full console)."""
        low = str(mode).lower()
        m = low if low in ("easy", "studio", "pro") else "easy"
        self.state.ui_experience_mode = m
        self._updating_ui = True
        try:
            self.btn_exp_easy.setChecked(m == "easy")
            self.btn_exp_studio.setChecked(m == "studio")
            self.btn_exp_pro.setChecked(m == "pro")
        finally:
            self._updating_ui = False
        idx = {"easy": 0, "studio": 1, "pro": 2}[m]
        self.exp_stack.setCurrentIndex(idx)
        if m == "pro":
            if self.src_group.parentWidget() is not self.pro_audio_tab_layout.parentWidget():
                self._root_layout.removeWidget(self.src_group)
                self.pro_audio_tab_layout.insertWidget(0, self.src_group)
            self.src_group.setVisible(True)
        else:
            if self.src_group.parentWidget() is not self._root_layout.parentWidget():
                self.pro_audio_tab_layout.removeWidget(self.src_group)
                self._root_layout.insertWidget(self._src_root_index, self.src_group)
            self.src_group.setVisible(self._audio_expanded)
        show_labels = m in ("studio", "pro")
        self.lbl_style_cap.setVisible(show_labels)
        self.cmb_label_style.setVisible(show_labels)
        self._refresh_lyric_status_ui()

    def open_fader_window(self) -> None:
        if self._fader_window is None:
            percent = lambda value: f"{value}%"
            db = lambda value: f"{value} dB"
            pixels = lambda value: f"{value} px"
            controls = [
                ("Bands", self.sld_bands, lambda value: "12*" if self.state.scale_mode == "chroma" else str(value)),
                ("Gain / Trim", self.sld_gain, lambda value: f"{value / 2:+.1f} dB"),
                ("Floor", self.sld_floor, db),
                ("High Tilt", self.sld_tilt, lambda value: f"{value / 2:+.1f} dB/o"),
                ("Attack", self.sld_attack, percent),
                ("Decay", self.sld_decay, percent),
                ("LED Dimmer", self.sld_dimmer, percent),
                ("EQ Opacity", self.sld_opacity, percent),
                ("Bar Gap", self.sld_bar_gap, pixels),
                ("Overload", self.sld_overload, percent),
                ("Noise Gate", self.sld_noise_gate, db),
                ("Edge Pad", self.sld_edge_pad, pixels),
                ("LED Gamma", self.sld_gamma, lambda value: f"{value / 10:.1f}"),
                ("BG Image Dim", self.sld_bg_dim, percent),
            ]
            self._fader_window = FaderWindow(self, controls, self.state.ui_scale)
        self._fader_window.show()
        self._fader_window.raise_()
        self._fader_window.activateWindow()

    def open_quick_setup_wizard(self) -> None:
        qss = self.styleSheet()
        dlg = QuickSetupWizard(
            state=self.state,
            loopback=self.loopback,
            player=self.player,
            output_window=self.output_window,
            media_dir=self.media_dir,
            on_add_media_paths=self.add_paths,
            on_reset_safe_window=self.reset_safe_output_window,
            on_toggle_test_sweep=lambda on: self.btn_test_signal.setChecked(on),
            logo_path=self._logo_path if self._logo_path.exists() else None,
            parent=self,
            qss=qss,
        )
        dlg.exec()
        self.state.setup_completed = True
        self._on_audio_expand_toggled(False)
        self._sync_controls_from_state()
        self.refresh_display_profiles()
        self.refresh_presets()
        self._sync_black_curtain()
        self.output_window.update()

    def open_simulator(self) -> None:
        if self.simulator_window is None:
            self.simulator_window = SimulatorWindow(
                self.output_window,
                on_apply_size=self._on_simulator_apply_size,
            )
        self.simulator_window.set_virtual_size(self.state.output_w, self.state.output_h)
        self.simulator_window.show()
        self.simulator_window.raise_()
        self.simulator_window.activateWindow()

    def _on_simulator_apply_size(self, pw: int, ph: int) -> None:
        self._updating_ui = True
        try:
            self.spn_w.setValue(int(pw))
            self.spn_h.setValue(int(ph))
        finally:
            self._updating_ui = False
        self._update_output_monitor_anchor()
        self.refresh_display_profiles()
        self._sync_controls_from_state()

    def redeploy_output_window(self) -> None:
        """Re-open, reset geometry/flags, and raise OutputWindow without altering saved settings or Blackout."""
        self.output_window.set_safe_preview_mode(False)
        self.output_window.apply_geometry(
            self.state.output_x,
            self.state.output_y,
            self.state.output_w,
            self.state.output_h,
        )
        if not self.output_window.isVisible():
            self.output_window.set_safe_preview_mode(True)
            self.output_window.showNormal()
            self.output_window.show()
        self.output_window.raise_()
        self.output_window.update()
        self._sync_black_curtain()
        if self.simulator_window is not None and self.simulator_window.isVisible():
            self.simulator_window.refresh()
        self._update_header_tagline()

    def hide_output_window(self) -> None:
        """Hide the external/LED output without hiding or lowering ControlWindow."""
        try:
            self.output_window.set_safe_preview_mode(False)
            self.output_window.hide()
        except Exception:
            pass
        if self.black_curtain_window is not None:
            self.black_curtain_window.hide()
        self._update_header_tagline()

    def reset_safe_output_window(self) -> None:
        """Rescue output back to a safe visible transparent window on the primary screen."""
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None
        sx = (avail.x() + 80) if avail else 80
        sy = (avail.y() + 80) if avail else 80
        sw = min(640, avail.width() - 120) if avail else 640
        sh = min(360, avail.height() - 120) if avail else 360
        self.state.black_curtain = False
        self.state.align_grid = False
        self.state.bg_mode = "Transparent"
        self.output_window.set_click_through(True)
        self.state.output_x = int(sx)
        self.state.output_y = int(sy)
        self.state.output_w = max(128, int(sw))
        self.state.output_h = max(64, int(sh))
        self.output_window.set_safe_preview_mode(True)
        self._update_output_monitor_anchor()
        self.output_window.apply_geometry(
            self.state.output_x, self.state.output_y, self.state.output_w, self.state.output_h
        )
        self._sync_black_curtain()
        self.refresh_display_profiles()
        self._sync_controls_from_state()
        self._update_header_tagline()

    def _on_black_curtain_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.black_curtain = bool(checked)
            self._sync_black_curtain()

    def _sync_black_curtain(self) -> None:
        if self.black_curtain_window is None:
            return
        if not self.state.black_curtain:
            self.black_curtain_window.hide()
            return
        target = self._find_screen_for_rect(
            self.state.output_x, self.state.output_y, self.state.output_w, self.state.output_h
        )
        if target is None:
            target = QGuiApplication.primaryScreen()
        if target is not None:
            control_screen = None
            try:
                control_screen = self.screen()
            except Exception:
                control_screen = QGuiApplication.primaryScreen()
            same_screen = control_screen is target
            self.black_curtain_window.set_same_screen_safe(same_screen)
            if same_screen:
                self.black_curtain_window.hide()
                self.output_window._configure_window_flags()
                self.raise_()
                return
            self.black_curtain_window.apply_monitor_geometry(target.geometry())
            self.black_curtain_window.show()
            self.output_window.raise_()

    @staticmethod
    def _find_screen_for_rect(x: int, y: int, w: int, h: int):
        cx, cy = x + w // 2, y + h // 2
        for scr in QGuiApplication.screens():
            if scr.geometry().contains(cx, cy):
                return scr
        return QGuiApplication.primaryScreen()

    def _update_output_monitor_anchor(self) -> None:
        scr = self._find_screen_for_rect(
            self.state.output_x, self.state.output_y, self.state.output_w, self.state.output_h
        )
        if scr is not None:
            g = scr.geometry()
            self.state.output_monitor_name = scr.name()
            self.state.output_rel_x = self.state.output_x - g.x()
            self.state.output_rel_y = self.state.output_y - g.y()

    def on_screens_changed(self, _screen=None) -> None:
        """Re-anchor output safely when displays are added or removed."""
        self.refresh_monitors()
        self.refresh_display_profiles()
        try:
            for screen in QGuiApplication.screens():
                try:
                    screen.geometryChanged.disconnect(self.on_screens_changed)
                except (RuntimeError, TypeError):
                    pass
                screen.geometryChanged.connect(self.on_screens_changed)
        except Exception:
            pass
        want = self.state.output_monitor_name.strip()
        matched = False
        if want:
            for scr in QGuiApplication.screens():
                if scr.name() == want:
                    g = scr.geometry()
                    self.state.output_x = g.x() + int(self.state.output_rel_x)
                    self.state.output_y = g.y() + int(self.state.output_rel_y)
                    matched = True
                    break
        if not matched:
            primary = QGuiApplication.primaryScreen()
            if primary is not None:
                x, y, w, h = self.output_window.safe_fallback_geometry(primary)
                self.state.output_x = x
                self.state.output_y = y
                self.state.output_w = w
                self.state.output_h = h
                self.hide_output_window()
        self.output_window.apply_geometry(
            self.state.output_x,
            self.state.output_y,
            self.state.output_w,
            self.state.output_h,
        )
        self.output_window.set_control_window(self)
        self._sync_black_curtain()
        self._sync_controls_from_state()
        self._update_header_tagline()

    def _update_band_hint(self) -> None:
        if not hasattr(self, "lbl_band_hint"):
            return
        usable_w = max(1, int(self.state.output_w) - 2 * int(self.state.edge_pad))
        safe_n = recommended_max_bands(usable_w, self.state.bar_gap)
        if self.state.scale_mode != "chroma" and self.state.bands > safe_n:
            self.lbl_band_hint.setText(
                f"Auto-fit active: {self.state.output_w}px width cleanly fits up to {safe_n} bars (gap {self.state.bar_gap}px)."
            )
            self.lbl_band_hint.setVisible(True)
        else:
            self.lbl_band_hint.setVisible(False)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            lyric_paths = [p for p in paths if p.suffix.lower() in (".lrc", ".txt")]
            audio_paths = [p for p in paths if p.suffix.lower() not in (".lrc", ".txt")]
            if lyric_paths:
                self.load_manual_lyric_path(lyric_paths[0])
            if audio_paths:
                self.add_paths(audio_paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    def _on_noise_gate_changed(self, val: int) -> None:
        self.lbl_noise_gate.setText(f"{val} dB")
        if not self._updating_ui:
            if self.state.input_mode == "microphone":
                self.state.mic_gate_db = float(val)
            else:
                self.state.noise_gate_db = float(val)

    # --- Library Drawer, Startup Probe, Incremental Scan & Playback Queue ---
    def _on_volume_changed(self, value: int) -> None:
        self.lbl_vol.setText(f"{value}%")
        vol = value / 100.0
        self.state.volume = vol
        self.player.set_volume(vol)
        if getattr(self, "_active_playback_backend", "local") == "mpv":
            self.video_backend.set_volume(vol)

    def _on_pre_fader_toggled(self, checked: bool) -> None:
        self.state.pre_fader = checked
        self.player.set_pre_fader(checked)

    # --- Output region controls ---
    def refresh_display_profiles(self) -> None:
        if not self.state.display_profiles:
            self.state.display_profiles = [dict(p) for p in DEFAULT_DISPLAY_PROFILES]
        cur_x = int(self.state.output_x)
        cur_y = int(self.state.output_y)
        cur_w = int(self.state.output_w)
        cur_h = int(self.state.output_h)

        self.cmb_profile.blockSignals(True)
        self.easy_cmb_profile.blockSignals(True)
        try:
            self.cmb_profile.clear()
            matched_pro = -1
            for idx, prof in enumerate(self.state.display_profiles):
                name = str(prof.get("name", "Profile"))
                px = int(prof.get("x", 0))
                py = int(prof.get("y", 0))
                pw = int(prof.get("w", 128))
                ph = int(prof.get("h", 64))
                self.cmb_profile.addItem(f"{name} ({pw}x{ph})", prof)
                cur_rel_x = int(self.state.output_rel_x) if self.state.output_monitor_name else cur_x
                cur_rel_y = int(self.state.output_rel_y) if self.state.output_monitor_name else cur_y
                if matched_pro < 0 and (
                    (px, py, pw, ph) == (cur_x, cur_y, cur_w, cur_h)
                    or (px, py, pw, ph) == (cur_rel_x, cur_rel_y, cur_w, cur_h)
                ):
                    matched_pro = idx

            self.easy_cmb_profile.clear()
            matched_easy = -1
            for prof in self.state.display_profiles:
                name = str(prof.get("name", "Profile"))
                px = int(prof.get("x", 0))
                py = int(prof.get("y", 0))
                pw = int(prof.get("w", 128))
                ph = int(prof.get("h", 64))
                self.easy_cmb_profile.addItem(f"{name} ({pw}x{ph})", ("profile", prof))
                cur_rel_x = int(self.state.output_rel_x) if self.state.output_monitor_name else cur_x
                cur_rel_y = int(self.state.output_rel_y) if self.state.output_monitor_name else cur_y
                if matched_easy < 0 and (
                    (px, py, pw, ph) == (cur_x, cur_y, cur_w, cur_h)
                    or (px, py, pw, ph) == (cur_rel_x, cur_rel_y, cur_w, cur_h)
                ):
                    matched_easy = self.easy_cmb_profile.count() - 1
            for i, scr in enumerate(QGuiApplication.screens(), start=1):
                g = scr.geometry()
                self.easy_cmb_profile.addItem(
                    f"Screen {i}: {scr.name()} ({g.width()}x{g.height()})",
                    ("monitor", g.x(), g.y(), g.width(), g.height(), scr.name()),
                )
                if matched_easy < 0 and (g.x(), g.y(), g.width(), g.height()) == (cur_x, cur_y, cur_w, cur_h):
                    matched_easy = self.easy_cmb_profile.count() - 1

            custom_label = f"Custom ({cur_w} × {cur_h})"
            if matched_pro >= 0:
                self.cmb_profile.setCurrentIndex(matched_pro)
            else:
                self.cmb_profile.insertItem(0, custom_label, None)
                self.cmb_profile.setCurrentIndex(0)

            if matched_easy >= 0:
                self.easy_cmb_profile.setCurrentIndex(matched_easy)
            else:
                self.easy_cmb_profile.insertItem(0, custom_label, ("custom", cur_x, cur_y, cur_w, cur_h))
                self.easy_cmb_profile.setCurrentIndex(0)
        finally:
            self.cmb_profile.blockSignals(False)
            self.easy_cmb_profile.blockSignals(False)

    def _apply_display_profile_dict(self, prof: dict) -> None:
        px = int(prof.get("x", 0))
        py = int(prof.get("y", 0))
        pw = max(16, int(prof.get("w", 128)))
        ph = max(16, int(prof.get("h", 64)))
        pb = int(prof.get("bands", self.state.bands))
        bg = str(prof.get("bg_mode", self.state.bg_mode))
        mon = str(prof.get("monitor", "")).strip()
        if mon:
            for scr in QGuiApplication.screens():
                if scr.name() == mon:
                    g = scr.geometry()
                    px = g.x() + px
                    py = g.y() + py
                    break
        else:
            mon_data = self.cmb_monitor.currentData()
            if isinstance(mon_data, tuple) and len(mon_data) >= 2:
                px = int(mon_data[0]) + px
                py = int(mon_data[1]) + py
        if bg in BG_MODES:
            self.state.bg_mode = bg
        self.spn_x.setValue(px)
        self.spn_y.setValue(py)
        self.spn_w.setValue(pw)
        self.spn_h.setValue(ph)
        self.sld_bands.setValue(max(5, min(128, pb)))
        self._apply_geometry_from_ui()
        self._sync_controls_from_state()

    def _on_save_display_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Display Profile", "Profile name:")
        if not ok or not name.strip():
            return
        prof = {
            "name": name.strip(),
            "x": int(self.state.output_rel_x if self.state.output_monitor_name else self.state.output_x),
            "y": int(self.state.output_rel_y if self.state.output_monitor_name else self.state.output_y),
            "w": int(self.state.output_w),
            "h": int(self.state.output_h),
            "bands": int(self.state.bands),
            "bg_mode": str(self.state.bg_mode),
            "monitor": str(self.state.output_monitor_name),
        }
        updated = False
        for i, existing in enumerate(self.state.display_profiles):
            if str(existing.get("name", "")).lower() == prof["name"].lower():
                self.state.display_profiles[i] = prof
                updated = True
                break
        if not updated:
            self.state.display_profiles.append(prof)
        self.refresh_display_profiles()

    def _on_delete_display_profile(self) -> None:
        idx = self.cmb_profile.currentIndex()
        if idx < 0 or len(self.state.display_profiles) <= 1:
            return
        self.state.display_profiles.pop(idx)
        self.refresh_display_profiles()

    def refresh_monitors(self) -> None:
        prev_idx = self.cmb_monitor.currentIndex()
        self.cmb_monitor.clear()
        sel_idx = 0
        want_mon = str(self.state.output_monitor_name or "").strip()
        for i, scr in enumerate(QGuiApplication.screens(), start=1):
            g = scr.geometry()
            self.cmb_monitor.addItem(
                f"{i}: {scr.name()} ({g.width()}x{g.height()} @ {g.x()},{g.y()})",
                (g.x(), g.y(), g.width(), g.height()),
            )
            if want_mon and scr.name() == want_mon:
                sel_idx = i - 1
        if 0 <= prev_idx < self.cmb_monitor.count() and not want_mon:
            sel_idx = prev_idx
        if self.cmb_monitor.count() > 0:
            self.cmb_monitor.setCurrentIndex(sel_idx)

    def _on_snap_monitor(self) -> None:
        data = self.cmb_monitor.currentData()
        if not data:
            return
        x, y, w, h = data
        self.spn_x.setValue(x)
        self.spn_y.setValue(y)
        self.spn_w.setValue(w)
        self.spn_h.setValue(h)
        self._apply_geometry_from_ui()

    def _on_apply_profile(self) -> None:
        prof = self.cmb_profile.currentData()
        if isinstance(prof, dict):
            self._apply_display_profile_dict(prof)

    def _apply_geometry_from_ui(self) -> None:
        self.state.output_x = self.spn_x.value()
        self.state.output_y = self.spn_y.value()
        self.state.output_w = self.spn_w.value()
        self.state.output_h = self.spn_h.value()
        clamp_state(self.state)
        self._update_output_monitor_anchor()
        self.output_window.apply_geometry(
            self.state.output_x,
            self.state.output_y,
            self.state.output_w,
            self.state.output_h,
        )
        self._sync_black_curtain()
        self._update_band_hint()
        self._update_lyric_offset_labels()
        self._refresh_lyric_status_ui()
        self.refresh_display_profiles()
        if self.video_backend.is_running():
            self.video_backend.sync_geometry(
                self.state.output_x,
                self.state.output_y,
                self.state.output_w,
                self.state.output_h,
            )
            self.output_window.raise_()
        info_txt = f"{self.state.output_w} x {self.state.output_h} @ ({self.state.output_x}, {self.state.output_y})"
        self.lbl_preview_info.setText(info_txt)
        self.st_lbl_preview_info.setText(info_txt)

    def _on_edge_pad_changed(self, val: int) -> None:
        self.lbl_edge_pad.setText(f"{val} px")
        if not self._updating_ui:
            self.state.edge_pad = int(val)
            self._update_band_hint()
            self.output_window.update()

    def _on_gamma_slider(self, val: int) -> None:
        gam = val / 10.0
        self.lbl_gamma.setText(f"{gam:.1f}")
        if not self._updating_ui:
            self.state.led_gamma = gam
            self.output_window.update()

    def _on_align_toggled(self, checked: bool) -> None:
        if self._updating_ui:
            return
        self.state.align_grid = checked
        self._updating_ui = True
        try:
            self.btn_align.setChecked(checked)
            self.easy_btn_align.setChecked(checked)
            self.st_btn_align.setChecked(checked)
            self.chk_align.setChecked(checked)
        finally:
            self._updating_ui = False
        self.output_window._configure_window_flags()
        self.output_window.update()

    def _on_bg_mode_changed(self, text: str) -> None:
        if not self._updating_ui and text in BG_MODES:
            self.state.bg_mode = text
            self._updating_ui = True
            try:
                self.cmb_bg_mode.setCurrentText(text)
                self.easy_cmb_bg.setCurrentText(text)
                self.easy_btn_bg_img.setVisible(text == "Image")
                self.easy_btn_bg_folder.setVisible(text == "Image")
            finally:
                self._updating_ui = False
            self.output_window.update()

    def _refresh_bg_image_label(self) -> None:
        raw = str(self.state.bg_image_path or "").strip()
        if not raw:
            self.lbl_bg_img_name.setText("Default (built-in)")
            self.lbl_bg_img_name.setToolTip("Using built-in assets/default_bg.png")
            return
        cand = Path(raw) if Path(raw).is_absolute() else (self.app_root / raw)
        if cand.is_dir():
            imgs = list_bg_slideshow_images(raw, self.app_root, None)
            self.lbl_bg_img_name.setText(f"Slideshow: {cand.name} ({len(imgs)} images)")
            self.lbl_bg_img_name.setToolTip(f"{cand} ({len(imgs)} images)")
        else:
            name = Path(raw).name or raw
            self.lbl_bg_img_name.setText(name)
            self.lbl_bg_img_name.setToolTip(raw)

    def _on_choose_bg_image(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Background Image",
            str(self.app_root / "media"),
            "Images (*.png *.jpg *.jpeg *.webp *.bmp);;All Files (*)",
        )
        if not chosen:
            return
        self.state.bg_image_path = to_portable_asset_path(chosen, self.app_root)
        self.state.bg_mode = "Image"
        self.output_window.invalidate_bg_cache()
        self._updating_ui = True
        try:
            self.cmb_bg_mode.setCurrentText("Image")
            self.easy_cmb_bg.setCurrentText("Image")
            self.easy_btn_bg_img.setVisible(True)
            self.easy_btn_bg_folder.setVisible(True)
            self._refresh_bg_image_label()
        finally:
            self._updating_ui = False
        self.output_window.update()

    def _on_choose_bg_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Choose Background Slideshow Folder",
            str(self.app_root / "media"),
        )
        if not chosen:
            return
        imgs = list_bg_slideshow_images(chosen, self.app_root, None)
        if not imgs:
            QMessageBox.information(
                self,
                "No Images Found",
                "No supported image files (.png, .jpg, .jpeg, .webp, .bmp) were found in that folder.",
            )
            return
        self.state.bg_image_path = to_portable_asset_path(chosen, self.app_root)
        self.state.bg_mode = "Image"
        self.output_window.invalidate_bg_cache()
        self._updating_ui = True
        try:
            self.cmb_bg_mode.setCurrentText("Image")
            self.easy_cmb_bg.setCurrentText("Image")
            self.easy_btn_bg_img.setVisible(True)
            self.easy_btn_bg_folder.setVisible(True)
            self._refresh_bg_image_label()
        finally:
            self._updating_ui = False
        self.output_window.update()

    def _on_bg_slide_sec_changed(self, val: int) -> None:
        if not self._updating_ui:
            self.state.bg_slideshow_interval_sec = int(val)

    def _on_bg_slide_shuffle_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.bg_slideshow_shuffle = bool(checked)
            self.output_window.invalidate_bg_cache()
            self.output_window.update()

    def _on_bg_slide_next(self) -> None:
        self.output_window.advance_slideshow(1)

    def _on_browse_video_backdrop(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Video Backdrop",
            str(self.app_root / "media"),
            "Videos (*.mp4 *.mkv *.webm *.mov *.avi *.m4v);;All Files (*)",
        )
        if chosen:
            self.txt_video_url.setText(chosen)

    def _sync_mpv_mode_controls(self, audio_only: bool) -> None:
        self._updating_ui = True
        try:
            if hasattr(self, "chk_video_audio_only"):
                self.chk_video_audio_only.setChecked(bool(audio_only))
            if hasattr(self, "btn_np_mpv_mode"):
                self.btn_np_mpv_mode.setChecked(bool(audio_only))
                self.btn_np_mpv_mode.setText("Audio Only" if audio_only else "Video")
        finally:
            self._updating_ui = False

    def _on_toggle_mpv_audio_only(self, audio_only: bool) -> None:
        if self._updating_ui:
            return
        self._sync_mpv_mode_controls(bool(audio_only))
        if getattr(self, "_active_playback_backend", "local") == "mpv" and self.video_backend.is_running():
            target = self.txt_video_url.text().strip()
            if not target:
                return
            pos = self.video_backend.get_position()
            self._on_play_video_backdrop()
            if pos > 1.0 and self.video_backend.is_running():
                QTimer.singleShot(800, lambda p=pos: self.video_backend.seek(p) if self.video_backend.is_running() else None)

    def _on_open_stream_url_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Stream Web URL or Video (mpv)")
        dlg.setMinimumWidth(int(480 * self._ui_scale()))
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        self.video_backend.refresh_binaries()
        status_lbl = QLabel(self.video_backend.status_summary())
        status_lbl.setObjectName("sectionSub")
        lay.addWidget(status_lbl)

        url_edit = QLineEdit()
        url_edit.setPlaceholderText("Paste YouTube / web URL or local video path...")
        url_edit.setClearButtonEnabled(True)
        clip = QGuiApplication.clipboard().text().strip()
        if is_web_url(clip):
            url_edit.setText(clip)
        elif self.txt_video_url.text().strip():
            url_edit.setText(self.txt_video_url.text().strip())
        lay.addWidget(url_edit)

        chk_audio = QCheckBox("Audio Only (--no-video, no mpv window)")
        chk_audio.setChecked(bool(self.chk_video_audio_only.isChecked()))
        lay.addWidget(chk_audio)

        hint = QLabel("Tip: You can also press Ctrl+V anywhere in Harmonia to play a copied URL.")
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = btns.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Load && Play")
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        url_edit.returnPressed.connect(dlg.accept)
        lay.addWidget(btns)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            target = url_edit.text().strip()
            if target:
                self.txt_video_url.setText(target)
                self._sync_mpv_mode_controls(bool(chk_audio.isChecked()))
                self._on_play_video_backdrop()

    def handle_paste_shortcut(self, text: str) -> bool:
        """Handle Ctrl+V anywhere outside text fields to immediately play a pasted URL or video file."""
        clean = str(text or "").strip().strip('"').strip("'")
        if not clean:
            return False
        video_exts = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}
        is_local_video = os.path.isfile(clean) and Path(clean).suffix.lower() in video_exts
        if not (is_web_url(clean) or is_local_video):
            return False
        self.txt_video_url.setText(clean)
        self._on_play_video_backdrop()
        return True

    def _on_play_video_backdrop(self) -> None:
        target = self.txt_video_url.text().strip()
        audio_only = bool(self.chk_video_audio_only.isChecked())
        self._sync_mpv_mode_controls(audio_only)
        self.video_backend.set_volume(self.state.volume)
        ok, msg = self.video_backend.load(
            target,
            audio_only=audio_only,
            x=self.state.output_x,
            y=self.state.output_y,
            w=self.state.output_w,
            h=self.state.output_h,
        )
        self.lbl_video_status.setText(msg)
        if not ok:
            self.lbl_now_playing.setText(msg)
            self.np_bar.setVisible(True)
            return
        self._active_playback_backend = "mpv"
        self.player.pause()
        if (not audio_only) and self.state.bg_mode != "Transparent":
            self._on_bg_mode_changed("Transparent")
        if LoopbackEngine.is_available() and self.state.input_mode not in ("default_loopback", "pinned_loopback"):
            self.set_input_mode("default_loopback", start_stream=True)
        self.lbl_now_playing.setText(f"Stream: {target}")
        self.btn_play.setText("Pause")
        self._apply_player_visibility()
        if not audio_only:
            self.output_window.raise_()

    def _on_pause_video_backdrop(self) -> None:
        paused = self.video_backend.toggle_pause()
        self.btn_play.setText("Play" if paused else "Pause")
        self.lbl_video_status.setText(self.video_backend.status_summary())

    def _on_stop_video_backdrop(self) -> None:
        self._active_playback_backend = "local"
        self.video_backend.cleanup()
        self.btn_play.setText("Play")
        self._apply_player_visibility()
        self.lbl_video_status.setText(self.video_backend.status_summary())

    def _on_mute_video_backdrop(self, checked: bool) -> None:
        self.video_backend.set_mute(bool(checked))

    def _on_sync_video_backdrop(self) -> None:
        self.video_backend.sync_geometry(
            self.state.output_x,
            self.state.output_y,
            self.state.output_w,
            self.state.output_h,
        )
        self.output_window.raise_()
        self.lbl_video_status.setText(self.video_backend.status_summary())

    def _on_reset_bg_image(self) -> None:
        self.state.bg_image_path = ""
        self.output_window.invalidate_bg_cache()
        self._refresh_bg_image_label()
        self.output_window.update()

    def _on_bg_fit_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        fk = self.cmb_bg_fit.itemData(idx)
        if isinstance(fk, str) and fk in BG_IMAGE_FITS:
            self.state.bg_image_fit = fk
            self.output_window.invalidate_bg_cache()
            self.output_window.update()

    def _on_bg_dim_slider(self, val: int) -> None:
        self.lbl_bg_dim.setText(f"{val}%")
        if not self._updating_ui:
            self.state.bg_image_dim = float(val) / 100.0
            self.output_window.update()

    def activate_mythic_stage(self, slot: int) -> None:
        """Apply one of the 5 canonical Mythic stages (1..5) with smooth crossfade."""
        stage = next((s for s in MYTHIC_STAGES if int(s["slot"]) == int(slot)), None)
        if stage is None:
            return
        self._active_mythic_slot = int(slot)
        self._stage_cycle_last_t = time.monotonic()
        for key in (
            "mode",
            "palette",
            "color_low",
            "color_mid",
            "color_high",
            "color_peak",
            "bands",
            "attack",
            "decay",
            "peak_effect",
            "symmetry",
        ):
            if key in stage:
                setattr(self.state, key, stage[key])
        if "overload_threshold" in stage:
            self.state.overload_threshold = float(stage["overload_threshold"])
        self.state.peak_caps = self.state.peak_effect != "off"
        clamp_state(self.state)
        self._sync_controls_from_state()
        self.output_window.update()

    def next_mythic_stage(self) -> None:
        """Advance cleanly to the next Mythic Stage (I -> V -> I)."""
        nxt = (self._active_mythic_slot % len(MYTHIC_STAGES)) + 1
        self.activate_mythic_stage(nxt)

    def tick_stage_sequencer(self, now: float) -> None:
        """Advance Mythic stages automatically when Auto Cycle is enabled."""
        if not self.state.stage_auto_cycle or self.state.blackout or self.state.freeze:
            return
        if (now - self._stage_cycle_last_t) >= float(self.state.stage_cycle_sec):
            self.next_mythic_stage()

    def _on_stage_cycle_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.stage_auto_cycle = bool(checked)
            self._stage_cycle_last_t = time.monotonic()

    def _on_stage_cycle_sec_changed(self, val: int) -> None:
        if not self._updating_ui:
            self.state.stage_cycle_sec = int(val)

    def _on_stage_xfade_changed(self, val: float) -> None:
        if not self._updating_ui:
            self.state.stage_crossfade_sec = float(val)

    def _on_overload_slider(self, val: int) -> None:
        self.lbl_overload.setText(f"{val}%")
        if not self._updating_ui:
            self.state.overload_threshold = float(val) / 100.0

    def _update_header_tagline(self) -> None:
        ct = "CLICK-THROUGH ON" if self.state.click_through else "CLICK-THROUGH OFF"
        same = bool(getattr(self.output_window, "_same_screen_as_control", False))
        suffix = "  ·  SAME SCREEN — OUTPUT BEHIND CONTROLS" if same else "  ·  dvLED READY"
        self.lbl_hero_eyebrow.setText(f"OFFLINE  ·  {ct}{suffix}")

    def confirm_and_quit(self) -> None:
        reply = QMessageBox.question(
            self,
            "Quit Harmonia",
            "Quit Harmonia? Live visual output will stop.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._force_quit = True
            self._on_quit()

    def _on_click_through_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.output_window.set_click_through(checked)
            self._update_header_tagline()

    def _on_allow_fullscreen_overlay_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.allow_fullscreen_overlay_on_control_screen = isinstance(checked, bool) and checked
            self.output_window.set_safe_preview_mode(False)
            self.output_window._configure_window_flags()
            self.output_window.update()
            self._update_header_tagline()

    def _on_blackout_bg_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.blackout_hides_bg = checked
            self.output_window.update()

    def _on_standby_emblem_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.show_emblem_watermark = bool(checked)
            self.output_window.update()

    def toggle_bg_transparent_black(self) -> None:
        next_mode = "Black" if self.state.bg_mode == "Transparent" else "Transparent"
        self.state.bg_mode = next_mode
        self._updating_ui = True
        try:
            self.cmb_bg_mode.setCurrentText(next_mode)
            self.easy_cmb_bg.setCurrentText(next_mode)
            self.easy_btn_bg_img.setVisible(False)
        finally:
            self._updating_ui = False
        self.output_window.update()

    # --- Visualizer & VJ controls ---
    def _on_mode_clicked(self, mode_name: str) -> None:
        if not self._updating_ui and mode_name in VISUAL_MODES:
            self.state.mode = mode_name
            matched_slot = next(
                (int(s["slot"]) for s in MYTHIC_STAGES if s["mode"] == mode_name), 0
            )
            self._active_mythic_slot = matched_slot
            self._updating_ui = True
            try:
                if mode_name in self._mode_buttons:
                    self._mode_buttons[mode_name].setChecked(True)
                for s_slot, s_btn in self._mythic_stage_btns.items():
                    s_btn.setChecked(s_slot == matched_slot)
                self.easy_cmb_mode.setCurrentText(mode_name)
                self.st_cmb_mode.setCurrentText(mode_name)
                if hasattr(self, "cmb_preset_gallery"):
                    g_idx = self.cmb_preset_gallery.findData(mode_name)
                    if g_idx >= 0:
                        self.cmb_preset_gallery.setCurrentIndex(g_idx)
            finally:
                self._updating_ui = False
            self.output_window.update()

    def _on_gallery_preset_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        pname = self.cmb_preset_gallery.itemData(idx)
        if isinstance(pname, str) and pname in VISUAL_MODES:
            self._on_mode_clicked(pname)

    def step_visualizer_preset(self, delta: int) -> None:
        if not VISUAL_MODES:
            return
        try:
            cur = VISUAL_MODES.index(self.state.mode)
        except ValueError:
            cur = 0
        nxt = (cur + int(delta)) % len(VISUAL_MODES)
        self._on_mode_clicked(VISUAL_MODES[nxt])

    def _on_bar_shape_clicked(self, shape_name: str) -> None:
        if not self._updating_ui and shape_name in BAR_SHAPES:
            self.state.bar_shape = shape_name
            self._updating_ui = True
            try:
                for sh, btn in self._shape_buttons.items():
                    btn.setChecked(sh == shape_name)
                for sh, btn in self._easy_shape_btns.items():
                    btn.setChecked(sh == shape_name)
            finally:
                self._updating_ui = False
            self.output_window.update()

    def _on_scale_clicked(self, scale_key: str) -> None:
        if not self._updating_ui and scale_key in SCALE_MODES:
            self.state.scale_mode = scale_key
            is_freq = scale_key == "frequency"
            self.spn_min_hz.setEnabled(is_freq)
            self.spn_max_hz.setEnabled(is_freq)
            self.sld_bands.setEnabled(scale_key != "chroma")
            self.lbl_bands.setText("12*" if scale_key == "chroma" else str(self.state.bands))

    def _refresh_color_swatches(self) -> None:
        if not self._color_swatch_btns:
            return
        if self.state.palette == "Custom":
            s0, s1, s2, s3, s4, s5, s6 = palette_anchor_hexes_7("Rainbow Spectrum")
            has_extra = any(str(getattr(self.state, k, "") or "").strip() for k in ("color_c2", "color_c3", "color_c5", "color_c6"))
            if has_extra:
                hex_map = {
                    "low": self.state.color_low,
                    "c2": self.state.color_c2 or s1,
                    "c3": self.state.color_c3 or s2,
                    "mid": self.state.color_mid,
                    "c5": self.state.color_c5 or s4,
                    "c6": self.state.color_c6 or s5,
                    "high": self.state.color_high,
                    "peak": self.state.color_peak,
                }
            else:
                from app.palettes import sample_custom_gradient
                def _c3(t_val: float) -> str:
                    qc = sample_custom_gradient(self.state.color_low, self.state.color_mid, self.state.color_high, t_val, 1.0, 1.0, 1.0, 0)
                    return f"#{qc.red():02X}{qc.green():02X}{qc.blue():02X}"
                hex_map = {
                    "low": self.state.color_low,
                    "c2": _c3(1.0 / 6.0),
                    "c3": _c3(2.0 / 6.0),
                    "mid": self.state.color_mid,
                    "c5": _c3(4.0 / 6.0),
                    "c6": _c3(5.0 / 6.0),
                    "high": self.state.color_high,
                    "peak": self.state.color_peak,
                }
        else:
            s0, s1, s2, s3, s4, s5, s6 = palette_anchor_hexes_7(self.state.palette)
            hex_map = {
                "low": s0,
                "c2": s1,
                "c3": s2,
                "mid": s3,
                "c5": s4,
                "c6": s5,
                "high": s6,
                "peak": self.state.color_peak,
            }

        m = self._metrics
        labels = {
            "low": "Low",
            "c2": "C2",
            "c3": "C3",
            "mid": "Mid",
            "c5": "C5",
            "c6": "C6",
            "high": "High",
            "peak": "Peak",
        }
        for role, btn in list(self._color_swatch_btns.items()):
            hx = hex_map[role]
            qc = QColor(hx)
            lum = 0.299 * qc.red() + 0.587 * qc.green() + 0.114 * qc.blue()
            fg = "#0B0F17" if lum > 140 else "#E8EEF5"
            qss_sw = (
                f"background-color: {hx}; color: {fg}; border: 2px solid #253042; "
                f"border-radius: 5px; font-weight: 700; font-size: {m['font_sub']}px; "
                f"min-height: {m['compact_h']}px; padding: 2px 6px;"
            )
            btn.setText(f"{labels[role]}")
            btn.setToolTip(f"{labels[role]}: {hx}  (click to pick)")
            btn.setStyleSheet(qss_sw)
            ebtn = self._easy_swatch_btns.get(role)
            if ebtn is not None:
                ebtn.setText(f"{labels[role]}")
                ebtn.setToolTip(f"{labels[role]}: {hx}  (click to pick)")
                ebtn.setStyleSheet(qss_sw)

    def _on_pick_color(self, role: str) -> None:
        grad_roles = ("low", "c2", "c3", "mid", "c5", "c6", "high")
        if role in grad_roles and self.state.palette != "Custom":
            s0, s1, s2, s3, s4, s5, s6 = palette_anchor_hexes_7(self.state.palette)
            self.state.color_low = s0
            self.state.color_c2 = s1
            self.state.color_c3 = s2
            self.state.color_mid = s3
            self.state.color_c5 = s4
            self.state.color_c6 = s5
            self.state.color_high = s6
        elif role in ("c2", "c3", "c5", "c6") and not any(
            str(getattr(self.state, k, "") or "").strip() for k in ("color_c2", "color_c3", "color_c5", "color_c6")
        ):
            from app.palettes import sample_custom_gradient
            def _c3(t_val: float) -> str:
                qc = sample_custom_gradient(self.state.color_low, self.state.color_mid, self.state.color_high, t_val, 1.0, 1.0, 1.0, 0)
                return f"#{qc.red():02X}{qc.green():02X}{qc.blue():02X}"
            self.state.color_c2 = _c3(1.0 / 6.0)
            self.state.color_c3 = _c3(2.0 / 6.0)
            self.state.color_c5 = _c3(4.0 / 6.0)
            self.state.color_c6 = _c3(5.0 / 6.0)

        cur_hex = {
            "low": self.state.color_low,
            "c2": self.state.color_c2 or self.state.color_low,
            "c3": self.state.color_c3 or self.state.color_mid,
            "mid": self.state.color_mid,
            "c5": self.state.color_c5 or self.state.color_mid,
            "c6": self.state.color_c6 or self.state.color_high,
            "high": self.state.color_high,
            "peak": self.state.color_peak,
        }.get(role, "#00E5FF")
        chosen = QColorDialog.getColor(QColor(cur_hex), self, f"Pick {role.upper()} Color")
        if not chosen.isValid():
            return
        hx = f"#{chosen.red():02X}{chosen.green():02X}{chosen.blue():02X}"
        if role == "low":
            self.state.color_low = hx
        elif role == "c2":
            self.state.color_c2 = hx
        elif role == "c3":
            self.state.color_c3 = hx
        elif role == "mid":
            self.state.color_mid = hx
        elif role == "c5":
            self.state.color_c5 = hx
        elif role == "c6":
            self.state.color_c6 = hx
        elif role == "high":
            self.state.color_high = hx
        elif role == "peak":
            self.state.color_peak = hx

        if role in grad_roles:
            self.state.palette = "Custom"
            self._updating_ui = True
            try:
                idx = self.cmb_palette.findData("Custom")
                if idx >= 0:
                    self.cmb_palette.setCurrentIndex(idx)
                eidx = self.easy_cmb_palette.findData("Custom")
                if eidx >= 0:
                    self.easy_cmb_palette.setCurrentIndex(eidx)
            finally:
                self._updating_ui = False

        self._refresh_color_swatches()
        self.output_window.update()

    def _on_palette_combo_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        pal_key = self.cmb_palette.itemData(idx)
        if isinstance(pal_key, str) and pal_key in PALETTE_NAMES:
            self.state.palette = pal_key
            self._updating_ui = True
            try:
                ep_idx = self.easy_cmb_palette.findData(pal_key)
                if ep_idx >= 0:
                    self.easy_cmb_palette.setCurrentIndex(ep_idx)
                sp_idx = self.st_cmb_palette.findData(pal_key)
                if sp_idx >= 0:
                    self.st_cmb_palette.setCurrentIndex(sp_idx)
            finally:
                self._updating_ui = False
            self._refresh_color_swatches()
            self.output_window.update()

    def _on_label_style_combo_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        sk = self.cmb_label_style.itemData(idx)
        if isinstance(sk, str):
            self.apply_ui_label_style(sk)

    def apply_ui_label_style(self, style: str) -> None:
        """Switch UI display labels live between technical, bilingual, and classical."""
        st = normalize_style(style)
        self.state.ui_label_style = st
        show_sub = st == "classical"

        self.setWindowTitle(WINDOW_TITLES[st])
        self.lbl_header_title.setText("ἉΡΜΟΝΊΑ" if st == "classical" else "HARMONIA")
        if st == "technical":
            self.lbl_header_sub.setText(HEADER_SUBTITLES["technical"])
        elif st == "classical":
            self.lbl_header_sub.setText(HEADER_SUBTITLES["classical"])
        else:
            self.lbl_header_sub.setText(HERO_SUBTITLE)

        # Section headers + tooltips + muted English subtitles (visible in classical mode)
        self.src_group.setTitle(SECTIONS["audio_input"][st])
        self.src_group.setToolTip(SECTIONS["audio_input"]["tooltip"])
        self.lbl_sub_audio.setText(SECTIONS["audio_input"]["subtitle"])
        self.lbl_sub_audio.setVisible(show_sub)

        self.lbl_viz_header.setText(SECTIONS["spectrum"][st].replace("&&", "&"))
        self.lbl_viz_header.setToolTip(SECTIONS["spectrum"]["tooltip"])
        self.lbl_sub_viz.setText(SECTIONS["spectrum"]["subtitle"])
        self.lbl_sub_viz.setVisible(show_sub)

        self.lbl_disp_header.setText(SECTIONS["output_bounds"][st])
        self.lbl_disp_header.setToolTip(SECTIONS["output_bounds"]["tooltip"])
        self.lbl_sub_disp.setText(SECTIONS["output_bounds"]["subtitle"])
        self.lbl_sub_disp.setVisible(show_sub)

        self.slot_group.setTitle(SECTIONS["presets"][st])
        self.slot_group.setToolTip(SECTIONS["presets"]["tooltip"])
        self.lbl_sub_presets.setText(SECTIONS["presets"]["subtitle"])
        self.lbl_sub_presets.setVisible(show_sub)

        if hasattr(self, "st_lyric_grp"):
            self.st_lyric_grp.setTitle(SECTIONS["lyrics"][st])
            self.st_lyric_grp.setToolTip(SECTIONS["lyrics"]["tooltip"])
            self.lbl_sub_lyrics.setText(SECTIONS["lyrics"]["subtitle"])
            self.lbl_sub_lyrics.setVisible(show_sub)

        # Top-level and inner compact tab labels
        self.main_tabs.setTabText(self.vj_tab_index, TAB_TITLES["vj_console"][st])
        self.main_tabs.setTabText(self.library_tab_index, TAB_TITLES["music_library"][st])
        self.tabs.setTabText(self.viz_tab_index, TAB_TITLES["visualizer"][st])
        self.tabs.setTabText(self.display_tab_index, TAB_TITLES["display"][st])
        self.tabs.setTabText(self.presets_tab_index, TAB_TITLES["presets"][st])
        self.tabs.setTabText(self.audio_tab_index, TAB_TITLES["audio"][st])

        # Key control labels + concise tooltips
        self.lbl_gate_title.setText(CONTROL_LABELS["gate"][st])
        self.lbl_gate_title.setToolTip(CONTROL_TOOLTIPS["gate"])
        self.sld_noise_gate.setToolTip(CONTROL_TOOLTIPS["gate"])

        self.chk_symmetry.setText(CONTROL_LABELS["symmetry"][st])
        self.chk_symmetry.setToolTip(CONTROL_TOOLTIPS["symmetry"])

        self._update_blackout_button_labels()
        self.btn_blackout.setToolTip(CONTROL_TOOLTIPS["blackout"])

        self.chk_click_through.setText(CONTROL_LABELS["click_through"][st])
        self.chk_click_through.setToolTip(CONTROL_TOOLTIPS["click_through"])
        self.cmb_bg_mode.setToolTip(CONTROL_TOOLTIPS["bg_mode"])
        self.sld_dimmer.setToolTip(CONTROL_TOOLTIPS["dimmer"])
        self.sld_opacity.setToolTip(CONTROL_TOOLTIPS["eq_opacity"])

        # Refresh palette dropdown text while keeping internal key untouched in itemData
        self._updating_ui = True
        try:
            style_idx = self.cmb_label_style.findData(st)
            if style_idx >= 0:
                self.cmb_label_style.setCurrentIndex(style_idx)
            for i in range(self.cmb_palette.count()):
                key = str(self.cmb_palette.itemData(i))
                self.cmb_palette.setItemText(i, palette_display_name(key, st))
            pal_idx = self.cmb_palette.findData(self.state.palette)
            if pal_idx >= 0:
                self.cmb_palette.setCurrentIndex(pal_idx)
        finally:
            self._updating_ui = False

        self._refresh_preset_slot_labels()

    def _refresh_preset_slot_labels(self) -> None:
        st = normalize_style(self.state.ui_label_style)
        for slot, btn in self._preset_recall_btns.items():
            path = self.presets_dir / f"preset_{slot}.json"
            disp_name, note = read_preset_meta(path)
            fallback_name, fallback_note = STARTER_PRESET_META.get(slot, (f"Preset {slot}", ""))
            label_name = disp_name or fallback_name
            tip_note = fallback_note if (not note or " — " in note) else note
            if st == "technical":
                btn.setText(f"{slot} · {path.stem}")
            else:
                short = label_name if len(label_name) <= 22 else label_name[:20] + "…"
                # Escape '&' as '&&' so Qt QPushButton does not strip it as a mnemonic
                btn.setText(f"{slot} · {short}".replace("&", "&&"))
            tip = f"{label_name} — {tip_note} ({path.name})" if tip_note else path.name
            btn.setToolTip(tip)
            card = self._preset_cards.get(slot)
            if card is not None:
                card.lbl_desc.setText(tip_note)
                card.lbl_desc.setToolTip(tip)
                card.set_active(self._active_preset_slot == slot)
            ecard = self._easy_mood_cards.get(slot)
            if ecard is not None:
                ecard.btn_recall.setText(textwrap.fill(f"{slot} · {label_name}", width=18).replace("&", "&&"))
                ecard.btn_recall.setToolTip(tip)
                ecard.lbl_desc.setText(tip_note)
                ecard.lbl_desc.setToolTip(tip)
                ecard.set_active(self._active_preset_slot == slot)

    def _show_about_dialog(self) -> None:
        m = self._metrics
        dlg = QDialog(self)
        dlg.setWindowTitle("About Harmonia")
        dlg.setMinimumWidth(int(m["ctrl_h"] * 17))
        dlg.setStyleSheet(self.styleSheet())
        v = QVBoxLayout(dlg)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(12)

        # Top brand row featuring slide-10 emblem hero graphic
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        hero_box = max(56, int(round(56 * self.state.ui_scale)))
        hero_img = max(48, hero_box - 8)
        hero_pm = self._asset_loader.get_pixmap("emblem", size_px=hero_img, variant="alpha")
        if hero_pm.isNull() and self._logo_path.exists():
            raw_pm = QPixmap(str(self._logo_path))
            if not raw_pm.isNull():
                hero_pm = raw_pm.scaled(
                    hero_img,
                    hero_img,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
        if not hero_pm.isNull():
            logo_lbl = QLabel()
            logo_lbl.setObjectName("logoWell")
            logo_lbl.setFixedSize(hero_box, hero_box)
            logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            logo_lbl.setPixmap(hero_pm)
            hdr.addWidget(logo_lbl)
        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        title = QLabel("Harmonia — The Joint of Sound & Light")
        title.setObjectName("dialogTitle")
        sub = QLabel(
            "A portable, offline Windows music visualizer and VJ console. "
            "A transparent, click-through overlay floats over your media player for live dvLED capture."
        )
        sub.setObjectName("mutedLabel")
        sub.setWordWrap(True)
        t_col.addWidget(title)
        t_col.addWidget(sub)
        hdr.addLayout(t_col, 1)
        v.addLayout(hdr)

        div = QFrame()
        div.setObjectName("hairline")
        div.setFrameShape(QFrame.Shape.HLine)
        v.addWidget(div)

        # 2x2 grid of Daedalus one-pager visual pillar cards accented by mythic_pack icons
        grid = QGridLayout()
        grid.setSpacing(12)
        pillar_stage_keys = ("stage_1", "stage_2", "stage_3", "stage_4")
        p_ico_px = max(20, int(round(22 * self.state.ui_scale)))
        for idx, meta in enumerate(ONE_PAGER_CARDS):
            card = QFrame()
            card.setObjectName("pillarCard")
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            cv = QVBoxLayout(card)
            cv.setContentsMargins(12, 12, 12, 12)
            cv.setSpacing(6)
            cv.addWidget(PosterArtCanvas(meta["key"], fixed_h=m["pillar_art_h"]))
            eb_row = QHBoxLayout()
            eb_row.setSpacing(6)
            p_pm = self._asset_loader.get_pixmap(pillar_stage_keys[idx], size_px=p_ico_px, variant="alpha")
            if not p_pm.isNull():
                p_ico_lbl = QLabel()
                p_ico_lbl.setFixedSize(p_ico_px, p_ico_px)
                p_ico_lbl.setPixmap(p_pm)
                eb_row.addWidget(p_ico_lbl)
            eyebrow = QLabel(meta["eyebrow"])
            eyebrow.setObjectName("cardEyebrowCyan" if meta["accent"] == "#00E5FF" else "cardEyebrowMagenta")
            eb_row.addWidget(eyebrow, 1)
            c_title = QLabel(meta["title"])
            c_title.setObjectName("cardTitle")
            c_desc = QLabel(meta["desc"])
            c_desc.setObjectName("cardDesc")
            c_desc.setWordWrap(True)
            cv.addLayout(eb_row)
            cv.addWidget(c_title)
            cv.addWidget(c_desc)
            grid.addWidget(card, idx // 2, idx % 2)
        v.addLayout(grid)

        ph_row = QHBoxLayout()
        ph_row.setSpacing(8)
        ph_pm = self._asset_loader.get_pixmap("stage_5", size_px=p_ico_px, variant="alpha")
        if not ph_pm.isNull():
            ph_ico = QLabel()
            ph_ico.setFixedSize(p_ico_px, p_ico_px)
            ph_ico.setPixmap(ph_pm)
            ph_row.addWidget(ph_ico)
        phaedo = QLabel(
            "Plato · Phaedo: Harmonia is not a substance stored apart, "
            "but the living proportion arising while the instrument plays."
        )
        phaedo.setObjectName("dialogItalic")
        phaedo.setWordWrap(True)
        ph_row.addWidget(phaedo, 1)
        v.addLayout(ph_row)

        sc_grp = QGroupBox("Keyboard Shortcuts")
        sc_grid = QGridLayout(sc_grp)
        sc_grid.setContentsMargins(10, 8, 10, 8)
        sc_grid.setSpacing(6)
        shortcuts = [
            ("Space", "Blackout (Fade Out / Unblackout)"),
            ("Ctrl+Shift+B", "Instant Emergency Blackout"),
            ("Ctrl+Shift+H", "Rescue Console & Reset Safe Output"),
            ("F", "Freeze / Unfreeze Visuals"),
            ("S", "Flash Burst"),
            ("T", "Toggle Transparent / Solid Black"),
            ("1 – 4", "Recall Starter Look / Preset 1–4"),
            ("P", "Play / Pause Built-In Music"),
            ("[ / ]", "Previous / Next Visualizer Preset"),
            ("Ctrl+V", "Paste URL & Play via mpv"),
            ("Left / Right", "Previous / Next Track (Shift = Seek ±10s)"),
            ("Esc / Ctrl+Q", "Close Dialog / Quit Harmonia (with confirm)"),
        ]
        for idx, (k, desc) in enumerate(shortcuts):
            r, c = idx // 2, (idx % 2) * 2
            klbl = QLabel(k)
            klbl.setObjectName("valReadout")
            dlbl = QLabel(desc)
            dlbl.setObjectName("mutedLabel")
            sc_grid.addWidget(klbl, r, c)
            sc_grid.addWidget(dlbl, r, c + 1)
        v.addWidget(sc_grp)

        footer = QLabel(HESIOD_FOOTER)
        footer.setObjectName("dialogFooter")
        footer.setWordWrap(True)
        v.addWidget(footer)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(dlg.accept)
        v.addWidget(buttons)
        dlg.exec()

    def _on_bands_changed(self, val: int) -> None:
        if self.state.scale_mode != "chroma":
            self.lbl_bands.setText(str(val))
        if not self._updating_ui:
            self.state.bands = val
            self._update_band_hint()

    def _on_gain_slider(self, step: int) -> None:
        db = step / 2.0
        self.lbl_gain.setText(f"{db:+.1f} dB")
        if not self._updating_ui:
            self.state.gain_db = db
            self._updating_ui = True
            try:
                self.easy_sld_sens.setValue(max(-12, min(48, step)))
                self.easy_lbl_sens.setText(f"{db:+.1f} dB")
            finally:
                self._updating_ui = False

    def _on_floor_slider(self, val: int) -> None:
        self.lbl_floor.setText(f"{val} dB")
        if not self._updating_ui:
            self.state.floor_db = float(val)

    def _on_tilt_slider(self, step: int) -> None:
        db = step / 2.0
        self.lbl_tilt.setText(f"{db:+.1f} dB/o")
        if not self._updating_ui:
            self.state.tilt_db_oct = db

    def _on_attack_slider(self, val: int) -> None:
        self.lbl_attack.setText(f"{val}%")
        if not self._updating_ui:
            self.state.attack = val / 100.0

    def _on_decay_slider(self, val: int) -> None:
        self.lbl_decay.setText(f"{val}%")
        if not self._updating_ui:
            self.state.decay = val / 100.0

    def _on_dimmer_changed(self, val: int) -> None:
        self.lbl_dimmer.setText(f"{val}%")
        if not self._updating_ui:
            self.state.dimmer = val / 100.0
            self._updating_ui = True
            try:
                self.sld_dimmer.setValue(val)
                self.easy_sld_dimmer.setValue(val)
                self.easy_lbl_dimmer.setText(f"{val}%")
                self.st_sld_dimmer.setValue(val)
                self.st_lbl_dimmer.setText(f"{val}%")
            finally:
                self._updating_ui = False
            self.output_window.update()

    def _on_opacity_changed(self, val: int) -> None:
        self.lbl_opacity.setText(f"{val}%")
        if not self._updating_ui:
            self.state.eq_opacity = val / 100.0
            self._updating_ui = True
            try:
                self.sld_opacity.setValue(val)
                self.easy_sld_opacity.setValue(val)
                self.easy_lbl_opacity.setText(f"{val}%")
            finally:
                self._updating_ui = False
            self.output_window.update()

    def _on_bar_gap_changed(self, val: int) -> None:
        self.lbl_bar_gap.setText(f"{val} px")
        if not self._updating_ui:
            self.state.bar_gap = int(val)
            self._update_band_hint()
            self.output_window.update()

    def _on_min_hz_changed(self, val: int) -> None:
        if not self._updating_ui:
            self.state.min_hz = float(val)
            clamp_state(self.state)

    def _on_max_hz_changed(self, val: int) -> None:
        if not self._updating_ui:
            self.state.max_hz = float(val)
            clamp_state(self.state)

    def _on_symmetry_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.symmetry = checked

    def _on_peaks_toggled(self, checked: bool) -> None:
        if self._updating_ui:
            return
        if checked:
            if self.state.peak_effect == "off":
                self.state.peak_effect = "classic"
            self.state.peak_caps = True
        else:
            self.state.peak_effect = "off"
            self.state.peak_caps = False
        self._sync_peak_effect_combos()
        self.output_window.update()

    def _sync_peak_effect_combos(self) -> None:
        self._updating_ui = True
        try:
            self.chk_peaks.setChecked(bool(self.state.peak_caps))
            for cmb in (self.cmb_peak_effect, self.easy_cmb_peak_effect):
                idx = cmb.findData(self.state.peak_effect)
                if idx >= 0:
                    cmb.setCurrentIndex(idx)
        finally:
            self._updating_ui = False

    def _on_peak_effect_changed(self, effect_key: str | None) -> None:
        if self._updating_ui or not effect_key or effect_key not in PEAK_EFFECTS:
            return
        self.state.peak_effect = effect_key
        self.state.peak_caps = effect_key != "off"
        self._sync_peak_effect_combos()
        self.output_window.update()

    def _on_apply_freq_preset(self, lo_hz: float, hi_hz: float) -> None:
        self.state.scale_mode = "frequency"
        self.state.min_hz = float(lo_hz)
        self.state.max_hz = float(hi_hz)
        clamp_state(self.state)
        self._sync_controls_from_state()
        self.output_window.update()

    def _refresh_clock_color_swatch(self) -> None:
        hx = self.state.clock.color
        qc = QColor(hx)
        lum = 0.299 * qc.red() + 0.587 * qc.green() + 0.114 * qc.blue()
        fg = "#0B0F17" if lum > 140 else "#E8EEF5"
        self.btn_clock_color.setStyleSheet(
            f"background-color: {hx}; color: {fg}; border: 2px solid #253042; "
            f"border-radius: 5px; font-weight: 700; padding: 2px 10px;"
        )
        self.btn_clock_color.setToolTip(f"Clock Color: {hx} (click to pick)")

    def _on_clock_behavior_changed(self, behavior_key: str | None) -> None:
        if self._updating_ui or not behavior_key or behavior_key not in CLOCK_BEHAVIORS:
            return
        self.state.clock.behavior = behavior_key
        self._updating_ui = True
        try:
            for cmb in (self.cmb_clock_behavior, self.easy_cmb_clock_beh):
                idx = cmb.findData(behavior_key)
                if idx >= 0:
                    cmb.setCurrentIndex(idx)
            self.spn_clock_idle.setEnabled(behavior_key == "auto_idle")
        finally:
            self._updating_ui = False
        self.output_window.update()

    def _on_clock_style_changed(self, style_key: str | None) -> None:
        if self._updating_ui or not style_key or style_key not in CLOCK_STYLES:
            return
        self.state.clock.style = style_key
        self._updating_ui = True
        try:
            for cmb in (self.cmb_clock_style, self.easy_cmb_clock_style):
                idx = cmb.findData(style_key)
                if idx >= 0:
                    cmb.setCurrentIndex(idx)
        finally:
            self._updating_ui = False
        self.output_window.update()

    def _on_clock_idle_changed(self, val: int) -> None:
        if not self._updating_ui:
            self.state.clock.idle_delay_sec = int(val)

    def _on_clock_24h_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.clock.use_24h = bool(checked)
            self.output_window.update()

    def _on_clock_sec_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.clock.show_seconds = bool(checked)
            self.output_window.update()

    def _on_pick_clock_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self.state.clock.color), self, "Pick Clock Color")
        if not chosen.isValid():
            return
        self.state.clock.color = f"#{chosen.red():02X}{chosen.green():02X}{chosen.blue():02X}"
        self._refresh_clock_color_swatch()
        self.output_window.update()

    def _on_direction_changed(self, direction: str | None) -> None:
        if self._updating_ui or not direction or direction not in RESPONSE_DIRECTIONS:
            return
        self.state.response_direction = direction
        self.state.flip_vertical = direction == "down"
        self._updating_ui = True
        try:
            for cmb in (self.cmb_direction, self.easy_cmb_direction):
                idx = cmb.findData(direction)
                if idx >= 0:
                    cmb.setCurrentIndex(idx)
            self.chk_flip_v.setChecked(self.state.flip_vertical)
        finally:
            self._updating_ui = False
        self.output_window.update()

    def _on_flip_v_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.flip_vertical = checked
            self.state.response_direction = "down" if checked else "up"
            self._updating_ui = True
            try:
                for cmb in (self.cmb_direction, self.easy_cmb_direction):
                    idx = cmb.findData(self.state.response_direction)
                    if idx >= 0:
                        cmb.setCurrentIndex(idx)
            finally:
                self._updating_ui = False
            self.output_window.update()

    def _on_reset_visual_defaults(self) -> None:
        defaults = AppState()
        for field in (
            "mode",
            "bar_shape",
            "palette",
            "color_low",
            "color_c2",
            "color_c3",
            "color_mid",
            "color_c5",
            "color_c6",
            "color_high",
            "color_peak",
            "response_direction",
            "scale_mode",
            "min_hz",
            "max_hz",
            "bands",
            "bar_gap",
            "gain_db",
            "floor_db",
            "tilt_db_oct",
            "attack",
            "decay",
            "dimmer",
            "eq_opacity",
            "symmetry",
            "peak_caps",
            "peak_effect",
            "flip_vertical",
        ):
            setattr(self.state, field, getattr(defaults, field))
        self._sync_controls_from_state()
        self.output_window.update()

    def _update_blackout_button_labels(self) -> None:
        st = normalize_style(self.state.ui_label_style)
        if self.state.blackout:
            pro_txt = "■ BLACKED OUT"
        else:
            pro_txt = f"■ {CONTROL_LABELS['blackout'][st].upper()}" if st == "bilingual" else "■ BLACKOUT"
        self.btn_blackout.setText(pro_txt)

    def _on_blackout_mode_changed(self, mode_key: str | None) -> None:
        if self._updating_ui or not mode_key or mode_key not in BLACKOUT_MODES:
            return
        self.state.blackout_mode = mode_key
        self._updating_ui = True
        try:
            for cmb in (self.cmb_blackout_mode, self.easy_cmb_blackout_mode):
                idx = cmb.findData(mode_key)
                if idx >= 0:
                    cmb.setCurrentIndex(idx)
            self.spn_blackout_fade.setEnabled(mode_key == "fade")
        finally:
            self._updating_ui = False

    def _on_blackout_fade_changed(self, val: float) -> None:
        if not self._updating_ui:
            self.state.blackout_fade_sec = float(val)

    def _on_blackout_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.output_window.set_blackout(checked, instant=False)
            self._updating_ui = True
            try:
                self.btn_blackout.setChecked(checked)
            finally:
                self._updating_ui = False
            self._update_blackout_button_labels()
            self.led_preview.refresh()

    def _on_freeze_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.freeze = checked
            self._updating_ui = True
            try:
                self.btn_freeze.setChecked(checked)
                self.easy_btn_freeze.setChecked(checked)
                self.st_btn_freeze.setChecked(checked)
            finally:
                self._updating_ui = False

    def toggle_blackout(self, force_instant: bool = False) -> None:
        new_bo = not self.state.blackout
        self.output_window.set_blackout(new_bo, instant=bool(force_instant and new_bo))
        self._updating_ui = True
        try:
            self.btn_blackout.setChecked(new_bo)
        finally:
            self._updating_ui = False
        self._update_blackout_button_labels()
        self.led_preview.refresh()

    def toggle_freeze(self) -> None:
        self.state.freeze = not self.state.freeze
        self._updating_ui = True
        try:
            self.btn_freeze.setChecked(self.state.freeze)
            self.easy_btn_freeze.setChecked(self.state.freeze)
            self.st_btn_freeze.setChecked(self.state.freeze)
        finally:
            self._updating_ui = False

    def trigger_flash(self) -> None:
        self.state.flash = 1.0
        self.output_window.update()

    def is_test_signal_active(self) -> bool:
        return self.btn_test_signal.isChecked()

    def test_signal_mode(self) -> str:
        data = self.cmb_test_mode.currentData()
        return str(data) if data else "sweep"

    def _update_clock_warning(self) -> None:
        """Say so when the clock is hiding the visuals: a moving meter alone looks like a lockup."""
        behavior = self.state.clock.behavior
        text = ""
        if behavior == "clock_only":
            text = "⚠ Clock Only: visuals are hidden · Show visuals"
        elif behavior == "auto_idle" and self.output_window._clock_blend >= 0.99:
            text = "⚠ Input is quiet: showing the clock · Turn clock off"
        btn = self.btn_clock_warning
        if btn.text() != text:
            btn.setText(text)
            btn.setAccessibleName(text.lstrip("⚠ "))
        if btn.isHidden() == bool(text):
            btn.setVisible(bool(text))

    def update_preview(self) -> None:
        self._update_clock_warning()
        self.led_preview.refresh()
        if self.simulator_window is not None and self.simulator_window.isVisible():
            self.simulator_window.refresh()

    # --- Presets ---
    def refresh_presets(self) -> None:
        self.presets_dir.mkdir(parents=True, exist_ok=True)
        current = self.cmb_presets.currentText()
        self.cmb_presets.clear()
        files = sorted(self.presets_dir.glob("*.json"))
        for f in files:
            self.cmb_presets.addItem(f.stem, f)
        if current:
            idx = self.cmb_presets.findText(current)
            if idx >= 0:
                self.cmb_presets.setCurrentIndex(idx)
        self._refresh_preset_slot_labels()

    def _on_load_selected_preset(self) -> None:
        path = self.cmb_presets.currentData()
        if isinstance(path, Path) and load_preset(
            self.state, path, apply_lyrics=self.state.lyrics.apply_on_preset
        ):
            self._sync_controls_from_state()
            self.output_window.update()

    def _on_save_preset_as(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Preset", "Preset name:")
        if not ok or not name.strip():
            return
        safe = "".join(c for c in name.strip() if c.isalnum() or c in ("-", "_", " ")).strip()
        if not safe:
            return
        slug = safe.lower().replace(" ", "_")
        target = self.presets_dir / f"{slug}.json"
        save_preset(self.state, target, name=safe)
        self.refresh_presets()
        idx = self.cmb_presets.findText(slug)
        if idx >= 0:
            self.cmb_presets.setCurrentIndex(idx)

    def recall_preset_slot(self, slot: int) -> None:
        target = self.presets_dir / f"preset_{slot}.json"
        if load_preset(self.state, target, apply_lyrics=self.state.lyrics.apply_on_preset):
            self._active_preset_slot = slot
            self._sync_controls_from_state()
            self._refresh_preset_slot_labels()
            self.output_window.update()

    def save_preset_slot(self, slot: int) -> None:
        target = self.presets_dir / f"preset_{slot}.json"
        existing_disp, existing_note = read_preset_meta(target)
        fb_disp, fb_note = STARTER_PRESET_META.get(slot, (f"Preset {slot}", ""))
        self._active_preset_slot = slot
        save_preset(
            self.state,
            target,
            name=f"Preset {slot}",
            display_name=existing_disp or fb_disp,
            note=existing_note or fb_note,
        )
        self.refresh_presets()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._force_quit:
            event.accept()
            self._on_quit()
            return
        reply = QMessageBox.question(
            self,
            "Quit Harmonia",
            "Quit Harmonia? Live visual output will stop.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._force_quit = True
            event.accept()
            self._on_quit()
        else:
            event.ignore()
