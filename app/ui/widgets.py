"""Reusable custom Qt widgets for Harmonia ControlWindow."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QListWidget,
    QMenu,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app.output_window import OutputWindow
from app.state import DEFAULT_LIBRARY_ROOTS, LIBRARY_AUDIO_EXTS, is_unc_path, normalize_track_path
from app.ui.theme import _paint_poster_art, _ui_metrics


class FlowLayout(QLayout):
    """Responsive wrapping layout so Easy Mode button rows never clip on narrow windows."""

    def __init__(self, parent: QWidget | None = None, margin: int = 0, h_spacing: int = 6, v_spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list = []
        self._h_space = int(h_spacing)
        self._v_space = int(v_spacing)
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item) -> None:  # type: ignore[override]
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, max(1, width), 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # type: ignore[override]
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_h = 0
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            hint.setWidth(min(hint.width(), max(0, eff.width())))
            next_x = x + hint.width() + self._h_space
            if next_x - self._h_space > eff.right() and line_h > 0:
                x = eff.x()
                y += line_h + self._v_space
                next_x = x + hint.width() + self._h_space
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


class PosterArtCanvas(QWidget):
    """Lightweight QPainter widget rendering crisp Daedalus poster illustrations."""

    def __init__(self, kind: str, fixed_h: int = 58) -> None:
        super().__init__()
        self._kind = kind
        self.setFixedHeight(fixed_h)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        _paint_poster_art(painter, float(self.width()), float(self.height()), self._kind)
        painter.setPen(QPen(QColor("#253042"), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0)))
        painter.end()


class PresetCardWidget(QFrame):
    """Interactive 2x2 poster preset card matching harmonia-presets.svg."""

    def __init__(
        self,
        slot: int,
        on_recall: Callable[[int], None],
        on_save: Callable[[int], None],
        metrics: dict[str, int] | None = None,
    ) -> None:
        super().__init__()
        self.slot = slot
        self._active = False
        m = metrics if metrics is not None else _ui_metrics(1.25)
        self.setObjectName("presetCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("activeSlot", False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)

        self.art = PosterArtCanvas(f"slot_{slot}", fixed_h=m["preset_art_h"])
        self.art.setCursor(Qt.CursorShape.PointingHandCursor)
        self.art.mousePressEvent = lambda _e, s=slot: on_recall(s)  # type: ignore[method-assign]
        v.addWidget(self.art)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 2, 0, 0)
        top_row.setSpacing(6)
        self.lbl_eyebrow = QLabel(f"HOTKEY {slot}")
        self.lbl_eyebrow.setObjectName("cardEyebrowCyan" if slot % 2 == 1 else "cardEyebrowMagenta")
        top_row.addWidget(self.lbl_eyebrow)
        top_row.addStretch(1)
        self.btn_save = QPushButton("Save")
        self.btn_save.setObjectName("presetSaveBtn")
        self.btn_save.clicked.connect(lambda _c=False, s=slot: on_save(s))
        top_row.addWidget(self.btn_save)
        v.addLayout(top_row)

        self.btn_recall = QPushButton(f"{slot} · Preset {slot}")
        self.btn_recall.setObjectName("presetRecallTitle")
        self.btn_recall.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recall.clicked.connect(lambda _c=False, s=slot: on_recall(s))
        v.addWidget(self.btn_recall)

        self.lbl_desc = QLabel("")
        self.lbl_desc.setObjectName("cardDesc")
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        v.addWidget(self.lbl_desc)
        self.apply_scale(m)

    def apply_scale(self, m: dict[str, int]) -> None:
        self.art.setFixedHeight(m["preset_art_h"])
        self.btn_save.setFixedWidth(m["save_btn_w"])
        self.lbl_desc.setFixedHeight(m["preset_desc_h"])
        self.setMinimumHeight(m["preset_card_min_h"])

    def set_active(self, active: bool) -> None:
        if self._active == active:
            return
        self._active = active
        self.setProperty("activeSlot", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class LedPreviewWidget(QWidget):
    """Nearest-neighbor magnified preview showing the exact dvLED pixel matrix."""

    offsetDragged = Signal(float, float)  # delta (dx_pct, dy_pct) when dragging lyrics

    def __init__(self, output_window: OutputWindow, draggable_lyrics: bool = False) -> None:
        super().__init__()
        self._output = output_window
        self._image: QImage | None = None
        self._draggable_lyrics = bool(draggable_lyrics)
        self._dragging = False
        self._last_pos: QPointF | None = None
        self._draw_rect = QRectF()
        self.set_scale_metrics(120, 148)
        if self._draggable_lyrics:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.setToolTip("Drag inside preview to adjust Lyric Offset X / Y %")

    def set_scale_metrics(self, min_h: int, max_h: int) -> None:
        self.setMinimumHeight(max(68, int(min_h)))
        self.setMaximumHeight(max(96, int(max_h)))

    def refresh(self) -> None:
        w = max(16, int(self._output.state.output_w))
        h = max(16, int(self._output.state.output_h))
        max_dim = 512
        if max(w, h) > max_dim:
            scale = max_dim / float(max(w, h))
            rw = max(16, int(round(w * scale)))
            rh = max(16, int(round(h * scale)))
        else:
            rw, rh = w, h

        if self._image is None or self._image.width() != rw or self._image.height() != rh:
            self._image = QImage(rw, rh, QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(self._image)
        self._output.render_canvas(p, rw, rh, logical_ref_h=h)
        p.end()
        self.update()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if self._draggable_lyrics and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._last_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._dragging and self._last_pos is not None and self._draw_rect.width() > 4 and self._draw_rect.height() > 4:
            cur = event.position()
            dx_pct = (cur.x() - self._last_pos.x()) / self._draw_rect.width() * 100.0
            dy_pct = (cur.y() - self._last_pos.y()) / self._draw_rect.height() * 100.0
            self._last_pos = cur
            self.offsetDragged.emit(dx_pct, dy_pct)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._dragging:
            self._dragging = False
            self._last_pos = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(8, 11, 18))
        if self._image is not None and not self._image.isNull():
            iw, ih = self._image.width(), self._image.height()
            avail_w = max(1, self.width() - 8)
            avail_h = max(1, self.height() - 8)
            scale = min(avail_w / float(iw), avail_h / float(ih))
            if iw <= 256 and ih <= 64 and scale >= 1.0:
                scale = float(max(1, int(scale)))
            dw = max(1, int(round(iw * scale)))
            dh = max(1, int(round(ih * scale)))
            dx = (self.width() - dw) // 2
            dy = (self.height() - dh) // 2
            self._draw_rect = QRectF(float(dx), float(dy), float(dw), float(dh))
            painter.fillRect(dx, dy, dw, dh, QColor(0, 0, 0))
            scaled = self._image.scaled(
                dw,
                dh,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
            painter.drawImage(dx, dy, scaled)
            painter.setPen(QColor(0, 229, 255, 190))
            painter.drawRect(dx - 1, dy - 1, dw + 1, dh + 1)
        if self._output.state.blackout:
            bw = min(max(110, int(self.width() * 0.38)), max(80, self.width() - 16))
            bh = min(30, max(20, int(self.height() * 0.34)))
            bx = (self.width() - bw) // 2
            by = (self.height() - bh) // 2
            painter.setPen(QPen(QColor(254, 202, 202, 235), 1.5))
            painter.setBrush(QColor(185, 28, 28, 220))
            painter.drawRoundedRect(QRectF(float(bx), float(by), float(bw), float(bh)), 5.0, 5.0)
            f = QFont("Segoe UI", max(8, min(12, bh // 2)))
            f.setBold(True)
            painter.setFont(f)
            painter.setPen(QColor(255, 255, 255, 255))
            painter.drawText(QRect(bx, by, bw, bh), Qt.AlignmentFlag.AlignCenter, "BLACKED OUT")
        painter.end()


class LibraryFoldersDialog(QDialog):
    """Modal editor for portable local and UNC/SMB music library roots."""

    def __init__(self, roots: list[str], parent: QWidget | None = None, metrics: dict[str, int] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Music Library Folders")
        m = metrics if metrics is not None else _ui_metrics(1.25)
        self.setMinimumSize(int(m["ctrl_h"] * 18), int(m["ctrl_h"] * 10))
        if parent is not None:
            self.setStyleSheet(parent.styleSheet())

        layout = QVBoxLayout(self)
        layout.setSpacing(m["row_space"])
        hint = QLabel(
            "Keep 'media' relative so offline tracks travel with the application. "
            "Add UNC paths directly without mapping a drive letter."
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.lst = QListWidget()
        for r in roots:
            self.lst.addItem(r)
        layout.addWidget(self.lst, 1)

        btn_row = QHBoxLayout()
        btn_add_dir = QPushButton("Add Folder...")
        btn_add_win = QPushButton("Add Windows Music")
        btn_remove = QPushButton("Remove")
        btn_add_dir.clicked.connect(self._on_add_folder)
        btn_add_win.clicked.connect(self._on_add_windows_music)
        btn_remove.clicked.connect(self._on_remove)
        for b in (btn_add_dir, btn_add_win, btn_remove):
            btn_row.addWidget(b)
        layout.addLayout(btn_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_unique(self, path_str: str) -> None:
        s = str(path_str).strip()
        if not s:
            return
        norm = normalize_track_path(s).rstrip("\\") if is_unc_path(s) else os.path.normpath(s)
        for i in range(self.lst.count()):
            if self.lst.item(i).text().strip().lower() == norm.lower():
                return
        self.lst.addItem(norm)

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose Music Library Folder")
        if folder:
            self._add_unique(folder)

    def _on_add_windows_music(self) -> None:
        music_dir = Path.home() / "Music"
        self._add_unique(str(music_dir))

    def _on_remove(self) -> None:
        for item in self.lst.selectedItems():
            self.lst.takeItem(self.lst.row(item))

    def get_roots(self) -> list[str]:
        out = [self.lst.item(i).text().strip() for i in range(self.lst.count())]
        out = [r for r in out if r]
        return out if out else list(DEFAULT_LIBRARY_ROOTS)


class LibraryTable(QTableWidget):
    """Drag-and-drop SQLite music library table with right-click queue menu."""

    files_dropped = Signal(list)
    context_action = Signal(str, int)  # (action_key, row)

    def __init__(self) -> None:
        super().__init__(0, 6)
        self.setHorizontalHeaderLabels(["Title", "Artist", "Album", "Time", "Fmt", "Status"])
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(22)
        self.setAcceptDrops(True)
        self.setAlternatingRowColors(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)

        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(1, 160)
        self.setColumnWidth(2, 160)
        self.setColumnWidth(3, 66)
        self.setColumnWidth(4, 64)
        self.setColumnWidth(5, 92)

    def apply_scale(self, m: dict[str, int]) -> None:
        self.verticalHeader().setDefaultSectionSize(m["table_row_h"])
        self.setColumnWidth(1, m["col_artist_w"])
        self.setColumnWidth(2, m["col_album_w"])
        self.setColumnWidth(3, m["col_time_w"])
        self.setColumnWidth(4, m["col_fmt_w"])
        self.setColumnWidth(5, m["col_status_w"])

    def _on_context_menu(self, pos) -> None:
        row = self.rowAt(pos.y())
        if row < 0:
            return
        self.selectRow(row)
        menu = QMenu(self)
        act_play = menu.addAction("Play Now")
        act_next = menu.addAction("Queue Next (Up Next)")
        act_add = menu.addAction("Add to Queue")
        menu.addSeparator()
        act_files = menu.addAction("Add Files...")
        chosen = menu.exec(self.viewport().mapToGlobal(pos))
        if chosen == act_play:
            self.context_action.emit("play", row)
        elif chosen == act_next:
            self.context_action.emit("queue_next", row)
        elif chosen == act_add:
            self.context_action.emit("queue_end", row)
        elif chosen == act_files:
            self.context_action.emit("add_files", row)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()


class PlaylistTable(LibraryTable):
    """Backwards-compatible alias for LibraryTable."""
