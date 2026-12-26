"""Main window: sidebar plus one page per section."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QMainWindow, QStackedWidget, QWidget

from wakfu_insights.i18n import tr
from wakfu_insights.presentation.controller import AppController

from .analysis import LivePage, PlayersPage, SummaryPage
from .common import Page
from .history import ComparePage, GlobalPage, HistoryPage
from .system import DiagnosticsPage, SettingsPage


class Dashboard(QMainWindow):
    """Pages are built the first time they are opened, to keep memory low."""

    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller
        self.setWindowTitle("Wakfu Combat Insights")
        self.resize(1280, 820)
        self.factories: tuple[tuple[str, Callable[[AppController], Page]], ...] = (
            (tr("Resumen"), SummaryPage),
            (tr("Combate actual"), LivePage),
            (tr("Historial"), HistoryPage),
            (tr("Comparador"), ComparePage),
            (tr("Jugadores"), PlayersPage),
            (tr("Estadísticas globales"), GlobalPage),
            (tr("Configuración"), SettingsPage),
            (tr("Diagnóstico de datos"), DiagnosticsPage),
        )
        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(220)
        self.sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.pages: dict[object, Page] = {}
        for name, _ in self.factories:
            self.sidebar.addItem(name)
        self.sidebar.currentRowChanged.connect(self._open_row)
        self.sidebar.setCurrentRow(0)
        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

    def page[P: Page](self, kind: type[P]) -> P:
        page = self.pages.get(kind)
        if page is None:
            page = self.pages[kind] = kind(self.controller)  # type: ignore[arg-type]
            self.stack.addWidget(page)
            if isinstance(page, HistoryPage):
                page.open_requested.connect(lambda: self.show_page(SummaryPage))
                page.replay_requested.connect(lambda: self.show_page(LivePage))
                page.compare_requested.connect(self._compare)
        return cast(P, page)

    def _open_row(self, row: int) -> None:
        kind = cast(type[Page], self.factories[row][1])
        self.stack.setCurrentWidget(self.page(kind))

    def show_page(self, kind: type[Page] | None = None) -> None:
        if kind is not None:
            kinds = [factory for _, factory in self.factories]
            self.sidebar.setCurrentRow(kinds.index(kind))
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def _compare(self, ids: list[str]) -> None:
        self.page(ComparePage).compare(ids)
        self.show_page(ComparePage)

    def closeEvent(self, event: QCloseEvent) -> None:
        # The overlay and the tray icon keep running.
        event.ignore()
        self.hide()
