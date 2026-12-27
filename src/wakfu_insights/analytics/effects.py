"""Effect tracking: reductions, bonuses and their observable intervals.

The client prints the *current* magnitude of a stacking effect, not the increment
(10 %, then 20 %, then 30 %). Net contribution is therefore the growth over the value
already standing for the same target, author, stat and label. Equal or lower values are
refreshes and add nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from wakfu_insights.domain.events import CombatEvent, EventType, Stat, Team

_TRACKED = {
    EventType.RESISTANCE_REDUCED,
    EventType.RESISTANCE_INCREASED,
    EventType.DAMAGE_BUFF_APPLIED,
    EventType.DAMAGE_DEBUFF_APPLIED,
    EventType.STAT_CHANGED,
}


@dataclass
class Interval:
    """A period during which an effect was known to be active."""

    target: str
    source: str | None
    label: str
    kind: EventType
    stat: Stat | None
    unit: str | None
    value: float
    start: datetime
    start_turn: int
    start_round: int
    end: datetime | None = None
    end_turn: int | None = None
    end_round: int | None = None
    element: str | None = None
    clock: str | None = None  # whose next turn completes one full turn of the effect
    clock_round: int = 0
    faded: bool = False  # assumed over: one full turn passed without a refresh

    @property
    def closed(self) -> bool:
        return self.end is not None


@dataclass
class ReductionSummary:
    """Resistance reductions by one author. Points are flat resistance."""

    attempted: float = 0
    effective: float = 0
    applications: int = 0
    refreshes: int = 0
    maximum: float = 0
    targets: dict[str, float] = field(default_factory=dict)
    exposure: float = 0  # points x turns, only over intervals with an observed end
    unknown_duration: int = 0

    @property
    def average(self) -> float:
        return self.attempted / self.applications if self.applications else 0.0


TeamOf = Callable[[str | None], Team]
_Key = tuple[str, str | None, str, str, str | None]


class EffectLedger:
    def __init__(self) -> None:
        self.intervals: list[Interval] = []
        self._active: dict[_Key, Interval] = {}
        self._net: dict[tuple[str | None, str, EventType, str | None], float] = {}
        self._attempts: dict[tuple[str | None, str], list[float]] = {}
        self._refreshes: dict[tuple[str | None, str], int] = {}

    def consume(self, e: CombatEvent) -> None:
        if e.type is EventType.TURN_STARTED:
            self._fade(e)
        elif e.type is EventType.EFFECT_REMOVED and e.target:
            self._close(e, lambda i: i.target == e.target and i.label == e.label)
        elif e.type in (EventType.ENTITY_DIED, EventType.SUMMON_REMOVED):
            self._close(e, lambda i: i.target == e.target)
        elif e.type is EventType.FIGHT_ENDED:
            # The end of the fight is not an observed expiry: leave intervals open.
            return
        elif e.type is EventType.EFFECT_APPLIED and e.target and e.label:
            self._open(e, e.label, "state")
        elif e.type in _TRACKED and e.target:
            self._magnitude(e)

    def _open(self, e: CombatEvent, label: str, kind: str) -> tuple[Interval, float]:
        """Register or refresh an effect and return its previous magnitude."""
        assert e.target
        element = e.element.value if e.element else None
        # A state on a target is unique whoever refreshes it.
        source = None if kind == "state" else e.source
        key = (e.target, source, label, kind, element)
        value = abs(e.value or 0.0)
        previous = self._active.get(key)
        if previous:
            before = previous.value
            previous.value = value
            previous.clock, previous.clock_round = e.turn_owner, e.round
            previous.faded = False
            return previous, before
        interval = Interval(
            target=e.target,
            source=e.source,
            label=label,
            kind=e.type,
            stat=e.stat,
            unit=e.unit,
            value=value,
            start=e.time,
            start_turn=e.turn,
            start_round=e.round,
            element=element,
            clock=e.turn_owner,
            clock_round=e.round,
        )
        self._active[key] = interval
        self.intervals.append(interval)
        return interval, 0.0

    def _magnitude(self, e: CombatEvent) -> None:
        assert e.target
        label = e.label or e.spell or e.stat_name or "?"
        value = abs(e.value or 0.0)
        _, before = self._open(e, label, f"{e.type}:{e.stat_name}")
        gain = max(0.0, value - before)
        key = (e.source, e.target, e.type, e.unit if e.type is not EventType.STAT_CHANGED else None)
        self._net[key] = self._net.get(key, 0.0) + gain
        if e.type is EventType.RESISTANCE_REDUCED:
            pair = (e.source, e.target)
            self._attempts.setdefault(pair, []).append(value)
            if gain == 0:
                self._refreshes[pair] = self._refreshes.get(pair, 0) + 1

    def _close(self, e: CombatEvent, matches: Callable[[Interval], bool]) -> None:
        for key in [k for k, i in self._active.items() if matches(i)]:
            interval = self._active.pop(key)
            interval.end, interval.end_turn, interval.end_round = e.time, e.turn, e.round

    def _fade(self, e: CombatEvent) -> None:
        """The log rarely prints that an effect ended, and most last one turn."""
        for interval in self._active.values():
            if e.source == interval.clock or e.round > interval.clock_round + 1:
                interval.faded = True

    # -- queries ------------------------------------------------------------------

    def active_on(self, target: str) -> list[Interval]:
        """Effects assumed to be in force: refreshed less than one full turn ago."""
        return [i for i in self._active.values() if i.target == target and not i.faded]

    def _sum(self, source: str, kind: EventType, unit: str, keep: Callable[[str], bool]) -> float:
        return sum(
            value
            for (author, target, k, u), value in self._net.items()
            if author == source and k is kind and u == unit and keep(target)
        )

    def resistance_reduced(self, source: str, team_of: TeamOf) -> float:
        """Net flat points removed from the opposite team."""
        mine = team_of(source)
        return self._sum(
            source,
            EventType.RESISTANCE_REDUCED,
            "points",
            lambda t: t != source and team_of(t) is not mine,
        )

    def resistance_granted(self, source: str, team_of: TeamOf) -> float:
        mine = team_of(source)
        return self._sum(
            source,
            EventType.RESISTANCE_INCREASED,
            "points",
            lambda t: t != source and team_of(t) is mine,
        )

    def damage_buffs(self, source: str, team_of: TeamOf) -> float:
        """Net percentage points of damage inflicted given to other allies."""
        mine = team_of(source)
        return self._sum(
            source,
            EventType.DAMAGE_BUFF_APPLIED,
            "percent",
            lambda t: t != source and team_of(t) is mine,
        )

    def reduction_summary(self, source: str, team_of: TeamOf) -> ReductionSummary:
        summary = ReductionSummary(effective=self.resistance_reduced(source, team_of))
        mine = team_of(source)
        for (author, target), values in self._attempts.items():
            if author != source or team_of(target) is mine:
                continue
            summary.attempted += sum(values)
            summary.applications += len(values)
            summary.maximum = max(summary.maximum, *values)
            summary.refreshes += self._refreshes.get((author, target), 0)
            summary.targets[target] = self._net.get(
                (source, target, EventType.RESISTANCE_REDUCED, "points"), 0.0
            )
        for interval in self.intervals:
            if (
                interval.source != source
                or interval.kind is not EventType.RESISTANCE_REDUCED
                or team_of(interval.target) is mine
            ):
                continue
            if interval.end_turn is None:
                summary.unknown_duration += 1
            else:
                summary.exposure += interval.value * (interval.end_turn - interval.start_turn + 1)
        return summary
