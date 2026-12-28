"""Offline Studio Mode lyric overlay panel and controller mixin."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.lyrics import (
    LyricDocument,
    LyricLoadWorker,
    LyricSnapshot,
    get_sample_snapshot,
    load_manual_lyric_file,
)
from app.palettes import PALETTE_NAMES
from app.state import (
    LYRIC_ANCHORS,
    LYRIC_BOX_MODES,
    LYRIC_CASES,
    LYRIC_DISPLAY_MODES,
    LYRIC_DISPLAY_MODE_LABELS,
    LYRIC_ROTATIONS,
    LYRIC_REACTIVE_DRIVERS,
    LYRIC_REACTIVE_STYLES,
    LYRIC_TRANSITIONS,
    LYRIC_WEIGHTS,
    VISUAL_MODES,
)
from app.ui.widgets import LedPreviewWidget


class _SampleLyricPreview(QWidget):
    """Compact live sample-lyric preview card for Studio Mode's bottom-left quadrant."""

    def __init__(self, state) -> None:
        super().__init__()
        self._state = state
        self.setMinimumHeight(96)
        self.setMaximumHeight(130)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        painter.fillRect(QRectF(0.0, 0.0, w, h), QColor("#080B12"))
        painter.setPen(QPen(QColor("#253042"), 1.0))
        painter.drawRect(QRectF(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0)))

        ls = self._state.lyrics
        sample = "Harmonia Studio — Sample Lyric Line"
        if ls.text_case == "upper":
            sample = sample.upper()
        elif ls.text_case == "lower":
            sample = sample.lower()
        elif ls.text_case == "title":
            sample = sample.title()

        font = QFont(ls.font_family or "Segoe UI")
        font.setPixelSize(max(13, min(26, int(round(h * 0.22)))))
        weight_map = {"normal": QFont.Weight.Normal, "semibold": QFont.Weight.DemiBold, "bold": QFont.Weight.Bold}
        font.setWeight(weight_map.get(str(ls.font_weight), QFont.Weight.Bold))
        font.setItalic(bool(ls.italic))
        painter.setFont(font)

        fm = painter.fontMetrics()
        tw = float(fm.horizontalAdvance(sample))
        th = float(fm.height())
        tx = max(12.0, (w - tw) * 0.5)
        ty = (h + fm.ascent() - fm.descent()) * 0.5

        if ls.box_mode != "none":
            bx = max(6.0, tx - 12.0)
            by = max(6.0, (h - th) * 0.5 - 6.0)
            bw = min(w - 12.0, tw + 24.0)
            bh = min(h - 12.0, th + 12.0)
            bc = QColor(ls.box_color)
            bc.setAlpha(int(round(255.0 * max(0.0, min(1.0, float(ls.box_opacity))))))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bc)
            painter.drawRoundedRect(QRectF(bx, by, bw, bh), float(ls.box_radius), float(ls.box_radius))

        if ls.shadow_enabled:
            sc = QColor(0, 0, 0, 180)
            painter.setPen(sc)
            painter.drawText(int(round(tx + 2)), int(round(ty + 2)), sample)

        if ls.outline_enabled:
            path = QPainterPath()
            path.addText(tx, ty, font, sample)
            op = QPen(QColor(ls.outline_color), max(1.0, min(6.0, float(ls.outline_px))))
            op.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(op)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

        painter.setPen(QColor(ls.active_color))
        painter.drawText(int(round(tx)), int(round(ty)), sample)
        painter.end()


