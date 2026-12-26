"""Data exports: CSV statistics, JSON events and shareable sessions."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from wakfu_insights import __version__
from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.domain.events import Team
from wakfu_insights.domain.models import Combat

FORMAT = "wakfu-combat-insights"
VERSION = 1


class SessionFile(BaseModel):
    """Versioned envelope of an exported combat."""

    format: Literal["wakfu-combat-insights"] = "wakfu-combat-insights"
    version: int = VERSION
    app_version: str = __version__
    combat: Combat
    tags: list[str] = []
    notes: str = ""


class UnsupportedSession(ValueError):
    pass


def anonymize(combat: Combat, prefix: str = "Jugador") -> Combat:
    """Copy with every player renamed. Monster and spell names are game content."""
    players = [e.name for e in combat.entities.values() if e.is_player]
    alias = {name: f"{prefix} {i}" for i, name in enumerate(players, 1)}

    def swap(name: str | None) -> str | None:
        return alias.get(name, name) if name else name

    result = combat.model_copy(deep=True)
    result.source_name = ""
    result.entities = {}
    for name, entity in combat.entities.items():
        renamed = entity.model_copy(
            update={"name": alias.get(name, name), "owner": swap(entity.owner)}
        )
        result.entities[renamed.name] = renamed
    result.events = [
        e.model_copy(
            update={
                "source": swap(e.source), "target": swap(e.target), "owner": swap(e.owner),
                "turn_owner": swap(e.turn_owner),
            }
        )
        for e in combat.events
    ]  # fmt: skip
    return result


def write_session(combat: Combat, path: Path, tags: tuple[str, ...] = (), notes: str = "") -> None:
    session = SessionFile(combat=combat, tags=list(tags), notes=notes)
    path.write_text(session.model_dump_json(exclude_none=True), encoding="utf-8")


def read_session(path: Path) -> SessionFile:
    try:
        session = SessionFile.model_validate_json(path.read_bytes())
    except ValueError as error:
        raise UnsupportedSession("not a valid session file") from error
    if session.version > VERSION:
        raise UnsupportedSession("created by a newer version")
    return session


def write_events(combat: Combat, path: Path) -> None:
    lines = ",\n".join(e.model_dump_json(exclude_none=True) for e in combat.events)
    path.write_text(f"[\n{lines}\n]\n", encoding="utf-8")


def write_csv(engine: StatsEngine, path: Path) -> None:
    metrics = [m for m in Metric if engine.available(m)]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["name", "team", "class", "turns", "hits", "critical_hits", "max_hit",
             *(m.value for m in metrics)]
        )  # fmt: skip
        for team in (Team.ALLY, Team.ENEMY, Team.UNKNOWN):
            for entity in engine.members(team):
                stats = engine.stats_for(entity.name)
                writer.writerow(
                    [
                        _safe(entity.name), team.value, entity.class_name or "", stats.turns,
                        stats.hits, stats.crit_hits, round(stats.max_hit),
                        *(round(engine.value(m, entity.name), 2) for m in metrics),
                    ]
                )  # fmt: skip


def _safe(text: str) -> str:
    """Imported names must not be run as formulas by a spreadsheet."""
    return f"'{text}" if text[:1] in "=+-@" else text
