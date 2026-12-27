"""Owns every overlay window, the detail popup and the global hotkeys."""

from __future__ import annotations

from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QByteArray, QObject, QPoint, Qt, Signal
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.application.settings import PanelSettings
from wakfu_insights.i18n import tr
from wakfu_insights.platform import windows
from wakfu_insights.presentation import labels
from wakfu_insights.presentation.controller import AppController
from wakfu_insights.presentation.themes.theme import OTHER
from wakfu_insights.presentation.widgets.bar_list import BarItem, BarList, apply_colors

from .panel import OverlayPanel

_TOGGLE, _CLICK_THROUGH = 1, 2


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback) -> None:  # type: ignore[no-untyped-def]
        super().__init__()
        self._callback = callback

    def nativeEventFilter(
        self, event_type: QByteArray | bytes | bytearray | memoryview, message: int
    ) -> tuple[bool, int]:
        if bytes(event_type) == b"windows_generic_MSG":  # type: ignore[arg-type]
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == windows.WM_HOTKEY:
                self._callback(msg.wParam)
                return True, 0
        return False, 0


class PlayerPopup(QWidget):
    """Breakdown of one character, next to the panel that was clicked."""

    def __init__(self, controller: AppController) -> None:
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.controller = controller
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(340)
        self.body = QVBoxLayout(self)
        self.body.setSpacing(6)

    def show_player(self, engine: StatsEngine, name: str, at: QPoint) -> None:
        while item := self.body.takeAt(0):
            if widget := item.widget():
                widget.deleteLater()
        entity = engine.combat.entities.get(name)
        stats = engine.stats_for(name)
        color = self.controller.colors(engine.combat).get(name, OTHER)
        class_name = entity.class_name if entity else None
        self._label(f"{name}{f' · {class_name}' if class_name else ''}", "section")
        crit = f"{stats.crit_hits / stats.hits * 100:.0f} %" if stats.hits else "—"
        per_turn = engine.value(Metric.DAMAGE_PER_TURN, name)
        facts = [
            (labels.metric_name(Metric.DAMAGE), labels.number(stats.damage)),
            (labels.metric_name(Metric.DAMAGE_PER_TURN), labels.number(per_turn)),
            (tr("Mayor golpe"), labels.number(stats.max_hit)),
            (tr("Golpes críticos"), crit),
            (labels.metric_name(Metric.DAMAGE_TAKEN), labels.number(stats.taken)),
            (labels.metric_name(Metric.HEALING), labels.number(stats.healing)),
        ]
        self._label("\n".join(f"{key}: {value}" for key, value in facts), "")
        self._bars(tr("Hechizos"), stats.by_spell, color)
        self._bars(tr("Objetivos"), stats.by_target, color)
        rounds = {tr("Ronda {n}", n=n): v for n, v in sorted(stats.by_round.items())}
        self._bars(tr("Por ronda"), rounds, color, ordered=False)
        self.adjustSize()
        screen = QApplication.screenAt(at) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        x = min(at.x() + 8, area.right() - self.width())
        y = min(at.y(), area.bottom() - self.height())
        self.move(max(area.left(), x), max(area.top(), y))
        self.show()

    def _label(self, text: str, kind: str) -> None:
        label = QLabel(text)
        label.setObjectName(kind)
        self.body.addWidget(label)

    def _bars(self, title: str, values: dict[str, float], color: str, ordered: bool = True) -> None:
        items = [(k, v) for k, v in values.items() if v > 0]
        if not items:
            return
        if ordered:
            items.sort(key=lambda pair: -pair[1])
        self._label(title, "muted")
        bars = BarList(20)
        bars.animated = False
        bars.ranked = ordered
        theme = self.controller.theme
        apply_colors(bars, theme["text"], theme["muted"], theme["raised"])
        bars.set_items(
            [BarItem(labels.spell_name(k), v, labels.short(v), color) for k, v in items[:6]]
        )
        self.body.addWidget(bars)


