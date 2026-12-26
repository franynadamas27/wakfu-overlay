"""Connects ingestion, statistics and storage to the views.

A worker thread reads and parses. It hands over immutable events plus a copy of the
roster, so the GUI thread owns the statistics it displays.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from wakfu_insights.analytics.engine import StatsEngine
from wakfu_insights.analytics.support import SupportProfile
from wakfu_insights.application.settings import Settings, SettingsStore
from wakfu_insights.domain.events import CombatEvent, Origin
from wakfu_insights.domain.models import Combat
from wakfu_insights.ingestion.discovery import discover, resolve
from wakfu_insights.ingestion.source import LogSource, SourceState, import_log
from wakfu_insights.ingestion.tailer import Position
from wakfu_insights.presentation.themes.theme import Theme
from wakfu_insights.simulation.generator import demo_combat, demo_profile
from wakfu_insights.simulation.replay import ReplayController
from wakfu_insights.storage.repository import CombatRepository

_POLL_SECONDS = 0.1


@dataclass
class Batch:
    combat_id: str
    header: Combat  # without events
    events: list[CombatEvent]


@dataclass
class SourceReport:
    path: str = ""
    state: SourceState | None = None
    lines: int = 0
    records: int = 0
    parser: str = ""
    unknown: list[tuple[str, int]] = field(default_factory=list)
    position: tuple[int, int] | None = None


class LogWorker(QThread):
    batch = Signal(object)
    finished_combat = Signal(object)
    report = Signal(object)

    def __init__(self, source: LogSource, repository: CombatRepository | None) -> None:
        super().__init__()
        self._source = source
        self._repository = repository
        self._stop_event = threading.Event()
        self._close_requested = threading.Event()
        self._start_requested = threading.Event()
        self._pending: list[tuple[Combat, CombatEvent]] = []
        source.tracker.on_event = lambda combat, event: self._pending.append((combat, event))
        source.tracker.on_finished = self._finished

    def stop(self) -> None:
        self._stop_event.set()
        self.wait(5000)

    def request_close(self) -> None:
        self._close_requested.set()

    def request_start(self) -> None:
        self._start_requested.set()

    def run(self) -> None:
        reported: tuple[object, ...] = ()
        last_report = 0.0
        while not self._stop_event.is_set():
            self._source.poll()
            if self._close_requested.is_set():
                self._close_requested.clear()
                self._source.tracker.close(datetime.now())
            if self._start_requested.is_set():
                self._start_requested.clear()
                self._source.tracker.start_manually(datetime.now())
            self._flush()
            state = (self._source.state, self._source.pipeline.records)
            if (state != reported and time.monotonic() - last_report > 0.5) or not reported:
                reported, last_report = state, time.monotonic()
                self.report.emit(self._report())
            self._stop_event.wait(_POLL_SECONDS)
        self._source.tracker.close()
        self._flush()
        self.report.emit(self._report())

    def _flush(self) -> None:
        pending, self._pending = self._pending, []
        groups: dict[str, Batch] = {}
        for combat, event in pending:
            group = groups.get(combat.id)
            if group is None:
                header = combat.model_copy(
                    update={
                        "events": [],
                        "entities": {k: v.model_copy() for k, v in combat.entities.items()},
                        "warnings": list(combat.warnings),
                    }
                )
                group = groups[combat.id] = Batch(combat.id, header, [])
            group.events.append(event)
        for group in groups.values():
            self.batch.emit(group)

    def _finished(self, combat: Combat) -> None:
        self._flush()
        if self._repository is not None:
            self._repository.save(combat)
        self.finished_combat.emit(combat)

    def _report(self) -> SourceReport:
        source = self._source
        position = source.tailer.position
        return SourceReport(
            path=str(source.path),
            state=source.state,
            lines=source.pipeline.lines,
            records=source.pipeline.records,
            parser=source.pipeline.parser.id if source.pipeline.parser else "",
            unknown=source.pipeline.unknown_shapes.most_common(30),
            position=(position.file_id, position.offset) if position else None,
        )


class ImportWorker(QThread):
    done = Signal(int, int)

    def __init__(self, path: Path, repository: CombatRepository) -> None:
        super().__init__()
        self._path, self._repository = path, repository

    def run(self) -> None:
        combats = import_log(self._path)
        self.done.emit(len(combats), sum(self._repository.save(c) for c in combats))


class AppController(QObject):
    """Single source of truth for the views."""

    stats_changed = Signal()  # values of the live engine moved
    live_combat_changed = Signal()  # another combat is on screen
    selected_changed = Signal()  # combat opened in the analysis pages
    history_changed = Signal()
    source_changed = Signal()
    settings_changed = Signal()
    imported = Signal(int, int)
    hotkeys_changed = Signal()

    def __init__(self, repository: CombatRepository, store: SettingsStore) -> None:
        super().__init__()
        self.repository = repository
        self.store = store
        self.settings: Settings = store.load()
        self.theme = Theme(self.settings.theme, self.settings.colorblind)
        self.engine: StatsEngine | None = None
        self.selected: StatsEngine | None = None
        self.replay: ReplayController | None = None
        self.report = SourceReport()
        self.failed_hotkeys: list[str] = []
        self._worker: LogWorker | None = None
        self._importer: ImportWorker | None = None
        self._clock = time.monotonic()
        self._dirty = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(self.settings.refresh_ms)
        self._saver = QTimer(self)
        self._saver.setSingleShot(True)
        self._saver.setInterval(400)
        self._saver.timeout.connect(lambda: self.store.save(self.settings))

    # -- source -------------------------------------------------------------------

    def log_path(self) -> Path | None:
        if self.settings.log_path:
            chosen = Path(self.settings.log_path)
            return resolve(chosen) or chosen
        found = discover()
        return found[0] if found else None

    def start_source(self) -> None:
        self.stop_source()
        path = self.log_path()
        if path is None:
            self.report = SourceReport(state=SourceState.NOT_FOUND)
            self.source_changed.emit()
            return
        saved = self.settings.positions.get(str(path))
        resume = saved if saved and not self.settings.follow_from_end else None
        source = LogSource(
            path,
            position=Position(*resume) if resume else None,
            from_end=self.settings.follow_from_end,
        )
        self._worker = LogWorker(source, self.repository if self.settings.autosave else None)
        self._worker.batch.connect(self._on_batch)
        self._worker.finished_combat.connect(self._on_finished)
        self._worker.report.connect(self._on_report)
        self._worker.start()

    def stop_source(self) -> None:
        if self._worker:
            self._worker.stop()
            self._worker = None

    def close_combat(self) -> None:
        if self._worker:
            self._worker.request_close()

    def start_combat(self) -> None:
        if self._worker:
            self._worker.request_start()

    def import_file(self, path: Path) -> None:
        if self._importer and self._importer.isRunning():
            return
        self._importer = ImportWorker(path, self.repository)
        self._importer.done.connect(self._on_imported)
        self._importer.start()

    def _on_imported(self, found: int, added: int) -> None:
        self.history_changed.emit()
        self.imported.emit(found, added)

    def _on_report(self, report: SourceReport) -> None:
        self.report = report
        if report.position:
            self.settings.positions[report.path] = report.position
            self.save_settings(notify=False)
        self.source_changed.emit()

    def _on_batch(self, batch: Batch) -> None:
        if self.replay:
            return  # a replay is on screen; the live fight is still being saved
        if self.engine is None or self.engine.combat.id != batch.combat_id:
            self.engine = StatsEngine(batch.header, self.settings.support_profile)
            self.live_combat_changed.emit()
        combat = self.engine.combat
        combat.entities = batch.header.entities
        combat.rounds, combat.state = batch.header.rounds, batch.header.state
        for event in batch.events:
            combat.events.append(event)
            self.engine.consume(event)
        self._dirty = True

    def _on_finished(self, combat: Combat) -> None:
        if not self.replay:
            # Teams may have been settled at the end, so recompute from scratch once.
            self.engine = StatsEngine.replay(combat, profile=self.settings.support_profile)
            self._dirty = True
        self.select(combat)
        self.history_changed.emit()

    # -- replay -------------------------------------------------------------------

    def start_demo(self) -> None:
        self.start_replay(demo_combat())

    def start_replay(self, combat: Combat) -> None:
        self.replay = ReplayController(combat, self.profile_for(combat))
        self.replay.playing = True
        self._clock = time.monotonic()
        self._show_replay()

    def restart_replay(self) -> None:
        if self.replay:
            self.replay.restart()
            self._show_replay()

    def step_replay(self, whole_round: bool) -> None:
        if self.replay:
            if whole_round:
                self.replay.next_round()
            else:
                self.replay.next_event()
            self._dirty = True

    def stop_replay(self) -> None:
        self.replay = None
        self.engine = None
        self.live_combat_changed.emit()
        self.stats_changed.emit()

    def _show_replay(self) -> None:
        assert self.replay
        self.engine = self.replay.engine
        self.live_combat_changed.emit()
        self._dirty = True

    def _tick(self) -> None:
        """Coalesces any number of events into one repaint."""
        now = time.monotonic()
        elapsed, self._clock = now - self._clock, now
        if self.replay and self.replay.playing:
            if self.replay.advance(elapsed):
                self._dirty = True
            if self.replay.finished:
                self.select(self.replay.combat)
                self.stats_changed.emit()
        if self._dirty:
            self._dirty = False
            self.stats_changed.emit()

    # -- analysis -----------------------------------------------------------------

    def profile_for(self, combat: Combat) -> SupportProfile:
        if combat.origin is Origin.SIMULATED:
            return demo_profile()
        return self.settings.support_profile

    def select(self, combat: Combat) -> None:
        self.selected = StatsEngine.replay(combat, profile=self.profile_for(combat))
        self.selected_changed.emit()

    def open_combat(self, combat_id: str) -> None:
        self.select(self.repository.load(combat_id))

    def colors(self, combat: Combat) -> dict[str, str]:
        return self.theme.player_colors(combat, self.settings.player_colors)

    # -- settings -----------------------------------------------------------------

    def save_settings(self, notify: bool = True) -> None:
        self._saver.start()
        if notify:
            self.theme = Theme(self.settings.theme, self.settings.colorblind)
            self._timer.setInterval(self.settings.refresh_ms)
            self.settings_changed.emit()

    def shutdown(self) -> None:
        self._timer.stop()
        self.stop_source()
        if self._importer:
            self._importer.wait()
        self.store.save(self.settings)
