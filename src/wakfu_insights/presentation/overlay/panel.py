"""One floating meter. Several can be open, each with its own metric and geometry."""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QGuiApplication,
    QMouseEvent,
    QMoveEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizeGrip,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wakfu_insights.analytics.engine import ADDITIVE, Metric, StatsEngine
from wakfu_insights.application.settings import PanelSettings
from wakfu_insights.domain.events import Origin, Team
from wakfu_insights.domain.models import CombatState
from wakfu_insights.i18n import tr
from wakfu_insights.ingestion.source import SourceState
from wakfu_insights.platform.windows import set_click_through
from wakfu_insights.presentation import labels
from wakfu_insights.presentation.controller import AppController
from wakfu_insights.presentation.themes.theme import OTHER
from wakfu_insights.presentation.widgets.bar_list import BarItem, BarList, apply_colors
from wakfu_insights.presentation.widgets.icons import icon

_MIN = QSize(210, 90)


class OverlayPanel(QWidget):
    player_clicked = Signal(str, QPoint)
    dashboard_requested = Signal()
    settings_requested = Signal()
    hide_requested = Signal()
    add_requested = Signal()
    remove_requested = Signal(object)

    def __init__(self, controller: AppController, config: PanelSettings) -> None:
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        super().__init__(None, flags)
        self.controller = controller
        self.config = config
        self.click_through = False
        self._drag: QPoint | None = None
        self._ready = False
        self._previous: StatsEngine | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMinimumSize(_MIN)
        self.setWindowTitle("Wakfu Combat Insights")

        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        self.title = QToolButton()
        self.title.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.title.setToolTip(tr("Cambiar métrica"))
        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self._fill_menu)
        self.title.setMenu(self.menu)
        self.clock = QLabel()
        self.history = self._button("history", tr("Combate actual o anterior"), self._history_menu)
        self.dashboard = self._button("chart", tr("Abrir dashboard"), self.dashboard_requested.emit)
        self.options = self._button("settings", tr("Opciones"), self._options_menu)
        self.minimize = self._button(
            "minimize", tr("Ocultar en la bandeja"), self.hide_requested.emit
        )
        header = QHBoxLayout()
        header.setSpacing(4)
        header.addWidget(self.dot)
        header.addWidget(self.title)
        header.addStretch()
        header.addWidget(self.clock)
        for button in (self.history, self.dashboard, self.options, self.minimize):
            header.addWidget(button)

        self.bars = BarList()
        self.bars.clicked.connect(
            lambda name: self.player_clicked.emit(name, self.mapToGlobal(QPoint(self.width(), 0)))
        )
        self.empty = QLabel()
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.total = QLabel()
        self.status = QLabel()
        self.grip = QSizeGrip(self)
        self.footer = QWidget()
        footer = QHBoxLayout(self.footer)
        footer.setContentsMargins(0, 0, 0, 0)
        footer.addWidget(self.total)
        footer.addStretch()
        footer.addWidget(self.status)
        footer.addWidget(self.grip, 0, Qt.AlignmentFlag.AlignBottom)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 8, 6)
        layout.setSpacing(6)
        layout.addLayout(header)
        layout.addWidget(self.bars, 1)
        layout.addWidget(self.empty, 1)
        layout.addWidget(self.footer)

        self.resize(config.width, config.height)
        self.move(self._on_screen(QPoint(config.x, config.y)))
        self._ready = True
        controller.stats_changed.connect(self.refresh)
        controller.live_combat_changed.connect(self.refresh)
        controller.source_changed.connect(self.refresh)
        controller.settings_changed.connect(self.apply_settings)
        self.apply_settings()

    def _button(self, name: str, tip: str, action) -> QToolButton:  # type: ignore[no-untyped-def]
        button = QToolButton()
        button.setProperty("icon_name", name)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.clicked.connect(lambda: action())
        return button

    @property
    def current_metric(self) -> Metric:
        try:
            return Metric(self.config.metric)
        except ValueError:
            return Metric.DAMAGE

    # -- appearance ---------------------------------------------------------------

    def apply_settings(self) -> None:
        theme, settings = self.controller.theme, self.controller.settings
        t = theme.tokens
        size = min(14, max(12, settings.font_size - 1))
        self.setStyleSheet(
            f"* {{ font-size: {size}px; color: {t['text']}; }}"
            "QLabel { background: transparent; }"
            "QToolButton { background: transparent; border: none; padding: 2px; }"
            f"QToolButton:hover {{ background: {t['raised']}; border-radius: 4px; }}"
            "QToolButton::menu-indicator { image: none; }"
        )
        self.title.setStyleSheet("font-weight: 600;")
        muted = f"color: {t['muted']};"
        for label in (self.clock, self.status, self.empty):
            label.setStyleSheet(muted)
        for button in (self.history, self.dashboard, self.options, self.minimize):
            button.setIcon(icon(button.property("icon_name"), t["muted"], 14))
        self.bars.animated = settings.animations
        self.bars.max_rows = settings.overlay_max_rows
        self.bars.row_height = size + 10
        apply_colors(self.bars, t["text"], t["muted"], t["raised"])
        self.grip.setVisible(not settings.overlay_locked)
        self.footer.setVisible(not self.config.compact)
        self.refresh()
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background = QColor(self.controller.theme["background"])
        background.setAlphaF(self.controller.settings.overlay_opacity)
        painter.setBrush(background)
        painter.setPen(QColor(self.controller.theme["border"]))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)

    # -- content ------------------------------------------------------------------

    @property
    def engine(self) -> StatsEngine | None:
        return self._previous or self.controller.engine

    def refresh(self) -> None:
        engine, metric = self.engine, self.current_metric
        theme = self.controller.theme
        self.title.setText(labels.metric_short_name(metric))
        active = engine is not None and engine.combat.state is CombatState.ACTIVE
        dot = theme["accent"] if active else theme["border"]
        self.dot.setStyleSheet(f"background: {dot}; border-radius: 4px;")
        self._refresh_status(engine)
        if engine is None or not engine.combat.events:
            self.clock.clear()
            self.total.clear()
            self._show_empty(tr("Esperando combate"))
            self.bars.set_items([])
            return
        self.clock.setText(f"R{engine.combat.rounds} · {labels.clock(engine.elapsed)}")
        if not engine.available(metric):
            self.bars.set_items([])
            self.total.clear()
            self._show_empty(tr("No disponible: el registro no contiene los datos necesarios."))
            return
        self.empty.hide()
        self.bars.show()
        settings = self.controller.settings
        rows = engine.ranking(metric, merge_summons=settings.merge_summons)
        if settings.show_enemies:
            rows += engine.ranking(metric, Team.ENEMY, settings.merge_summons)
        colors = self.controller.colors(engine.combat)
        self.bars.set_items(
            [
                BarItem(
                    key=row.name,
                    value=row.value,
                    text=labels.short(row.value),
                    color=colors.get(row.name, OTHER),
                    share="" if row.share is None else f"{row.share * 100:.0f} %",
                    detail=f"{row.name}{f' · {row.class_name}' if row.class_name else ''}: "
                    f"{labels.number(row.value)} {labels.metric_unit(metric)}",
                )
                for row in rows
            ]
        )
        if metric in ADDITIVE:
            total = labels.number(engine.total(metric))
            self.total.setText(tr("Equipo: {total}", total=total))
        else:
            self.total.clear()

    def _show_empty(self, text: str) -> None:
        self.empty.setText(text)
        self.empty.show()
        self.bars.hide()

    def _refresh_status(self, engine: StatsEngine | None) -> None:
        state = self.controller.report.state
        if engine and engine.combat.origin is Origin.SIMULATED:
            text = tr("SIMULADO")
        elif self._previous:
            text = tr("Combate anterior")
        elif engine and "no_roster" in engine.combat.warnings:
            text = tr("Datos parciales")
        elif state in (SourceState.RECEIVING, SourceState.WAITING, SourceState.CONNECTED):
            text = ""
        else:
            text = labels.source_state_name(state)
        self.status.setText(text)

    # -- menus --------------------------------------------------------------------

    def _fill_menu(self) -> None:
        self.menu.clear()
        for metric in Metric:
            action = self.menu.addAction(labels.metric_name(metric))
            action.setCheckable(True)
            action.setChecked(metric is self.current_metric)
            if self.engine and not self.engine.available(metric):
                action.setEnabled(False)
                action.setText(f"{action.text()} — {tr('no disponible')}")
            action.triggered.connect(partial(self._pick, metric))

    def _pick(self, metric: Metric, _checked: bool = False) -> None:
        self.set_metric(metric)

    def set_metric(self, metric: Metric) -> None:
        self.config.metric = metric.value
        self.controller.save_settings(notify=False)
        self.refresh()

    def _history_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction(tr("Combate actual"), lambda: self.show_previous(None))
        menu.addSeparator()
        for summary in self.controller.repository.list()[:8]:
            text = f"{summary.started_at:%d/%m %H:%M} · {summary.title}"
            menu.addAction(text, partial(self.show_previous, summary.id))
        menu.exec(self.history.mapToGlobal(QPoint(0, self.history.height())))

    def show_previous(self, combat_id: str | None) -> None:
        if combat_id is None:
            self._previous = None
        else:
            combat = self.controller.repository.load(combat_id)
            self._previous = StatsEngine.replay(combat, profile=self.controller.profile_for(combat))
        self.refresh()

    def _options_menu(self) -> None:
        menu = QMenu(self)
        settings = self.controller.settings
        lock = menu.addAction(tr("Bloquear posición"))
        lock.setCheckable(True)
        lock.setChecked(settings.overlay_locked)
        lock.triggered.connect(self._set_locked)
        compact = menu.addAction(tr("Modo compacto"))
        compact.setCheckable(True)
        compact.setChecked(self.config.compact)
        compact.triggered.connect(self._set_compact)
        menu.addSeparator()
        menu.addAction(tr("Añadir panel"), self.add_requested.emit)
        close = menu.addAction(tr("Cerrar panel"), lambda: self.remove_requested.emit(self))
        close.setEnabled(len(settings.panels) > 1)
        menu.addSeparator()
        menu.addAction(tr("Iniciar combate manualmente"), self.controller.start_combat)
        menu.addAction(tr("Cerrar combate manualmente"), self.controller.close_combat)
        menu.addSeparator()
        menu.addAction(tr("Configuración"), self.settings_requested.emit)
        menu.exec(self.options.mapToGlobal(QPoint(0, self.options.height())))

    def _set_locked(self, locked: bool) -> None:
        self.controller.settings.overlay_locked = locked
        self.controller.save_settings()

    def _set_compact(self, compact: bool) -> None:
        self.config.compact = compact
        self.controller.save_settings()

    # -- window behaviour ---------------------------------------------------------

    def set_click_through(self, enabled: bool) -> None:
        self.click_through = enabled
        set_click_through(int(self.winId()), enabled)
        self.setWindowOpacity(0.92 if enabled else 1.0)

    @staticmethod
    def _on_screen(position: QPoint) -> QPoint:
        """Bring a panel back when its monitor is gone."""
        for screen in QGuiApplication.screens():
            if screen.availableGeometry().adjusted(-20, -20, -60, -40).contains(position):
                return position
        return QGuiApplication.primaryScreen().availableGeometry().topLeft() + QPoint(60, 120)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        left = event.button() is Qt.MouseButton.LeftButton
        if left and not self.controller.settings.overlay_locked:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag = None

    def moveEvent(self, _event: QMoveEvent) -> None:
        self._remember()

    def resizeEvent(self, _event: QResizeEvent) -> None:
        self._remember()

    def _remember(self) -> None:
        if self._ready:
            self.config.x, self.config.y = self.x(), self.y()
            self.config.width, self.config.height = self.width(), self.height()
            self.controller.save_settings(notify=False)

    def closeEvent(self, event: QCloseEvent) -> None:
        # Alt+F4 on the overlay hides it; the tray keeps the application alive.
        event.ignore()
        self.hide_requested.emit()
