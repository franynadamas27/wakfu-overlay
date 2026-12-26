"""Main window: sidebar plus one page per section."""

from __future__ import annotations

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
    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.setWindowTitle("Wakfu Combat Insights")
        self.resize(1280, 820)
        self.summary = SummaryPage(controller)
        self.live = LivePage(controller)
        self.history = HistoryPage(controller)
        self.compare = ComparePage(controller)
        self.players = PlayersPage(controller)
        self.globals = GlobalPage(controller)
        self.settings = SettingsPage(controller)
        self.diagnostics = DiagnosticsPage(controller)
        pages: tuple[tuple[str, Page], ...] = (
            (tr("Resumen"), self.summary),
            (tr("Combate actual"), self.live),
            (tr("Historial"), self.history),
            (tr("Comparador"), self.compare),
            (tr("Jugadores"), self.players),
            (tr("Estadísticas globales"), self.globals),
            (tr("Configuración"), self.settings),
            (tr("Diagnóstico de datos"), self.diagnostics),
        )
        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(220)
        self.sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        for name, page in pages:
            self.sidebar.addItem(name)
            self.stack.addWidget(page)
        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.setCurrentRow(0)
        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.history.open_requested.connect(lambda: self.show_page(self.summary))
        self.history.compare_requested.connect(self._compare)

    def show_page(self, page: QWidget | None = None) -> None:
        if page is not None:
            self.sidebar.setCurrentRow(self.stack.indexOf(page))
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def _compare(self, ids: list[str]) -> None:
        self.compare.compare(ids)
        self.show_page(self.compare)

    def closeEvent(self, event: QCloseEvent) -> None:
        # The overlay and the tray icon keep running.
        event.ignore()
        self.hide()
