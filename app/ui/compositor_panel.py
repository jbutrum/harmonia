"""Resolume-inspired 4x8 VJ Compositor Deck, Drag-and-Drop Effects, Masks & BPM UI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.bpm import BpmClock
from app.command_bus import CommandBus
from app.platform_paths import data_root
from app.smpte import SMPTE_RATES, TimecodeCueScheduler, seconds_to_smpte, smpte_to_seconds
from app.ui.theme import install_double_click_reset
from app.compositor import (
    BIND_SOURCES,
    BLEND_MODES,
    EFFECT_CATALOG,
    MASK_SHAPES,
    NUM_COLUMNS,
    NUM_LAYERS,
    ClipSlot,
    CompositorEngine,
    EffectNode,
    MaskConfig,
)
from visualizers.presets import list_presets


class CompositorPanel(QWidget):
    """4-Layer x 8-Column Deck, A/B Crossfader, Drag-Drop FX Chain, Masks & BPM Sync."""

    def __init__(
        self,
        compositor: CompositorEngine,
        bpm_clock: BpmClock,
        command_bus: CommandBus,
        app_root: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.compositor = compositor
        self.bpm_clock = bpm_clock
        self.command_bus = command_bus
        self.app_root = app_root
        self._slot_buttons: list[list[QPushButton]] = []
        self._layer_opacity_sliders: list[QSlider] = []
        self._layer_mute_btns: list[QPushButton] = []
        self._layer_solo_btns: list[QPushButton] = []
        self._layer_blend_combos: list[QComboBox] = []
        self._layer_bus_combos: list[QComboBox] = []
        self._syncing_fx = False

        self._build_ui()
        self._register_commands()
        self.refresh_all()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(8)

        # --- Top Bar: Compositor Enable & BPM Clock ---
        top_grp = QGroupBox("Compositor & BPM Clock")
        top_l = QHBoxLayout(top_grp)
        top_l.setContentsMargins(10, 8, 10, 8)
        top_l.setSpacing(8)

        self.chk_comp_enabled = QCheckBox("Enable VJ Compositor")
        self.chk_comp_enabled.setToolTip("Composite 4x8 deck layers, blend modes, FX, and masks onto OutputWindow")
        self.chk_comp_enabled.toggled.connect(self._on_comp_enabled_toggled)

        self.spn_bpm = QDoubleSpinBox()
        self.spn_bpm.setRange(20.0, 300.0)
        self.spn_bpm.setDecimals(1)
        self.spn_bpm.setSingleStep(1.0)
        self.spn_bpm.setValue(self.bpm_clock.bpm)
        self.spn_bpm.setSuffix(" BPM")
        self.spn_bpm.valueChanged.connect(lambda v: self.command_bus.dispatch("bpm.set", float(v)))

        self.btn_bpm_tap = QPushButton("Tap")
        self.btn_bpm_tap.setObjectName("compactBtn")
        self.btn_bpm_tap.clicked.connect(lambda: self.command_bus.dispatch("bpm.tap", None))

        self.chk_bpm_auto = QCheckBox("Auto BPM")
        self.chk_bpm_auto.toggled.connect(lambda c: self.command_bus.dispatch("bpm.auto", bool(c)))

        self.btn_bpm_half = QPushButton("÷2")
        self.btn_bpm_half.setObjectName("compactBtn")
        self.btn_bpm_half.clicked.connect(lambda: self.command_bus.dispatch("bpm.half", None))

        self.btn_bpm_double = QPushButton("×2")
        self.btn_bpm_double.setObjectName("compactBtn")
        self.btn_bpm_double.clicked.connect(lambda: self.command_bus.dispatch("bpm.double", None))

        self.btn_bpm_resync = QPushButton("Resync")
        self.btn_bpm_resync.setObjectName("compactBtn")
        self.btn_bpm_resync.clicked.connect(lambda: self.command_bus.dispatch("bpm.resync", None))

        self.lbl_bpm_status = QLabel("Beat 1 · 120.0 BPM")
        self.lbl_bpm_status.setObjectName("valReadout")

        top_l.addWidget(self.chk_comp_enabled)
        top_l.addWidget(self.spn_bpm)
        top_l.addWidget(self.btn_bpm_tap)
        top_l.addWidget(self.chk_bpm_auto)
        top_l.addWidget(self.btn_bpm_half)
        top_l.addWidget(self.btn_bpm_double)
        top_l.addWidget(self.btn_bpm_resync)
        top_l.addStretch(1)
        top_l.addWidget(self.lbl_bpm_status)
        root.addWidget(top_grp)

        # --- SMPTE Timecode & Cue Bar ---
        tc_grp = QGroupBox("SMPTE Timecode & Command Bus Cues")
        tc_l = QHBoxLayout(tc_grp)
        tc_l.setContentsMargins(10, 6, 10, 6)
        tc_l.setSpacing(8)
        self.lbl_smpte_tc = QLabel("00:00:00:00")
        self.lbl_smpte_tc.setObjectName("valReadout")
        self.cmb_smpte_rate = QComboBox()
        self.cmb_smpte_rate.addItems(list(SMPTE_RATES.keys()))
        self.cmb_smpte_rate.setCurrentText("30")
        self.chk_smpte_ltc = QCheckBox("LTC Audio Lock")
        self.chk_smpte_ltc.setToolTip("Lock SMPTE readout & cues to incoming LTC audio (falls back to transport/free-run if lost)")
        self.btn_smpte_add_cue = QPushButton("+ Cue at TC")
        self.btn_smpte_add_cue.setObjectName("compactBtn")
        self.btn_smpte_add_cue.setToolTip("Schedule a Command Bus cue (Column Trigger / Blackout / Flash) at a SMPTE timecode")
        self.btn_smpte_clear_cues = QPushButton("Clear Cues")
        self.btn_smpte_clear_cues.setObjectName("compactBtn")
        self.lbl_smpte_cues = QLabel("0 cues · Internal")
        self.lbl_smpte_cues.setObjectName("sectionSub")
        tc_l.addWidget(QLabel("SMPTE:"))
        tc_l.addWidget(self.lbl_smpte_tc)
        tc_l.addWidget(self.cmb_smpte_rate)
        tc_l.addWidget(self.chk_smpte_ltc)
        tc_l.addWidget(self.btn_smpte_add_cue)
        tc_l.addWidget(self.btn_smpte_clear_cues)
        tc_l.addStretch(1)
        tc_l.addWidget(self.lbl_smpte_cues)
        root.addWidget(tc_grp)

        # --- 4x8 Deck Matrix + Crossfader ---
        deck_grp = QGroupBox("4-Layer × 8-Column Deck (Left-click: Trigger · Right-click: Assign)")
        deck_v = QVBoxLayout(deck_grp)
        deck_v.setContentsMargins(10, 8, 10, 8)
        deck_v.setSpacing(6)

        grid = QGridLayout()
        grid.setSpacing(4)

        grid.addWidget(QLabel("Layer / Mix"), 0, 0, 1, 6)
        self._col_btns: list[QPushButton] = []
        for c in range(NUM_COLUMNS):
            cb = QPushButton(f"Col {c + 1}")
            cb.setObjectName("compactBtn")
            cb.setToolTip(f"Trigger Column {c + 1} across all layers")
            cb.clicked.connect(lambda _chk=False, col=c: self.command_bus.dispatch("column.trigger", col))
            cb.setAccessibleName(f"Trigger Column {c + 1}")
            self._col_btns.append(cb)
            grid.addWidget(cb, 0, 6 + c)

        for r in range(NUM_LAYERS):
            row = r + 1
            lbl = QLabel(f"L{r + 1}")
            lbl.setObjectName("valReadout")
            grid.addWidget(lbl, row, 0)

            op_sld = QSlider(Qt.Orientation.Horizontal)
            op_sld.setRange(0, 100)
            op_sld.setValue(100)
            op_sld.setFixedWidth(72)
            op_sld.setAccessibleName(f"Layer {r + 1} Opacity")
            install_double_click_reset(op_sld, 100)
            op_sld.valueChanged.connect(
                lambda val, lyr=r: self.command_bus.dispatch("layer.opacity", (lyr, val / 100.0))
            )
            self._layer_opacity_sliders.append(op_sld)
            grid.addWidget(op_sld, row, 1)

            btn_m = QPushButton("M")
            btn_m.setObjectName("compactBtn")
            btn_m.setCheckable(True)
            btn_m.setFixedWidth(28)
            btn_m.setAccessibleName(f"Mute Layer {r + 1}")
            btn_m.toggled.connect(lambda chk, lyr=r: self.command_bus.dispatch("layer.mute", (lyr, bool(chk))))
            self._layer_mute_btns.append(btn_m)
            grid.addWidget(btn_m, row, 2)

            btn_s = QPushButton("S")
            btn_s.setObjectName("compactBtn")
            btn_s.setCheckable(True)
            btn_s.setFixedWidth(28)
            btn_s.setAccessibleName(f"Solo Layer {r + 1}")
            btn_s.toggled.connect(lambda chk, lyr=r: self.command_bus.dispatch("layer.solo", (lyr, bool(chk))))
            self._layer_solo_btns.append(btn_s)
            grid.addWidget(btn_s, row, 3)

            cmb_blend = QComboBox()
            cmb_blend.addItems(list(BLEND_MODES))
            cmb_blend.setAccessibleName(f"Layer {r + 1} Blend Mode")
            cmb_blend.currentTextChanged.connect(
                lambda txt, lyr=r: self.command_bus.dispatch("layer.blend", (lyr, txt))
            )
            self._layer_blend_combos.append(cmb_blend)
            grid.addWidget(cmb_blend, row, 4)

            cmb_bus = QComboBox()
            cmb_bus.addItems(["Off", "A", "B"])
            cmb_bus.setAccessibleName(f"Layer {r + 1} Crossfader Bus")
            cmb_bus.currentTextChanged.connect(
                lambda txt, lyr=r: self.command_bus.dispatch("layer.bus", (lyr, txt))
            )
            self._layer_bus_combos.append(cmb_bus)
            grid.addWidget(cmb_bus, row, 5)

            row_slots: list[QPushButton] = []
            for c in range(NUM_COLUMNS):
                sb = QPushButton("—")
                sb.setObjectName("compactBtn")
                sb.setCheckable(True)
                sb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                sb.clicked.connect(
                    lambda _chk=False, lyr=r, col=c: self.command_bus.dispatch("layer.trigger", (lyr, col))
                )
                sb.customContextMenuRequested.connect(
                    lambda pos, lyr=r, col=c, btn=sb: self._on_slot_context_menu(lyr, col, btn.mapToGlobal(pos))
                )
                sb.setAccessibleName(f"Layer {r + 1} Column {c + 1} Slot")
                row_slots.append(sb)
                grid.addWidget(sb, row, 6 + c)
            self._slot_buttons.append(row_slots)

        deck_v.addLayout(grid)

        xf_row = QHBoxLayout()
        xf_row.setSpacing(8)
        xf_row.addWidget(QLabel("A/B Crossfader:  Bus A"))
        self.sld_crossfader = QSlider(Qt.Orientation.Horizontal)
        self.sld_crossfader.setRange(0, 100)
        self.sld_crossfader.setValue(50)
        self.sld_crossfader.setAccessibleName("Master A/B Crossfader")
        self.sld_crossfader.valueChanged.connect(
            lambda v: self.command_bus.dispatch("crossfader.set", v / 100.0)
        )
        xf_row.addWidget(self.sld_crossfader, 1)
        xf_row.addWidget(QLabel("Bus B"))
        self.btn_xf_center = QPushButton("Center")
        self.btn_xf_center.setObjectName("compactBtn")
        self.btn_xf_center.clicked.connect(lambda: self.sld_crossfader.setValue(50))
        xf_row.addWidget(self.btn_xf_center)
        deck_v.addLayout(xf_row)
        root.addWidget(deck_grp)

        # --- Bottom Split: Effects Chain & Feathered Masks ---
        bot_row = QHBoxLayout()
        bot_row.setSpacing(8)

        fx_grp = QGroupBox("Drag-and-Drop Effects Chain")
        fx_v = QVBoxLayout(fx_grp)
        fx_v.setContentsMargins(10, 8, 10, 8)
        fx_v.setSpacing(6)

        fx_top = QHBoxLayout()
        fx_top.addWidget(QLabel("Target:"))
        self.cmb_fx_target = QComboBox()
        self.cmb_fx_target.addItems(["Master"] + [f"Layer {i + 1}" for i in range(NUM_LAYERS)])
        self.cmb_fx_target.currentIndexChanged.connect(self._refresh_fx_and_mask_ui)
        self.cmb_fx_add = QComboBox()
        for eid, title in EFFECT_CATALOG:
            self.cmb_fx_add.addItem(title, eid)
        self.btn_fx_add = QPushButton("+ Add FX")
        self.btn_fx_add.setObjectName("compactBtn")
        self.btn_fx_add.clicked.connect(self._on_add_effect)
        self.btn_fx_remove = QPushButton("Remove")
        self.btn_fx_remove.setObjectName("compactBtn")
        self.btn_fx_remove.clicked.connect(self._on_remove_effect)
        fx_top.addWidget(self.cmb_fx_target)
        fx_top.addWidget(self.cmb_fx_add, 1)
        fx_top.addWidget(self.btn_fx_add)
        fx_top.addWidget(self.btn_fx_remove)
        fx_v.addLayout(fx_top)

        self.lst_fx_chain = QListWidget()
        self.lst_fx_chain.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.lst_fx_chain.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.lst_fx_chain.setMinimumHeight(90)
        self.lst_fx_chain.model().rowsMoved.connect(self._on_fx_rows_moved)
        self.lst_fx_chain.currentRowChanged.connect(self._on_fx_selected)
        fx_v.addWidget(self.lst_fx_chain, 1)

        fx_ctrl = QHBoxLayout()
        self.chk_fx_enabled = QCheckBox("Enabled")
        self.chk_fx_enabled.toggled.connect(self._on_fx_param_changed)
        self.sld_fx_amount = QSlider(Qt.Orientation.Horizontal)
        self.sld_fx_amount.setRange(0, 100)
        self.sld_fx_amount.setValue(50)
        self.sld_fx_amount.valueChanged.connect(self._on_fx_param_changed)
        self.cmb_fx_bind = QComboBox()
        self.cmb_fx_bind.addItems(list(BIND_SOURCES))
        self.cmb_fx_bind.currentTextChanged.connect(self._on_fx_param_changed)
        self.sld_fx_bind_amt = QSlider(Qt.Orientation.Horizontal)
        self.sld_fx_bind_amt.setRange(0, 100)
        self.sld_fx_bind_amt.setValue(50)
        self.sld_fx_bind_amt.valueChanged.connect(self._on_fx_param_changed)
        fx_ctrl.addWidget(self.chk_fx_enabled)
        fx_ctrl.addWidget(QLabel("Amt:"))
        fx_ctrl.addWidget(self.sld_fx_amount, 1)
        fx_ctrl.addWidget(QLabel("Bind:"))
        fx_ctrl.addWidget(self.cmb_fx_bind)
        fx_ctrl.addWidget(self.sld_fx_bind_amt, 1)
        fx_v.addLayout(fx_ctrl)
        bot_row.addWidget(fx_grp, 3)

        mask_grp = QGroupBox("Feathered Mask")
        mk_v = QVBoxLayout(mask_grp)
        mk_v.setContentsMargins(10, 8, 10, 8)
        mk_v.setSpacing(6)

        mk_r1 = QHBoxLayout()
        mk_r1.addWidget(QLabel("Shape:"))
        self.cmb_mask_shape = QComboBox()
        self.cmb_mask_shape.addItems(list(MASK_SHAPES))
        self.cmb_mask_shape.currentTextChanged.connect(self._on_mask_changed)
        self.btn_mask_image = QPushButton("Image...")
        self.btn_mask_image.setObjectName("compactBtn")
        self.btn_mask_image.clicked.connect(self._on_pick_mask_image)
        self.chk_mask_invert = QCheckBox("Invert")
        self.chk_mask_invert.toggled.connect(self._on_mask_changed)
        mk_r1.addWidget(self.cmb_mask_shape, 1)
        mk_r1.addWidget(self.btn_mask_image)
        mk_r1.addWidget(self.chk_mask_invert)
        mk_v.addLayout(mk_r1)

        mk_r2 = QHBoxLayout()
        mk_r2.addWidget(QLabel("Size:"))
        self.sld_mask_size = QSlider(Qt.Orientation.Horizontal)
        self.sld_mask_size.setRange(10, 100)
        self.sld_mask_size.setValue(85)
        self.sld_mask_size.valueChanged.connect(self._on_mask_changed)
        mk_r2.addWidget(self.sld_mask_size, 1)
        mk_v.addLayout(mk_r2)

        mk_r3 = QHBoxLayout()
        mk_r3.addWidget(QLabel("Feather:"))
        self.sld_mask_feather = QSlider(Qt.Orientation.Horizontal)
        self.sld_mask_feather.setRange(0, 100)
        self.sld_mask_feather.setValue(20)
        self.sld_mask_feather.valueChanged.connect(self._on_mask_changed)
        mk_r3.addWidget(self.sld_mask_feather, 1)
        mk_v.addLayout(mk_r3)
        mk_v.addStretch(1)
        bot_row.addWidget(mask_grp, 2)

        root.addLayout(bot_row)

        for w, dflt in (
            (self.sld_crossfader, 50),
            (self.sld_fx_amount, 50),
            (self.sld_fx_bind_amt, 50),
            (self.sld_mask_size, 85),
            (self.sld_mask_feather, 20),
        ):
            install_double_click_reset(w, dflt)
        for w, name in (
            (self.chk_comp_enabled, "Enable VJ Compositor"),
            (self.spn_bpm, "Manual BPM"),
            (self.btn_bpm_tap, "Tap Tempo"),
            (self.chk_bpm_auto, "Auto Detect BPM"),
            (self.btn_bpm_half, "Half BPM"),
            (self.btn_bpm_double, "Double BPM"),
            (self.btn_bpm_resync, "Resync Beat Phase"),
            (self.btn_xf_center, "Center Crossfader"),
            (self.cmb_fx_target, "Effects and Mask Target"),
            (self.cmb_fx_add, "Select Effect to Add"),
            (self.btn_fx_add, "Add Effect"),
            (self.btn_fx_remove, "Remove Selected Effect"),
            (self.lst_fx_chain, "Effects Chain List"),
            (self.chk_fx_enabled, "Enable Selected Effect"),
            (self.sld_fx_amount, "Selected Effect Amount"),
            (self.cmb_fx_bind, "Effect Audio or BPM Binding"),
            (self.sld_fx_bind_amt, "Effect Binding Depth"),
            (self.cmb_mask_shape, "Mask Shape"),
            (self.btn_mask_image, "Choose Mask Image"),
            (self.chk_mask_invert, "Invert Mask"),
            (self.sld_mask_size, "Mask Size"),
            (self.sld_mask_feather, "Mask Feather"),
            (self.cmb_smpte_rate, "SMPTE Frame Rate"),
            (self.chk_smpte_ltc, "External LTC Audio Lock"),
            (self.btn_smpte_add_cue, "Add SMPTE Timecode Cue"),
            (self.btn_smpte_clear_cues, "Clear SMPTE Timecode Cues"),
        ):
            w.setAccessibleName(name)

    def _register_commands(self) -> None:
        self.command_bus.register("column.trigger", self._cmd_column_trigger)
        self.command_bus.register("layer.trigger", self._cmd_layer_trigger)
        self.command_bus.register("layer.opacity", self._cmd_layer_opacity)
        self.command_bus.register("layer.mute", self._cmd_layer_mute)
        self.command_bus.register("layer.solo", self._cmd_layer_solo)
        self.command_bus.register("layer.clear", self._cmd_layer_clear)
        self.command_bus.register("layer.blend", self._cmd_layer_blend)
        self.command_bus.register("layer.bus", self._cmd_layer_bus)
        self.command_bus.register("crossfader.set", self._cmd_crossfader)
        self.command_bus.register("bpm.tap", lambda _v: self._cmd_bpm_tap())
        self.command_bus.register("bpm.set", self._cmd_bpm_set)
        self.command_bus.register("bpm.half", lambda _v: self._cmd_bpm_half())
        self.command_bus.register("bpm.double", lambda _v: self._cmd_bpm_double())
        self.command_bus.register("bpm.resync", lambda _v: self._cmd_bpm_resync())
        self.command_bus.register("bpm.auto", self._cmd_bpm_auto)

    # --- Command handlers ---

    def _cmd_column_trigger(self, col: Any) -> None:
        self.compositor.state.trigger_column(int(col))
        self.refresh_deck()

    def _cmd_layer_trigger(self, val: Any) -> None:
        lyr, col = int(val[0]), int(val[1])
        self.compositor.state.trigger_slot(lyr, col)
        self.refresh_deck()

    def _cmd_layer_opacity(self, val: Any) -> None:
        lyr, op = int(val[0]), float(val[1])
        if 0 <= lyr < NUM_LAYERS:
            self.compositor.state.layers[lyr].opacity = max(0.0, min(1.0, op))

    def _cmd_layer_mute(self, val: Any) -> None:
        lyr, m = int(val[0]), bool(val[1])
        if 0 <= lyr < NUM_LAYERS:
            self.compositor.state.layers[lyr].muted = m

    def _cmd_layer_solo(self, val: Any) -> None:
        lyr, s = int(val[0]), bool(val[1])
        if 0 <= lyr < NUM_LAYERS:
            self.compositor.state.layers[lyr].solo = s

    def _cmd_layer_clear(self, val: Any) -> None:
        self.compositor.state.clear_layer(int(val))
        self.refresh_deck()

    def _cmd_layer_blend(self, val: Any) -> None:
        lyr, mode = int(val[0]), str(val[1])
        if 0 <= lyr < NUM_LAYERS and mode in BLEND_MODES:
            self.compositor.state.layers[lyr].blend_mode = mode

    def _cmd_layer_bus(self, val: Any) -> None:
        lyr, bus = int(val[0]), str(val[1])
        if 0 <= lyr < NUM_LAYERS and bus in ("Off", "A", "B"):
            self.compositor.state.layers[lyr].bus = bus

    def _cmd_crossfader(self, val: Any) -> None:
        self.compositor.state.crossfader = max(0.0, min(1.0, float(val)))

    def _cmd_bpm_tap(self) -> None:
        bpm = self.bpm_clock.tap()
        self.spn_bpm.blockSignals(True)
        self.spn_bpm.setValue(bpm)
        self.spn_bpm.blockSignals(False)
        self.update_bpm_readout()

    def _cmd_bpm_set(self, val: Any) -> None:
        self.bpm_clock.set_bpm(float(val))
        self.update_bpm_readout()

    def _cmd_bpm_half(self) -> None:
        bpm = self.bpm_clock.half_time()
        self.spn_bpm.blockSignals(True)
        self.spn_bpm.setValue(bpm)
        self.spn_bpm.blockSignals(False)
        self.update_bpm_readout()

    def _cmd_bpm_double(self) -> None:
        bpm = self.bpm_clock.double_time()
        self.spn_bpm.blockSignals(True)
        self.spn_bpm.setValue(bpm)
        self.spn_bpm.blockSignals(False)
        self.update_bpm_readout()

    def _cmd_bpm_resync(self) -> None:
        self.bpm_clock.resync()
        self.update_bpm_readout()

    def _cmd_bpm_auto(self, val: Any) -> None:
        self.bpm_clock.set_auto_detect(bool(val))
        self.update_bpm_readout()

    # --- UI callbacks ---

    def _on_comp_enabled_toggled(self, checked: bool) -> None:
        self.compositor.state.enabled = bool(checked)

    def _on_slot_context_menu(self, lyr: int, col: int, global_pos) -> None:
        menu = QMenu(self)
        act_viz = menu.addAction("Assign Visualizer Preset...")
        act_img = menu.addAction("Assign Image File...")
        act_col = menu.addAction("Assign Solid Color...")
        act_clr = menu.addAction("Clear Slot")
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        if chosen == act_viz:
            names = [p.name for p in list_presets()]
            sel, ok = QInputDialog.getItem(self, "Assign Visualizer Preset", "Preset:", names, 0, False)
            if ok and sel:
                self.compositor.state.deck[lyr][col] = ClipSlot(kind="visualizer", label=sel, target=sel)
        elif chosen == act_img:
            start_dir = str(data_root(self.app_root) / "media") if self.app_root else ""
            path_str, _ = QFileDialog.getOpenFileName(
                self, "Choose Image Clip", start_dir, "Images (*.png *.jpg *.jpeg *.webp *.bmp)"
            )
            if path_str:
                p = Path(path_str)
                self.compositor.state.deck[lyr][col] = ClipSlot(kind="image", label=p.stem[:14], target=str(p))
        elif chosen == act_col:
            from app.ui.widgets import pick_hermes_color

            c = pick_hermes_color("#FFAA00", self, "Pick Color Clip")
            if c.isValid():
                self.compositor.state.deck[lyr][col] = ClipSlot(kind="color", label=c.name(), target=c.name())
        elif chosen == act_clr:
            self.compositor.state.deck[lyr][col] = ClipSlot()
            if self.compositor.state.layers[lyr].active_col == col:
                self.compositor.state.clear_layer(lyr)
        self.refresh_deck()

    def _current_fx_and_mask(self) -> tuple[list[EffectNode], MaskConfig]:
        idx = self.cmb_fx_target.currentIndex()
        if idx <= 0:
            return self.compositor.state.master_effects, self.compositor.state.master_mask
        lyr = min(NUM_LAYERS - 1, idx - 1)
        return self.compositor.state.layers[lyr].effects, self.compositor.state.layers[lyr].mask

    def _on_add_effect(self) -> None:
        eid = str(self.cmb_fx_add.currentData() or "brightness_contrast")
        fx_list, _ = self._current_fx_and_mask()
        fx_list.append(EffectNode(effect_id=eid))
        self._refresh_fx_and_mask_ui()
        self.lst_fx_chain.setCurrentRow(len(fx_list) - 1)

    def _on_remove_effect(self) -> None:
        row = self.lst_fx_chain.currentRow()
        fx_list, _ = self._current_fx_and_mask()
        if 0 <= row < len(fx_list):
            fx_list.pop(row)
            self._refresh_fx_and_mask_ui()

    def _on_fx_rows_moved(self, *_args) -> None:
        fx_list, _ = self._current_fx_and_mask()
        reordered: list[EffectNode] = []
        for i in range(self.lst_fx_chain.count()):
            node = self.lst_fx_chain.item(i).data(Qt.ItemDataRole.UserRole)
            if isinstance(node, EffectNode):
                reordered.append(node)
        if len(reordered) == len(fx_list):
            fx_list[:] = reordered

    def _on_fx_selected(self, row: int) -> None:
        fx_list, _ = self._current_fx_and_mask()
        if not (0 <= row < len(fx_list)):
            return
        node = fx_list[row]
        self._syncing_fx = True
        self.chk_fx_enabled.setChecked(node.enabled)
        self.sld_fx_amount.setValue(int(round(node.amount * 100)))
        self.cmb_fx_bind.setCurrentText(node.bind_source if node.bind_source in BIND_SOURCES else "none")
        self.sld_fx_bind_amt.setValue(int(round(node.bind_amount * 100)))
        self._syncing_fx = False

    def _on_fx_param_changed(self, *_args) -> None:
        if self._syncing_fx:
            return
        row = self.lst_fx_chain.currentRow()
        fx_list, _ = self._current_fx_and_mask()
        if not (0 <= row < len(fx_list)):
            return
        node = fx_list[row]
        node.enabled = bool(self.chk_fx_enabled.isChecked())
        node.amount = self.sld_fx_amount.value() / 100.0
        node.bind_source = self.cmb_fx_bind.currentText()
        node.bind_amount = self.sld_fx_bind_amt.value() / 100.0
        item = self.lst_fx_chain.item(row)
        if item is not None:
            state_tag = "ON" if node.enabled else "OFF"
            item.setText(f"[{state_tag}] {node.label()} ({int(node.amount * 100)}%)")

    def _on_mask_changed(self, *_args) -> None:
        if self._syncing_fx:
            return
        _, mask = self._current_fx_and_mask()
        mask.shape = self.cmb_mask_shape.currentText()
        mask.size = self.sld_mask_size.value() / 100.0
        mask.feather = self.sld_mask_feather.value() / 100.0
        mask.invert = bool(self.chk_mask_invert.isChecked())

    def _on_pick_mask_image(self) -> None:
        start_dir = str(self.app_root / "assets") if self.app_root else ""
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Choose Alpha Mask Image", start_dir, "Images (*.png *.jpg *.jpeg *.bmp)"
        )
        if not path_str:
            return
        _, mask = self._current_fx_and_mask()
        mask.image_path = path_str
        mask.shape = "image"
        self._refresh_fx_and_mask_ui()

    def _refresh_fx_and_mask_ui(self) -> None:
        fx_list, mask = self._current_fx_and_mask()
        self._syncing_fx = True
        self.lst_fx_chain.clear()
        for node in fx_list:
            state_tag = "ON" if node.enabled else "OFF"
            item = QListWidgetItem(f"[{state_tag}] {node.label()} ({int(node.amount * 100)}%)")
            item.setData(Qt.ItemDataRole.UserRole, node)
            self.lst_fx_chain.addItem(item)
        self.cmb_mask_shape.setCurrentText(mask.shape if mask.shape in MASK_SHAPES else "none")
        self.sld_mask_size.setValue(int(round(mask.size * 100)))
        self.sld_mask_feather.setValue(int(round(mask.feather * 100)))
        self.chk_mask_invert.setChecked(mask.invert)
        self._syncing_fx = False

    def refresh_deck(self) -> None:
        self.chk_comp_enabled.blockSignals(True)
        self.chk_comp_enabled.setChecked(self.compositor.state.enabled)
        self.chk_comp_enabled.blockSignals(False)

        for r in range(NUM_LAYERS):
            lyr = self.compositor.state.layers[r]
            for c in range(NUM_COLUMNS):
                slot = self.compositor.state.deck[r][c]
                btn = self._slot_buttons[r][c]
                txt = slot.label or "—"
                if len(txt) > 13:
                    txt = txt[:12] + "…"
                btn.setText(txt)
                btn.blockSignals(True)
                btn.setChecked(lyr.active_col == c and not slot.is_empty())
                btn.blockSignals(False)

    def update_bpm_readout(self) -> None:
        snap = self.bpm_clock.snapshot()
        beat_idx = min(4, int(snap.bar_phase * 4.0) + 1)
        self.lbl_bpm_status.setText(f"Beat {beat_idx} · {snap.bpm:.1f} BPM")
        if snap.auto_detect:
            self.spn_bpm.blockSignals(True)
            self.spn_bpm.setValue(snap.bpm)
            self.spn_bpm.blockSignals(False)

    def refresh_all(self) -> None:
        self.refresh_deck()
        self._refresh_fx_and_mask_ui()
        self.update_bpm_readout()
