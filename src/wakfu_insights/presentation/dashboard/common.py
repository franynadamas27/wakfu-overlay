"""Pieces shared by the dashboard pages."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt, SignalInstance
from PySide6.QtGui import QColor, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class SortItem(QTableWidgetItem):
    """Sorts by the raw value instead of the formatted text."""

    def __init__(self, text: str, key: float | str | None = None) -> None:
        super().__init__(text)
        self.key = text.casefold() if key is None else key
        if isinstance(key, int | float):
            self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, SortItem) and type(self.key) is type(other.key):
            return self.key < other.key  # type: ignore[operator]
        return super().__lt__(other)


class Table(QTableWidget):
    def __init__(self, headers: Sequence[str], multi: bool = False, sortable: bool = True) -> None:
        super().__init__(0, len(headers))
        self._sortable = sortable
        self.setHorizontalHeaderLabels(list(headers))
        self.verticalHeader().hide()
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        mode = QAbstractItemView.SelectionMode
        self.setSelectionMode(mode.ExtendedSelection if multi else mode.SingleSelection)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setHighlightSections(False)
        header.setMinimumSectionSize(70)
        self.setSortingEnabled(sortable)

    def fill(
        self, rows: Sequence[Sequence[str | tuple[str, float]]], ids: Sequence[str] = ()
    ) -> None:
        """Cells are text, or (text, sort value) pairs."""
        self.setSortingEnabled(False)
        self.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                item = SortItem(cell) if isinstance(cell, str) else SortItem(*cell)
                if c == 0 and ids:
                    item.setData(Qt.ItemDataRole.UserRole, ids[r])
                self.setItem(r, c, item)
        self.setSortingEnabled(self._sortable)

    def selected_ids(self) -> list[str]:
        rows = sorted({index.row() for index in self.selectedIndexes()})
        return [str(item.data(Qt.ItemDataRole.UserRole)) for r in rows if (item := self.item(r, 0))]

    def tint(self, row: int, column: int, color: str) -> None:
        if item := self.item(row, column):
            item.setForeground(QColor(color))


class Page(QWidget):
    """Scrollable page with a title."""

    def __init__(self, title: str) -> None:
        super().__init__()
        self.setObjectName("page")
        self._stale: dict[Callable[[], None], None] = {}
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        content = QWidget()
        self.body = QVBoxLayout(content)
        self.body.setContentsMargins(24, 20, 24, 24)
        self.body.setSpacing(14)
        self.heading = label(title, "title")
        self.body.addWidget(self.heading)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)

    def update_on(self, action: Callable[[], None], *signals: SignalInstance) -> None:
        """Run ``action`` now and after each signal, but only do the work while visible."""

        def react() -> None:
            if self.isVisible():
                action()
            else:
                self._stale[action] = None

        for signal in signals:
            signal.connect(react)
        action()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        pending, self._stale = self._stale, {}
        for action in pending:
            action()


def label(text: str = "", kind: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(kind)
    widget.setWordWrap(wrap)
    return widget


class StatCard(QFrame):
    def __init__(self, title: str, color: str) -> None:
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        self.value = label("—", "kpi")
        self.note = label("", "muted")
        caption = label(title, "muted")
        caption.setStyleSheet(f"border-left: 3px solid {color}; padding-left: 6px;")
        layout.addWidget(caption)
        layout.addWidget(self.value)
        layout.addWidget(self.note)
        layout.addStretch()
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        # Let the row shrink with the window instead of forcing a horizontal scroll.
        caption.setMinimumWidth(60)
        caption.setToolTip(title)

    def set(self, value: str, note: str = "") -> None:
        self.value.setText(value)
        self.note.setText(note or " ")  # keeps every card the same height
