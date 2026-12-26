"""Render every view with simulated fights, for the documentation and for visual checks.

Usage: uv run python scripts/screenshots.py OUTPUT_DIR
Uses a temporary data folder, so it never touches the real history.
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path


def main() -> None:
    out = Path(sys.argv[1])
    theme = sys.argv[2] if len(sys.argv) > 2 else "dark"
    out.mkdir(parents=True, exist_ok=True)
    os.environ["WCI_DATA_DIR"] = tempfile.mkdtemp(prefix="wci-shots-")

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QApplication

    from wakfu_insights.__main__ import Application
    from wakfu_insights.analytics.engine import Metric
    from wakfu_insights.application.settings import Settings, SettingsStore
    from wakfu_insights.presentation.dashboard.history import ComparePage, GlobalPage
    from wakfu_insights.simulation.generator import demo_combat

    SettingsStore().save(Settings(theme=theme))
    qt = QApplication([])
    app = Application(qt)
    controller = app.controller
    now = datetime(2026, 12, 20, 21, 0)
    for index in range(14):
        combat = demo_combat(index, now - timedelta(days=5 * index), 5 + index % 5)
        controller.repository.save(combat, ["build A" if index % 2 else "build B"])
    controller.history_changed.emit()

    def settle() -> None:
        for _ in range(8):
            qt.processEvents()

    controller.start_demo()
    assert controller.replay
    controller.replay.advance(170)
    controller.replay.playing = False
    controller.stats_changed.emit()
    controller.select(controller.replay.combat)
    window = app.dashboard
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    window.page(GlobalPage).simulated.setChecked(True)
    window.page(ComparePage).compare([s.id for s in controller.repository.list()[:3]])
    pages = (
        "summary",
        "live",
        "history",
        "compare",
        "players",
        "globals",
        "settings",
        "diagnostics",
    )
    for index, name in enumerate(pages):
        window.sidebar.setCurrentRow(index)
        settle()
        window.grab().save(str(out / f"{name}.png"))
        page = window.stack.currentWidget()
        content = page.widget() if hasattr(page, "widget") else None
        if content is not None and content.height() > window.height():
            content.grab().save(str(out / f"{name}_full.png"))
    settings = controller.settings
    settings.animations = False
    app.overlay.panels[0].apply_settings()
    for metric in (Metric.DAMAGE, Metric.RESISTANCE):
        panel = app.overlay.panels[0]
        panel.set_metric(metric)
        settle()
        panel.grab().save(str(out / f"overlay_{metric.value}.png"))
    assert controller.engine
    app.overlay.popup.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    name = controller.engine.ranking(Metric.DAMAGE)[0].name
    app.overlay.popup.show_player(controller.engine, name, QPoint(100, 100))
    settle()
    app.overlay.popup.grab().save(str(out / "popup.png"))
    app.shutdown()


if __name__ == "__main__":
    main()
