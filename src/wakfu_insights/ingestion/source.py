"""One log source: tailer, parser, clock and tracker wired together."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from datetime import date, datetime
from enum import StrEnum
from itertools import batched
from pathlib import Path

from wakfu_insights.application.clock import LogClock, count_midnights
from wakfu_insights.application.tracker import CombatTracker, Listener
from wakfu_insights.domain.models import Combat, CombatState
from wakfu_insights.parsers import records as r
from wakfu_insights.parsers.registry import detect
from wakfu_insights.parsers.spanish import SpanishParser

from .tailer import LogTailer, Position, iter_lines

_FORMAT_SAMPLE = 400  # lines inspected before calling a format unknown


class SourceState(StrEnum):
    CONNECTED = "connected"
    WAITING = "waiting"
    RECEIVING = "receiving"
    NOT_FOUND = "not_found"
    UNKNOWN_FORMAT = "unknown_format"
    ERROR = "error"


class LinePipeline:
    """Raw lines in, tracked combats out. Shared by live reading and imports."""

    def __init__(self, tracker: CombatTracker, start: date) -> None:
        self.tracker = tracker
        self.parser: SpanishParser | None = None
        self.clock = LogClock(start)
        self.lines = 0
        self.records = 0
        # Shapes only, never raw text: see ``anonymize_shape``.
        self.unknown_shapes: Counter[str] = Counter()
        # The roster precedes the first line that reveals the language. Chat is not kept.
        self._early: list[str] = []

    def feed(self, lines: list[str]) -> int:
        self.lines += len(lines)
        if self.parser is None:
            self.parser = detect(lines)
            if self.parser is None:
                self._early += [x for x in lines if "[_FL_]" in x or "[FIGHT]" in x]
                return 0
        early, self._early = self._early, []
        count = 0
        for line in [*early, *lines]:
            parsed = self.parser.parse(line)
            if parsed is None:
                continue
            count += 1
            if isinstance(parsed.record, r.Unknown):
                self.unknown_shapes[parsed.record.shape] += 1
            self.tracker.feed(self.clock.stamp(parsed.at), parsed.record)
        self.records += count
        return count


class LogSource:
    """Live source. ``poll`` is meant to run on a worker thread."""

    def __init__(
        self,
        path: Path,
        on_event: Listener | None = None,
        on_finished: Callable[[Combat], None] | None = None,
        position: Position | None = None,
        from_end: bool = True,
    ) -> None:
        self.path = path
        self.tracker = CombatTracker(path.name, on_event=on_event, on_finished=on_finished)
        self.pipeline = LinePipeline(self.tracker, datetime.now().date())
        if path.is_file():
            # Existing content tells the language before the next fight starts.
            self.pipeline.parser = detect(iter_lines(path))
        self.tailer = LogTailer(path, position, from_end)
        self.state = SourceState.CONNECTED if path.exists() else SourceState.NOT_FOUND
        self.error: str | None = None

    def poll(self) -> int:
        try:
            lines = self.tailer.poll()
        except FileNotFoundError:
            self.state = SourceState.NOT_FOUND
            return 0
        except OSError as error:
            self.state, self.error = SourceState.ERROR, type(error).__name__
            return 0
        count = self.pipeline.feed(lines)
        if self.tracker.state in (CombatState.ACTIVE, CombatState.PREPARATION):
            self.state = SourceState.RECEIVING
        elif self.pipeline.parser is None and self.pipeline.lines > _FORMAT_SAMPLE:
            self.state = SourceState.UNKNOWN_FORMAT
        else:
            self.state = SourceState.WAITING
        return count


def with_backups(path: Path) -> list[Path]:
    """The log preceded by its rotated parts, oldest first."""
    backups = []
    for index in range(1, 100):
        backup = path.with_name(f"{path.name}.{index}")
        if not backup.is_file():
            break
        backups.append(backup)
    return [*reversed(backups), path]


def import_log(path: Path, batch: int = 2000) -> list[Combat]:
    """Read a finished log. The date comes from the file, since lines only have a time."""
    files = with_backups(path)

    def lines() -> Iterator[str]:
        for file in files:
            yield from iter_lines(file)

    parser = detect(lines())
    if parser is None:
        return []
    midnights = count_midnights(p.at for line in lines() if (p := parser.parse(line)))
    last_day = date.fromtimestamp(path.stat().st_mtime)
    start = date.fromordinal(last_day.toordinal() - midnights)
    combats: list[Combat] = []
    tracker = CombatTracker(path.name, on_finished=combats.append)
    pipeline = LinePipeline(tracker, start)
    pipeline.parser = parser
    for chunk in batched(lines(), batch):
        pipeline.feed(list(chunk))
    tracker.close()
    return combats
