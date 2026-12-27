"""Drives the real widgets on the offscreen platform."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from wakfu_insights import i18n
from wakfu_insights.__main__ import Application
from wakfu_insights.analytics.engine import Metric
from wakfu_insights.application.settings import Settings, SettingsStore
from wakfu_insights.domain.models import Combat
from wakfu_insights.presentation.dashboard.analysis import LivePage, PlayersPage, SummaryPage
from wakfu_insights.presentation.dashboard.history import (
    ComparePage,
    ExportDialog,
    GlobalPage,
    HistoryPage,
)
from wakfu_insights.presentation.dashboard.monster_picker import MonsterPicker
from wakfu_insights.presentation.dashboard.support_tab import ShareBar
from wakfu_insights.presentation.dashboard.system import DiagnosticsPage, SettingsPage
from wakfu_insights.presentation.widgets.bar_list import BarItem, BarList
from wakfu_insights.simulation.generator import BOSS, PANDAWA, XELOR, YOPUKA, DemoFight, demo_combat


@pytest.fixture
def app(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Application]:
    monkeypatch.setenv("WCI_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    log = tmp_path / "wakfu.log"
    log.write_text("", encoding="utf-8")
    SettingsStore().save(Settings(log_path=str(log), animations=False, refresh_ms=50))
    application = Application(qapp)
    yield application
    application.shutdown()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    i18n.set_language("es")


def fill(app: Application, count: int = 3) -> list[Combat]:
    combats = [demo_combat(i, datetime(2026, 1, 1 + i, 20), 4 + i) for i in range(count)]
    for combat in combats:
        app.controller.repository.save(combat)
    app.controller.history_changed.emit()
    return combats


def test_live_log_reaches_overlay_and_history(app: Application, qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    controller, panel = app.controller, app.overlay.panels[0]
    controller.start_source()
    qtbot.waitUntil(lambda: controller.report.state is not None, timeout=3000)
    lines = DemoFight(seed=2, rounds=2, start=datetime.now().replace(microsecond=0)).lines()
    log = tmp_path / "wakfu.log"
    half = len(lines) // 2
    with log.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines[:half]) + "\n")
    qtbot.waitUntil(lambda: len(panel.bars.keys()) >= 5, timeout=3000)
    assert controller.repository.list() == []
    with log.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines[half:]) + "\n")
    qtbot.waitUntil(lambda: len(controller.repository.list()) == 1, timeout=3000)
    qtbot.waitUntil(lambda: controller.selected is not None, timeout=3000)
    saved = controller.repository.list()[0]
    assert controller.selected is not None
    assert saved.damage == controller.selected.total(Metric.DAMAGE)


def test_demo_updates_panel_and_popup(app: Application, qtbot) -> None:  # type: ignore[no-untyped-def]
    app.controller.start_demo()
    replay = app.controller.replay
    assert replay
    replay.advance(100)
    app.controller.stats_changed.emit()
    panel = app.overlay.panels[0]
    ranking = replay.engine.ranking(Metric.DAMAGE)
    assert panel.bars.keys()[:2] == [r.name for r in ranking[:2]]
    assert panel.status.text() == "SIMULADO"
    panel.player_clicked.emit(ranking[0].name, panel.pos())
    assert app.overlay.popup.isVisible()
    app.overlay.popup.hide()


def test_panels_are_added_removed_and_remembered(app: Application) -> None:
    first = app.overlay.panels[0]
    second = app.overlay.add_panel(first)
    assert second.current_metric is not first.current_metric
    second.move(210, 220)
    second.resize(400, 300)
    second.set_metric(Metric.HEALING)
    app.controller.store.save(app.controller.settings)
    saved = SettingsStore().load().panels[1]
    assert (saved.x, saved.y, saved.width, saved.height) == (210, 220, 400, 300)
    assert saved.metric == Metric.HEALING.value
    app.overlay.remove_panel(second)
    app.overlay.remove_panel(first)  # the last one stays
    assert len(app.overlay.panels) == len(app.controller.settings.panels) == 1


def test_overlay_visibility_and_tray_stay_in_step(app: Application) -> None:
    app.show_overlay.setChecked(False)
    assert not app.overlay.panels[0].isVisible()
    app.overlay.set_visible(True)
    assert app.show_overlay.isChecked()
    app.pass_clicks.setChecked(True)
    assert app.overlay.panels[0].click_through


def test_pages_with_and_without_data(app: Application, qapp: QApplication) -> None:
    window = app.dashboard
    window.show()
    for row in range(8):
        window.sidebar.setCurrentRow(row)
        qapp.processEvents()
    app.controller.select(fill(app)[0])
    for row in range(8):
        window.sidebar.setCurrentRow(row)
        qapp.processEvents()
    kinds = (SummaryPage, LivePage, HistoryPage, ComparePage, PlayersPage, GlobalPage,
             SettingsPage, DiagnosticsPage)  # fmt: skip
    assert set(window.pages) == set(kinds)
    assert window.page(SummaryPage).heading.text() == "Coloso de Práctica"


def test_hidden_pages_catch_up_when_shown(app: Application, qapp: QApplication) -> None:
    window = app.dashboard
    page = window.page(HistoryPage)
    fill(app)
    assert page.table.rowCount() == 0
    window.show_page(HistoryPage)
    qapp.processEvents()
    assert page.table.rowCount() == 3


def test_history_actions(
    app: Application, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    fill(app)
    window = app.dashboard
    window.show_page(HistoryPage)
    page = window.page(HistoryPage)
    page.table.selectAll()
    assert page.buttons["compare"].isEnabled()
    assert not page.buttons["open"].isEnabled()
    page.buttons["favorite"].click()
    page.favorites.setChecked(True)
    assert page.table.rowCount() == 3
    page.text.setText("no existe")
    assert page.table.rowCount() == 0
    page.text.clear()

    page.table.selectAll()
    page.buttons["compare"].click()
    compare = window.page(ComparePage)
    assert window.stack.currentWidget() is compare
    assert compare.table.columnCount() == 4
    assert "simulados" in compare.warnings.text()

    window.show_page(HistoryPage)
    page.table.selectRow(0)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    page.buttons["delete"].click()
    assert len(app.controller.repository.list()) == 3
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    page.buttons["delete"].click()
    assert len(app.controller.repository.list()) == 2


def test_export_dialog_writes_what_was_chosen(app: Application, tmp_path: Path) -> None:
    combat = demo_combat(1, datetime(2026, 1, 1, 20), 3)
    dialog = ExportDialog(app.controller, combat, app.dashboard)
    for box in dialog.formats.values():
        box.setChecked(True)
    for index in range(1, dialog.charts.count()):
        dialog.charts.item(index).setCheckState(Qt.CheckState.Unchecked)
    dialog.dpi.setValue(80)
    dialog.anonymous.setChecked(True)
    written = dialog.export(tmp_path / "out")
    assert len(written) == 6
    assert all(p.stat().st_size > 0 for p in written)


def test_global_page_shows_sample_size(app: Application, qapp: QApplication) -> None:
    fill(app)
    app.dashboard.show_page(GlobalPage)
    page = app.dashboard.page(GlobalPage)
    assert "0 combates" in page.sample.text()  # simulated fights are left out by default
    page.simulated.setChecked(True)
    assert "3 combates" in page.sample.text()
    assert "demasiado pequeña" in page.sample.text()
    page.group.setCurrentIndex(2)
    assert page.trend.chart is not None
    assert len(page.trend.chart.series[0].x) == 1


def test_diagnostics_can_be_shared(app: Application) -> None:
    text = app.dashboard.page(DiagnosticsPage).diagnostics()
    assert os.path.expanduser("~") not in text


def test_support_profile_editor(app: Application) -> None:
    combat = demo_combat(1, datetime(2026, 1, 1, 20), 3)
    app.controller.select(combat)
    page = app.dashboard.page(SettingsPage)
    item = page.profile.item(0, 1)
    name = page.profile.item(0, 0)
    assert item and name
    item.setText("350,5")
    page._save_profile()
    assert app.controller.settings.support_profile.base_damage_inflicted[name.text()] == 350.5


def test_choosing_the_monster_of_an_enemy(app: Application) -> None:
    app.controller.select(demo_combat(1, datetime(2026, 1, 1, 20), 3))
    page = app.dashboard.page(SettingsPage)
    rows = {page.profile.item(r, 0).text(): r for r in range(page.profile.rowCount())}
    page.profile.setCurrentCell(rows[BOSS], 0)
    assert page.pick_monster.isEnabled()
    page.profile.setCurrentCell(rows[XELOR], 0)
    assert not page.pick_monster.isEnabled()

    picker = MonsterPicker(BOSS, None)
    picker.search.setText("northern guard")
    visible = [r for r in range(picker.list.count()) if not picker.list.item(r).isHidden()]
    assert len(visible) == 1
    picker.list.setCurrentRow(visible[0])
    assert picker.chosen() == "Northern Guard"
    picker.search.setText("tofu")
    assert picker.chosen() == ""

    page.set_monster(BOSS, "Northern Guard")
    assert "Northern Guard" in page.profile.item(rows[BOSS], 2).text()
    assert app.controller.settings.support_profile.monster[BOSS] == "Northern Guard"


def test_support_tab_explains_each_character(app: Application) -> None:
    app.controller.select(demo_combat(1, datetime(2026, 1, 1, 20), 3))
    app.dashboard.show_page(SummaryPage)
    tab = app.dashboard.page(SummaryPage).support
    text = " ".join(w.text() for w in tab.findChildren(QLabel))
    assert YOPUKA in text and PANDAWA in text
    assert "por bajar resistencias" in text and "por subir sus daños infligidos" in text
    assert tab.findChildren(ShareBar)


def test_chart_tooltip_hide_and_export(app: Application, tmp_path: Path) -> None:
    app.controller.select(demo_combat(1, datetime(2026, 1, 1, 20), 3))
    app.dashboard.show_page(SummaryPage)
    view = app.dashboard.page(SummaryPage).views[1]
    assert view.chart
    first = view.chart.series[0].name
    from PySide6.QtCore import QPointF

    found = view._describe(QPointF(30, 0))
    assert found and first in found[1]
    view._toggle(first, False)
    found = view._describe(QPointF(30, 0))
    assert found and first not in found[1]
    for kind in ("png", "svg"):
        view.export(tmp_path / f"c.{kind}")
        assert (tmp_path / f"c.{kind}").stat().st_size > 1000


@pytest.mark.parametrize("language", ["en", "fr"])
def test_other_languages(language: str, app: Application) -> None:
    i18n.set_language(language)
    assert i18n.tr("Historial") != "Historial"


def test_bar_list_orders_and_limits(qtbot) -> None:  # type: ignore[no-untyped-def]
    bars = BarList()
    bars.max_rows = 2
    bars.set_items([BarItem(k, v, "", "#fff") for k, v in (("a", 1), ("b", 3), ("c", 2))])
    assert bars.keys() == ["b", "c"]
    bars.set_items([BarItem(k, 1, "", "#fff") for k in ("a", "b", "c")])
    assert bars.keys() == ["b", "c"]  # ties do not reshuffle


def test_ui_stays_fast_with_a_long_fight(app: Application) -> None:
    combat = demo_combat(1, datetime(2026, 1, 1, 20), 60)
    begin = time.perf_counter()
    app.controller.select(combat)
    assert time.perf_counter() - begin < 2
