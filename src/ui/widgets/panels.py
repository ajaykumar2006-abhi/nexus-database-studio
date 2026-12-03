"""Shared NEXUS UI atoms: panels, chips, metric tiles, empty states and toasts."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme


class Panel(QFrame):
    """White card surface used throughout the workstation."""

    def __init__(self, parent: QWidget | None = None, *, flat: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("PanelFlat" if flat else "Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

    def add_heading(self, text: str, *, trailing: QWidget | None = None) -> QLabel:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        label = QLabel(text.upper())
        label.setObjectName("SectionTitle")
        row.addWidget(label)
        row.addStretch(1)
        if trailing is not None:
            row.addWidget(trailing)
        self.layout().addLayout(row)
        return label


class Chip(QLabel):
    """Small status pill with a tone."""

    TONES = {
        "neutral": (theme.MUTED, "#F1EEE7", "#E4DFD4"),
        "indigo": (theme.INDIGO_DARK, theme.INDIGO_SOFT, "#D9D2F2"),
        "green": (theme.GREEN, theme.GREEN_SOFT, "#CBE7DB"),
        "amber": (theme.AMBER, theme.AMBER_SOFT, "#EEDCBB"),
        "red": (theme.RED, theme.RED_SOFT, "#EFC9CF"),
    }

    def __init__(self, text: str = "", tone: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(20)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        fg, bg, border = self.TONES.get(tone, self.TONES["neutral"])
        self.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {border};"
            "border-radius: 8px; padding: 1px 8px; font-size: 10px; font-weight: 600;"
        )

    def set_status(self, text: str, tone: str) -> None:
        self.setText(text)
        self.set_tone(tone)


class MetricTile(QFrame):
    """Compact KPI tile: label, value, note."""

    def __init__(self, label: str, value: str = "—", note: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelFlat")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)
        self._label = QLabel(label.upper())
        self._label.setObjectName("SectionTitle")
        self._value = QLabel(value)
        self._value.setObjectName("Metric")
        self._note = QLabel(note)
        self._note.setObjectName("Small")
        self._note.setWordWrap(True)
        layout.addWidget(self._label)
        layout.addWidget(self._value)
        layout.addWidget(self._note)

    def set_value(self, value: str, note: str | None = None) -> None:
        self._value.setText(value)
        if note is not None:
            self._note.setText(note)

    def set_note_tone(self, color: str) -> None:
        self._note.setStyleSheet(f"color: {color}; font-size: 11px; background: transparent;")


class EmptyState(QWidget):
    def __init__(self, title: str, message: str = "", glyph: str = "◇", action: QPushButton | None = None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 30, 24, 30)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon = QLabel(glyph)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet("color: #B9B2A3; font-size: 26px; background: transparent;")
        heading = QLabel(title)
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.setStyleSheet(f"color: {theme.INK}; font-size: 13px; font-weight: 600; background: transparent;")
        body = QLabel(message)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setWordWrap(True)
        body.setObjectName("Muted")
        layout.addWidget(icon)
        layout.addWidget(heading)
        layout.addWidget(body)
        if action is not None:
            layout.addSpacing(6)
            layout.addWidget(action, 0, Qt.AlignmentFlag.AlignCenter)

    def set_message(self, title: str, message: str) -> None:
        labels = self.findChildren(QLabel)
        if len(labels) >= 3:
            labels[1].setText(title)
            labels[2].setText(message)


class ValueBars(QWidget):
    """Horizontal bar chart for category counts."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: list[tuple[str, float]] = []
        self._color = theme.INDIGO
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_data(self, data: list[tuple[str, float]], color: str = theme.INDIGO) -> None:
        self._data = list(data)
        self._color = color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self._data:
            painter.setPen(QColor(theme.MUTED))
            painter.setFont(theme.ui_font(11))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No values to display")
            painter.end()
            return
        peak = max((value for _, value in self._data), default=1.0) or 1.0
        rows = len(self._data)
        row_h = max(14.0, min(26.0, (self.height() - 6) / rows))
        label_w = min(150.0, self.width() * 0.38)
        painter.setFont(theme.ui_font(10))
        for index, (label, value) in enumerate(self._data):
            y = index * row_h + 2
            text = label if len(label) <= 22 else label[:21] + "…"
            painter.setPen(QColor(theme.INK_SOFT))
            painter.drawText(0, int(y + row_h - 6), int(label_w - 8), int(row_h), Qt.AlignmentFlag.AlignLeft, text)
            bar_w = (self.width() - label_w - 48) * (value / peak)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.BORDER_SOFT))
            painter.drawRoundedRect(int(label_w), int(y + 3), int(self.width() - label_w - 48), int(row_h - 8), 2, 2)
            painter.setBrush(QColor(self._color))
            painter.drawRoundedRect(int(label_w), int(y + 3), max(2, int(bar_w)), int(row_h - 8), 2, 2)
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(
                int(self.width() - 44), int(y + row_h - 6), 44, int(row_h), Qt.AlignmentFlag.AlignRight, f"{value:,.0f}"
            )
        painter.end()


