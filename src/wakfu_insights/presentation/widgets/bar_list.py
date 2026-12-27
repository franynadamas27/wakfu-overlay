"""Ranked horizontal bars with stable, animated reordering."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPalette
from PySide6.QtWidgets import QToolTip, QWidget

_EASE = 0.28
_FRAME_MS = 16


@dataclass(frozen=True, slots=True)
class BarItem:
    key: str
    value: float
    text: str
    color: str
    share: str = ""
    detail: str = ""


@dataclass
class _Shown:
    item: BarItem
    width: float  # fraction of the longest bar
    row: float


class BarList(QWidget):
    clicked = Signal(str)

    def __init__(self, row_height: int = 24, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row_height = row_height
        self.animated = True
        self.ranked = True  # False keeps the given order
        self.max_rows = 20
        self.text_color = "#E9EDF5"
        self.muted_color = "#96A2B5"
        self.track_color = "#232B38"
        self._shown: dict[str, _Shown] = {}
        self._order: list[str] = []
        self._timer = QTimer(self)
        self._timer.setInterval(_FRAME_MS)
        self._timer.timeout.connect(self._animate)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_items(self, items: Sequence[BarItem]) -> None:
        """Sorts by value. Ties keep their previous order to avoid flicker."""
        position = {key: i for i, key in enumerate(self._order)}
        ranked = list(items)
        if self.ranked:
            ranked.sort(key=lambda i: (-i.value, position.get(i.key, len(position))))
        ranked = ranked[: self.max_rows]
        top = max((i.value for i in ranked), default=0.0)
        self._order = [i.key for i in ranked]
        self._targets = {
            i.key: (i.value / top if top else 0.0, float(row)) for row, i in enumerate(ranked)
        }
        for i in ranked:
            width, row = self._targets[i.key]
            if shown := self._shown.get(i.key):
                shown.item = i
            else:
                self._shown[i.key] = _Shown(i, 0.0 if self.animated else width, row)
        self._shown = {key: self._shown[key] for key in self._order}
        self.setMinimumHeight(len(ranked) * self.row_height)
        if self.animated and self.isVisible():
            self._timer.start()
        else:
            self._settle()
        self.update()

    def keys(self) -> list[str]:
        return list(self._order)

    def _settle(self) -> None:
        for key, shown in self._shown.items():
            shown.width, shown.row = self._targets[key]
        self._timer.stop()

    def _animate(self) -> None:
        moving = False
        for key, shown in self._shown.items():
            width, row = self._targets[key]
            shown.width += (width - shown.width) * _EASE
            shown.row += (row - shown.row) * _EASE
            moving |= abs(width - shown.width) > 0.002 or abs(row - shown.row) > 0.01
        if not moving:
            self._settle()
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        text = QColor(self.text_color)
        for shown in self._shown.values():
            box = QRectF(0, shown.row * self.row_height + 1, self.width(), self.row_height - 2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(self.track_color))
            painter.drawRoundedRect(box, 4, 4)
            color = QColor(shown.item.color)
            fill = QRectF(box)
            fill.setWidth(max(3.0, box.width() * shown.width) if shown.item.value else 0)
            color.setAlphaF(0.42)  # keeps the text readable on any series colour
            painter.setBrush(color)
            painter.drawRoundedRect(fill, 4, 4)
            color.setAlphaF(1.0)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(box.x(), box.y(), 3, box.height()), 1.5, 1.5)

            painter.setPen(text)
            inner = box.adjusted(10, 0, -8, 0)
            right = inner
            metrics = painter.fontMetrics()
            if shown.item.share:
                painter.setPen(QColor(self.muted_color))
                painter.drawText(
                    right, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    shown.item.share,
                )  # fmt: skip
                right = right.adjusted(0, 0, -metrics.horizontalAdvance("100 %") - 8, 0)
            painter.setPen(text)
            painter.drawText(
                right, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, shown.item.text
            )
            left = right.adjusted(0, 0, -metrics.horizontalAdvance(shown.item.text) - 8, 0)
            name = metrics.elidedText(
                shown.item.key, Qt.TextElideMode.ElideRight, int(max(0, left.width()))
            )
            painter.drawText(left, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)
        painter.end()

    def _at(self, point: QPointF) -> BarItem | None:
        row = int(point.y() // self.row_height)
        return self._shown[self._order[row]].item if 0 <= row < len(self._order) else None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        item = self._at(event.position())
        if item and event.button() is Qt.MouseButton.LeftButton:
            self.clicked.emit(item.key)
        else:
            event.ignore()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        item = self._at(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if item else Qt.CursorShape.ArrowCursor)
        if item and item.detail:
            QToolTip.showText(event.globalPosition().toPoint(), item.detail, self)
        event.ignore()


def apply_colors(widget: BarList, text: str, muted: str, track: str) -> None:
    widget.text_color, widget.muted_color, widget.track_color = text, muted, track
    palette = widget.palette()
    palette.setColor(QPalette.ColorRole.WindowText, QColor(text))
    widget.setPalette(palette)
