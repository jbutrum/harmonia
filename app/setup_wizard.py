"""3-Step First-Run Quick Setup Wizard for schools, venues, and artists."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import time
from typing import Callable

from PySide6.QtCore import QThread, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.audio_loopback import LoopbackEngine, evaluate_signal_hint
from app.audio_player import LocalAudioPlayer
from app.output_window import OutputWindow
from app.state import STARTER_LOOKS, AppState, active_noise_gate_db, clamp_state

SYSTEM = "Mac" if sys.platform == "darwin" else "Windows"
FOLLOW_OUTPUT = (
    "System audio through BlackHole" if sys.platform == "darwin" else "Follow Windows Default Output"
)


class ActiveOutputScanWorker(QThread):
    """Background WASAPI loopback scanner finding which output currently has live signal."""

    finished_scan = Signal(list)

    def __init__(self, loopback: LoopbackEngine) -> None:
        super().__init__()
        self._loopback = loopback

    def run(self) -> None:
        results = self._loopback.scan_active_outputs(sample_sec=0.35)
        self.finished_scan.emit(results)


class QuickSetupWizard(QDialog):
    """Clean, skippable 3-step setup: 1) Sound Source, 2) Display & Shape, 3) Starting Look."""

    def __init__(
        self,
        state: AppState,
        loopback: LoopbackEngine,
        player: LocalAudioPlayer,
        output_window: OutputWindow,
        media_dir: Path,
        on_add_media_paths: Callable[[list[Path]], None] | None = None,
        on_reset_safe_window: Callable[[], None] | None = None,
        on_toggle_test_sweep: Callable[[bool], None] | None = None,
        logo_path: Path | None = None,
        parent: QWidget | None = None,
        qss: str = "",
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.loopback = loopback
        self.player = player
        self.output_window = output_window
        self.media_dir = media_dir
        self._on_add_media_paths = on_add_media_paths
        self._on_reset_safe_window = on_reset_safe_window
        self._on_toggle_test_sweep = on_toggle_test_sweep
        self._logo_path = logo_path

        self._orig_align = bool(state.align_grid)
        self._selected_monitor_idx = 0
        self._selected_shape = "fullscreen"
        self._selected_look_slot = 1
        self._scan_worker: ActiveOutputScanWorker | None = None
        self._scanned_outputs: list[dict] = []
        self._meter_smooth_db = -60.0

        self.setWindowTitle("Harmonia — Quick Setup")
        self.setMinimumSize(780, 620)
        if qss:
            self.setStyleSheet(qss)
        elif parent is not None:
            self.setStyleSheet(parent.styleSheet())

        self._build_ui()
        self._refresh_monitors()
        self._refresh_mic_devices()
        self._refresh_line_in_devices()
        self._select_source_card(
            "local"
            if state.input_mode == "local_player"
            else (
                "mic"
                if state.input_mode == "microphone"
                else ("rig" if state.input_mode == "line_in" else "pc")
            )
        )
        self._select_look_card(1, apply_preview=False)
        self._update_step_header(0)

        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(80)
        self._meter_timer.timeout.connect(self._tick_meter)
        self._meter_timer.start()

        # Automatically probe active outputs on open so users see live audio right away
        QTimer.singleShot(150, self._start_active_scan)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)

        # Header row
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        if self._logo_path and self._logo_path.exists():
            pm = QPixmap(str(self._logo_path))
            if not pm.isNull():
                logo_lbl = QLabel()
                logo_lbl.setObjectName("logoWell")
                logo_lbl.setFixedSize(44, 44)
                logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                logo_lbl.setPixmap(
                    pm.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                hdr.addWidget(logo_lbl)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        self.lbl_eyebrow = QLabel("QUICK SETUP  ·  STEP 1 OF 3")
        self.lbl_eyebrow.setObjectName("headerEyebrow")
        self.lbl_title = QLabel("Welcome to Harmonia — Ready in 60 Seconds")
        self.lbl_title.setObjectName("dialogTitle")
        tcol.addWidget(self.lbl_eyebrow)
        tcol.addWidget(self.lbl_title)
        hdr.addLayout(tcol, 1)

        btn_skip = QPushButton("Skip Setup")
        btn_skip.setObjectName("compactBtn")
        btn_skip.clicked.connect(self._on_skip)
        hdr.addWidget(btn_skip)
        root.addLayout(hdr)

        line = QFrame()
        line.setObjectName("hairline")
        line.setFrameShape(QFrame.Shape.HLine)
        root.addWidget(line)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_step1_sound())
        self.stack.addWidget(self._build_step2_display())
        self.stack.addWidget(self._build_step3_look())
        root.addWidget(self.stack, 1)

        # Navigation bar
        nav = QHBoxLayout()
        nav.setSpacing(10)
        self.btn_back = QPushButton("← Back")
        self.btn_back.clicked.connect(self._go_back)
        self.btn_back.setEnabled(False)

        self.btn_next = QPushButton("Next →")
        self.btn_next.setProperty("primaryAction", True)
        self.btn_next.clicked.connect(self._go_next)

        nav.addWidget(self.btn_back)
        nav.addStretch(1)
        nav.addWidget(self.btn_next)
        root.addLayout(nav)

    # --- Step 1: Sound Source ---
    def _build_step1_sound(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(10)

        intro = QLabel("Pick where your music or sound is coming from. Watch the live meter below to confirm it's moving.")
        intro.setObjectName("mutedLabel")
        intro.setWordWrap(True)
        v.addWidget(intro)

        self._src_cards: dict[str, QFrame] = {}
        self._src_btn_group = QButtonGroup(self)
        self._src_btn_group.setExclusive(True)

        cards_grid = QGridLayout()
        cards_grid.setSpacing(10)

        # Card A: Existing PC Audio
        c_pc = self._make_choice_card(
            "pc",
            "Existing Audio Playing on This PC",
            f"Spotify, YouTube, VLC, PowerPoint, or any {SYSTEM} audio playing right now.",
            lambda: self._select_source_card("pc"),
        )
        pc_row = QHBoxLayout()
        self.cmb_pc_outputs = QComboBox()
        self.cmb_pc_outputs.addItem(FOLLOW_OUTPUT, "")
        self.cmb_pc_outputs.currentIndexChanged.connect(self._on_pc_output_changed)
        self.btn_scan_outputs = QPushButton("Scan Active")
        self.btn_scan_outputs.setObjectName("compactBtn")
        self.btn_scan_outputs.clicked.connect(self._start_active_scan)
        pc_row.addWidget(self.cmb_pc_outputs, 1)
        pc_row.addWidget(self.btn_scan_outputs)
        c_pc.layout().addLayout(pc_row)  # type: ignore[union-attr]
        cards_grid.addWidget(c_pc, 0, 0)

        # Card B: Live Microphone (Room / Vocal)
        c_mic = self._make_choice_card(
            "mic",
            "Live Microphone (Room / Vocal)",
            "Reacts directly to your laptop, USB, or stage mic — 80 Hz rumble filter included.",
            lambda: self._select_source_card("mic"),
        )
        mic_row = QHBoxLayout()
        self.cmb_mic = QComboBox()
        self.cmb_mic.currentTextChanged.connect(self._on_mic_changed)
        btn_ref_mic = QPushButton("Refresh")
        btn_ref_mic.setObjectName("compactBtn")
        btn_ref_mic.clicked.connect(self._refresh_mic_devices)
        mic_row.addWidget(self.cmb_mic, 1)
        mic_row.addWidget(btn_ref_mic)
        c_mic.layout().addLayout(mic_row)  # type: ignore[union-attr]
        cards_grid.addWidget(c_mic, 0, 1)

        # Card C: Mixer / USB Interface / Line-In
        c_rig = self._make_choice_card(
            "rig",
            "Audio Rig / Mixer / Line-In",
            "Plug your mixer's Aux/Rec Out into Line-In or a USB audio interface.",
            lambda: self._select_source_card("rig"),
        )
        rig_row = QHBoxLayout()
        self.cmb_line_in = QComboBox()
        self.cmb_line_in.currentTextChanged.connect(self._on_line_in_changed)
        btn_ref_in = QPushButton("Refresh")
        btn_ref_in.setObjectName("compactBtn")
        btn_ref_in.clicked.connect(self._refresh_line_in_devices)
        rig_row.addWidget(self.cmb_line_in, 1)
        rig_row.addWidget(btn_ref_in)
        c_rig.layout().addLayout(rig_row)  # type: ignore[union-attr]
        cards_grid.addWidget(c_rig, 1, 0)

        # Card D: Local Music Files
        c_local = self._make_choice_card(
            "local",
            "Play Music Files Locally",
            "Built-in player for MP3, FLAC, WAV, OGG, and M4A from USB or media/.",
            lambda: self._select_source_card("local"),
        )
        loc_row = QHBoxLayout()
        btn_add_files = QPushButton("Add Files...")
        btn_add_files.setObjectName("compactBtn")
        btn_add_files.clicked.connect(self._on_add_local_files)
        btn_add_folder = QPushButton("Add Folder...")
        btn_add_folder.setObjectName("compactBtn")
        btn_add_folder.clicked.connect(self._on_add_local_folder)
        loc_row.addWidget(btn_add_files)
        loc_row.addWidget(btn_add_folder)
        loc_row.addStretch(1)
        c_local.layout().addLayout(loc_row)  # type: ignore[union-attr]
        cards_grid.addWidget(c_local, 1, 1)
        v.addLayout(cards_grid)

        # Live Signal Meter + Clip/Quiet Hint + Test Sweep
        meter_box = QFrame()
        meter_box.setObjectName("pillarCard")
        meter_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        mv = QVBoxLayout(meter_box)
        mv.setContentsMargins(12, 10, 12, 10)
        mv.setSpacing(6)
        mrow = QHBoxLayout()
        self.meter = QProgressBar()
        self.meter.setObjectName("signalMeter")
        self.meter.setRange(0, 100)
        self.meter.setTextVisible(False)
        self.lbl_meter_db = QLabel("-inf dB")
        self.lbl_meter_db.setObjectName("valReadout")
        self.lbl_meter_db.setMinimumWidth(72)
        self.btn_test_sweep = QPushButton("Play Test Sweep")
        self.btn_test_sweep.setObjectName("testBtn")
        self.btn_test_sweep.setCheckable(True)
        self.btn_test_sweep.toggled.connect(self._on_test_sweep_toggled)
        mrow.addWidget(QLabel("Live Level:"))
        mrow.addWidget(self.meter, 1)
        mrow.addWidget(self.lbl_meter_db)
        mrow.addWidget(self.btn_test_sweep)
        mv.addLayout(mrow)

        self.lbl_hint = QLabel("Scanning outputs for live sound...")
        self.lbl_hint.setObjectName("statusBadge")
        self.lbl_hint.setWordWrap(True)
        mv.addWidget(self.lbl_hint)
        v.addWidget(meter_box)
        v.addStretch(1)
        return page

    def _make_choice_card(self, key: str, title: str, desc: str, on_click) -> QFrame:
        card = QFrame()
        card.setObjectName("presetCard")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        card.setProperty("activeSlot", False)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(12, 10, 12, 10)
        cv.setSpacing(5)
        btn = QPushButton(title)
        btn.setObjectName("presetRecallTitle")
        btn.setCheckable(True)
        btn.clicked.connect(on_click)
        self._src_btn_group.addButton(btn)
        lbl = QLabel(desc)
        lbl.setObjectName("cardDesc")
        lbl.setWordWrap(True)
        cv.addWidget(btn)
        cv.addWidget(lbl)
        card.mousePressEvent = lambda _e, fn=on_click: fn()  # type: ignore[method-assign]
        self._src_cards[key] = card
        return card

    def _select_source_card(self, key: str) -> None:
        self._source_choice = key
        for k, card in self._src_cards.items():
            card.setProperty("activeSlot", k == key)
            card.style().unpolish(card)
            card.style().polish(card)
        if key == "pc":
            target = str(self.cmb_pc_outputs.currentData() or "")
            if target:
                self.state.input_mode = "pinned_loopback"
                self.state.selected_device_name = target
                self.loopback.start("pinned_loopback", device_name=target, reason="Wizard")
            else:
                self.state.input_mode = "default_loopback"
                self.loopback.start("default_loopback", reason="Wizard")
            self.state.audio_source = "loopback"
        elif key == "mic":
            self.state.input_mode = "microphone"
            self.state.audio_source = "loopback"
            dev = self.cmb_mic.currentText().strip()
            if dev and not dev.startswith("("):
                self.state.selected_mic_name = dev
                self.loopback.start("microphone", device_name=dev, reason="Wizard")
        elif key == "rig":
            self.state.input_mode = "line_in"
            self.state.audio_source = "loopback"
            dev = self.cmb_line_in.currentText().strip()
            if dev and not dev.startswith("("):
                self.state.selected_device_name = dev
                self.loopback.start("line_in", device_name=dev, reason="Wizard")
        else:
            self.state.input_mode = "local_player"
            self.state.audio_source = "local"
            self.loopback.stop()

    def _start_active_scan(self) -> None:
        if not self.loopback.is_available():
            self.lbl_hint.setText("System audio loopback isn't available here — use Local Music Files.")
            return
        if self._scan_worker is not None and self._scan_worker.isRunning():
            return
        self.btn_scan_outputs.setEnabled(False)
        self.btn_scan_outputs.setText("Scanning...")
        self._scan_worker = ActiveOutputScanWorker(self.loopback)
        self._scan_worker.finished_scan.connect(self._on_scan_done)
        self._scan_worker.start()

    def _on_scan_done(self, results: list) -> None:
        self.btn_scan_outputs.setEnabled(True)
        self.btn_scan_outputs.setText("Scan Active Outputs")
        self._scanned_outputs = list(results)
        self.cmb_pc_outputs.blockSignals(True)
        try:
            self.cmb_pc_outputs.clear()
            self.cmb_pc_outputs.addItem(FOLLOW_OUTPUT, "")
            best_active_idx = 0
            for idx, r in enumerate(results, start=1):
                tag = "● ACTIVE  " if r["has_signal"] else ("(Default) " if r["is_default"] else "")
                db_str = f"{r['peak_dbfs']:.0f} dB" if r["peak_dbfs"] > -90.0 else "quiet"
                self.cmb_pc_outputs.addItem(f"{tag}{r['name']} [{db_str}]", r["name"])
                if best_active_idx == 0 and r["has_signal"]:
                    best_active_idx = idx
            if best_active_idx > 0:
                self.cmb_pc_outputs.setCurrentIndex(best_active_idx)
                best_name = str(self.cmb_pc_outputs.itemData(best_active_idx) or "")
                if self._source_choice == "pc" and best_name:
                    self.state.input_mode = "pinned_loopback"
                    self.state.selected_device_name = best_name
                    self.loopback.start("pinned_loopback", device_name=best_name, reason="Auto-detected active")
        finally:
            self.cmb_pc_outputs.blockSignals(False)

    def _on_pc_output_changed(self, _idx: int) -> None:
        if self._source_choice == "pc":
            self._select_source_card("pc")

    def _refresh_mic_devices(self) -> None:
        self.cmb_mic.blockSignals(True)
        try:
            self.cmb_mic.clear()
            devs = self.loopback.list_devices("microphone", refresh_pa=False)
            if not devs:
                self.cmb_mic.addItem("(No microphones detected)")
            else:
                for d in devs:
                    self.cmb_mic.addItem(d["name"])
        finally:
            self.cmb_mic.blockSignals(False)

    def _on_mic_changed(self, _name: str) -> None:
        if self._source_choice == "mic":
            self._select_source_card("mic")

    def _refresh_line_in_devices(self) -> None:
        self.cmb_line_in.blockSignals(True)
        try:
            self.cmb_line_in.clear()
            devs = self.loopback.list_devices("line_in", refresh_pa=False)
            if not devs:
                self.cmb_line_in.addItem("(No Line-In / Mic devices detected)")
            else:
                for d in devs:
                    self.cmb_line_in.addItem(d["name"])
        finally:
            self.cmb_line_in.blockSignals(False)

    def _on_line_in_changed(self, _name: str) -> None:
        if self._source_choice == "rig":
            self._select_source_card("rig")

    def _on_add_local_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Add Music Files",
            str(self.media_dir),
            "Audio Files (*.mp3 *.flac *.wav *.ogg *.m4a *.aac *.opus *.wma);;All Files (*)",
        )
        if files and self._on_add_media_paths:
            self._on_add_media_paths([Path(f) for f in files])
            self._select_source_card("local")

    def _on_add_local_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add Music Folder", str(self.media_dir))
        if folder and self._on_add_media_paths:
            self._on_add_media_paths([Path(folder)])
            self._select_source_card("local")

    def _on_test_sweep_toggled(self, checked: bool) -> None:
        if self._on_toggle_test_sweep:
            self._on_toggle_test_sweep(checked)

    # --- Step 2: Display & Shape ---
    def _build_step2_display(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(10)

        intro = QLabel(
            "Choose which screen receives the visualizer and what shape you need. "
            "The Alignment Guide turns on automatically so you can see where it lands."
        )
        intro.setObjectName("mutedLabel")
        intro.setWordWrap(True)
        v.addWidget(intro)

        v.addWidget(QLabel("1. Connected Screens"))
        self._mon_cards_layout = QHBoxLayout()
        self._mon_cards_layout.setSpacing(8)
        v.addLayout(self._mon_cards_layout)

        v.addWidget(QLabel("2. Output Shape"))
        shape_grid = QGridLayout()
        shape_grid.setSpacing(8)
        self._shape_cards: dict[str, QFrame] = {}
        shapes = [
            ("fullscreen", "Full Screen HD / TV / Projector", "Fills the chosen screen on solid black."),
            ("overlay", "Transparent Overlay (Same Screen)", "Floats see-through & click-through over slides or video."),
            ("custom_led", "Custom LED Wall / Crop", "Exact W × H pixels starting at (0, 0) on the chosen screen."),
            ("ribbon", "Wide Banner / Ribbon", "Low-height ultra-wide fascia bar (512×64 or 1920×128)."),
            ("portrait", "Vertical / Portrait Totem", "Tall portrait canvas (1080×1920 or screen portrait)."),
        ]
        for idx, (skey, stitle, sdesc) in enumerate(shapes):
            card = QFrame()
            card.setObjectName("presetCard")
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            card.setProperty("activeSlot", skey == self._selected_shape)
            cv = QVBoxLayout(card)
            cv.setContentsMargins(10, 8, 10, 8)
            cv.setSpacing(4)
            btn = QPushButton(stitle)
            btn.setObjectName("presetRecallTitle")
            btn.clicked.connect(lambda _c=False, k=skey: self._select_shape(k))
            lbl = QLabel(sdesc)
            lbl.setObjectName("cardDesc")
            lbl.setWordWrap(True)
            cv.addWidget(btn)
            cv.addWidget(lbl)
            card.mousePressEvent = lambda _e, k=skey: self._select_shape(k)  # type: ignore[method-assign]
            self._shape_cards[skey] = card
            shape_grid.addWidget(card, idx // 2, idx % 2)
        v.addLayout(shape_grid)

        # Custom LED W/H + Reset Safe Window button
        cust_row = QHBoxLayout()
        cust_row.addWidget(QLabel("Custom Size — W:"))
        self.spn_led_w = QSpinBox()
        self.spn_led_w.setRange(16, 16384)
        self.spn_led_w.setValue(max(16, self.state.output_w))
        self.spn_led_w.valueChanged.connect(lambda: self._apply_step2_geometry() if self._selected_shape == "custom_led" else None)
        cust_row.addWidget(self.spn_led_w)
        cust_row.addWidget(QLabel("H:"))
        self.spn_led_h = QSpinBox()
        self.spn_led_h.setRange(16, 16384)
        self.spn_led_h.setValue(max(16, self.state.output_h))
        self.spn_led_h.valueChanged.connect(lambda: self._apply_step2_geometry() if self._selected_shape == "custom_led" else None)
        cust_row.addWidget(self.spn_led_h)
        cust_row.addStretch(1)

        btn_safe = QPushButton("Undo / Reset to Safe Window")
        btn_safe.setObjectName("compactBtn")
        btn_safe.clicked.connect(self._on_safe_reset)
        cust_row.addWidget(btn_safe)
        v.addLayout(cust_row)
        v.addStretch(1)
        return page

    def _refresh_monitors(self) -> None:
        while self._mon_cards_layout.count():
            item = self._mon_cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._mon_cards: list[QFrame] = []
        screens = QGuiApplication.screens()
        primary = QGuiApplication.primaryScreen()
        for idx, scr in enumerate(screens):
            g = scr.geometry()
            orient = "Portrait" if g.height() > g.width() else "Landscape"
            p_tag = " · Primary" if scr == primary else ""
            card = QFrame()
            card.setObjectName("presetCard")
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            card.setProperty("activeSlot", idx == self._selected_monitor_idx)
            cv = QVBoxLayout(card)
            cv.setContentsMargins(10, 8, 10, 8)
            cv.setSpacing(2)
            t = QPushButton(f"Screen {idx + 1}: {scr.name()}")
            t.setObjectName("presetRecallTitle")
            t.clicked.connect(lambda _c=False, i=idx: self._select_monitor(i))
            d = QLabel(f"{g.width()} × {g.height()}  ·  {orient}{p_tag}")
            d.setObjectName("cardDesc")
            cv.addWidget(t)
            cv.addWidget(d)
            card.mousePressEvent = lambda _e, i=idx: self._select_monitor(i)  # type: ignore[method-assign]
            self._mon_cards.append(card)
            self._mon_cards_layout.addWidget(card)

    def _select_monitor(self, idx: int) -> None:
        self._selected_monitor_idx = idx
        for i, card in enumerate(self._mon_cards):
            card.setProperty("activeSlot", i == idx)
            card.style().unpolish(card)
            card.style().polish(card)
        self._apply_step2_geometry()

    def _select_shape(self, shape_key: str) -> None:
        self._selected_shape = shape_key
        for k, card in self._shape_cards.items():
            card.setProperty("activeSlot", k == shape_key)
            card.style().unpolish(card)
            card.style().polish(card)
        self._apply_step2_geometry()

    def _apply_step2_geometry(self) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        scr = screens[min(self._selected_monitor_idx, len(screens) - 1)]
        g = scr.geometry()
        self.state.output_monitor_name = scr.name()
        sk = self._selected_shape
        if sk == "fullscreen":
            x, y, w, h, bg, ct = g.x(), g.y(), g.width(), g.height(), "Black", False
        elif sk == "overlay":
            w = min(960, max(320, int(g.width() * 0.65)))
            h = min(360, max(160, int(g.height() * 0.35)))
            x = g.x() + (g.width() - w) // 2
            y = g.y() + (g.height() - h) // 2
            bg, ct = "Transparent", True
        elif sk == "custom_led":
            w, h = self.spn_led_w.value(), self.spn_led_h.value()
            x, y, bg, ct = g.x(), g.y(), "Black", False
        elif sk == "ribbon":
            w = min(g.width(), 1920 if g.width() >= 1920 else 512)
            h = 128 if w >= 1200 else 64
            x, y, bg, ct = g.x(), g.y(), "Black", False
        else:  # portrait
            h = min(g.height(), 1920)
            w = min(g.width(), 1080 if g.height() >= 1600 else max(320, int(h * 9 / 16)))
            x, y, bg, ct = g.x(), g.y(), "Black", False

        self.state.output_x = int(x)
        self.state.output_y = int(y)
        self.state.output_w = int(w)
        self.state.output_h = int(h)
        self.state.output_rel_x = int(x - g.x())
        self.state.output_rel_y = int(y - g.y())
        self.state.bg_mode = bg
        self.state.align_grid = True
        clamp_state(self.state)
        self.output_window.set_click_through(ct)
        self.output_window.apply_geometry(self.state.output_x, self.state.output_y, self.state.output_w, self.state.output_h)

    def _on_safe_reset(self) -> None:
        if self._on_reset_safe_window:
            self._on_reset_safe_window()
        else:
            self.state.output_x, self.state.output_y = 80, 80
            self.state.output_w, self.state.output_h = 640, 360
            self.state.bg_mode = "Transparent"
            self.state.black_curtain = False
            self.output_window.set_click_through(True)
            self.output_window.apply_geometry(80, 80, 640, 360)

    # --- Step 3: Starting Look ---
    def _build_step3_look(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(10)

        intro = QLabel(
            "Choose a starting style. Every starter look is photosensitivity-safe "
            "with zero automatic flashing—and you can customize colors and shapes anytime."
        )
        intro.setObjectName("mutedLabel")
        intro.setWordWrap(True)
        v.addWidget(intro)

        grid = QGridLayout()
        grid.setSpacing(10)
        self._look_cards: dict[int, QFrame] = {}
        for idx, look in enumerate(STARTER_LOOKS):
            slot = int(look["slot"])
            card = QFrame()
            card.setObjectName("presetCard")
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            card.setProperty("activeSlot", slot == self._selected_look_slot)
            cv = QVBoxLayout(card)
            cv.setContentsMargins(14, 12, 14, 12)
            cv.setSpacing(6)
            eb = QLabel(f"LOOK {slot}  ·  {look['mode'].upper()}")
            eb.setObjectName("cardEyebrowCyan" if slot % 2 == 1 else "cardEyebrowMagenta")
            btn = QPushButton(look["name"])
            btn.setObjectName("presetRecallTitle")
            btn.clicked.connect(lambda _c=False, s=slot: self._select_look_card(s, apply_preview=True))
            desc = QLabel(look["note"])
            desc.setObjectName("cardDesc")
            desc.setWordWrap(True)
            cv.addWidget(eb)
            cv.addWidget(btn)
            cv.addWidget(desc)
            card.mousePressEvent = lambda _e, s=slot: self._select_look_card(s, apply_preview=True)  # type: ignore[method-assign]
            self._look_cards[slot] = card
            grid.addWidget(card, idx // 2, idx % 2)
        v.addLayout(grid)
        v.addStretch(1)
        return page

    def _select_look_card(self, slot: int, apply_preview: bool = True) -> None:
        self._selected_look_slot = slot
        for s, card in self._look_cards.items():
            card.setProperty("activeSlot", s == slot)
            card.style().unpolish(card)
            card.style().polish(card)
        if apply_preview:
            for look in STARTER_LOOKS:
                if int(look["slot"]) == slot:
                    self.state.mode = look["mode"]
                    self.state.bar_shape = look["bar_shape"]
                    self.state.palette = look["palette"]
                    self.state.eq_opacity = float(look["eq_opacity"])
                    self.state.bands = int(look["bands"])
                    self.state.peak_caps = bool(look["peak_caps"])
                    self.state.attack = float(look["attack"])
                    self.state.decay = float(look["decay"])
                    self.output_window.update()
                    break

    # --- Navigation & Live Meter ---
    def _update_step_header(self, idx: int) -> None:
        titles = [
            ("QUICK SETUP  ·  STEP 1 OF 3", "Pick Your Sound Source"),
            ("QUICK SETUP  ·  STEP 2 OF 3", "Pick Your Display & Shape"),
            ("QUICK SETUP  ·  STEP 3 OF 3", "Choose a Starting Look"),
        ]
        eb, tt = titles[max(0, min(2, idx))]
        self.lbl_eyebrow.setText(eb)
        self.lbl_title.setText(tt)
        self.btn_back.setEnabled(idx > 0)
        self.btn_next.setText("Finish && Launch" if idx == 2 else "Next →")
        if idx == 1:
            self.state.align_grid = True
            self.output_window.update()
        else:
            self.state.align_grid = self._orig_align
            self.output_window.update()

    def _go_back(self) -> None:
        i = self.stack.currentIndex()
        if i > 0:
            self.stack.setCurrentIndex(i - 1)
            self._update_step_header(i - 1)

    def _go_next(self) -> None:
        i = self.stack.currentIndex()
        if i < 2:
            self.stack.setCurrentIndex(i + 1)
            self._update_step_header(i + 1)
            return
        self._finish()

    def _finish(self) -> None:
        self._cleanup()
        self.state.align_grid = False
        self.state.setup_completed = True
        self.state.ui_experience_mode = "easy"
        self.output_window.update()
        self.accept()

    def _on_skip(self) -> None:
        self._cleanup()
        self.state.align_grid = self._orig_align
        self.state.setup_completed = True
        self.output_window.update()
        self.reject()

    def _tick_meter(self) -> None:
        if self.btn_test_sweep.isChecked():
            self.meter.setValue(78)
            self.lbl_meter_db.setText("-12.0 dB")
            self.lbl_hint.setText("Test sweep active — visuals should be moving smoothly")
            return
        if self.state.input_mode == "local_player":
            rms_db = float(self.player.get_rms_dbfs()) if self.player.is_playing() else -120.0
            self._meter_smooth_db += (max(-60.0, min(0.0, rms_db)) - self._meter_smooth_db) * 0.45
            pct = int(round(max(0.0, min(100.0, (self._meter_smooth_db + 60.0) / 60.0 * 100.0))))
            self.meter.setValue(pct)
            self.lbl_meter_db.setText("-inf dB" if rms_db <= -100.0 else f"{self._meter_smooth_db:.1f} dB")
            self.lbl_hint.setText("Local player ready — add files or click Play inside Harmonia")
            return

        d = self.loopback.get_diagnostics()
        rms_db = float(d["rms_dbfs"])
        pk_db = float(d["peak_dbfs"])
        age = (time.monotonic() - float(d["last_audio_time"])) if float(d["last_audio_time"]) > 0 else -1.0
        target = max(-60.0, min(0.0, rms_db))
        self._meter_smooth_db += (target - self._meter_smooth_db) * (0.60 if target >= self._meter_smooth_db else 0.16)
        pct = int(round(max(0.0, min(100.0, (self._meter_smooth_db + 60.0) / 60.0 * 100.0))))
        self.meter.setValue(pct)
        self.lbl_meter_db.setText("-inf dB" if rms_db <= -100.0 and self._meter_smooth_db <= -59.5 else f"{self._meter_smooth_db:.1f} dB")

        sev, msg = evaluate_signal_hint(
            bool(d["stream_alive"]),
            rms_db,
            pk_db,
            age,
            active_noise_gate_db(self.state),
            input_mode=self.state.input_mode,
        )
        color = {
            "clip": "#F87171",
            "quiet": "#F2B94B",
            "ok": "#6EE7B7",
            "warn": "#F2B94B",
        }.get(sev, "#9AA8BC")
        self.lbl_hint.setText(msg)
        self.lbl_hint.setStyleSheet(f"color: {color}; font-weight: 600; background-color: transparent;")

    def _cleanup(self) -> None:
        self._meter_timer.stop()
        if self.btn_test_sweep.isChecked():
            self.btn_test_sweep.setChecked(False)
        if self._scan_worker is not None and self._scan_worker.isRunning():
            self._scan_worker.wait(3000)

    def reject(self) -> None:  # type: ignore[override]
        self._cleanup()
        super().reject()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._cleanup()
        self.state.align_grid = self._orig_align
        self.output_window.update()
        super().closeEvent(event)
