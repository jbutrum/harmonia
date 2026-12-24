"""Standalone library browser; playback and persistence stay with the host.

Construct ``LibraryBrowser(library, parent=None, cover_art=None)`` where library
provides ``query_tracks()`` and cover_art, if supplied, maps a track to a QIcon,
QPixmap, image path, or None. Call refresh() after the index changes and connect
the request signals to the existing player/queue. No files are written here.
play_requested emits (track, displayed_tracks); queue signals emit lists in
display order. clear_queue_requested has no arguments.

export_state()/import_state() exchange JSON-serializable UI state. The host owns
storage and should keep the window instance alive when toggling its visibility.
"""

from __future__ import annotations

import base64
import ntpath
from typing import Any, Callable

from PySide6.QtCore import QAbstractTableModel, QByteArray, QModelIndex, QSize, Qt, QSortFilterProxyModel, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListView, QListWidget, QListWidgetItem, QMenu, QPushButton, QSplitter,
    QStackedWidget, QTableView, QVBoxLayout, QWidget,
)


_COLUMNS = (
    ("Title", "title"), ("Artist", "artist"), ("Album", "album"),
    ("Genre", "genre"), ("Track", "track_no"), ("Time", "duration_sec"),
    ("Format", "format"), ("Status", "status"),
)
_UNKNOWN = "(Unknown)"


def _text(track: object, field: str) -> str:
    value = getattr(track, field, "")
    if field == "title" and not value:
        value = ntpath.splitext(ntpath.basename(str(getattr(track, "path", "") or "")))[0]
    return str(value or "").strip()


def _facet(track: object, field: str) -> str:
    return _text(track, field) or _UNKNOWN


def _folder(track: object) -> str:
    path = str(getattr(track, "path", "") or "").replace("/", "\\")
    return ntpath.dirname(path).rstrip("\\") or str(getattr(track, "root_path", "") or "")


def _number(track: object, field: str) -> float:
    try:
        return float(getattr(track, field, 0) or 0)
    except (TypeError, ValueError):
        return 0.0


class _TrackModel(QAbstractTableModel):
    def __init__(self, cover_art: Callable[[object], Any] | None, parent: QWidget) -> None:
        super().__init__(parent)
        self.tracks: list[object] = []
        self.cover_art = cover_art
        self._icons: dict[int, QIcon] = {}

    def set_tracks(self, tracks: list[object]) -> None:
        self.beginResetModel()
        self.tracks = tracks
        self._icons.clear()
        self.endResetModel()

    def invalidate_icons(self) -> None:
        self._icons.clear()
        if self.tracks:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self.tracks) - 1, 0),
                [Qt.ItemDataRole.DecorationRole],
            )

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.tracks)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(_COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return _COLUMNS[section][0] if 0 <= section < len(_COLUMNS) else None
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self.tracks):
            return None
        track = self.tracks[index.row()]
        field = _COLUMNS[index.column()][1]
        if role == Qt.ItemDataRole.UserRole:
            if field in ("track_no", "duration_sec"):
                return _number(track, field)
            if field == "status":
                return self._status(track).casefold()
            return _text(track, field).casefold()
        if role == Qt.ItemDataRole.DecorationRole and index.column() == 0 and self.cover_art:
            row = index.row()
            if row not in self._icons:
                try:
                    image = self.cover_art(track)
                    if isinstance(image, QIcon):
                        icon = image
                    elif isinstance(image, QPixmap):
                        icon = QIcon(image)
                    elif image:
                        icon = QIcon(str(image))
                    else:
                        icon = QIcon()
                except Exception:
                    icon = QIcon()
                self._icons[row] = icon
            return self._icons[row]
        if role == Qt.ItemDataRole.ToolTipRole:
            return str(getattr(track, "path", "") or "")
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if field == "duration_sec":
            seconds = max(0, int(_number(track, field)))
            return f"{seconds // 60}:{seconds % 60:02d}" if seconds else "--:--"
        if field == "track_no":
            value = int(_number(track, field))
            return str(value) if value else ""
        if field == "status":
            return self._status(track)
        return _text(track, field)

    @staticmethod
    def _status(track: object) -> str:
        if not getattr(track, "available", True):
            return "Offline"
        if not getattr(track, "supported", True):
            return "Unsupported"
        return "Ready"


