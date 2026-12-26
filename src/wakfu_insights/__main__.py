"""Entry point."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

import pyqtgraph as pg
from PySide6.QtGui import QAction
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from wakfu_insights import __version__
from wakfu_insights.application.settings import SettingsStore, data_dir
from wakfu_insights.i18n import set_language, tr
from wakfu_insights.presentation.controller import AppController
from wakfu_insights.presentation.dashboard.window import Dashboard
from wakfu_insights.presentation.overlay.manager import OverlayManager
from wakfu_insights.presentation.themes.theme import stylesheet
from wakfu_insights.presentation.widgets.icons import icon
from wakfu_insights.storage.repository import CombatRepository

_INSTANCE = "wakfu-combat-insights"


def _configure_logging() -> None:
    handler = RotatingFileHandler(
        data_dir() / "app.log", maxBytes=500_000, backupCount=1, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s"
    )
    sys.excepthook = lambda *error: logging.critical("unhandled error", exc_info=error)


class Application:
    """Builds and connects everything; kept apart from ``main`` so tests can use it."""

    def __init__(self, qt: QApplication) -> None:
        self.qt = qt
        repository = CombatRepository(data_dir() / "history.db")
        store = SettingsStore()
        settings = store.load()
        set_language(settings.language)
        self.controller = AppController(repository, store)
        repository.apply_retention(settings.keep_days)
        pg.setConfigOptions(antialias=True)
        qt.setStyleSheet(stylesheet(self.controller.theme, settings.font_size))
        app_icon = icon("app", self.controller.theme["accent"], 32)
        qt.setWindowIcon(app_icon)
        self.dashboard = Dashboard(self.controller)
        self.overlay = OverlayManager(self.controller)
        self.overlay.dashboard_requested.connect(self.open_dashboard)
        self.overlay.settings_requested.connect(
            lambda: self.dashboard.show_page(self.dashboard.settings)
        )
        self.dashboard.settings.show_failed_hotkeys(self.overlay.failed_hotkeys)
        self._hotkeys = (settings.hotkey_toggle, settings.hotkey_click_through)
        self.controller.settings_changed.connect(self._settings_changed)
        self._build_tray(app_icon)

    def _build_tray(self, app_icon) -> None:  # type: ignore[no-untyped-def]
        self.tray = QSystemTrayIcon(app_icon)
        self.tray.setToolTip("Wakfu Combat Insights")
        self.menu = QMenu()
        self.show_overlay = QAction(tr("Mostrar overlay"), self.menu, checkable=True)
        self.show_overlay.setChecked(self.overlay.visible)
        self.show_overlay.toggled.connect(self.overlay.set_visible)
        self.overlay.visibility_changed.connect(self.show_overlay.setChecked)
        self.pass_clicks = QAction(tr("Dejar pasar los clics"), self.menu, checkable=True)
        self.pass_clicks.toggled.connect(self.overlay.set_click_through)
        self.overlay.click_through_changed.connect(self.pass_clicks.setChecked)
        self.menu.addAction(tr("Abrir dashboard"), self.open_dashboard)
        self.menu.addAction(self.show_overlay)
        self.menu.addAction(self.pass_clicks)
        self.menu.addAction(tr("Iniciar demostración"), self.controller.start_demo)
        self.menu.addSeparator()
        self.menu.addAction(tr("Salir"), self.qt.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(
            lambda reason: (
                self.open_dashboard()
                if reason is QSystemTrayIcon.ActivationReason.DoubleClick
                else None
            )
        )
        self.tray.show()

    def open_dashboard(self) -> None:
        self.dashboard.show_page()

    def _settings_changed(self) -> None:
        settings = self.controller.settings
        wanted = (settings.hotkey_toggle, settings.hotkey_click_through)
        if wanted != self._hotkeys:
            self._hotkeys = wanted
            self.overlay.register_hotkeys()
            self.dashboard.settings.show_failed_hotkeys(self.overlay.failed_hotkeys)

    def shutdown(self) -> None:
        self.overlay.shutdown()
        self.tray.hide()
        self.controller.shutdown()
        self.controller.repository.close()


def _already_running() -> bool:
    socket = QLocalSocket()
    socket.connectToServer(_INSTANCE)
    return socket.waitForConnected(200)


def main() -> int:
    parser = argparse.ArgumentParser(prog="wakfu-insights")
    parser.add_argument("--demo", action="store_true", help="play a simulated fight")
    parser.add_argument("--tray", action="store_true", help="start without the dashboard")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=__version__)
    arguments = parser.parse_args()
    if sys.stderr is None:  # windowed executable
        sys.stderr = open(os.devnull, "w")  # noqa: SIM115
    _configure_logging()
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("Wakfu Combat Insights")
    qt.setQuitOnLastWindowClosed(False)
    if arguments.smoke_test:
        application = Application(qt)
        application.controller.start_demo()
        qt.processEvents()
        application.shutdown()
        return 0
    if _already_running():
        return 0  # the running instance brings its dashboard to the front
    server = QLocalServer()
    QLocalServer.removeServer(_INSTANCE)
    server.listen(_INSTANCE)
    application = Application(qt)
    server.newConnection.connect(application.open_dashboard)
    if not arguments.tray:
        application.dashboard.show()
    application.controller.start_source()
    if arguments.demo:
        application.controller.start_demo()
        application.dashboard.show_page(application.dashboard.live)
    code = qt.exec()
    application.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