class OverlayManager(QObject):
    dashboard_requested = Signal()
    settings_requested = Signal()
    visibility_changed = Signal(bool)
    click_through_changed = Signal(bool)

    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller
        self.panels: list[OverlayPanel] = []
        self.popup = PlayerPopup(controller)
        self.visible = False
        self.click_through = False
        self._filter = _HotkeyFilter(self._hotkey)
        for config in controller.settings.panels:
            self._create(config)
        app = QApplication.instance()
        assert app is not None
        app.installNativeEventFilter(self._filter)
        self.register_hotkeys()
        self.set_visible(controller.settings.overlay_visible)

    def _create(self, config: PanelSettings) -> OverlayPanel:
        panel = OverlayPanel(self.controller, config)
        panel.dashboard_requested.connect(self.dashboard_requested)
        panel.settings_requested.connect(self.settings_requested)
        panel.hide_requested.connect(lambda: self.set_visible(False))
        panel.add_requested.connect(lambda: self.add_panel(panel))
        panel.remove_requested.connect(self.remove_panel)
        panel.player_clicked.connect(
            lambda name, at: (
                self.popup.show_player(panel.engine, name, at) if panel.engine else None
            )
        )
        self.panels.append(panel)
        return panel

    def add_panel(self, near: OverlayPanel | None = None) -> OverlayPanel:
        used = {p.current_metric for p in self.panels}
        preferred = (Metric.DAMAGE, Metric.RESISTANCE, Metric.HEALING, Metric.ARMOR, *Metric)
        metric = next(m for m in (*preferred, Metric.DAMAGE) if m not in used or len(used) > 12)
        config = PanelSettings(metric=metric.value)
        if near:
            config.x, config.y = near.x() + 24, near.y() + 24
        self.controller.settings.panels.append(config)
        panel = self._create(config)
        panel.setVisible(self.visible)
        if self.click_through:
            panel.set_click_through(True)
        self.controller.save_settings(notify=False)
        return panel

    def remove_panel(self, panel: OverlayPanel) -> None:
        if len(self.panels) == 1:
            return
        self.panels.remove(panel)
        self.controller.settings.panels.remove(panel.config)
        panel.hide()
        panel.deleteLater()
        self.controller.save_settings(notify=False)

    def set_visible(self, visible: bool) -> None:
        self.visible = visible
        for panel in self.panels:
            panel.setVisible(visible)
            if visible:
                panel.set_click_through(self.click_through)
        self.controller.settings.overlay_visible = visible
        self.controller.save_settings(notify=False)
        self.visibility_changed.emit(visible)

    def set_click_through(self, enabled: bool) -> None:
        self.click_through = enabled
        for panel in self.panels:
            panel.set_click_through(enabled)
        self.click_through_changed.emit(enabled)

    def register_hotkeys(self) -> None:
        self.unregister_hotkeys()
        settings = self.controller.settings
        wanted = {_TOGGLE: settings.hotkey_toggle, _CLICK_THROUGH: settings.hotkey_click_through}
        self.controller.failed_hotkeys = [
            text for number, text in wanted.items() if not windows.register_hotkey(number, text)
        ]
        self.controller.hotkeys_changed.emit()

    @staticmethod
    def unregister_hotkeys() -> None:
        for number in (_TOGGLE, _CLICK_THROUGH):
            windows.unregister_hotkey(number)

    def _hotkey(self, number: int) -> None:
        if number == _TOGGLE:
            self.set_visible(not self.visible)
        elif number == _CLICK_THROUGH:
            self.set_click_through(not self.click_through)

    def shutdown(self) -> None:
        self.unregister_hotkeys()
        app = QApplication.instance()
        if app:
            app.removeNativeEventFilter(self._filter)
        for panel in self.panels:
            panel.hide()
            panel.deleteLater()
        self.popup.deleteLater()
