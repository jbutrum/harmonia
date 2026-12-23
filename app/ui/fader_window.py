"""Non-modal mixer view for the existing visualizer slider controls."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QScrollArea, QSlider, QVBoxLayout, QWidget


class FaderWindow(QDialog):
    """Mirror existing sliders without duplicating their state or handlers."""

    def __init__(
        self,
        parent: QWidget,
        controls: list[tuple[str, QSlider, Callable[[int], str]]],
        scale: float,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Harmonia - Visualizer Faders")
        self.setModal(False)
        self._sources: dict[QObject, QSlider] = {}
        self._readouts: dict[QObject, tuple[QLabel, Callable[[int], str]]] = {}
        self.faders: dict[str, QSlider] = {}
        self._strips: list[QWidget] = []

        layout = QVBoxLayout(self)
        note = QLabel("Visualizer faders - changes are shared with the main controls.")
        note.setWordWrap(True)
        layout.addWidget(note)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        strips = QHBoxLayout(content)
        strips.setAlignment(Qt.AlignmentFlag.AlignLeft)
        for name, source, formatter in controls:
            strip = QWidget()
            column = QVBoxLayout(strip)
            title = QLabel(name)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title.setWordWrap(True)
            value = QLabel()
            value.setObjectName("valReadout")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fader = QSlider(Qt.Orientation.Vertical)
            fader.setAccessibleName(name)
            fader.setToolTip(source.toolTip() or name)
            fader.setRange(source.minimum(), source.maximum())
            fader.setSingleStep(source.singleStep())
            fader.setPageStep(source.pageStep())
            fader.setValue(source.value())
            fader.setEnabled(source.isEnabled())
            value.setText(formatter(source.value()))
            fader.valueChanged.connect(source.setValue)
            source.valueChanged.connect(fader.setValue)
            source.valueChanged.connect(lambda v, label=value, fmt=formatter: label.setText(fmt(v)))
            source.rangeChanged.connect(fader.setRange)
            source.installEventFilter(self)
            self._sources[source] = fader
            self._readouts[source] = (value, formatter)
            self.faders[name] = fader
            self._strips.append(strip)
            column.addWidget(title)
            column.addWidget(value)
            column.addWidget(fader, 1, Qt.AlignmentFlag.AlignHCenter)
            strips.addWidget(strip)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        self.apply_scale(scale)
        self.resize(900, 440)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.EnabledChange and watched in self._sources:
            source = watched
            if isinstance(source, QSlider):
                self._sources[source].setEnabled(source.isEnabled())
                label, formatter = self._readouts[source]
                label.setText(formatter(source.value()))
        return super().eventFilter(watched, event)

    def apply_scale(self, scale: float) -> None:
        for strip in self._strips:
            strip.setMinimumWidth(int(round(90 * scale)))
        for fader in self.faders.values():
            fader.setMinimumHeight(int(round(190 * scale)))