class Histogram(QWidget):
    """Vertical histogram used by the analytics screen."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: list[tuple[str, float]] = []
        self.setMinimumHeight(110)

    def set_data(self, data: list[tuple[str, float]]) -> None:
        self._data = list(data)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self._data:
            painter.setPen(QColor(theme.MUTED))
            painter.setFont(theme.ui_font(11))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Choose a numeric column to see its distribution")
            painter.end()
            return
        peak = max((value for _, value in self._data), default=1.0) or 1.0
        count = len(self._data)
        slot = self.width() / count
        width = max(4.0, slot * 0.66)
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.drawLine(0, self.height() - 20, self.width(), self.height() - 20)
        for index, (label, value) in enumerate(self._data):
            height = (self.height() - 30) * (value / peak)
            x = slot * index + (slot - width) / 2
            y = self.height() - 20 - height
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.INDIGO))
            painter.drawRect(int(x), int(y), int(width), int(max(1.0, height)))
            # Draw a label only when there is room for it, otherwise every
            # other one, so narrow bins never produce overlapping text.
            painter.setFont(theme.mono_font(8))
            label_width = painter.fontMetrics().horizontalAdvance(label)
            if count <= 14 and slot >= label_width + 6:
                painter.setPen(QColor(theme.MUTED))
                painter.drawText(
                    int(slot * index), self.height() - 16, int(slot), 14, Qt.AlignmentFlag.AlignCenter, label
                )
        painter.end()


class Toast(QFrame):
    """Bottom-right transient notification."""

    def __init__(self, parent: QWidget, message: str, tone: str = "indigo", timeout_ms: int = 3600) -> None:
        super().__init__(parent)
        fg, bg, border = Chip.TONES.get(tone, Chip.TONES["indigo"])
        self.setStyleSheet(
            f"QFrame {{ background-color: {theme.WHITE}; border: 1px solid {border}; border-left: 3px solid {fg};"
            " border-radius: 4px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 14, 8)
        label = QLabel(message)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {theme.INK}; font-size: 12px; background: transparent; border: none;")
        layout.addWidget(label)
        self.setMaximumWidth(420)
        self.adjustSize()
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._fade = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade.setDuration(160)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.Type.OutQuad)
        QTimer.singleShot(timeout_ms, self._dismiss)

    def present(self, offset: int = 0) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.adjustSize()
        x = parent.width() - self.width() - 22
        y = parent.height() - self.height() - 40 - offset
        self.move(max(0, x), y)
        self.show()
        self.raise_()
        self._fade.start()

    def _dismiss(self) -> None:
        self._fade.setStartValue(self._effect.opacity())
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self.deleteLater)
        self._fade.start()


class ToastHost:
    def __init__(self, parent: QWidget) -> None:
        self._parent = parent
        self._active: list[Toast] = []

    def show(self, message: str, tone: str = "indigo") -> None:
        alive = []
        for toast in self._active:
            try:
                if toast.isVisible():
                    alive.append(toast)
            except RuntimeError:
                continue
        self._active = alive
        toast = Toast(self._parent, message, tone)
        toast.present(offset=len(self._active) * 52)
        self._active.append(toast)


class SectionRow(QWidget):
    """Heading with an optional right-aligned control row."""

    def __init__(self, title: str, hint: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        label = QLabel(title)
        label.setStyleSheet(f"color: {theme.INK}; font-size: 15px; font-weight: 600; background: transparent;")
        layout.addWidget(label)
        if hint:
            note = QLabel(hint)
            note.setObjectName("Small")
            layout.addWidget(note)
        layout.addStretch(1)


def mono_label(text: str, size: int = 11, color: str = theme.INK_SOFT) -> QLabel:
    label = QLabel(text)
    label.setFont(theme.mono_font(size))
    label.setStyleSheet(f"color: {color}; background: transparent;")
    return label


def heading_font(size: int = 13) -> QFont:
    return theme.ui_font(size, QFont.Weight.DemiBold)


def hline() -> QFrame:
    frame = QFrame()
    frame.setObjectName("Divider")
    frame.setFixedHeight(1)
    return frame


def make_button(text: str, *, primary: bool = False, icon: str | None = None, quiet: bool = False) -> QPushButton:
    button = QPushButton(text)
    if primary:
        button.setProperty("primary", "true")
    if quiet:
        button.setProperty("quiet", "true")
    if icon:
        button.setIcon(theme.make_icon(icon, theme.WHITE if primary else theme.INDIGO_DARK, 14))
    return button


def scroll_bar_space(widget: QWidget) -> QPoint:
    return widget.rect().bottomRight()


__all__ = [
    "Panel",
    "Chip",
    "MetricTile",
    "EmptyState",
    "ValueBars",
    "Histogram",
    "Toast",
    "ToastHost",
    "SectionRow",
    "mono_label",
    "heading_font",
    "hline",
    "make_button",
]
