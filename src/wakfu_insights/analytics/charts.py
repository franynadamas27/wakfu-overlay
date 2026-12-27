"""Chart contents, independent from the library that draws them."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from wakfu_insights.domain.events import EventType, Team

from .engine import ActorStats, StatsEngine


class Kind(StrEnum):
    BARS = "bars"  # horizontal, one value per category
    LINES = "lines"
    GROUPED = "grouped"  # vertical, one bar per series and category
    HEATMAP = "heatmap"
    TIMELINE = "timeline"


@dataclass(frozen=True, slots=True)
class Series:
    name: str
    x: tuple[float, ...]
    y: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class Span:
    row: str
    label: str
    start: float
    end: float
    open_end: bool  # the expiry was never observed
    harmful: bool


@dataclass(frozen=True, slots=True)
class Chart:
    id: str
    kind: Kind
    categories: tuple[str, ...] = ()
    series: tuple[Series, ...] = ()
    spans: tuple[Span, ...] = field(default=())
    # Categories (or series) are characters, so they carry the character's colour.
    by_player: bool = False

    @property
    def empty(self) -> bool:
        return not self.spans and not any(any(s.y) for s in self.series)


def bars(
    chart_id: str, values: dict[str, float], limit: int = 12, by_player: bool = False
) -> Chart:
    ordered = sorted(((v, k) for k, v in values.items() if v > 0), reverse=True)
    names = tuple(k for _, k in ordered[:limit])
    return Chart(
        chart_id, Kind.BARS, names,
        (Series(chart_id, tuple(range(len(names))), tuple(v for v, _ in ordered[:limit])),),
        by_player=by_player,
    )  # fmt: skip


def _rounds(engine: StatsEngine) -> range:
    return range(1, max(1, engine.combat.rounds) + 1)


def per_round(
    chart_id: str, engine: StatsEngine, pick: Callable[[ActorStats], dict[int, float]],
    kind: Kind = Kind.GROUPED,
) -> Chart:  # fmt: skip
    rounds = _rounds(engine)
    series = []
    for member in engine.members():
        values = pick(engine.stats_for(member.name))
        row = tuple(values.get(n, 0.0) for n in rounds)
        if any(row):
            series.append(Series(member.name, tuple(map(float, rounds)), row))
    return Chart(chart_id, kind, tuple(str(n) for n in rounds), tuple(series), by_player=True)


def cumulative_damage(engine: StatsEngine) -> Chart:
    running: dict[str, float] = {}
    points: dict[str, list[tuple[float, float]]] = {}
    for e in engine.combat.events:
        if e.type is not EventType.DAMAGE_DEALT or not e.source or not e.value:
            continue
        if engine.team(e.source) is not Team.ALLY or engine.team(e.target) is Team.ALLY:
            continue
        name = e.owner or e.source
        at = (e.time - engine.started_at).total_seconds()
        line = points.setdefault(name, [(0.0, 0.0)])
        running[name] = running.get(name, 0.0) + e.value
        line.append((at, running[name]))
    series = []
    for name, line in points.items():
        line.append((engine.elapsed, running[name]))
        series.append(Series(name, tuple(p[0] for p in line), tuple(p[1] for p in line)))
    return Chart("cumulative", Kind.LINES, series=tuple(series), by_player=True)


def damage_per_turn(engine: StatsEngine, name: str) -> Chart:
    """Damage of each of the character's own turns, in order."""
    turns = [
        e.turn
        for e in engine.combat.events
        if e.type is EventType.TURN_STARTED and e.source == name
    ]
    by_turn = engine.stats_for(name).by_turn
    y = tuple(by_turn.get(turn, 0.0) for turn in turns)
    x = tuple(float(i) for i in range(1, len(turns) + 1))
    return Chart("damage_turns", Kind.LINES, series=(Series(name, x, y),), by_player=True)


def effect_timeline(engine: StatsEngine, target: str, limit: int = 16) -> Chart:
    """Observed intervals. Those without a visible end run to the end, flagged as open."""
    harmful = {EventType.RESISTANCE_REDUCED, EventType.DAMAGE_DEBUFF_APPLIED}
    foe = engine.team(target) is Team.ENEMY
    weight: dict[str, float] = {}
    spans = []
    for i in engine.effects.intervals:
        if i.target != target:
            continue
        start = (i.start - engine.started_at).total_seconds()
        end = (i.end - engine.started_at).total_seconds() if i.end else engine.elapsed
        if end <= start:
            continue
        weight[i.label] = weight.get(i.label, 0.0) + (end - start if i.end else 0.001)
        bad = i.kind in harmful or (
            i.kind is EventType.EFFECT_APPLIED
            and i.source is not None
            and (engine.team(i.source) is Team.ENEMY) != foe
        )
        spans.append(Span(i.label, i.label, start, end, i.end is None, bad))
    rows = sorted(weight, key=lambda label: -weight[label])[:limit]
    return Chart(
        "effects", Kind.TIMELINE, tuple(rows), spans=tuple(s for s in spans if s.row in rows)
    )


def combat_charts(engine: StatsEngine) -> list[Chart]:
    """Every chart that describes the whole team."""
    members = [m.name for m in engine.members()]
    stats = {name: engine.stats_for(name) for name in members}

    def total(attribute: str) -> dict[str, float]:
        merged: dict[str, float] = {}
        for s in stats.values():
            for key, value in getattr(s, attribute).items():
                merged[key] = merged.get(key, 0.0) + value
        return merged

    return [
        bars("damage_players", {n: s.damage for n, s in stats.items()}, by_player=True),
        cumulative_damage(engine),
        per_round("damage_rounds", engine, lambda s: s.by_round),
        per_round("damage_heatmap", engine, lambda s: s.by_round, Kind.HEATMAP),
        bars("damage_targets", total("by_target")),
        bars("damage_spells", total("by_spell")),
        bars("damage_elements", total("by_element")),
        per_round("healing_rounds", engine, lambda s: s.heal_by_round),
        per_round("armor_rounds", engine, lambda s: s.armor_by_round),
        per_round("taken_rounds", engine, lambda s: s.taken_by_round),
        bars(
            "reductions",
            {n: engine.effects.resistance_reduced(n, engine.team) for n in members},
            by_player=True,
        ),
        bars(
            "buffs",
            {n: engine.effects.damage_buffs(n, engine.team) for n in members},
            by_player=True,
        ),
    ]
