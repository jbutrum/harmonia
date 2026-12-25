"""Portable SQLite Music Library tab, scanner, playlist I/O, and playback mixin."""

from __future__ import annotations

import os
from pathlib import Path
import random
import sqlite3

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.audio_player import LocalAudioPlayer, TrackPreloadWorker, has_pyav_support, is_extension_playable
from app.library import (
    LibraryScanWorker,
    LyricsSyncWorker,
    NasProbeWorker,
    TrackRecord,
    extract_cover_art_bytes,
    extract_unc_host,
)
from app.state import (
    LIBRARY_AUDIO_EXTS,
    is_unc_path,
    load_playlist,
    normalize_track_path,
    save_playlist,
)
from app.ui.library_browser import LibraryBrowser
from app.ui.theme import _format_time
from app.ui.widgets import LibraryFoldersDialog, LibraryTable


class _CoverArtWorker(QThread):
    """Loads cover art bytes off the GUI thread so Library scrolling never freezes."""

    art_ready = Signal(str, QImage)

    def __init__(self, jobs: list[tuple[str, TrackRecord, Path]], parent=None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._cancel = False

    def request_cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        for key, track, media_dir in self._jobs:
            if self._cancel:
                return
            raw = extract_cover_art_bytes(track, media_dir)
            img = QImage()
            if raw and img.loadFromData(raw):
                img = img.scaled(
                    64,
                    64,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            self.art_ready.emit(key, img)


class LibraryPanelMixin:
    """Mixin supplying Harmonia's Music Library tab, NAS probe, queue, and playback transport."""

    def _build_library_tab(self) -> QWidget:
        m = self._metrics
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        self.player_group = tab

        # Row 1: NAS status pill, Rescan, Folders, Playback Device, M3U8 I/O
        tb1 = QHBoxLayout()
        tb1.setSpacing(8)
        self.lbl_nas_pill = QLabel("NAS: Checking...")
        self.btn_rescan = QPushButton("Rescan")
        self.btn_rescan.clicked.connect(self._on_rescan_clicked)
        self.btn_folders = QPushButton("Folders...")
        self.btn_folders.clicked.connect(self._on_edit_library_folders)
        self.btn_classic_browser = QPushButton("Classic Browser")
        self.btn_classic_browser.setToolTip("Open the multi-pane Classic Library Browser (Genre / Artist / Album / Cover Art)")
        self.btn_classic_browser.clicked.connect(self.toggle_classic_browser)

        self.cmb_playback_dev = QComboBox()
        self.cmb_playback_dev.setMinimumWidth(160)
        self.cmb_playback_dev.setToolTip("Playback audio output device for Built-In Library")
        self.cmb_playback_dev.currentIndexChanged.connect(self._on_playback_device_changed)

        self.btn_import_m3u = QPushButton("Import .m3u8")
        self.btn_import_m3u.clicked.connect(self._on_load_playlist)
        self.btn_export_m3u = QPushButton("Export .m3u8")
        self.btn_export_m3u.clicked.connect(self._on_save_playlist)

        for b in (self.btn_rescan, self.btn_folders, self.btn_classic_browser, self.btn_import_m3u, self.btn_export_m3u):
            b.setObjectName("compactBtn")

        tb1.addWidget(self.lbl_nas_pill)
        tb1.addWidget(self.btn_rescan)
        tb1.addWidget(self.btn_folders)
        tb1.addWidget(self.btn_classic_browser)
        tb1.addWidget(self.cmb_playback_dev, 1)
        tb1.addWidget(self.btn_import_m3u)
        tb1.addWidget(self.btn_export_m3u)
        layout.addLayout(tb1)

        # Row 2: Search, Filter mode + value, Sort, Stats
        tb2 = QHBoxLayout()
        tb2.setSpacing(8)
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Search title, artist, album, path...")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.textChanged.connect(self.refresh_library_view)

        self.cmb_filter_mode = QComboBox()
        self.cmb_filter_mode.addItem("All", "all")
        self.cmb_filter_mode.addItem("Artist", "artist")
        self.cmb_filter_mode.addItem("Album", "album")
        self.cmb_filter_mode.addItem("Folder", "folder")
        self.cmb_filter_mode.currentIndexChanged.connect(self._on_filter_mode_changed)

        self.cmb_filter_val = QComboBox()
        self.cmb_filter_val.setMinimumWidth(120)
        self.cmb_filter_val.setEnabled(False)
        self.cmb_filter_val.currentTextChanged.connect(self.refresh_library_view)

        self.cmb_sort = QComboBox()
        self.cmb_sort.addItem("Artist/Album", "artist_album")
        self.cmb_sort.addItem("Title", "title")
        self.cmb_sort.addItem("Duration", "duration")
        self.cmb_sort.currentIndexChanged.connect(self.refresh_library_view)

        self.lbl_lib_stats = QLabel("0 tracks")
        self.lbl_lib_stats.setObjectName("valReadout")

        tb2.addWidget(self.txt_search, 1)
        tb2.addWidget(self.cmb_filter_mode)
        tb2.addWidget(self.cmb_filter_val)
        tb2.addWidget(self.cmb_sort)
        tb2.addWidget(self.lbl_lib_stats)
        layout.addLayout(tb2)

        # Library Track Table (double-click plays, right-click queues, drag-and-drop imports)
        self.library_table = LibraryTable()
        self.library_table.apply_scale(m)
        self.playlist_table = self.library_table
        self.library_table.files_dropped.connect(self.add_paths)
        self.library_table.cellDoubleClicked.connect(self._on_library_double_clicked)
        self.library_table.context_action.connect(self._on_library_context_action)
        layout.addWidget(self.library_table, 3)

        # Compact Up Next Queue section
        queue_group = QGroupBox("Up Next Queue")
        qv = QVBoxLayout(queue_group)
        qv.setContentsMargins(10, 8, 10, 8)
        qv.setSpacing(6)

        q_top = QHBoxLayout()
        q_top.setSpacing(6)
        btn_q_add = QPushButton("+ Queue Selected")
        btn_q_next = QPushButton("Queue Next")
        btn_q_files = QPushButton("Add Files...")
        btn_q_rem = QPushButton("Remove")
        btn_q_clr = QPushButton("Clear Queue")
        for b in (btn_q_add, btn_q_next, btn_q_files, btn_q_rem, btn_q_clr):
            b.setObjectName("compactBtn")
        btn_q_add.clicked.connect(lambda: self._queue_selected_library_track(next_up=False))
        btn_q_next.clicked.connect(lambda: self._queue_selected_library_track(next_up=True))
        btn_q_files.clicked.connect(self._on_add_files)
        btn_q_rem.clicked.connect(self._on_remove_queue_item)
        btn_q_clr.clicked.connect(self._on_clear_queue)
        for b in (btn_q_add, btn_q_next, btn_q_files):
            q_top.addWidget(b)
        q_top.addStretch(1)
        q_top.addWidget(btn_q_rem)
        q_top.addWidget(btn_q_clr)
        qv.addLayout(q_top)

        self.queue_list = QListWidget()
        self.queue_list.setMaximumHeight(m["queue_h"])
        self.queue_list.itemDoubleClicked.connect(self._on_queue_double_clicked)
        qv.addWidget(self.queue_list)
        layout.addWidget(queue_group, 1)
        return tab

    def _build_player_tab(self) -> QWidget:
        return self._build_library_tab()


    def _on_toggle_library_drawer(self) -> None:
        if self.state.ui_experience_mode != "pro":
            self.apply_experience_mode("pro")
            self.main_tabs.setCurrentIndex(self.library_tab_index)
            return
        if self.main_tabs.currentIndex() == self.library_tab_index:
            self.main_tabs.setCurrentIndex(self.vj_tab_index)
        else:
            self.main_tabs.setCurrentIndex(self.library_tab_index)

    def _on_main_tab_changed(self, idx: int) -> None:
        self.btn_lib_drawer.setChecked(idx == self.library_tab_index)


    def refresh_playback_devices(self) -> None:
        self._updating_ui = True
        try:
            self.cmb_playback_dev.clear()
            self.cmb_playback_dev.addItem("Default Output", "")
            selected_idx = 0
            want = self.state.playback_device_name.strip().lower()
            for dev in LocalAudioPlayer.list_playback_devices():
                name = dev["name"]
                self.cmb_playback_dev.addItem(name, name)
                if want and name.lower() == want:
                    selected_idx = self.cmb_playback_dev.count() - 1
            self.cmb_playback_dev.setCurrentIndex(selected_idx)
        finally:
            self._updating_ui = False

    def _on_playback_device_changed(self, idx: int) -> None:
        if self._updating_ui or idx < 0:
            return
        name = str(self.cmb_playback_dev.itemData(idx) or "")
        self.state.playback_device_name = name
        ok, err = self.player.set_output_device(name)
        if not ok and err:
            self._last_playback_notice = err
            self._update_audio_source_ui()

    def start_startup_probe(self) -> None:
        if self._probe_worker is not None and self._probe_worker.isRunning():
            return
        self.lbl_nas_pill.setText("NAS: Probing...")
        self._probe_worker = NasProbeWorker(
            self.library,
            self.state.library_roots,
            timeout=self.state.nas_probe_timeout_sec,
        )
        self._probe_worker.root_status.connect(self._on_root_status)
        self._probe_worker.probe_done.connect(self._on_startup_probe_done)
        self._probe_worker.start()

    def _on_startup_probe_done(self, _results: dict) -> None:
        self._update_nas_pill()
        self.refresh_library_view()
        # Automatically run an incremental background scan only if DB is empty
        stats = self.library.count_stats()
        if stats["total"] == 0:
            self.start_library_scan()

    def _on_root_status(self, root: str, online: bool, host_label: str) -> None:
        self._nas_statuses[root] = (online, host_label)
        self._update_nas_pill()

    def _update_nas_pill(self) -> None:
        fs = self._metrics["font_mono"]
        if self._scan_worker is not None and self._scan_worker.isRunning():
            return
        unc_roots = [r for r in self.state.library_roots if is_unc_path(r)]
        if not unc_roots:
            self.lbl_nas_pill.setText("Local Only")
            self.lbl_nas_pill.setStyleSheet(
                "background-color: #080B12; border: 1px solid #253042; border-radius: 4px; "
                f"padding: 4px 10px; color: #9AA8BC; font-family: 'Consolas', monospace; font-size: {fs}px;"
            )
            return
        parts: list[str] = []
        any_online = False
        any_offline = False
        for r in unc_roots:
            host = extract_unc_host(r) or "NAS"
            if r in self._nas_statuses:
                ok, _ = self._nas_statuses[r]
                parts.append(f"{host}: {'Online' if ok else 'Offline'}")
                any_online = any_online or ok
                any_offline = any_offline or (not ok)
            else:
                parts.append(f"{host}: Idle")
        color = "#00E5FF" if (any_online and not any_offline) else ("#F2B94B" if any_offline else "#9AA8BC")
        self.lbl_nas_pill.setText(" | ".join(parts))
        self.lbl_nas_pill.setStyleSheet(
            f"background-color: #080B12; border: 1px solid {color}; border-radius: 4px; "
            f"padding: 4px 10px; color: {color}; font-family: 'Consolas', monospace; font-size: {fs}px;"
        )

    def _on_rescan_clicked(self) -> None:
        if self._scan_worker is not None and self._scan_worker.isRunning():
            self._scan_worker.request_cancel()
            self.btn_rescan.setText("Cancelling...")
            self.btn_rescan.setEnabled(False)
            return
        self.start_library_scan()

    def start_library_scan(self) -> None:
        if self._scan_worker is not None and self._scan_worker.isRunning():
            return
        self.btn_rescan.setText("Cancel")
        self.btn_rescan.setEnabled(True)
        fs = self._metrics["font_mono"]
        self.lbl_nas_pill.setText("Scanning...")
        self.lbl_nas_pill.setStyleSheet(
            "background-color: #080B12; border: 1px solid #00E5FF; border-radius: 4px; "
            f"padding: 4px 10px; color: #00E5FF; font-family: 'Consolas', monospace; font-size: {fs}px;"
        )
        self._scan_worker = LibraryScanWorker(
            self.library,
            self.state.library_roots,
            timeout=self.state.nas_probe_timeout_sec,
            has_pyav=has_pyav_support(),
        )
        self._scan_worker.progress.connect(self._on_scan_progress)
        self._scan_worker.root_status.connect(self._on_root_status)
        self._scan_worker.finished_scan.connect(self._on_scan_finished)
        self._scan_worker.start()

    def _on_scan_progress(self, count: int, _root: str) -> None:
        self.lbl_nas_pill.setText(f"Scanning: {count}")

    def _on_scan_finished(self, summary: dict) -> None:
        self.btn_rescan.setText("Rescan")
        self.btn_rescan.setEnabled(True)
        self._update_nas_pill()
        self.refresh_library_filters()
        self.refresh_library_view()
        if getattr(self, "_classic_browser", None) is not None:
            self._classic_browser.refresh()
        if summary.get("offline_roots"):
            self._last_playback_notice = f"Offline root(s): {len(summary['offline_roots'])}"
            self._update_audio_source_ui()

    def _on_edit_library_folders(self) -> None:
        dlg = LibraryFoldersDialog(self.state.library_roots, self, metrics=self._metrics)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.state.library_roots = dlg.get_roots()
            self.start_library_scan()

    def _on_filter_mode_changed(self, _idx: int) -> None:
        self.refresh_library_filters()
        self.refresh_library_view()
        if getattr(self, "_classic_browser", None) is not None:
            self._classic_browser.refresh()

    def refresh_library_filters(self) -> None:
        fm = str(self.cmb_filter_mode.currentData() or "all")
        self.cmb_filter_val.blockSignals(True)
        try:
            prev = self.cmb_filter_val.currentText()
            self.cmb_filter_val.clear()
            if fm == "all":
                self.cmb_filter_val.setEnabled(False)
                self.cmb_filter_val.addItem("(All)")
            else:
                self.cmb_filter_val.setEnabled(True)
                self.cmb_filter_val.addItem("(All)")
                for val in self.library.list_filter_values(fm):
                    self.cmb_filter_val.addItem(val)
                idx = self.cmb_filter_val.findText(prev)
                if idx >= 0:
                    self.cmb_filter_val.setCurrentIndex(idx)
        finally:
            self.cmb_filter_val.blockSignals(False)

    def refresh_library_view(self) -> None:
        search = self.txt_search.text().strip()
        fm = str(self.cmb_filter_mode.currentData() or "all")
        fv = self.cmb_filter_val.currentText()
        sort_by = str(self.cmb_sort.currentData() or "artist_album")

        rows = self.library.query_tracks(search=search, filter_mode=fm, filter_value=fv, sort_by=sort_by)
        self._library_rows = rows
        self.library_table.setUpdatesEnabled(False)
        self.library_table.setRowCount(len(rows))
        muted = QColor("#6C7A91")
        gold = QColor("#F2B94B")
        cyan = QColor("#00E5FF")

        for r, tr in enumerate(rows):
            it_title = QTableWidgetItem(tr.title)
            it_artist = QTableWidgetItem(tr.artist)
            it_album = QTableWidgetItem(tr.album)
            it_time = QTableWidgetItem(_format_time(tr.duration_sec))
            it_fmt = QTableWidgetItem(tr.format)

            if not tr.available:
                status_txt = "Offline"
                tip = f"Unavailable / NAS unreachable: {tr.path}"
                status_color = muted
            elif not tr.supported:
                status_txt = "No Codec"
                tip = f"{tr.format} playback requires optional PyAV (av) package."
                status_color = gold
            elif is_unc_path(tr.path):
                status_txt = "NAS"
                tip = tr.path
                status_color = cyan
            else:
                status_txt = "Local"
                tip = tr.path
                status_color = QColor("#9AA8BC")

            it_status = QTableWidgetItem(status_txt)
            it_status.setForeground(status_color)
            it_title.setToolTip(tip)
            it_status.setToolTip(tip)
            if not tr.available or not tr.supported:
                for it in (it_title, it_artist, it_album, it_time, it_fmt):
                    it.setForeground(muted)

            self.library_table.setItem(r, 0, it_title)
            self.library_table.setItem(r, 1, it_artist)
            self.library_table.setItem(r, 2, it_album)
            self.library_table.setItem(r, 3, it_time)
            self.library_table.setItem(r, 4, it_fmt)
            self.library_table.setItem(r, 5, it_status)
        self.library_table.setUpdatesEnabled(True)

        stats = self.library.count_stats()
        stat_txt = f"{len(rows)}/{stats['total']} tracks"
        if stats["offline"] > 0:
            stat_txt += f" · {stats['offline']} off"
        self.lbl_lib_stats.setText(stat_txt)

    def _collect_audio_files(self, paths: list[Path]) -> list[Path]:
        collected: list[Path] = []
        for p in paths:
            raw = str(p)
            if is_unc_path(raw):
                if p.suffix.lower() in LIBRARY_AUDIO_EXTS:
                    collected.append(p)
                continue
            if p.is_dir():
                for root_d, _dirs, files in os.walk(raw):
                    for fn in sorted(files):
                        if os.path.splitext(fn)[1].lower() in LIBRARY_AUDIO_EXTS:
                            collected.append(Path(os.path.join(root_d, fn)))
            elif p.is_file() and p.suffix.lower() in LIBRARY_AUDIO_EXTS:
                collected.append(p)
        return collected

    def add_paths(self, paths: list[Path]) -> None:
        files = self._collect_audio_files(paths)
        if not files:
            return
        added_records: list[TrackRecord] = []
        has_av = has_pyav_support()
        for f in files:
            raw_s = str(f)
            if is_unc_path(raw_s):
                root_lbl = os.path.dirname(raw_s)
            else:
                try:
                    f.resolve().relative_to(self.media_dir.resolve())
                    root_lbl = "media"
                except (ValueError, OSError):
                    root_lbl = str(f.parent)
            rec = self.library.upsert_single_file(f, root_lbl, has_pyav=has_av)
            if rec is not None:
                added_records.append(rec)
                self._tracks.append(f)
        self.refresh_library_filters()
        self.refresh_library_view()
        if getattr(self, "_classic_browser", None) is not None:
            self._classic_browser.refresh()
        if added_records:
            for rec in added_records:
                self._queue.append(rec)
            self._refresh_queue_ui()

    def _on_add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Add Audio Files",
            str(self.media_dir),
            "Audio Files (*.mp3 *.flac *.wav *.ogg *.m4a *.mp4 *.aac *.adts *.wma *.opus *.aiff *.aif);;All Files (*)",
        )
        if files:
            self.add_paths([Path(f) for f in files])

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add Audio Folder", str(self.media_dir))
        if folder:
            self.add_paths([Path(folder)])

    def _on_save_playlist(self) -> None:
        tracks_to_save: list[Path] = []
        if self._queue:
            tracks_to_save = [Path(t.full_path(self.media_dir)) for t in self._queue]
        elif self._library_rows:
            tracks_to_save = [Path(t.full_path(self.media_dir)) for t in self._library_rows]
        if not tracks_to_save:
            return
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Export Portable Playlist (.m3u8)",
            str(self.playlists_dir / "playlist.m3u8"),
            "M3U8 Playlist (*.m3u8);;M3U Playlist (*.m3u);;Harmonia JSON Playlist (*.json)",
        )
        if target:
            save_playlist(tracks_to_save, Path(target), self.media_dir)

    def _on_load_playlist(self) -> None:
        target, _ = QFileDialog.getOpenFileName(
            self,
            "Import Playlist (.m3u8 / .m3u / .json)",
            str(self.playlists_dir),
            "Playlists (*.m3u8 *.m3u *.json)",
        )
        if not target:
            return
        loaded = load_playlist(Path(target), self.media_dir, self.data_root)
        if not loaded:
            QMessageBox.information(self, "Playlist Empty", "No track entries found in that playlist.")
            return
        has_av = has_pyav_support()
        self._queue.clear()
        for p in loaded:
            raw_s = str(p)
            if is_unc_path(raw_s):
                # Preserve UNC path directly without blocking on offline NAS
                rec = TrackRecord(
                    id=0,
                    path=normalize_track_path(raw_s),
                    root_path=os.path.dirname(normalize_track_path(raw_s)),
                    title=p.stem,
                    artist="Unknown Artist",
                    album="",
                    track_no=0,
                    genre="",
                    duration_sec=0.0,
                    format=p.suffix.lstrip(".").upper() or "AUDIO",
                    sample_rate=0,
                    bitrate=0,
                    size_bytes=0,
                    mtime=0.0,
                    available=True,
                    supported=is_extension_playable(p.suffix),
                )
                self._queue.append(rec)
            elif p.is_file():
                rec = self.library.upsert_single_file(p, "media" if str(self.media_dir) in raw_s else str(p.parent), has_pyav=has_av)
                if rec is not None:
                    self._queue.append(rec)
        self._refresh_queue_ui()
        self.refresh_library_filters()
        self.refresh_library_view()
        if getattr(self, "_classic_browser", None) is not None:
            self._classic_browser.refresh()

    def _on_library_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._library_rows):
            self._play_context = list(self._library_rows)
            self._current_index = row
            self.play_track_record(self._library_rows[row])

    def _on_library_context_action(self, action: str, row: int) -> None:
        if action == "add_files":
            self._on_add_files()
            return
        if not (0 <= row < len(self._library_rows)):
            return
        tr = self._library_rows[row]
        if action == "play":
            self._play_context = list(self._library_rows)
            self._current_index = row
            self.play_track_record(tr)
        elif action == "queue_next":
            self._queue.insert(0, tr)
            self._refresh_queue_ui()
        elif action == "queue_end":
            self._queue.append(tr)
            self._refresh_queue_ui()

    def _queue_selected_library_track(self, next_up: bool = False) -> None:
        row = self.library_table.currentRow()
        if not (0 <= row < len(self._library_rows)):
            return
        tr = self._library_rows[row]
        if next_up:
            self._queue.insert(0, tr)
        else:
            self._queue.append(tr)
        self._refresh_queue_ui()

    def _on_remove_queue_item(self) -> None:
        row = self.queue_list.currentRow()
        if 0 <= row < len(self._queue):
            del self._queue[row]
            self._refresh_queue_ui()

    def _on_clear_queue(self) -> None:
        self._queue.clear()
        self._refresh_queue_ui()

    def _on_queue_double_clicked(self, item: QListWidgetItem) -> None:
        row = self.queue_list.row(item)
        if 0 <= row < len(self._queue):
            tr = self._queue.pop(row)
            self._refresh_queue_ui()
            self.play_track_record(tr)

    def _refresh_queue_ui(self) -> None:
        self.queue_list.clear()
        for idx, tr in enumerate(self._queue, start=1):
            dur = _format_time(tr.duration_sec) if tr.duration_sec > 0 else "--:--"
            self.queue_list.addItem(f"{idx}. {tr.display_label()}  [{dur}]")

    def play_track_record(self, track: TrackRecord, allow_skip_on_error: bool = True) -> None:
        """Auto-switch to Built-In Library and play track (async RAM preload for UNC)."""
        if not track.supported:
            self._last_playback_notice = f"Unsupported audio format ({track.format})"
            self.lbl_now_playing.setText(self._last_playback_notice)
            self._update_audio_source_ui()
            return

        if self.state.input_mode != "local_player":
            self.set_input_mode("local_player")
        if getattr(self, "_active_playback_backend", "local") == "mpv":
            self._active_playback_backend = "local"
            if getattr(self, "video_backend", None) is not None:
                self.video_backend.stop()

        full = track.full_path(self.media_dir)
        self._last_playback_notice = ""

        # Use pre-buffered bytes instantly if cached for this track
        if self._prebuffer_path == full and self._prebuffer_bytes is not None:
            data = self._prebuffer_bytes
            self._prebuffer_path = ""
            self._prebuffer_bytes = None
            self._finish_load_and_play(track, full, data, allow_skip_on_error)
            return

        if is_unc_path(full):
            self._preload_gen += 1
            gen = self._preload_gen
            self._pending_track = track
            self._buffering = True
            self.lbl_now_playing.setText(f"Buffering: {track.display_label()}...")
            self._update_audio_source_ui()
            self._preload_worker = TrackPreloadWorker(
                gen, full, max_preload_mb=self.state.smb_preload_max_mb
            )
            self._preload_worker.loaded.connect(self._on_preload_finished)
            self._preload_worker.start()
            return

        self._finish_load_and_play(track, full, None, allow_skip_on_error)

    def _on_preload_finished(self, gen: int, full_path: str, data_obj: object, err: str) -> None:
        if gen != self._preload_gen:
            return
        self._buffering = False
        track = self._pending_track
        self._pending_track = None
        if track is None:
            return
        if err:
            self.library.mark_track_unavailable(track.path)
            self._last_playback_notice = f"Offline: {track.title}"
            self.lbl_now_playing.setText(f"Unavailable — {track.title}")
            self.refresh_library_view()
            self._update_audio_source_ui()
            return
        data_bytes = data_obj if isinstance(data_obj, (bytes, bytearray)) else None
        self._finish_load_and_play(track, full_path, bytes(data_bytes) if data_bytes else None, allow_skip_on_error=True)

    def _finish_load_and_play(
        self,
        track: TrackRecord,
        full_path: str,
        preloaded_bytes: bytes | None,
        allow_skip_on_error: bool = True,
    ) -> None:
        try:
            info = self.player.load(
                Path(full_path),
                preloaded_bytes=preloaded_bytes,
                duration_hint=track.duration_sec,
                title=track.title,
                format_name=track.format,
            )
        except Exception as exc:
            self.library.mark_track_unavailable(track.path)
            self._last_playback_notice = f"Skipped: {track.title} ({exc})"
            self.lbl_now_playing.setText(f"Could not open: {track.title}")
            self.refresh_library_view()
            self._update_audio_source_ui()
            if allow_skip_on_error and self._queue:
                nxt = self._queue.pop(0)
                self._refresh_queue_ui()
                self.play_track_record(nxt, allow_skip_on_error=False)
            return

        self._current_track = track
        self._prebuffer_requested_for = ""
        self.lbl_now_playing.setText(f"{track.display_label()}  [{info['format']}]")
        self.player.set_volume(self.state.volume)
        self.player.set_pre_fader(self.state.pre_fader)
        ok, err = self.player.play()
        if not ok:
            self._last_playback_notice = err
            self.btn_play.setText("Play")
        else:
            self.btn_play.setText("Pause")
            try:
                self.library.record_play(track)
            except sqlite3.Error as exc:
                self._last_playback_notice = f"Could not record play history: {exc}"
        self._start_lyric_load(full_path)
        self._update_audio_source_ui()

    def _peek_next_track(self) -> TrackRecord | None:
        if self._queue:
            return self._queue[0]
        if self.state.repeat_mode == "one" and self._current_track is not None:
            return self._current_track
        if not self._play_context or self.state.shuffle:
            return None
        next_idx = self._current_index + 1
        if next_idx < len(self._play_context):
            return self._play_context[next_idx]
        if self.state.repeat_mode == "all" and self._play_context:
            return self._play_context[0]
        return None

    def _maybe_prebuffer_next(self, remaining_sec: float) -> None:
        if remaining_sec > 10.0 or remaining_sec <= 0.0:
            return
        nxt = self._peek_next_track()
        if nxt is None or not nxt.supported:
            return
        full = nxt.full_path(self.media_dir)
        if not is_unc_path(full):
            return
        if full == self._prebuffer_requested_for or full == self._prebuffer_path:
            return
        if self._prebuffer_worker is not None and self._prebuffer_worker.isRunning():
            return
        self._prebuffer_requested_for = full
        self._prebuffer_worker = TrackPreloadWorker(
            0, full, max_preload_mb=self.state.smb_preload_max_mb
        )
        self._prebuffer_worker.loaded.connect(self._on_prebuffer_done)
        self._prebuffer_worker.start()

    def _on_prebuffer_done(self, _gen: int, full_path: str, data_obj: object, err: str) -> None:
        if not err and isinstance(data_obj, (bytes, bytearray)):
            self._prebuffer_path = full_path
            self._prebuffer_bytes = bytes(data_obj)

    def toggle_play_pause(self) -> None:
        if getattr(self, "_active_playback_backend", "local") == "mpv" and self.video_backend.is_running():
            paused = self.video_backend.toggle_pause()
            self.btn_play.setText("Play" if paused else "Pause")
            self.lbl_video_status.setText(self.video_backend.status_summary())
            return
        if self.state.input_mode != "local_player":
            self.set_input_mode("local_player")
        if self.player.is_playing():
            self.player.pause()
            self.btn_play.setText("Play")
        else:
            if self.player.current_path() is None:
                if self._queue:
                    nxt = self._queue.pop(0)
                    self._refresh_queue_ui()
                    self.play_track_record(nxt)
                    return
                if self._library_rows:
                    self._play_context = list(self._library_rows)
                    self._current_index = 0
                    self.play_track_record(self._library_rows[0])
                    return
                self.main_tabs.setCurrentIndex(self.library_tab_index)
                return
            ok, err = self.player.play()
            if not ok:
                self._last_playback_notice = err
                self.btn_play.setText("Play")
            else:
                self.btn_play.setText("Pause")
        self._update_audio_source_ui()

    def stop_track(self) -> None:
        if getattr(self, "_active_playback_backend", "local") == "mpv":
            self._active_playback_backend = "local"
            if getattr(self, "video_backend", None) is not None:
                self.video_backend.stop()
            self.btn_play.setText("Play")
            self.seek_slider.setValue(0)
            self.lbl_time.setText("00:00 / 00:00")
            if hasattr(self, "lbl_video_status"):
                self.lbl_video_status.setText(self.video_backend.status_summary())
            self._apply_player_visibility()
            return
        self._preload_gen += 1
        self._buffering = False
        self.player.stop()
        self.btn_play.setText("Play")
        self.seek_slider.setValue(0)
        self.lbl_time.setText(f"00:00 / {_format_time(self.player.get_duration_sec())}")
        self._update_audio_source_ui()

    def prev_track(self) -> None:
        if self.player.get_position_sec() > 3.0:
            self.player.seek(0.0)
            return
        ctx = self._play_context or self._library_rows
        if not ctx:
            return
        self._play_context = ctx
        self._current_index = (self._current_index - 1) % len(ctx)
        self.play_track_record(ctx[self._current_index])

    def next_track(self) -> None:
        if self._queue:
            nxt = self._queue.pop(0)
            self._refresh_queue_ui()
            self.play_track_record(nxt)
            return
        ctx = self._play_context or self._library_rows
        if not ctx:
            return
        self._play_context = ctx
        if self.state.shuffle and len(ctx) > 1:
            choices = [i for i in range(len(ctx)) if i != self._current_index]
            self._current_index = random.choice(choices)
        else:
            self._current_index = (self._current_index + 1) % len(ctx)
        self.play_track_record(ctx[self._current_index])

    def on_track_ended(self) -> None:
        if self.state.repeat_mode == "one" and self._current_track is not None:
            self.play_track_record(self._current_track)
            return
        if self._queue:
            nxt = self._queue.pop(0)
            self._refresh_queue_ui()
            self.play_track_record(nxt)
            return
        ctx = self._play_context or self._library_rows
        if not ctx:
            self.btn_play.setText("Play")
            self._update_audio_source_ui()
            return
        self._play_context = ctx
        if self.state.shuffle and len(ctx) > 1:
            choices = [i for i in range(len(ctx)) if i != self._current_index]
            self._current_index = random.choice(choices)
            self.play_track_record(ctx[self._current_index])
            return
        next_idx = self._current_index + 1
        if next_idx < len(ctx):
            self._current_index = next_idx
            self.play_track_record(ctx[next_idx])
        elif self.state.repeat_mode == "all":
            self._current_index = 0
            self.play_track_record(ctx[0])
        else:
            self.player.stop()
            self.btn_play.setText("Play")
            self._update_audio_source_ui()

    def seek_relative(self, delta_sec: float) -> None:
        dur = self.player.get_duration_sec()
        if dur <= 0.0:
            return
        self.player.seek(max(0.0, min(dur, self.player.get_position_sec() + delta_sec)))

    def _on_seek_pressed(self) -> None:
        self._seeking = True

    def _on_seek_released(self) -> None:
        self._seeking = False
        if getattr(self, "_active_playback_backend", "local") == "mpv" and self.video_backend.is_running():
            dur = getattr(self, "_mpv_last_dur", 0.0)
            if dur <= 0.0:
                dur = self.video_backend.get_duration()
            if dur > 0.0:
                self.video_backend.seek((self.seek_slider.value() / 1000.0) * dur)
            return
        dur = self.player.get_duration_sec()
        if dur > 0.0:
            self.player.seek((self.seek_slider.value() / 1000.0) * dur)

    def update_transport_ui(self) -> None:
        if getattr(self, "_active_playback_backend", "local") == "mpv":
            if not self.video_backend.is_running():
                self._active_playback_backend = "local"
                self.btn_play.setText("Play")
                self._apply_player_visibility()
                return
            import time as _t
            now_t = _t.monotonic()
            if (now_t - getattr(self, "_mpv_poll_t", 0.0)) < 0.5:
                return
            self._mpv_poll_t = now_t
            dur = self.video_backend.get_duration()
            pos = self.video_backend.get_position()
            self._mpv_last_dur = dur
            self.lbl_time.setText(f"{_format_time(pos)} / {_format_time(dur)}")
            if not self._seeking and dur > 0.0:
                val = int(round(max(0.0, min(1.0, pos / dur)) * 1000.0))
                self.seek_slider.blockSignals(True)
                self.seek_slider.setValue(val)
                self.seek_slider.blockSignals(False)
            return
        error = self.player.consume_playback_error()
        if error:
            self._last_playback_notice = error
            self.lbl_now_playing.setText(error)
            self.btn_play.setText("Play")
            self._update_audio_source_ui()
        dur = self.player.get_duration_sec()
        pos = self.player.get_position_sec()
        self.lbl_time.setText(f"{_format_time(pos)} / {_format_time(dur)}")
        if not self._seeking and dur > 0.0:
            val = int(round(max(0.0, min(1.0, pos / dur)) * 1000.0))
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(val)
            self.seek_slider.blockSignals(False)
        if self.player.is_playing() and dur > 0.0:
            self._maybe_prebuffer_next(dur - pos)

    def _on_shuffle_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.state.shuffle = checked

    def _cycle_repeat_mode(self) -> None:
        order = ("off", "all", "one")
        idx = order.index(self.state.repeat_mode) if self.state.repeat_mode in order else 0
        self.state.repeat_mode = order[(idx + 1) % len(order)]
        self.btn_repeat.setText(f"Rpt: {self.state.repeat_mode.capitalize()}")

    def _cover_art_for_track(self, track: TrackRecord) -> QPixmap | None:
        key = str(track.folder_label() or track.album or track.path)
        if key in self._cover_art_cache:
            return self._cover_art_cache[key]
        if not getattr(track, "available", True):
            return None
        pending = getattr(self, "_cover_art_pending", None)
        if pending is None:
            pending = {}
            self._cover_art_pending = pending
        if key not in pending and len(pending) < 120:
            pending[key] = track
            self._schedule_cover_art_worker()
        return None

    def _schedule_cover_art_worker(self) -> None:
        w = getattr(self, "_cover_worker", None)
        if w is not None and w.isRunning():
            return
        pending = getattr(self, "_cover_art_pending", None)
        if not pending:
            return
        jobs = [(k, tr, self.media_dir) for k, tr in list(pending.items())[:40]]
        for k, _tr, _md in jobs:
            pending.pop(k, None)
        worker = _CoverArtWorker(jobs, self)
        worker.art_ready.connect(self._on_cover_art_ready)
        worker.finished.connect(self._schedule_cover_art_worker)
        self._cover_worker = worker
        worker.start()

    def _on_cover_art_ready(self, key: str, img: QImage) -> None:
        if len(self._cover_art_cache) > 512:
            self._cover_art_cache.clear()
        self._cover_art_cache[key] = QPixmap.fromImage(img) if not img.isNull() else None
        if getattr(self, "_classic_browser", None) is not None:
            self._classic_browser.model.invalidate_icons()

    def _start_lyrics_sync(self) -> None:
        w = getattr(self, "_lyrics_sync_worker", None)
        if w is not None and w.isRunning():
            return
        worker = LyricsSyncWorker(self.library, self)
        worker.finished_sync.connect(self._on_lyrics_sync_finished)
        self._lyrics_sync_worker = worker
        worker.start()

    def _on_lyrics_sync_finished(self, updated: int) -> None:
        if updated > 0:
            self.refresh_library_view()
            if getattr(self, "_classic_browser", None) is not None:
                self._classic_browser.refresh()

    def toggle_classic_browser(self) -> None:
        if self._classic_browser is None:
            browser = LibraryBrowser(
                self.library,
                parent=None,
                cover_art=self._cover_art_for_track,
            )
            browser.setWindowTitle("Harmonia — Classic Library Browser")
            browser.setStyleSheet(self.styleSheet())
            if not self.windowIcon().isNull():
                browser.setWindowIcon(self.windowIcon())
            browser.play_requested.connect(self._on_browser_play)
            browser.queue_next_requested.connect(self._on_browser_queue_next)
            browser.queue_end_requested.connect(self._on_browser_queue_end)
            browser.clear_queue_requested.connect(self._on_clear_queue)
            if isinstance(self.state.library_browser_state, dict) and self.state.library_browser_state:
                browser.import_state(self.state.library_browser_state)
            self._classic_browser = browser
        self._classic_browser.toggle()
        if self._classic_browser.isVisible():
            self._start_lyrics_sync()

    def _on_browser_play(self, track: TrackRecord, displayed: list) -> None:
        self._play_context = list(displayed)
        for idx, tr in enumerate(self._play_context):
            if tr.id == track.id:
                self._current_index = idx
                break
        self.play_track_record(track)

    def _on_browser_queue_next(self, tracks: list) -> None:
        for tr in reversed(list(tracks)):
            self._queue.insert(0, tr)
        self._refresh_queue_ui()

    def _on_browser_queue_end(self, tracks: list) -> None:
        self._queue.extend(list(tracks))
        self._refresh_queue_ui()

    def save_classic_browser_state(self) -> None:
        if self._classic_browser is not None:
            self.state.library_browser_state = self._classic_browser.export_state()

    def stop_background_workers(self) -> None:
        self.save_classic_browser_state()
        if getattr(self, "video_backend", None) is not None:
            self.video_backend.close()
        if self._classic_browser is not None:
            self._classic_browser.close()
        for w in (
            self._scan_worker,
            self._probe_worker,
            getattr(self, "_cover_worker", None),
            getattr(self, "_lyrics_sync_worker", None),
        ):
            if w is not None and w.isRunning():
                if hasattr(w, "request_cancel"):
                    w.request_cancel()
                w.wait(2000)
        if self._mic_cal_timer is not None and self._mic_cal_timer.isActive():
            self._mic_cal_timer.stop()
        for w in (self._preload_worker, self._prebuffer_worker, self._lyric_worker):
            if w is not None and w.isRunning():
                w.wait(1500)
