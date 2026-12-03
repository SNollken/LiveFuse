"""Reusable UI widgets."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .theme import STATE_COLORS, TOKENS


def _state_color(state: str | None, ok: bool | None) -> str:
    if state:
        key = str(state).strip().lower()
        if key in STATE_COLORS:
            return STATE_COLORS[key]
    if ok is True:
        return TOKENS["success"]
    if ok is False:
        return TOKENS["danger"]
    return TOKENS["muted"]


class Card(QFrame):
    def __init__(self, title: str = "", subtitle: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setProperty("card", True)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(16, 14, 16, 14)
        self.v.setSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setProperty("h2", True)
        self.title_label.setVisible(bool(title))
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setProperty("muted", True)
        self.subtitle_label.setVisible(bool(subtitle))
        head.addWidget(self.title_label)
        head.addWidget(self.subtitle_label)
        self.v.addLayout(head)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)
        self.title_label.setVisible(bool(title))

    def set_subtitle(self, subtitle: str) -> None:
        self.subtitle_label.setText(subtitle)
        self.subtitle_label.setVisible(bool(subtitle))


class StatusPill(QLabel):
    def __init__(self, text: str = "unknown", ok: bool | None = None, parent: QWidget | None = None, state: str | None = None):
        super().__init__(text, parent)
        self.setObjectName("StatusPill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state(text, ok, state)

    def set_state(self, text: str, ok: bool | None = None, state: str | None = None) -> None:
        self.setText(text)
        color = _state_color(state, ok)
        self.setToolTip(text)
        self.setStyleSheet(
            f"#StatusPill {{ color: {color}; border-color: {color}; background: {TOKENS['surface']}; }}"
        )


class MetricTile(QFrame):
    def __init__(self, label: str, value: str = "-", state: str = "muted", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("MetricTile")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(2)
        self.label = QLabel(label)
        self.label.setProperty("kind", "metric-label")
        self.value = QLabel(value)
        self.value.setProperty("kind", "metric-value")
        self.value.setProperty("state", state)
        lay.addWidget(self.label)
        lay.addWidget(self.value)

    def set_value(self, value: str, state: str | None = None) -> None:
        self.value.setText(value)
        if state is not None:
            self.value.setProperty("state", state)
            self.value.style().unpolish(self.value)
            self.value.style().polish(self.value)
            self.value.update()


def make_nav_button(text: str, key: str) -> QPushButton:
    btn = QPushButton(text)
    btn.setProperty("nav", True)
    btn.setCheckable(True)
    btn.setObjectName(f"nav_{key}")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def hline() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setStyleSheet("color: #303030;")
    return line


def labeled_row(label: str, widget: QWidget) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lab = QLabel(label)
    lab.setProperty("muted", True)
    lay.addWidget(lab)
    lay.addStretch(1)
    lay.addWidget(widget)
    return w


class PresetCard(QFrame):
    def __init__(self, preset: dict, on_add, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("PresetCard")
        self.setProperty("card", True)
        self.preset = preset
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        cat = QLabel(str(preset.get("category", "Preset")))
        cat.setProperty("muted", True)
        title = QLabel(str(preset.get("title", "Preset")))
        title.setProperty("h2", True)
        desc = QLabel(str(preset.get("description", "")))
        desc.setWordWrap(True)
        desc.setProperty("muted", True)
        btn = QPushButton("+ Adicionar")
        btn.setProperty("variant", "ghost")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda: on_add(preset))
        lay.addWidget(cat)
        lay.addWidget(title)
        lay.addWidget(desc, 1)
        lay.addWidget(btn, alignment=Qt.AlignmentFlag.AlignLeft)