class LibraryBrowser(QWidget):
    """Independent window exposing track requests instead of touching playback."""

    play_requested = Signal(object, object)
    queue_next_requested = Signal(object)
    queue_end_requested = Signal(object)
    clear_queue_requested = Signal()

    def __init__(
        self, library: object, parent: QWidget | None = None,
        cover_art: Callable[[object], Any] | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.library = library
        self._tracks: list[object] = []
        self._updating = False
        self.setWindowTitle("Music Library Browser")
        self.resize(1100, 720)

        self.sidebar = QListWidget()
        self.sidebar.setMaximumWidth(230)
        for label, key in (
            ("All Music", "all_music"),
            ("Has Lyrics (LRC)", "has_lrc"),
            ("Recently Added", "recent_added"),
            ("Recently Played", "recent_played"),
            ("Most Played", "most_played"),
            ("Folders", "folders"),
            ("Playlists", "playlists"),
        ):
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.sidebar.addItem(item)
        self.sidebar.setCurrentRow(0)
        self.sidebar.currentItemChanged.connect(self._sidebar_changed)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, artist, album, genre or path")
        self.smart_view = QComboBox()
        for label, key in (("All tracks", "all"), ("Available", "available"),
                           ("Offline", "offline"), ("Unsupported", "unsupported")):
            self.smart_view.addItem(label, key)
        self.folder = QComboBox()
        self.folder.addItem("All folders", "")
        self.view_mode = QComboBox()
        self.view_mode.addItem("List", "list")
        self.view_mode.addItem("Grid", "grid")
        self.lrc_only = QCheckBox("Has Lyrics (LRC)")
        self.lrc_only.toggled.connect(self._lrc_toggle_changed)
        toolbar = QHBoxLayout()
        for widget in (self.search, self.smart_view, self.folder, self.view_mode, self.lrc_only):
            toolbar.addWidget(widget)

        self.facets: dict[str, QListWidget] = {}
        filters = QSplitter()
        for field in ("genre", "artist", "album"):
            box = QWidget()
            layout = QVBoxLayout(box)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(QLabel(field.title()))
            choices = QListWidget()
            choices.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            choices.itemSelectionChanged.connect(self._filters_changed)
            layout.addWidget(choices)
            filters.addWidget(box)
            self.facets[field] = choices

        self.model = _TrackModel(cover_art, self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.verticalHeader().hide()
        self.table.doubleClicked.connect(self._play_index)
        self.grid = QListView()
        self.grid.setModel(self.proxy)
        self.grid.setModelColumn(0)
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.grid.setIconSize(QSize(96, 96))
        self.grid.setGridSize(QSize(140, 140))
        self.grid.setWordWrap(True)
        self.grid.doubleClicked.connect(self._play_index)
        self.views = QStackedWidget()
        self.views.addWidget(self.table)
        self.views.addWidget(self.grid)
        for view in (self.table, self.grid):
            view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            view.customContextMenuRequested.connect(lambda pos, v=view: self._context_menu(v, pos))

        self.count = QLabel()
        actions = QHBoxLayout()
        for label, callback in (
            ("Play", self.play_selected), ("Play Next", self.queue_next),
            ("Add to Queue", self.queue_end), ("Clear Queue", self.clear_queue_requested.emit),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            actions.addWidget(button)
        actions.addStretch()
        actions.addWidget(self.count)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(filters)
        splitter.addWidget(self.views)
        splitter.setStretchFactor(1, 1)

        horizontal = QSplitter(Qt.Orientation.Horizontal)
        self.horizontal_splitter = horizontal
        horizontal.addWidget(self.sidebar)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addLayout(toolbar)
        right_layout.addWidget(splitter)
        right_layout.addLayout(actions)
        horizontal.addWidget(right)
        horizontal.setSizes([180, 920])

        layout = QVBoxLayout(self)
        layout.addWidget(horizontal)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Return"), self.table, activated=self.play_selected)
        QShortcut(QKeySequence("Enter"), self.table, activated=self.play_selected)
        QShortcut(QKeySequence("Alt+Return"), self.table, activated=self.queue_end)
        QShortcut(QKeySequence("Alt+Enter"), self.table, activated=self.queue_end)
        QShortcut(QKeySequence("Shift+Q"), self, activated=self.queue_end)
        self.search.textChanged.connect(self._filters_changed)
        self.smart_view.currentIndexChanged.connect(self._filters_changed)
        self.folder.currentIndexChanged.connect(self._filters_changed)
        self.view_mode.currentIndexChanged.connect(self._view_changed)
        self.table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
        self.refresh()

    def _lrc_toggle_changed(self, checked: bool) -> None:
        if checked:
            for row in range(self.sidebar.count()):
                item = self.sidebar.item(row)
                if item.data(Qt.ItemDataRole.UserRole) == "has_lrc":
                    self.sidebar.setCurrentItem(item)
                    break
        else:
            item = self.sidebar.currentItem()
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == "has_lrc":
                self.sidebar.setCurrentRow(0)
        self._filters_changed()

    def _sidebar_changed(self, current: QListWidgetItem, _previous: QListWidgetItem) -> None:
        if current is not None and current.data(Qt.ItemDataRole.UserRole) == "has_lrc":
            self.lrc_only.blockSignals(True)
            self.lrc_only.setChecked(True)
            self.lrc_only.blockSignals(False)
        self._filters_changed()

    def _focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def toggle(self) -> None:
        """Show or hide the existing window without destroying its state."""
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()

    def refresh(self) -> None:
        """Reload the index; call on the GUI thread after a library scan."""
        self._tracks = list(self.library.query_tracks())
        selected_folder = self.folder.currentData()
        self.folder.blockSignals(True)
        self.folder.clear()
        self.folder.addItem("All folders", "")
        folders = sorted({_folder(track) for track in self._tracks} - {""}, key=str.casefold)
        for folder in folders:
            self.folder.addItem(folder, folder)
        index = self.folder.findData(selected_folder)
        self.folder.setCurrentIndex(max(0, index))
        self.folder.blockSignals(False)
        self._filters_changed()

    def _filters_changed(self, *_args: object) -> None:
        if self._updating:
            return
        self._updating = True
        try:
            query = self.search.text().strip().casefold()
            folder = self.folder.currentData()
            smart = self.smart_view.currentData()
            sidebar_key = "all_music"
            item = self.sidebar.currentItem()
            if item is not None:
                sidebar_key = str(item.data(Qt.ItemDataRole.UserRole) or "all_music")
            tracks = []
            for track in self._tracks:
                if query and not any(query in _text(track, field).casefold()
                                     for field in ("title", "artist", "album", "genre", "path")):
                    continue
                if folder and _folder(track).casefold() != str(folder).casefold():
                    continue
                available = bool(getattr(track, "available", True))
                supported = bool(getattr(track, "supported", True))
                if ((smart == "available" and not available)
                        or (smart == "offline" and available)
                        or (smart == "unsupported" and supported)):
                    continue
                if self.lrc_only.isChecked() or sidebar_key == "has_lrc":
                    if not bool(getattr(track, "has_lyrics", False)):
                        continue
                if sidebar_key == "recent_added":
                    pass
                tracks.append(track)
            if sidebar_key == "recent_added":
                tracks = sorted(tracks, key=lambda t: float(getattr(t, "mtime", 0) or 0), reverse=True)[:100]
            elif sidebar_key == "recent_played":
                tracks = sorted(tracks, key=lambda t: float(getattr(t, "last_played", 0) or 0), reverse=True)
                tracks = [track for track in tracks if getattr(track, "last_played", None)]
            elif sidebar_key == "most_played":
                tracks = sorted(tracks, key=lambda t: int(getattr(t, "play_count", 0) or 0), reverse=True)
                tracks = [track for track in tracks if int(getattr(track, "play_count", 0) or 0) > 0]
            for field, choices in self.facets.items():
                selected = {item.text() for item in choices.selectedItems()}
                values = sorted({_facet(track, field) for track in tracks}, key=str.casefold)
                choices.setUpdatesEnabled(False)
                try:
                    choices.clear()
                    choices.addItems(values)
                    if selected:
                        for idx in range(choices.count()):
                            it = choices.item(idx)
                            if it.text() in selected:
                                it.setSelected(True)
                finally:
                    choices.setUpdatesEnabled(True)
                selected &= set(values)
                if selected:
                    tracks = [track for track in tracks if _facet(track, field) in selected]
            self.model.set_tracks(tracks)
            self.count.setText(f"{len(tracks)} tracks")
        finally:
            self._updating = False

    def _view_changed(self, *_args: object) -> None:
        self.views.setCurrentIndex(1 if self.view_mode.currentData() == "grid" else 0)

    def displayed_tracks(self) -> list[object]:
        return [self.model.tracks[self.proxy.mapToSource(self.proxy.index(row, 0)).row()]
                for row in range(self.proxy.rowCount())]

    def selected_tracks(self) -> list[object]:
        selection = self.views.currentWidget().selectionModel()
        rows = sorted({index.row() for index in selection.selectedIndexes()})
        displayed = self.displayed_tracks()
        return [displayed[row] for row in rows if 0 <= row < len(displayed)]

    def _play_index(self, index: QModelIndex) -> None:
        displayed = self.displayed_tracks()
        if 0 <= index.row() < len(displayed):
            self.play_requested.emit(displayed[index.row()], displayed)

    def play_selected(self) -> None:
        tracks = self.selected_tracks()
        if tracks:
            self.play_requested.emit(tracks[0], self.displayed_tracks())

    def queue_next(self) -> None:
        tracks = self.selected_tracks()
        if tracks:
            self.queue_next_requested.emit(tracks)

    def queue_end(self) -> None:
        tracks = self.selected_tracks()
        if tracks:
            self.queue_end_requested.emit(tracks)

    def _context_menu(self, view: QAbstractItemView, pos: Any) -> None:
        if not view.indexAt(pos).isValid():
            return
        menu = QMenu(self)
        menu.addAction("Play", self.play_selected)
        menu.addAction("Play Next", self.queue_next)
        menu.addAction("Add to Queue", self.queue_end)
        menu.exec(view.viewport().mapToGlobal(pos))

    def export_state(self) -> dict[str, Any]:
        """Return JSON-compatible geometry, filters, sort, and display settings."""
        header = self.table.horizontalHeader()
        return {
            "geometry": bytes(self.saveGeometry().toBase64()).decode("ascii"),
            "search": self.search.text(), "smart_view": self.smart_view.currentData(),
            "folder": self.folder.currentData(), "view_mode": self.view_mode.currentData(),
            "lrc_only": self.lrc_only.isChecked(),
            "sidebar_key": self.sidebar.currentItem().data(Qt.ItemDataRole.UserRole)
            if self.sidebar.currentItem() is not None else "all_music",
            "horizontal_sizes": self.horizontal_splitter.sizes(),
            "facets": {field: [item.text() for item in widget.selectedItems()]
                       for field, widget in self.facets.items()},
            "sort_column": header.sortIndicatorSection(),
            "sort_descending": header.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder,
        }

    def import_state(self, state: dict[str, Any]) -> None:
        """Restore previously exported UI state; unknown choices are ignored."""
        if not isinstance(state, dict):
            return
        geometry = state.get("geometry")
        if isinstance(geometry, str):
            try:
                data = base64.b64decode(geometry, validate=True)
                self.restoreGeometry(QByteArray(data))
            except (ValueError, TypeError):
                pass
        self._updating = True
        try:
            self.search.setText(str(state.get("search", "") or ""))
            for combo, key in ((self.smart_view, "smart_view"), (self.folder, "folder"),
                               (self.view_mode, "view_mode")):
                idx = combo.findData(state.get(key))
                combo.setCurrentIndex(idx if idx >= 0 else 0)
            for widget in self.facets.values():
                widget.clearSelection()
            sidebar_key = str(state.get("sidebar_key", "all_music") or "all_music")
            for row in range(self.sidebar.count()):
                item = self.sidebar.item(row)
                if item.data(Qt.ItemDataRole.UserRole) == sidebar_key:
                    self.sidebar.setCurrentRow(row)
                    break
            self.lrc_only.setChecked(bool(state.get("lrc_only", False)))
            sizes = state.get("horizontal_sizes")
            if isinstance(sizes, list) and len(sizes) == 2:
                self.horizontal_splitter.setSizes([int(sizes[0]), int(sizes[1])])
        finally:
            self._updating = False
        self._filters_changed()
        facets = state.get("facets")
        if isinstance(facets, dict):
            for field, widget in self.facets.items():
                values = facets.get(field, [])
                if not isinstance(values, list):
                    continue
                self._updating = True
                try:
                    for row in range(widget.count()):
                        item = widget.item(row)
                        item.setSelected(item.text() in values)
                finally:
                    self._updating = False
                self._filters_changed()
        column = state.get("sort_column", 1)
        if not isinstance(column, int) or not 0 <= column < len(_COLUMNS):
            column = 1
        order = Qt.SortOrder.DescendingOrder if state.get("sort_descending") is True else Qt.SortOrder.AscendingOrder
        self.table.sortByColumn(column, order)
        self._view_changed()
