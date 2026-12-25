"""Modal dialog for optional offline FFmpeg MP4 video export."""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.platform_paths import data_root, executable_name, helper_folder_label
from app.state import AppState
from backends.ffmpeg_export import VideoExportWorker, discover_ffmpeg
from visualizers.presets import list_presets


class ExportVideoDialog(QDialog):
    """Offline deterministic MP4 exporter using optional ffmpeg.exe."""

    def __init__(
        self,
        state: AppState,
        app_root: Path | None = None,
        initial_audio_path: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Harmonia — Export Video (.mp4)")
        self.setMinimumWidth(520)
        self.state = state
        self.app_root = app_root
        self.ffmpeg_path = discover_ffmpeg(app_root)
        self._worker: VideoExportWorker | None = None

        root = QVBoxLayout(self)
        root.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        aud_row = QHBoxLayout()
        self.txt_audio = QLineEdit(initial_audio_path)
        self.txt_audio.setPlaceholderText("Select local audio file (.mp3, .flac, .wav, .ogg, .m4a)...")
        btn_aud = QPushButton("Browse...")
        btn_aud.clicked.connect(self._browse_audio)
        aud_row.addWidget(self.txt_audio, 1)
        aud_row.addWidget(btn_aud)
        form.addRow("Audio Source:", aud_row)

        out_row = QHBoxLayout()
        self.txt_output = QLineEdit()
        self.txt_output.setPlaceholderText("Output .mp4 path...")
        btn_out = QPushButton("Save As...")
        btn_out.clicked.connect(self._browse_output)
        out_row.addWidget(self.txt_output, 1)
        out_row.addWidget(btn_out)
        form.addRow("Output MP4:", out_row)

        res_row = QHBoxLayout()
        self.cmb_res = QComboBox()
        self.cmb_res.addItem("1080p (1920 × 1080)", (1920, 1080))
        self.cmb_res.addItem("1440p (2560 × 1440)", (2560, 1440))
        self.cmb_res.addItem("4K (3840 × 2160)", (3840, 2160))
        self.cmb_res.addItem("Custom", None)
        self.spn_w = QSpinBox()
        self.spn_w.setRange(64, 7680)
        self.spn_w.setValue(1920)
        self.spn_h = QSpinBox()
        self.spn_h.setRange(64, 4320)
        self.spn_h.setValue(1080)
        self.cmb_res.currentIndexChanged.connect(self._on_res_preset_changed)
        res_row.addWidget(self.cmb_res, 1)
        res_row.addWidget(self.spn_w)
        res_row.addWidget(QLabel("×"))
        res_row.addWidget(self.spn_h)
        form.addRow("Resolution:", res_row)

        self.cmb_fps = QComboBox()
        self.cmb_fps.addItem("30 fps", 30)
        self.cmb_fps.addItem("60 fps", 60)
        form.addRow("Frame Rate:", self.cmb_fps)

        self.cmb_preset = QComboBox()
        for p in list_presets():
            self.cmb_preset.addItem(p.name)
        idx = self.cmb_preset.findText(state.mode)
        if idx >= 0:
            self.cmb_preset.setCurrentIndex(idx)
        form.addRow("Visualizer:", self.cmb_preset)

        self.chk_lyrics = QCheckBox("Include synced sidecar .lrc lyrics (if present)")
        self.chk_lyrics.setChecked(True)
        form.addRow("Lyrics:", self.chk_lyrics)
        root.addLayout(form)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        root.addWidget(self.progress_bar)

        self.lbl_status = QLabel(
            f"Ready (ffmpeg: {self.ffmpeg_path.name})"
            if self.ffmpeg_path
            else f"Offline MP4 export requires {executable_name('ffmpeg')} in {helper_folder_label()} or PATH."
        )
        root.addWidget(self.lbl_status)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_export = QPushButton("Export MP4")
        self.btn_export.setEnabled(self.ffmpeg_path is not None)
        self.btn_export.clicked.connect(self._start_export)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self._on_cancel)
        btns.addWidget(self.btn_export)
        btns.addWidget(self.btn_cancel)
        root.addLayout(btns)

    def _on_res_preset_changed(self) -> None:
        data = self.cmb_res.currentData()
        if isinstance(data, tuple):
            self.spn_w.setValue(data[0])
            self.spn_h.setValue(data[1])

    def _browse_audio(self) -> None:
        start = str(data_root(self.app_root) / "media") if self.app_root else ""
        p, _ = QFileDialog.getOpenFileName(
            self, "Select Audio File", start, "Audio Files (*.mp3 *.flac *.wav *.ogg *.m4a *.aac *.wma)"
        )
        if p:
            self.txt_audio.setText(p)
            if not self.txt_output.text().strip():
                self.txt_output.setText(str(Path(p).with_suffix(".mp4")))

    def _browse_output(self) -> None:
        start = self.txt_output.text().strip() or (str(data_root(self.app_root) / "media" / "export.mp4") if self.app_root else "export.mp4")
        p, _ = QFileDialog.getSaveFileName(self, "Save Exported MP4", start, "MP4 Video (*.mp4)")
        if p:
            self.txt_output.setText(p)

    def _start_export(self) -> None:
        if self.ffmpeg_path is None:
            return
        aud = Path(self.txt_audio.text().strip())
        out = Path(self.txt_output.text().strip() or str(aud.with_suffix(".mp4")))
        if not aud.is_file():
            self.lbl_status.setText("Please select a valid local audio file.")
            return
        self.btn_export.setEnabled(False)
        self.progress_bar.setValue(0)
        self.lbl_status.setText("Rendering frames...")
        snap = copy.copy(self.state)
        self._worker = VideoExportWorker(
            ffmpeg_path=self.ffmpeg_path,
            audio_path=aud,
            output_path=out,
            width=self.spn_w.value(),
            height=self.spn_h.value(),
            fps=int(self.cmb_fps.currentData() or 30),
            preset_name=self.cmb_preset.currentText(),
            palette_name=self.state.palette,
            include_lyrics=self.chk_lyrics.isChecked(),
            state_snapshot=snap,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_finished)
        self._worker.start()

    def _on_progress(self, cur: int, total: int, eta: float) -> None:
        pct = int(round(100.0 * cur / max(1, total)))
        self.progress_bar.setValue(pct)
        self.lbl_status.setText(f"Frame {cur} / {total} ({pct}%) · ETA {eta:.1f}s")

    def _on_finished(self, ok: bool, msg: str) -> None:
        self.btn_export.setEnabled(self.ffmpeg_path is not None)
        if ok:
            self.progress_bar.setValue(100)
        self.lbl_status.setText(msg)

    def _on_cancel(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(2000)
        self.reject()