class StudioPanelMixin:
    """Mixin supplying Harmonia's Studio Mode lyric overlay UI and event handlers."""

    def _build_studio_page(self) -> QWidget:
        """Offline Studio Mode: live Optikon drag preview + full lyric styling & positioning."""
        page = QWidget()
        outer = QHBoxLayout(page)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(12)

        # --- Left Column (~38%): Quick EQ + Safety Notices (Live Preview & Blackout live in shared top strip) ---
        left = QVBoxLayout()
        left.setSpacing(8)

        eq_grp = QGroupBox("Quick EQ && Lyrics Preview")
        eq_v = QVBoxLayout(eq_grp)
        eq_v.setSpacing(6)
        eq_r1 = QHBoxLayout()
        eq_r1.setSpacing(6)
        eq_r1.addWidget(QLabel("Style:"))
        self.st_cmb_mode = QComboBox()
        self.st_cmb_mode.addItems(VISUAL_MODES)
        self.st_cmb_mode.currentTextChanged.connect(self._on_mode_clicked)
        eq_r1.addWidget(self.st_cmb_mode, 1)
        eq_r1.addWidget(QLabel("Colors:"))
        self.st_cmb_palette = QComboBox()
        for pal_key in PALETTE_NAMES:
            self.st_cmb_palette.addItem(pal_key, pal_key)
        self.st_cmb_palette.currentIndexChanged.connect(self._on_studio_palette_combo_changed)
        eq_r1.addWidget(self.st_cmb_palette, 1)
        eq_v.addLayout(eq_r1)

        eq_r2 = QHBoxLayout()
        eq_r2.setSpacing(6)
        eq_r2.addWidget(QLabel("Dimmer:"))
        self.st_sld_dimmer = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_dimmer.setRange(5, 100)
        self.st_sld_dimmer.valueChanged.connect(self._on_dimmer_changed)
        self.st_lbl_dimmer = QLabel("100%")
        self.st_lbl_dimmer.setObjectName("valReadout")
        eq_r2.addWidget(self.st_sld_dimmer, 1)
        eq_r2.addWidget(self.st_lbl_dimmer)
        eq_v.addLayout(eq_r2)

        drag_hint = QLabel("Tip: Drag inside the Live Preview above to move Lyric Offset X / Y %.")
        drag_hint.setObjectName("sectionSub")
        drag_hint.setWordWrap(True)
        eq_v.addWidget(drag_hint)
        left.addWidget(eq_grp)

        self.st_lbl_live_notice = QLabel(
            "Lyrics require Built-In Library playback (no track metadata in live audio)."
        )
        self.st_lbl_live_notice.setWordWrap(True)
        self.st_lbl_live_notice.setStyleSheet(
            "color: #93c5fd; background: #0E1522; border: 1px solid #253042; border-radius: 6px; padding: 6px 10px;"
        )
        left.addWidget(self.st_lbl_live_notice)

        self.st_low_res_box = QFrame()
        self.st_low_res_box.setStyleSheet(
            "background: #261E0E; border: 1px solid #F2B94B; border-radius: 6px; padding: 4px;"
        )
        lr_v = QVBoxLayout(self.st_low_res_box)
        lr_v.setContentsMargins(8, 6, 8, 6)
        lr_v.setSpacing(4)
        self.st_lbl_low_res = QLabel("Output is under 180 px tall — lyrics may be hard to read.")
        self.st_lbl_low_res.setWordWrap(True)
        self.st_lbl_low_res.setStyleSheet("color: #F2B94B; border: none; background: transparent;")
        self.st_chk_override_lr = QCheckBox("Override low-res guard (experimental)")
        self.st_chk_override_lr.setStyleSheet("border: none; background: transparent;")
        self.st_chk_override_lr.toggled.connect(self._on_lyric_override_lr_toggled)
        lr_v.addWidget(self.st_lbl_low_res)
        lr_v.addWidget(self.st_chk_override_lr)
        left.addWidget(self.st_low_res_box)

        sample_grp = QGroupBox("Sample Lyric Preview")
        sp_v = QVBoxLayout(sample_grp)
        sp_v.setContentsMargins(8, 6, 8, 6)
        self.st_sample_preview = _SampleLyricPreview(self.state)
        sp_v.addWidget(self.st_sample_preview)
        left.addWidget(sample_grp)
        left.addStretch(1)

        # --- Right Column (~56%): Lyric Master Bar + Format/Position Tabs ---
        right = QVBoxLayout()
        right.setSpacing(8)

        self.st_lyric_grp = QGroupBox("Lyrics Overlay")
        lg_v = QVBoxLayout(self.st_lyric_grp)
        lg_v.setSpacing(6)
        self.lbl_sub_lyrics = QLabel("")
        self.lbl_sub_lyrics.setObjectName("sectionSub")
        self.lbl_sub_lyrics.setVisible(False)
        lg_v.addWidget(self.lbl_sub_lyrics)

        mr1 = QHBoxLayout()
        mr1.setSpacing(8)
        self.st_chk_enabled = QCheckBox("Enable Lyrics")
        self.st_chk_enabled.setToolTip("OFF by default so unexpected text never appears on venue displays")
        self.st_chk_enabled.toggled.connect(self._on_lyric_enabled_toggled)
        self.st_chk_only = QCheckBox("Lyrics Only (Hide EQ)")
        self.st_chk_only.toggled.connect(self._on_lyric_only_toggled)
        self.st_chk_auto_show = QCheckBox("Auto-Show When Present")
        self.st_chk_auto_show.setToolTip("In Built-In Library mode, show lyrics automatically only when a timed lyric document exists")
        self.st_chk_auto_show.toggled.connect(self._on_lyric_auto_show_toggled)
        mr1.addWidget(self.st_chk_enabled)
        mr1.addWidget(self.st_chk_auto_show)
        mr1.addWidget(self.st_chk_only)
        mr1.addStretch(1)
        mr1.addWidget(QLabel("Layer:"))
        self.st_cmb_layer = QComboBox()
        self.st_cmb_layer.addItem("Above EQ", "above")
        self.st_cmb_layer.addItem("Behind EQ", "behind")
        self.st_cmb_layer.currentIndexChanged.connect(self._on_lyric_layer_changed)
        mr1.addWidget(self.st_cmb_layer)
        lg_v.addLayout(mr1)

        mr2 = QHBoxLayout()
        mr2.setSpacing(6)
        self.st_btn_sample = QPushButton("Sample Preview")
        self.st_btn_sample.setObjectName("compactBtn")
        self.st_btn_sample.setCheckable(True)
        self.st_btn_sample.setToolTip("Show 3 generic test lines even with no audio playing")
        self.st_btn_sample.toggled.connect(self._on_toggle_sample_lyrics)
        self.st_btn_load_lrc = QPushButton("Load .lrc...")
        self.st_btn_load_lrc.setObjectName("compactBtn")
        self.st_btn_load_lrc.clicked.connect(self._on_load_manual_lrc)
        self.st_btn_clear_lrc = QPushButton("Clear")
        self.st_btn_clear_lrc.setObjectName("compactBtn")
        self.st_btn_clear_lrc.clicked.connect(self._on_clear_lyrics)
        mr2.addWidget(self.st_btn_sample)
        mr2.addWidget(self.st_btn_load_lrc)
        mr2.addWidget(self.st_btn_clear_lrc)
        mr2.addStretch(1)
        self.st_lbl_source = QLabel("No lyrics loaded")
        self.st_lbl_source.setObjectName("valReadout")
        mr2.addWidget(self.st_lbl_source)
        lg_v.addLayout(mr2)
        right.addWidget(self.st_lyric_grp)

        self.st_tabs = QTabWidget()

        # Tab A: Format & Style
        fmt_tab = QWidget()
        fmt_v = QVBoxLayout(fmt_tab)
        fmt_v.setContentsMargins(8, 6, 8, 6)
        fmt_v.setSpacing(6)

        f_g = QGridLayout()
        f_g.setHorizontalSpacing(6)
        f_g.setVerticalSpacing(5)
        f_g.setColumnStretch(1, 1)
        f_g.setColumnStretch(3, 1)

        f_g.addWidget(QLabel("Display:"), 0, 0)
        self.st_cmb_disp_mode = QComboBox()
        self.st_cmb_disp_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.st_cmb_disp_mode.setMinimumContentsLength(10)
        for dk in LYRIC_DISPLAY_MODES:
            self.st_cmb_disp_mode.addItem(LYRIC_DISPLAY_MODE_LABELS[dk], dk)
        self.st_cmb_disp_mode.currentIndexChanged.connect(self._on_lyric_disp_mode_changed)
        f_g.addWidget(self.st_cmb_disp_mode, 0, 1)

        f_g.addWidget(QLabel("Font:"), 0, 2)
        self.st_cmb_font = QComboBox()
        self.st_cmb_font.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.st_cmb_font.setMinimumContentsLength(10)
        self.st_cmb_font.addItems(sorted(QFontDatabase.families()))
        self.st_cmb_font.currentTextChanged.connect(self._on_lyric_font_changed)
        f_g.addWidget(self.st_cmb_font, 0, 3)

        f_g.addWidget(QLabel("Weight:"), 1, 0)
        self.st_cmb_weight = QComboBox()
        self.st_cmb_weight.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.st_cmb_weight.setMinimumContentsLength(8)
        for wk in LYRIC_WEIGHTS:
            self.st_cmb_weight.addItem(wk.capitalize(), wk)
        self.st_cmb_weight.currentIndexChanged.connect(self._on_lyric_weight_changed)
        f_g.addWidget(self.st_cmb_weight, 1, 1)

        f_g.addWidget(QLabel("Case:"), 1, 2)
        self.st_cmb_case = QComboBox()
        self.st_cmb_case.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.st_cmb_case.setMinimumContentsLength(8)
        for ck, cl in (("original", "Original"), ("upper", "UPPERCASE"), ("lower", "lowercase"), ("title", "Title Case")):
            self.st_cmb_case.addItem(cl, ck)
        self.st_cmb_case.currentIndexChanged.connect(self._on_lyric_case_changed)
        f_g.addWidget(self.st_cmb_case, 1, 3)
        fmt_v.addLayout(f_g)

        sz_row = QHBoxLayout()
        sz_row.setSpacing(6)
        self.st_cmb_size_mode = QComboBox()
        self.st_cmb_size_mode.addItem("Size (% H)", "percent")
        self.st_cmb_size_mode.addItem("Size (px)", "px")
        self.st_cmb_size_mode.currentIndexChanged.connect(self._on_lyric_size_mode_changed)
        self.st_sld_size = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_size.setRange(15, 240)
        self.st_sld_size.valueChanged.connect(self._on_lyric_size_slider)
        self.st_lbl_size = QLabel("5.5%")
        self.st_lbl_size.setObjectName("valReadout")
        sz_row.addWidget(self.st_cmb_size_mode)
        sz_row.addWidget(self.st_sld_size, 1)
        sz_row.addWidget(self.st_lbl_size)
        fmt_v.addLayout(sz_row)

        chk_row = QHBoxLayout()
        chk_row.setSpacing(12)
        self.st_chk_autofit = QCheckBox("Auto-Fit Long Lines")
        self.st_chk_autofit.toggled.connect(self._on_lyric_autofit_toggled)
        self.st_chk_italic = QCheckBox("Italic")
        self.st_chk_italic.toggled.connect(self._on_lyric_italic_toggled)
        self.st_chk_wrap = QCheckBox("Word Wrap")
        self.st_chk_wrap.toggled.connect(self._on_lyric_wrap_toggled)
        chk_row.addWidget(self.st_chk_autofit)
        chk_row.addWidget(self.st_chk_italic)
        chk_row.addWidget(self.st_chk_wrap)
        chk_row.addStretch(1)
        fmt_v.addLayout(chk_row)

        sp_g = QGridLayout()
        sp_g.setHorizontalSpacing(8)
        sp_g.setVerticalSpacing(4)
        sp_g.setColumnStretch(1, 1)
        sp_g.setColumnStretch(4, 1)
        sp_g.addWidget(QLabel("Letter:"), 0, 0)
        self.st_sld_letter_sp = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_letter_sp.setRange(-40, 200)
        self.st_sld_letter_sp.valueChanged.connect(self._on_lyric_letter_sp_changed)
        self.st_lbl_letter_sp = QLabel("0.0")
        self.st_lbl_letter_sp.setObjectName("valReadout")
        sp_g.addWidget(self.st_sld_letter_sp, 0, 1)
        sp_g.addWidget(self.st_lbl_letter_sp, 0, 2)

        sp_g.addWidget(QLabel("Line:"), 0, 3)
        self.st_sld_line_sp = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_line_sp.setRange(90, 220)
        self.st_sld_line_sp.valueChanged.connect(self._on_lyric_line_sp_changed)
        self.st_lbl_line_sp = QLabel("1.25x")
        self.st_lbl_line_sp.setObjectName("valReadout")
        sp_g.addWidget(self.st_sld_line_sp, 0, 4)
        sp_g.addWidget(self.st_lbl_line_sp, 0, 5)

        sp_g.addWidget(QLabel("Opacity:"), 1, 0)
        self.st_sld_text_op = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_text_op.setRange(10, 100)
        self.st_sld_text_op.valueChanged.connect(self._on_lyric_text_op_changed)
        self.st_lbl_text_op = QLabel("100%")
        self.st_lbl_text_op.setObjectName("valReadout")
        sp_g.addWidget(self.st_sld_text_op, 1, 1)
        sp_g.addWidget(self.st_lbl_text_op, 1, 2)

        sp_g.addWidget(QLabel("Sec Op:"), 1, 3)
        self.st_sld_sec_op = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_sec_op.setRange(10, 100)
        self.st_sld_sec_op.valueChanged.connect(self._on_lyric_sec_op_changed)
        self.st_lbl_sec_op = QLabel("55%")
        self.st_lbl_sec_op.setObjectName("valReadout")
        sp_g.addWidget(self.st_sld_sec_op, 1, 4)
        sp_g.addWidget(self.st_lbl_sec_op, 1, 5)

        sp_g.addWidget(QLabel("Sec Size:"), 2, 0)
        self.st_sld_sec_sc = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_sec_sc.setRange(45, 100)
        self.st_sld_sec_sc.valueChanged.connect(self._on_lyric_sec_sc_changed)
        self.st_lbl_sec_sc = QLabel("75%")
        self.st_lbl_sec_sc.setObjectName("valReadout")
        sp_g.addWidget(self.st_sld_sec_sc, 2, 1)
        sp_g.addWidget(self.st_lbl_sec_sc, 2, 2)

        self.st_chk_vocal_glow = QCheckBox("Vocal Glow:")
        self.st_chk_vocal_glow.setToolTip("Soft mid-band audio-reactive halo around the active lyric line")
        self.st_chk_vocal_glow.toggled.connect(self._on_lyric_vocal_glow_toggled)
        self.st_sld_glow = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_glow.setRange(10, 100)
        self.st_sld_glow.valueChanged.connect(self._on_lyric_glow_strength_changed)
        self.st_lbl_glow = QLabel("60%")
        self.st_lbl_glow.setObjectName("valReadout")
        sp_g.addWidget(self.st_chk_vocal_glow, 2, 3)
        sp_g.addWidget(self.st_sld_glow, 2, 4)
        sp_g.addWidget(self.st_lbl_glow, 2, 5)
        fmt_v.addLayout(sp_g)

        kar_row = QHBoxLayout()
        self.st_chk_karaoke = QCheckBox("Karaoke Word Highlight (Enhanced-LRC <mm:ss.xx>)")
        self.st_chk_karaoke.setToolTip("Highlights each word in Karaoke color when inline timestamps exist")
        self.st_chk_karaoke.toggled.connect(self._on_lyric_karaoke_toggled)
        kar_row.addWidget(self.st_chk_karaoke)
        kar_row.addStretch(1)
        fmt_v.addLayout(kar_row)

        col_row = QHBoxLayout()
        col_row.setSpacing(6)
        for role, cap in (
            ("active", "Active"),
            ("secondary", "Sec"),
            ("karaoke", "Karaoke"),
            ("outline", "Outline"),
            ("box", "Box"),
        ):
            cb = QPushButton(cap)
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.clicked.connect(lambda _c=False, r=role: self._on_studio_color_pick(r))
            self._st_color_btns[role] = cb
            col_row.addWidget(cb, 1)
        fmt_v.addLayout(col_row)

        fx_g = QGridLayout()
        fx_g.setHorizontalSpacing(8)
        fx_g.setVerticalSpacing(4)
        fx_g.setColumnStretch(1, 1)
        fx_g.setColumnStretch(4, 1)

        self.st_chk_outline = QCheckBox("Outline:")
        self.st_chk_outline.toggled.connect(self._on_lyric_outline_toggled)
        self.st_sld_outline = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_outline.setRange(5, 120)
        self.st_sld_outline.valueChanged.connect(self._on_lyric_outline_px_changed)
        self.st_lbl_outline = QLabel("3.0")
        self.st_lbl_outline.setObjectName("valReadout")
        fx_g.addWidget(self.st_chk_outline, 0, 0)
        fx_g.addWidget(self.st_sld_outline, 0, 1)
        fx_g.addWidget(self.st_lbl_outline, 0, 2)

        self.st_chk_shadow = QCheckBox("Shadow:")
        self.st_chk_shadow.toggled.connect(self._on_lyric_shadow_toggled)
        self.st_sld_shadow_op = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_shadow_op.setRange(0, 100)
        self.st_sld_shadow_op.valueChanged.connect(self._on_lyric_shadow_op_changed)
        self.st_lbl_shadow_op = QLabel("65%")
        self.st_lbl_shadow_op.setObjectName("valReadout")
        fx_g.addWidget(self.st_chk_shadow, 0, 3)
        fx_g.addWidget(self.st_sld_shadow_op, 0, 4)
        fx_g.addWidget(self.st_lbl_shadow_op, 0, 5)

        fx_g.addWidget(QLabel("Box:"), 1, 0)
        self.st_cmb_box = QComboBox()
        self.st_cmb_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.st_cmb_box.setMinimumContentsLength(6)
        for bk, bl in (("off", "Off"), ("pill", "Pill"), ("block", "Block")):
            self.st_cmb_box.addItem(bl, bk)
        self.st_cmb_box.currentIndexChanged.connect(self._on_lyric_box_mode_changed)
        fx_g.addWidget(self.st_cmb_box, 1, 1, 1, 2)

        fx_g.addWidget(QLabel("Box Op:"), 1, 3)
        self.st_sld_box_op = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_box_op.setRange(0, 100)
        self.st_sld_box_op.valueChanged.connect(self._on_lyric_box_op_changed)
        self.st_lbl_box_op = QLabel("58%")
        self.st_lbl_box_op.setObjectName("valReadout")
        fx_g.addWidget(self.st_sld_box_op, 1, 4)
        fx_g.addWidget(self.st_lbl_box_op, 1, 5)

        fx_g.addWidget(QLabel("Pad X/Y:"), 2, 0)
        pad_r = QHBoxLayout()
        self.st_spn_pad_x = QSpinBox()
        self.st_spn_pad_x.setRange(0, 80)
        self.st_spn_pad_x.valueChanged.connect(self._on_lyric_box_pad_changed)
        self.st_spn_pad_y = QSpinBox()
        self.st_spn_pad_y.setRange(0, 60)
        self.st_spn_pad_y.valueChanged.connect(self._on_lyric_box_pad_changed)
        pad_r.addWidget(self.st_spn_pad_x)
        pad_r.addWidget(self.st_spn_pad_y)
        fx_g.addLayout(pad_r, 2, 1, 1, 2)

        fx_g.addWidget(QLabel("Radius:"), 2, 3)
        self.st_spn_radius = QSpinBox()
        self.st_spn_radius.setRange(0, 64)
        self.st_spn_radius.valueChanged.connect(self._on_lyric_box_radius_changed)
        fx_g.addWidget(self.st_spn_radius, 2, 4, 1, 2)
        fmt_v.addLayout(fx_g)
        fmt_v.addStretch(1)

        # Tab B: Position & Timing
        pos_tab = QWidget()
        pos_v = QVBoxLayout(pos_tab)
        pos_v.setContentsMargins(8, 6, 8, 6)
        pos_v.setSpacing(8)

        anc_row = QHBoxLayout()
        anc_row.setSpacing(12)
        anc_box = QGroupBox("9-Point Anchor")
        anc_grid = QGridLayout(anc_box)
        anc_grid.setSpacing(4)
        anc_grp = QButtonGroup(self)
        anc_grp.setExclusive(True)
        anc_labels = (
            ("top_left", "TL"), ("top_center", "TC"), ("top_right", "TR"),
            ("middle_left", "ML"), ("middle_center", "MC"), ("middle_right", "MR"),
            ("bottom_left", "BL"), ("bottom_center", "BC"), ("bottom_right", "BR"),
        )
        for idx, (ak, al) in enumerate(anc_labels):
            ab = QPushButton(al)
            ab.setObjectName("compactBtn")
            ab.setCheckable(True)
            ab.setFixedWidth(44)
            ab.clicked.connect(lambda _c=False, a=ak: self._on_studio_anchor_clicked(a))
            anc_grp.addButton(ab)
            self._st_anchor_btns[ak] = ab
            anc_grid.addWidget(ab, idx // 3, idx % 3)
        anc_row.addWidget(anc_box)

        align_col = QVBoxLayout()
        align_col.setSpacing(6)
        ar = QHBoxLayout()
        ar.addWidget(QLabel("Text Align:"))
        self.st_cmb_align = QComboBox()
        for ak, al in (("left", "Left"), ("center", "Center"), ("right", "Right")):
            self.st_cmb_align.addItem(al, ak)
        self.st_cmb_align.currentIndexChanged.connect(self._on_lyric_align_changed)
        ar.addWidget(self.st_cmb_align, 1)
        align_col.addLayout(ar)

        rr = QHBoxLayout()
        rr.addWidget(QLabel("Rotation:"))
        rot_grp = QButtonGroup(self)
        rot_grp.setExclusive(True)
        for rv in LYRIC_ROTATIONS:
            rb = QPushButton(f"{rv}°")
            rb.setObjectName("compactBtn")
            rb.setCheckable(True)
            rb.clicked.connect(lambda _c=False, deg=rv: self._on_lyric_rotation_clicked(deg))
            rot_grp.addButton(rb)
            self._st_rot_btns[rv] = rb
            rr.addWidget(rb, 1)
        align_col.addLayout(rr)

        tr_r = QHBoxLayout()
        tr_r.addWidget(QLabel("Transition:"))
        self.st_cmb_trans = QComboBox()
        for tk, tl in (("cut", "Instant Cut"), ("fade", "Smooth Fade"), ("slide", "Gentle Slide")):
            self.st_cmb_trans.addItem(tl, tk)
        self.st_cmb_trans.currentIndexChanged.connect(self._on_lyric_trans_changed)
        tr_r.addWidget(self.st_cmb_trans, 1)
        self.st_spn_trans_ms = QSpinBox()
        self.st_spn_trans_ms.setRange(100, 600)
        self.st_spn_trans_ms.setSingleStep(20)
        self.st_spn_trans_ms.setSuffix(" ms")
        self.st_spn_trans_ms.valueChanged.connect(self._on_lyric_trans_ms_changed)
        tr_r.addWidget(self.st_spn_trans_ms)
        align_col.addLayout(tr_r)
        anc_row.addLayout(align_col, 1)
        pos_v.addLayout(anc_row)

        pg = QGridLayout()
        pg.setHorizontalSpacing(8)
        pg.setVerticalSpacing(5)
        pg.setColumnStretch(1, 1)

        pg.addWidget(QLabel("Offset X %:"), 0, 0)
        self.st_sld_off_x = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_off_x.setRange(-450, 450)
        self.st_sld_off_x.valueChanged.connect(self._on_lyric_offset_sliders)
        self.st_lbl_off_x = QLabel("+0.0% (0 px)")
        self.st_lbl_off_x.setObjectName("valReadout")
        pg.addWidget(self.st_sld_off_x, 0, 1)
        pg.addWidget(self.st_lbl_off_x, 0, 2)

        pg.addWidget(QLabel("Offset Y %:"), 1, 0)
        self.st_sld_off_y = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_off_y.setRange(-450, 450)
        self.st_sld_off_y.valueChanged.connect(self._on_lyric_offset_sliders)
        self.st_lbl_off_y = QLabel("+0.0% (0 px)")
        self.st_lbl_off_y.setObjectName("valReadout")
        pg.addWidget(self.st_sld_off_y, 1, 1)
        pg.addWidget(self.st_lbl_off_y, 1, 2)

        pg.addWidget(QLabel("Max Width %:"), 2, 0)
        self.st_sld_max_w = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_max_w.setRange(20, 100)
        self.st_sld_max_w.valueChanged.connect(self._on_lyric_margins_changed)
        self.st_lbl_max_w = QLabel("88%")
        self.st_lbl_max_w.setObjectName("valReadout")
        pg.addWidget(self.st_sld_max_w, 2, 1)
        pg.addWidget(self.st_lbl_max_w, 2, 2)

        pg.addWidget(QLabel("Margin X / Y %:"), 3, 0)
        m_row = QHBoxLayout()
        self.st_spn_mx = QSpinBox()
        self.st_spn_mx.setRange(0, 25)
        self.st_spn_mx.setSuffix("%")
        self.st_spn_mx.valueChanged.connect(self._on_lyric_margins_changed)
        self.st_spn_my = QSpinBox()
        self.st_spn_my.setRange(0, 25)
        self.st_spn_my.setSuffix("%")
        self.st_spn_my.valueChanged.connect(self._on_lyric_margins_changed)
        m_row.addWidget(self.st_spn_mx, 1)
        m_row.addWidget(self.st_spn_my, 1)
        pg.addLayout(m_row, 3, 1, 1, 2)
        pos_v.addLayout(pg)

        sync_grp = QGroupBox("Sync Timing")
        sy_v = QVBoxLayout(sync_grp)
        sy_v.setSpacing(6)
        sr1 = QHBoxLayout()
        self.st_sld_sync = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_sync.setRange(-5000, 5000)
        self.st_sld_sync.valueChanged.connect(self._on_lyric_sync_changed)
        self.st_lbl_sync = QLabel("0 ms")
        self.st_lbl_sync.setObjectName("valReadout")
        sr1.addWidget(self.st_sld_sync, 1)
        sr1.addWidget(self.st_lbl_sync)
        sy_v.addLayout(sr1)

        sr2 = QHBoxLayout()
        sr2.setSpacing(6)
        for delta, lbl_d in ((-100, "-100 ms"), (-50, "-50 ms"), (0, "Reset 0 ms"), (50, "+50 ms"), (100, "+100 ms")):
            nb = QPushButton(lbl_d)
            nb.setObjectName("compactBtn")
            if delta == 0:
                nb.clicked.connect(lambda: self.st_sld_sync.setValue(0))
            else:
                nb.clicked.connect(lambda _c=False, d=delta: self.st_sld_sync.setValue(max(-5000, min(5000, self.state.lyrics.sync_offset_ms + d))))
            sr2.addWidget(nb, 1)
        sy_v.addLayout(sr2)
        pos_v.addWidget(sync_grp)

        opt_r = QHBoxLayout()
        self.st_chk_plain_txt = QCheckBox("Allow untimed .txt fallback")
        self.st_chk_plain_txt.toggled.connect(self._on_lyric_plain_txt_toggled)
        opt_r.addWidget(self.st_chk_plain_txt)
        opt_r.addStretch(1)
        opt_r.addWidget(QLabel("Auto-hide below:"))
        self.st_spn_min_h = QSpinBox()
        self.st_spn_min_h.setRange(16, 1080)
        self.st_spn_min_h.setSuffix(" px")
        self.st_spn_min_h.valueChanged.connect(self._on_lyric_min_h_changed)
        opt_r.addWidget(self.st_spn_min_h)
        pos_v.addLayout(opt_r)
        pos_v.addStretch(1)

        reactive_tab = QWidget()
        reactive_v = QVBoxLayout(reactive_tab)
        reactive_v.setContentsMargins(8, 6, 8, 6)
        reactive_v.setSpacing(8)
        reactive_grp = QGroupBox("Audio-Reactive Lyrics")
        reactive_g = QGridLayout(reactive_grp)
        reactive_g.setHorizontalSpacing(8)
        reactive_g.setVerticalSpacing(6)
        reactive_g.setColumnStretch(1, 1)
        reactive_g.setColumnStretch(3, 1)

        style_labels = (
            ("off", "Off"),
            ("bass_breath", "Bass Breath"),
            ("vocal_halo", "Vocal Halo"),
            ("spectrum_fill", "EQ Inside Text"),
            ("pill_eq", "Backing Pill EQ"),
            ("karaoke_sweep", "Karaoke Sweep"),
            ("tracking_breathe", "Tracking Breathe"),
            ("transient_split", "Transient Split"),
        )
        reactive_g.addWidget(QLabel("Style:"), 0, 0)
        self.st_cmb_lyric_reactive_style = QComboBox()
        for key, label in style_labels:
            if key in LYRIC_REACTIVE_STYLES:
                self.st_cmb_lyric_reactive_style.addItem(label, key)
        self.st_cmb_lyric_reactive_style.currentIndexChanged.connect(
            self._on_lyric_reactive_style_changed
        )
        reactive_g.addWidget(self.st_cmb_lyric_reactive_style, 0, 1, 1, 3)

        reactive_g.addWidget(QLabel("Driver:"), 1, 0)
        self.st_cmb_lyric_reactive_driver = QComboBox()
        for key, label in (
            ("auto", "Auto"),
            ("bass", "Bass"),
            ("mid", "Vocal (Mid)"),
            ("treble", "Treble"),
            ("beat", "Beat"),
        ):
            if key in LYRIC_REACTIVE_DRIVERS:
                self.st_cmb_lyric_reactive_driver.addItem(label, key)
        self.st_cmb_lyric_reactive_driver.currentIndexChanged.connect(
            self._on_lyric_reactive_driver_changed
        )
        reactive_g.addWidget(self.st_cmb_lyric_reactive_driver, 1, 1, 1, 3)

        reactive_g.addWidget(QLabel("Intensity:"), 2, 0)
        self.st_sld_lyric_reactive_intensity = QSlider(Qt.Orientation.Horizontal)
        self.st_sld_lyric_reactive_intensity.setRange(0, 100)
        self.st_sld_lyric_reactive_intensity.setValue(65)
        self.st_sld_lyric_reactive_intensity.valueChanged.connect(
            self._on_lyric_reactive_intensity_changed
        )
        self.st_lbl_lyric_reactive_intensity = QLabel("65%")
        self.st_lbl_lyric_reactive_intensity.setObjectName("valReadout")
        reactive_g.addWidget(self.st_sld_lyric_reactive_intensity, 2, 1, 1, 2)
        reactive_g.addWidget(self.st_lbl_lyric_reactive_intensity, 2, 3)

        reactive_g.addWidget(QLabel("Max scale:"), 3, 0)
        self.st_spn_lyric_reactive_max_scale = QDoubleSpinBox()
        self.st_spn_lyric_reactive_max_scale.setRange(1.0, 2.0)
        self.st_spn_lyric_reactive_max_scale.setDecimals(2)
        self.st_spn_lyric_reactive_max_scale.setSingleStep(0.05)
        self.st_spn_lyric_reactive_max_scale.setValue(1.10)
        self.st_spn_lyric_reactive_max_scale.valueChanged.connect(
            self._on_lyric_reactive_max_scale_changed
        )
        reactive_g.addWidget(self.st_spn_lyric_reactive_max_scale, 3, 1)

        reactive_g.addWidget(QLabel("Max shift:"), 3, 2)
        self.st_spn_lyric_reactive_max_shift = QSpinBox()
        self.st_spn_lyric_reactive_max_shift.setRange(0, 100)
        self.st_spn_lyric_reactive_max_shift.setSuffix(" px")
        self.st_spn_lyric_reactive_max_shift.setValue(6)
        self.st_spn_lyric_reactive_max_shift.valueChanged.connect(
            self._on_lyric_reactive_max_shift_changed
        )
        reactive_g.addWidget(self.st_spn_lyric_reactive_max_shift, 3, 3)

        reactive_g.addWidget(QLabel("Decay:"), 4, 0)
        self.st_spn_lyric_reactive_decay = QDoubleSpinBox()
        self.st_spn_lyric_reactive_decay.setRange(0.0, 1.0)
        self.st_spn_lyric_reactive_decay.setDecimals(2)
        self.st_spn_lyric_reactive_decay.setSingleStep(0.01)
        self.st_spn_lyric_reactive_decay.setValue(0.18)
        self.st_spn_lyric_reactive_decay.setSuffix(" s")
        self.st_spn_lyric_reactive_decay.valueChanged.connect(
            self._on_lyric_reactive_decay_changed
        )
        reactive_g.addWidget(self.st_spn_lyric_reactive_decay, 4, 1)

        reactive_g.addWidget(QLabel("Deadzone:"), 4, 2)
        self.st_spn_lyric_reactive_deadzone = QDoubleSpinBox()
        self.st_spn_lyric_reactive_deadzone.setRange(0.0, 1.0)
        self.st_spn_lyric_reactive_deadzone.setDecimals(2)
        self.st_spn_lyric_reactive_deadzone.setSingleStep(0.01)
        self.st_spn_lyric_reactive_deadzone.setValue(0.03)
        self.st_spn_lyric_reactive_deadzone.valueChanged.connect(
            self._on_lyric_reactive_deadzone_changed
        )
        reactive_g.addWidget(self.st_spn_lyric_reactive_deadzone, 4, 3)

        self.st_chk_lyric_reactive_hit_flash = QCheckBox("Karaoke hit flash")
        self.st_chk_lyric_reactive_hit_flash.toggled.connect(
            self._on_lyric_reactive_hit_flash_toggled
        )
        self.st_chk_lyric_reactive_low_res = QCheckBox("Auto-downgrade effects on low-resolution outputs")
        self.st_chk_lyric_reactive_low_res.setChecked(True)
        self.st_chk_lyric_reactive_low_res.toggled.connect(
            self._on_lyric_reactive_low_res_toggled
        )
        reactive_g.addWidget(self.st_chk_lyric_reactive_hit_flash, 5, 0, 1, 2)
        reactive_g.addWidget(self.st_chk_lyric_reactive_low_res, 5, 2, 1, 2)
        reactive_v.addWidget(reactive_grp)
        reactive_v.addStretch(1)

        fmt_scroll = self._wrap_scroll(fmt_tab)
        fmt_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.st_tabs.addTab(fmt_scroll, "Format && Style")
        self.st_tabs.addTab(self._wrap_scroll(pos_tab), "Position && Timing")
        self.st_tabs.addTab(self._wrap_scroll(reactive_tab), "Audio-Reactive")
        for _w_s in (
            self.st_sld_letter_sp,
            self.st_sld_line_sp,
            self.st_sld_text_op,
            self.st_sld_sec_op,
            self.st_sld_sec_sc,
            self.st_sld_glow,
            self.st_sld_outline,
            self.st_sld_shadow_op,
            self.st_sld_box_op,
            self.st_sld_size,
        ):
            _w_s.setMinimumWidth(48)
        for _sp_s in (self.st_spn_pad_x, self.st_spn_pad_y, self.st_spn_radius):
            _sp_s.setMinimumWidth(52)
        right.addWidget(self.st_tabs, 1)

        outer.addLayout(left, 38)
        outer.addLayout(right, 62)
        return page

    def _sync_studio_lyric_reactive(self) -> None:
        reactive = self.state.lyrics.reactive
        style_idx = self.st_cmb_lyric_reactive_style.findData(reactive.style)
        if style_idx >= 0:
            self.st_cmb_lyric_reactive_style.setCurrentIndex(style_idx)
        driver_idx = self.st_cmb_lyric_reactive_driver.findData(reactive.driver)
        if driver_idx >= 0:
            self.st_cmb_lyric_reactive_driver.setCurrentIndex(driver_idx)
        self.st_sld_lyric_reactive_intensity.setValue(reactive.intensity_pct)
        self.st_lbl_lyric_reactive_intensity.setText(f"{reactive.intensity_pct}%")
        self.st_spn_lyric_reactive_max_scale.setValue(reactive.max_scale)
        self.st_spn_lyric_reactive_max_shift.setValue(reactive.max_shift_px)
        self.st_spn_lyric_reactive_decay.setValue(reactive.decay)
        self.st_spn_lyric_reactive_deadzone.setValue(reactive.deadzone)
        self.st_chk_lyric_reactive_hit_flash.setChecked(reactive.hit_flash_enabled)
        self.st_chk_lyric_reactive_low_res.setChecked(reactive.auto_downgrade_low_res)

    def _on_lyric_reactive_style_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        value = self.st_cmb_lyric_reactive_style.itemData(idx)
        if value in LYRIC_REACTIVE_STYLES:
            self.state.lyrics.reactive.style = str(value)
            self.output_window.update()

    def _on_lyric_reactive_driver_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        value = self.st_cmb_lyric_reactive_driver.itemData(idx)
        if value in LYRIC_REACTIVE_DRIVERS:
            self.state.lyrics.reactive.driver = str(value)
            self.output_window.update()

    def _on_lyric_reactive_intensity_changed(self, value: int) -> None:
        self.st_lbl_lyric_reactive_intensity.setText(f"{value}%")
        if not self._updating_ui:
            self.state.lyrics.reactive.intensity_pct = int(value)
            self.output_window.update()

    def _on_lyric_reactive_max_scale_changed(self, value: float) -> None:
        if not self._updating_ui:
            self.state.lyrics.reactive.max_scale = float(value)
            self.output_window.update()

    def _on_lyric_reactive_max_shift_changed(self, value: int) -> None:
        if not self._updating_ui:
            self.state.lyrics.reactive.max_shift_px = int(value)
            self.output_window.update()

    def _on_lyric_reactive_decay_changed(self, value: float) -> None:
        if not self._updating_ui:
            self.state.lyrics.reactive.decay = float(value)
            self.output_window.update()

    def _on_lyric_reactive_deadzone_changed(self, value: float) -> None:
        if not self._updating_ui:
            self.state.lyrics.reactive.deadzone = float(value)
            self.output_window.update()

    def _on_lyric_reactive_hit_flash_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.reactive.hit_flash_enabled = bool(checked)
            self.output_window.update()

    def _on_lyric_reactive_low_res_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.reactive.auto_downgrade_low_res = bool(checked)
            self.output_window.update()

    def _on_studio_palette_combo_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        pal_key = self.st_cmb_palette.itemData(idx)
        if isinstance(pal_key, str) and pal_key in PALETTE_NAMES:
            self.state.palette = pal_key
            self._updating_ui = True
            try:
                p_idx = self.cmb_palette.findData(pal_key)
                if p_idx >= 0:
                    self.cmb_palette.setCurrentIndex(p_idx)
                ep_idx = self.easy_cmb_palette.findData(pal_key)
                if ep_idx >= 0:
                    self.easy_cmb_palette.setCurrentIndex(ep_idx)
            finally:
                self._updating_ui = False
            self._refresh_color_swatches()
            self.output_window.update()

    def _refresh_studio_color_swatches(self) -> None:
        if not self._st_color_btns:
            return
        ls = self.state.lyrics
        hex_map = {
            "active": ls.active_color,
            "secondary": ls.secondary_color,
            "karaoke": ls.karaoke_color,
            "outline": ls.outline_color,
            "box": ls.box_color,
        }
        labels = {"active": "Active", "secondary": "Sec", "karaoke": "Karaoke", "outline": "Outline", "box": "Box"}
        m = self._metrics
        for role, btn in self._st_color_btns.items():
            hx = hex_map[role]
            qc = QColor(hx)
            lum = 0.299 * qc.red() + 0.587 * qc.green() + 0.114 * qc.blue()
            fg = "#0B0F17" if lum > 140 else "#E8EEF5"
            btn.setText(labels[role])
            btn.setToolTip(f"{labels[role]} Color: {hx} (click to pick)")
            btn.setStyleSheet(
                f"background-color: {hx}; color: {fg}; border: 2px solid #4B5E7A; "
                f"border-radius: 5px; font-weight: 700; font-size: {m['font_sub']}px; "
                f"min-height: {m['compact_h']}px; padding: 2px 6px;"
            )
        if hasattr(self, "st_sample_preview"):
            self.st_sample_preview.update()

    def _on_studio_color_pick(self, role: str) -> None:
        ls = self.state.lyrics
        cur_hex = {
            "active": ls.active_color,
            "secondary": ls.secondary_color,
            "karaoke": ls.karaoke_color,
            "outline": ls.outline_color,
            "box": ls.box_color,
        }.get(role, "#FFFFFF")
        from app.ui.widgets import pick_hermes_color

        chosen = pick_hermes_color(cur_hex, self, f"Pick Lyric {role.capitalize()} Color")
        if not chosen.isValid():
            return
        hx = f"#{chosen.red():02X}{chosen.green():02X}{chosen.blue():02X}"
        if role == "active":
            ls.active_color = hx
        elif role == "secondary":
            ls.secondary_color = hx
        elif role == "karaoke":
            ls.karaoke_color = hx
        elif role == "outline":
            ls.outline_color = hx
        elif role == "box":
            ls.box_color = hx
        self._refresh_studio_color_swatches()
        self.output_window.update()

    def _update_lyric_offset_labels(self) -> None:
        ls = self.state.lyrics
        ox_px = int(round(self.state.output_w * (ls.offset_x_pct / 100.0)))
        oy_px = int(round(self.state.output_h * (ls.offset_y_pct / 100.0)))
        self.st_lbl_off_x.setText(f"{ls.offset_x_pct:+.1f}% ({ox_px:+d} px)")
        self.st_lbl_off_y.setText(f"{ls.offset_y_pct:+.1f}% ({oy_px:+d} px)")

    def _refresh_lyric_status_ui(self) -> None:
        if not hasattr(self, "st_lbl_source"):
            return
        ls = self.state.lyrics
        is_local = self.state.input_mode == "local_player"
        self.st_lbl_live_notice.setVisible((not is_local) and (not self._preview_sample_lyrics))
        low_res = self.state.output_h < ls.auto_hide_below_px
        self.st_low_res_box.setVisible(low_res)
        self.st_lbl_low_res.setText(
            f"Output is under {ls.auto_hide_below_px} px tall ({self.state.output_h} px) — lyrics may be hard to read."
        )
        has_track_doc = self._lyric_doc is not None and not self._lyric_doc.is_empty
        self.easy_chk_show_lyrics.setVisible(is_local and has_track_doc)
        if self._preview_sample_lyrics:
            self.st_lbl_source.setText("Sample Preview (3 lines)")
        elif not is_local:
            self.st_lbl_source.setText("Live Audio (no lyrics)")
        elif has_track_doc and self._lyric_doc is not None:
            badge = "Untimed" if not self._lyric_doc.timed else f"{len(self._lyric_doc.lines)} lines"
            self.st_lbl_source.setText(f"{self._lyric_doc.source_label} ({badge})")
        else:
            self.st_lbl_source.setText("No lyrics loaded")

    def get_lyric_frame(self, now: float) -> tuple[LyricSnapshot | None, bool]:
        """Return (snapshot, should_show) for OutputWindow on each 60 fps tick."""
        if self._preview_sample_lyrics:
            return get_sample_snapshot(now), True
        if self.state.input_mode != "local_player":
            return None, False
        effective_enabled = self.state.lyrics.enabled or (
            self.state.lyrics.auto_show_when_present
            and self._lyric_doc is not None
            and not self._lyric_doc.is_empty
        )
        if not effective_enabled:
            return None, False
        if self._lyric_doc is None or self._lyric_doc.is_empty:
            return None, False
        snap = self._lyric_doc.lookup(self.player.get_position_sec(), self.state.lyrics.sync_offset_ms)
        return snap, True

    def _start_lyric_load(self, full_path: str) -> None:
        self._lyric_load_gen += 1
        gen = self._lyric_load_gen
        self._lyric_manual_override = False
        self._lyric_doc = None
        self._refresh_lyric_status_ui()
        self._lyric_worker = LyricLoadWorker(
            gen,
            full_path,
            timeout=self.state.nas_probe_timeout_sec,
            allow_plain_txt=self.state.lyrics.allow_plain_txt,
        )
        self._lyric_worker.loaded.connect(self._on_lyric_loaded)
        self._lyric_worker.start()

    def _on_lyric_loaded(self, gen: int, _audio_path: str, doc_obj: object) -> None:
        if gen != self._lyric_load_gen or self._lyric_manual_override:
            return
        self._lyric_doc = doc_obj if isinstance(doc_obj, LyricDocument) else None
        self._refresh_lyric_status_ui()

    def _on_load_manual_lrc(self) -> None:
        start_dir = str(self.media_dir) if self.media_dir.exists() else str(self.app_root)
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Load Local Lyric File",
            start_dir,
            "Lyric Files (*.lrc *.txt);;All Files (*.*)",
        )
        if not path_str:
            return
        self.load_manual_lyric_path(Path(path_str))

    def load_manual_lyric_path(self, path: Path) -> bool:
        doc = load_manual_lyric_file(str(path))
        if doc is None:
            self.st_lbl_source.setText(f"Empty/unreadable: {path.name}")
            return False
        self._lyric_doc = doc
        self._lyric_manual_override = True
        self._preview_sample_lyrics = False
        self.st_btn_sample.setChecked(False)
        self._refresh_lyric_status_ui()
        self.output_window.update()
        return True

    def _on_clear_lyrics(self) -> None:
        self._lyric_doc = None
        self._lyric_manual_override = False
        self._preview_sample_lyrics = False
        self.st_btn_sample.setChecked(False)
        self._refresh_lyric_status_ui()
        self.output_window.update()

    def _on_toggle_sample_lyrics(self, checked: bool) -> None:
        self._preview_sample_lyrics = bool(checked)
        self._refresh_lyric_status_ui()
        self.output_window.update()

    def _on_lyric_auto_show_toggled(self, checked: bool) -> None:
        if self._updating_ui:
            return
        self.state.lyrics.auto_show_when_present = isinstance(checked, bool) and checked
        self._refresh_lyric_status_ui()
        self.output_window.update()

    def _on_lyric_enabled_toggled(self, checked: bool) -> None:
        if self._updating_ui:
            return
        self.state.lyrics.enabled = bool(checked)
        self._updating_ui = True
        try:
            self.st_chk_enabled.setChecked(bool(checked))
            self.easy_chk_show_lyrics.setChecked(bool(checked))
        finally:
            self._updating_ui = False
        self._refresh_lyric_status_ui()
        self.output_window.update()

    def _on_lyric_only_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.lyrics_only = bool(checked)
            self.output_window.update()

    def _on_lyric_override_lr_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.override_low_res = bool(checked)
            self.output_window.update()

    def _on_lyric_layer_changed(self, idx: int) -> None:
        if not self._updating_ui and idx >= 0:
            val = self.st_cmb_layer.itemData(idx)
            if val in ("above", "behind"):
                self.state.lyrics.layer_order = str(val)
                self.output_window.update()

    def _on_lyric_disp_mode_changed(self, idx: int) -> None:
        if not self._updating_ui and idx >= 0:
            val = self.st_cmb_disp_mode.itemData(idx)
            if val in LYRIC_DISPLAY_MODES:
                self.state.lyrics.display_mode = str(val)
                self.output_window.update()

    def _on_lyric_font_changed(self, family: str) -> None:
        if not self._updating_ui and family:
            self.state.lyrics.font_family = family
            self.output_window.update()

    def _on_lyric_weight_changed(self, idx: int) -> None:
        if not self._updating_ui and idx >= 0:
            val = self.st_cmb_weight.itemData(idx)
            if val in LYRIC_WEIGHTS:
                self.state.lyrics.font_weight = str(val)
                self.output_window.update()

    def _on_lyric_case_changed(self, idx: int) -> None:
        if not self._updating_ui and idx >= 0:
            val = self.st_cmb_case.itemData(idx)
            if val in LYRIC_CASES:
                self.state.lyrics.text_case = str(val)
                self.output_window.update()

    def _on_lyric_size_mode_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        mode = str(self.st_cmb_size_mode.itemData(idx))
        self.state.lyrics.font_size_mode = "px" if mode == "px" else "percent"
        self._updating_ui = True
        try:
            if self.state.lyrics.font_size_mode == "px":
                self.st_sld_size.setRange(8, 280)
                self.st_sld_size.setValue(self.state.lyrics.font_size_px)
                self.st_lbl_size.setText(f"{self.state.lyrics.font_size_px} px")
            else:
                self.st_sld_size.setRange(15, 240)
                self.st_sld_size.setValue(int(round(self.state.lyrics.font_size_pct * 10.0)))
                self.st_lbl_size.setText(f"{self.state.lyrics.font_size_pct:.1f}%")
        finally:
            self._updating_ui = False
        self.output_window.update()

    def _on_lyric_size_slider(self, val: int) -> None:
        if self.state.lyrics.font_size_mode == "px":
            self.st_lbl_size.setText(f"{val} px")
            if not self._updating_ui:
                self.state.lyrics.font_size_px = int(val)
        else:
            pct = val / 10.0
            self.st_lbl_size.setText(f"{pct:.1f}%")
            if not self._updating_ui:
                self.state.lyrics.font_size_pct = pct
        if not self._updating_ui:
            self.output_window.update()

    def _on_lyric_autofit_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.auto_fit = bool(checked)
            self.output_window.update()

    def _on_lyric_italic_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.italic = bool(checked)
            self.output_window.update()

    def _on_lyric_wrap_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.word_wrap = bool(checked)
            self.output_window.update()

    def _on_lyric_letter_sp_changed(self, val: int) -> None:
        sp = val / 10.0
        self.st_lbl_letter_sp.setText(f"{sp:.1f}")
        if not self._updating_ui:
            self.state.lyrics.letter_spacing = sp
            self.output_window.update()

    def _on_lyric_line_sp_changed(self, val: int) -> None:
        sp = val / 100.0
        self.st_lbl_line_sp.setText(f"{sp:.2f}x")
        if not self._updating_ui:
            self.state.lyrics.line_spacing = sp
            self.output_window.update()

    def _on_lyric_text_op_changed(self, val: int) -> None:
        self.st_lbl_text_op.setText(f"{val}%")
        if not self._updating_ui:
            self.state.lyrics.text_opacity = val / 100.0
            self.output_window.update()

    def _on_lyric_sec_op_changed(self, val: int) -> None:
        self.st_lbl_sec_op.setText(f"{val}%")
        if not self._updating_ui:
            self.state.lyrics.secondary_opacity = val / 100.0
            self.output_window.update()

    def _on_lyric_sec_sc_changed(self, val: int) -> None:
        self.st_lbl_sec_sc.setText(f"{val}%")
        if not self._updating_ui:
            self.state.lyrics.secondary_scale = val / 100.0
            self.output_window.update()

    def _on_lyric_karaoke_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.karaoke_highlight = bool(checked)
            self.output_window.update()

    def _on_lyric_vocal_glow_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.vocal_glow = bool(checked)
            self.output_window.update()

    def _on_lyric_glow_strength_changed(self, val: int) -> None:
        self.st_lbl_glow.setText(f"{val}%")
        if not self._updating_ui:
            self.state.lyrics.vocal_glow_strength = val / 100.0
            self.output_window.update()

    def _sync_studio_karaoke_glow(self) -> None:
        ls = self.state.lyrics
        self.st_chk_karaoke.setChecked(ls.karaoke_highlight)
        self.st_chk_vocal_glow.setChecked(ls.vocal_glow)
        gp = int(round(ls.vocal_glow_strength * 100.0))
        self.st_sld_glow.setValue(gp)
        self.st_lbl_glow.setText(f"{gp}%")

    def _on_lyric_outline_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.outline_enabled = bool(checked)
            self.output_window.update()

    def _on_lyric_outline_px_changed(self, val: int) -> None:
        px = val / 10.0
        self.st_lbl_outline.setText(f"{px:.1f}")
        if not self._updating_ui:
            self.state.lyrics.outline_px = px
            self.output_window.update()

    def _on_lyric_shadow_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.shadow_enabled = bool(checked)
            self.output_window.update()

    def _on_lyric_shadow_op_changed(self, val: int) -> None:
        self.st_lbl_shadow_op.setText(f"{val}%")
        if not self._updating_ui:
            self.state.lyrics.shadow_opacity = val / 100.0
            self.output_window.update()

    def _on_lyric_box_mode_changed(self, idx: int) -> None:
        if not self._updating_ui and idx >= 0:
            val = self.st_cmb_box.itemData(idx)
            if val in LYRIC_BOX_MODES:
                self.state.lyrics.box_mode = str(val)
                self.output_window.update()

    def _on_lyric_box_op_changed(self, val: int) -> None:
        self.st_lbl_box_op.setText(f"{val}%")
        if not self._updating_ui:
            self.state.lyrics.box_opacity = val / 100.0
            self.output_window.update()

    def _on_lyric_box_pad_changed(self) -> None:
        if not self._updating_ui:
            self.state.lyrics.box_pad_x = self.st_spn_pad_x.value()
            self.state.lyrics.box_pad_y = self.st_spn_pad_y.value()
            self.output_window.update()

    def _on_lyric_box_radius_changed(self, val: int) -> None:
        if not self._updating_ui:
            self.state.lyrics.box_radius = int(val)
            self.output_window.update()

    def _on_studio_anchor_clicked(self, anchor: str) -> None:
        if not self._updating_ui and anchor in LYRIC_ANCHORS:
            self.state.lyrics.anchor = anchor
            self.output_window.update()

    def _on_lyric_align_changed(self, idx: int) -> None:
        if not self._updating_ui and idx >= 0:
            val = self.st_cmb_align.itemData(idx)
            if val in ("left", "center", "right"):
                self.state.lyrics.text_align = str(val)
                self.output_window.update()

    def _on_lyric_rotation_clicked(self, deg: int) -> None:
        if not self._updating_ui and deg in LYRIC_ROTATIONS:
            self.state.lyrics.rotation = int(deg)
            self.output_window.update()

    def _on_lyric_trans_changed(self, idx: int) -> None:
        if not self._updating_ui and idx >= 0:
            val = self.st_cmb_trans.itemData(idx)
            if val in LYRIC_TRANSITIONS:
                self.state.lyrics.transition = str(val)

    def _on_lyric_trans_ms_changed(self, val: int) -> None:
        if not self._updating_ui:
            self.state.lyrics.transition_ms = int(val)

    def _on_lyric_offset_sliders(self) -> None:
        if not self._updating_ui:
            self.state.lyrics.offset_x_pct = self.st_sld_off_x.value() / 10.0
            self.state.lyrics.offset_y_pct = self.st_sld_off_y.value() / 10.0
        self._update_lyric_offset_labels()
        if not self._updating_ui:
            self.output_window.update()

    def _on_studio_drag_offset(self, dx_pct: float, dy_pct: float) -> None:
        ls = self.state.lyrics
        ls.offset_x_pct = max(-45.0, min(45.0, ls.offset_x_pct + dx_pct))
        ls.offset_y_pct = max(-45.0, min(45.0, ls.offset_y_pct + dy_pct))
        self._updating_ui = True
        try:
            self.st_sld_off_x.setValue(int(round(ls.offset_x_pct * 10.0)))
            self.st_sld_off_y.setValue(int(round(ls.offset_y_pct * 10.0)))
        finally:
            self._updating_ui = False
        self._update_lyric_offset_labels()
        self.output_window.update()

    def _on_lyric_margins_changed(self) -> None:
        mw = self.st_sld_max_w.value()
        self.st_lbl_max_w.setText(f"{mw}%")
        if not self._updating_ui:
            self.state.lyrics.max_width_pct = float(mw)
            self.state.lyrics.margin_x_pct = float(self.st_spn_mx.value())
            self.state.lyrics.margin_y_pct = float(self.st_spn_my.value())
            self.output_window.update()

    def _on_lyric_sync_changed(self, val: int) -> None:
        self.st_lbl_sync.setText(f"{val:+d} ms" if val != 0 else "0 ms")
        if not self._updating_ui:
            self.state.lyrics.sync_offset_ms = int(val)

    def _on_lyric_plain_txt_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.allow_plain_txt = bool(checked)
            if self._current_track is not None and not self._lyric_manual_override:
                self._start_lyric_load(self._current_track.full_path(self.media_dir))

    def _on_lyric_min_h_changed(self, val: int) -> None:
        if not self._updating_ui:
            self.state.lyrics.auto_hide_below_px = int(val)
            self._refresh_lyric_status_ui()
            self.output_window.update()

    def _on_apply_lyric_preset_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.lyrics.apply_on_preset = bool(checked)
