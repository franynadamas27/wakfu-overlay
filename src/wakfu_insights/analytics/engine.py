"""Incremental combat statistics. Every event is folded in exactly once."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from wakfu_insights.domain.events import CombatEvent, Element, EventType, Stat, Team
from wakfu_insights.domain.models import Combat, Entity

from .effects import EffectLedger
from .support import SupportEstimator, SupportProfile

UNATTRIBUTED = "—"

# Effects only one class can cause. They fire later, in somebody else's turn, so the author
# guessed from the last spell is often wrong.
_CLASS_EFFECTS = {
    "Belaura": "Belíade", "Maldición Ébano": "Belíade", "Filón": "Anutrof",
    "Vínculo de Amistad": "Aniripsa", "Revitalización": "Aniripsa",
    "Puntualidad": "Xelor", "Espada de Yopuka": "Yopuka", "Amplificación": "Yopuka",
}  # fmt: skip
_SAME_MOMENT = 0.05  # seconds


def _bucket() -> defaultdict[str, float]:
    return defaultdict(float)


def _series() -> defaultdict[int, float]:
    return defaultdict(float)


@dataclass
class ActorStats:
    """Raw totals of one entity; summons keep their own and are merged on demand."""

    name: str
    damage: float = 0  # to enemies
    ally_damage: float = 0
    self_damage: float = 0
    indirect: float = 0
    summon: float = 0
    hits: int = 0
    crit_hits: int = 0
    casts: int = 0
    crit_casts: int = 0
    max_hit: float = 0
    turns: int = 0
    by_spell: defaultdict[str, float] = field(default_factory=_bucket)
    casts_by_spell: defaultdict[str, float] = field(default_factory=_bucket)
    by_element: defaultdict[str, float] = field(default_factory=_bucket)
    by_target: defaultdict[str, float] = field(default_factory=_bucket)
    by_turn: defaultdict[int, float] = field(default_factory=_series)
    by_round: defaultdict[int, float] = field(default_factory=_series)
    taken: float = 0
    max_taken: float = 0
    taken_by_source: defaultdict[str, float] = field(default_factory=_bucket)
    taken_by_element: defaultdict[str, float] = field(default_factory=_bucket)
    taken_by_round: defaultdict[int, float] = field(default_factory=_series)
    healing: float = 0
    self_healing: float = 0
    healing_received: float = 0
    max_heal: float = 0
    heal_by_spell: defaultdict[str, float] = field(default_factory=_bucket)
    heal_by_round: defaultdict[int, float] = field(default_factory=_series)
    armor: float = 0
    self_armor: float = 0
    armor_by_spell: defaultdict[str, float] = field(default_factory=_bucket)
    armor_by_round: defaultdict[int, float] = field(default_factory=_series)
    ap_mp_given: float = 0
    ap_mp_removed: float = 0
    deaths: int = 0

    def merge(self, other: ActorStats) -> None:
        for name in _SUMS:
            setattr(self, name, getattr(self, name) + getattr(other, name))
        for name in _MAXIMA:
            setattr(self, name, max(getattr(self, name), getattr(other, name)))
        for name in _MAPS:
            mine = getattr(self, name)
            for key, value in getattr(other, name).items():
                mine[key] += value


# ``turns`` and ``deaths`` of a summon say nothing about its owner.
_SUMS = (
    "damage", "ally_damage", "self_damage", "indirect", "summon", "hits", "crit_hits", "casts",
    "crit_casts", "taken", "healing", "self_healing", "healing_received", "armor",
    "self_armor", "ap_mp_given", "ap_mp_removed",
)  # fmt: skip
_MAXIMA = ("max_hit", "max_taken", "max_heal")
_MAPS = (
    "by_spell", "casts_by_spell", "by_element", "by_target", "by_turn", "by_round",
    "taken_by_source", "taken_by_element", "taken_by_round", "heal_by_spell",
    "heal_by_round", "armor_by_spell", "armor_by_round",
)  # fmt: skip


class Metric(StrEnum):
    DAMAGE = "damage"
    DAMAGE_PER_TURN = "damage_per_turn"
    DAMAGE_PER_MINUTE = "damage_per_minute"
    DAMAGE_TAKEN = "damage_taken"
    HEALING = "healing"
    ARMOR = "armor"
    RESISTANCE = "resistance"
    OFFENSIVE = "offensive"
    DEFENSIVE = "defensive"
    AP_MP_GIVEN = "ap_mp_given"
    AP_MP_REMOVED = "ap_mp_removed"
    INDIRECT = "indirect"
    SUMMON = "summon"
    SUPPORT_DAMAGE = "support_damage"


# Shares are only meaningful for quantities that add up to a team total.
ADDITIVE = frozenset(Metric) - {Metric.DAMAGE_PER_TURN}


@dataclass(frozen=True, slots=True)
class Row:
    name: str
    value: float
    share: float | None
    class_name: str | None


class StatsEngine:
    def __init__(self, combat: Combat, profile: SupportProfile | None = None) -> None:
        self.combat = combat
        self.actors: dict[str, ActorStats] = {}
        self.effects = EffectLedger()
        self.support = SupportEstimator(profile)
        self.started_at: datetime = combat.started_at
        self.last_at: datetime = combat.started_at
        self.last_seq = -1
        self.unattributed_damage = 0.0
        self._last_state: CombatEvent | None = None
        self._handlers: dict[EventType, Callable[[CombatEvent], None]] = {
            EventType.DAMAGE_DEALT: self._damage,
            EventType.HEAL_RECEIVED: self._heal,
            EventType.ARMOR_GRANTED: self._armor,
            EventType.SPELL_CAST: self._cast,
            EventType.TURN_STARTED: self._turn,
            EventType.RESOURCE_CHANGED: self._resource,
            EventType.ENTITY_DIED: self._death,
        }

    @classmethod
    def replay(
        cls,
        combat: Combat,
        events: Iterable[CombatEvent] | None = None,
        profile: SupportProfile | None = None,
    ) -> StatsEngine:
        engine = cls(combat, profile)
        for event in combat.events if events is None else events:
            engine.consume(event)
        return engine

    def consume(self, event: CombatEvent) -> bool:
        """Fold one event in. Repeated or out-of-date events are ignored."""
        if event.seq <= self.last_seq:
            return False
        self.last_seq = event.seq
        if event.type is EventType.FIGHT_STARTED:
            self.started_at = event.time
        self.last_at = event.time
        event = self._credit(event)
        self.effects.consume(event)
        if handler := self._handlers.get(event.type):
            handler(event)
        return True

    def _credit(self, e: CombatEvent) -> CombatEvent:
        """Correct the author of effects that only one class can cause."""
        if e.type is EventType.EFFECT_APPLIED:
            self._last_state = e
            return e
        if e.stat not in (Stat.RESISTANCE, Stat.DAMAGE_INFLICTED):
            return e
        label, state = e.label, self._last_state
        if (
            label is None
            and state is not None
            and state.target == e.target
            and (state.label or "").startswith("Filón")
            and (e.time - state.time).total_seconds() <= _SAME_MOMENT
        ):
            label = state.label  # the bonus of a mine is printed without its name
        wanted = next(
            (c for start, c in _CLASS_EFFECTS.items() if (label or "").startswith(start)), None
        )
        if wanted is None:
            return e
        players = [p.name for p in self.members() if p.class_name == wanted]
        if len(players) != 1 or players[0] == e.source:
            return e
        return e.model_copy(update={"source": players[0], "owner": None})

    # -- handlers -----------------------------------------------------------------

    def actor(self, name: str) -> ActorStats:
        return self.actors.setdefault(name, ActorStats(name))

    def team(self, name: str | None) -> Team:
        entity = self.combat.entities.get(name) if name else None
        return entity.team if entity else Team.UNKNOWN

    def _damage(self, e: CombatEvent) -> None:
        value = e.value or 0.0
        if e.target:
            victim = self.actor(e.target)
            victim.taken += value
            victim.max_taken = max(victim.max_taken, value)
            victim.taken_by_source[e.source or UNATTRIBUTED] += value
            victim.taken_by_element[_element(e)] += value
            victim.taken_by_round[e.round] += value
        if e.source is None:
            self.unattributed_damage += value
            return
        dealer = self.actor(e.source)
        if e.source == e.target:
            dealer.self_damage += value
            return
        team = self.team(e.source)
        if team is not Team.UNKNOWN and team is self.team(e.target):
            dealer.ally_damage += value
            return
        dealer.damage += value
        dealer.hits += 1
        dealer.crit_hits += bool(e.critical)
        dealer.max_hit = max(dealer.max_hit, value)
        if e.indirect:
            dealer.indirect += value
        if e.owner:
            dealer.summon += value
        dealer.by_spell[_spell(e)] += value
        dealer.by_element[_element(e)] += value
        dealer.by_target[e.target or UNATTRIBUTED] += value
        dealer.by_turn[e.turn] += value
        dealer.by_round[e.round] += value
        if team is Team.ALLY:
            self.support.observe_hit(e, self.effects, self._ally)

    def _heal(self, e: CombatEvent) -> None:
        value = e.value or 0.0
        if e.target:
            self.actor(e.target).healing_received += value
        if e.source is None:
            return
        healer = self.actor(e.source)
        healer.healing += value
        if e.source == e.target:
            healer.self_healing += value
        healer.max_heal = max(healer.max_heal, value)
        healer.heal_by_spell[_spell(e)] += value
        healer.heal_by_round[e.round] += value

    def _armor(self, e: CombatEvent) -> None:
        value = e.value or 0.0
        if e.source is None:
            return
        giver = self.actor(e.source)
        giver.armor += value
        if e.source == e.target:
            giver.self_armor += value
        giver.armor_by_spell[_spell(e)] += value
        giver.armor_by_round[e.round] += value

    def _cast(self, e: CombatEvent) -> None:
        if e.source:
            caster = self.actor(e.source)
            caster.casts += 1
            caster.crit_casts += bool(e.critical)
            caster.casts_by_spell[e.spell or UNATTRIBUTED] += 1

    def _turn(self, e: CombatEvent) -> None:
        if e.source:
            self.actor(e.source).turns += 1

    def _resource(self, e: CombatEvent) -> None:
        if e.source is None or e.source == e.target or e.stat not in (Stat.AP, Stat.MP):
            return
        value = e.value or 0.0
        same = self.team(e.source) is self.team(e.target)
        if value > 0 and same:
            self.actor(e.source).ap_mp_given += value
        elif value < 0 and not same:
            self.actor(e.source).ap_mp_removed -= value

    def _death(self, e: CombatEvent) -> None:
        if e.target:
            self.actor(e.target).deaths += 1

    # -- queries ------------------------------------------------------------------

    @property
    def elapsed(self) -> float:
        return max(0.0, (self.last_at - self.started_at).total_seconds())

    def owner_of(self, name: str) -> str:
        entity = self.combat.entities.get(name)
        return entity.owner if entity and entity.owner else name

    def _ally(self, name: str | None) -> str | None:
        """The player of our team behind a name, or None."""
        if name is None or self.team(name) is not Team.ALLY:
            return None
        return self.owner_of(name)

    def members(self, team: Team = Team.ALLY, merge_summons: bool = True) -> list[Entity]:
        return [
            e
            for e in self.combat.entities.values()
            if e.team is team and not (merge_summons and e.owner)
        ]

    def stats_for(self, name: str, merge_summons: bool = True) -> ActorStats:
        """A copy of the totals, including those of owned summons when asked."""
        result = ActorStats(name)
        if own := self.actors.get(name):
            result.merge(own)
            result.turns, result.deaths = own.turns, own.deaths
        if merge_summons:
            for other in self.actors.values():
                if other.name != name and self.owner_of(other.name) == name:
                    result.merge(other)
        return result

    def value(self, metric: Metric, name: str, merge_summons: bool = True) -> float:
        names = {name}
        if merge_summons:
            names |= {n for n in self.combat.entities if self.owner_of(n) == name}
        match metric:
            case Metric.RESISTANCE:
                return sum(self.effects.resistance_reduced(n, self.team) for n in names)
            case Metric.OFFENSIVE:
                return sum(self.effects.damage_buffs(n, self.team) for n in names)
            case Metric.DEFENSIVE:
                return sum(self.effects.resistance_granted(n, self.team) for n in names)
            case Metric.SUPPORT_DAMAGE:
                return sum(self.support.extra_damage.get(n, 0.0) for n in names)
        stats = self.stats_for(name, merge_summons)
        match metric:
            case Metric.DAMAGE:
                return stats.damage
            case Metric.DAMAGE_PER_TURN:
                return stats.damage / stats.turns if stats.turns else 0.0
            case Metric.DAMAGE_PER_MINUTE:
                return stats.damage / self.elapsed * 60 if self.elapsed else 0.0
            case Metric.DAMAGE_TAKEN:
                return stats.taken
            case Metric.HEALING:
                return stats.healing
            case Metric.ARMOR:
                return stats.armor
            case Metric.AP_MP_GIVEN:
                return stats.ap_mp_given
            case Metric.AP_MP_REMOVED:
                return stats.ap_mp_removed
            case Metric.INDIRECT:
                return stats.indirect
            case Metric.SUMMON:
                return stats.summon
        raise ValueError(metric)

    def available(self, metric: Metric) -> bool:
        """False only when the metric cannot be computed, not when it is zero."""
        return metric is not Metric.SUPPORT_DAMAGE or self.support.available

    def ranking(
        self, metric: Metric, team: Team = Team.ALLY, merge_summons: bool = True
    ) -> list[Row]:
        members = self.members(team, merge_summons)
        values = {m.name: self.value(metric, m.name, merge_summons) for m in members}
        total = sum(values.values())
        rows = [
            Row(
                m.name,
                values[m.name],
                values[m.name] / total if total and metric in ADDITIVE else None,
                m.class_name,
            )
            for m in members
        ]
        return sorted(rows, key=lambda row: (-row.value, row.name))

    def total(self, metric: Metric, team: Team = Team.ALLY) -> float:
        return sum(row.value for row in self.ranking(metric, team))


def _spell(e: CombatEvent) -> str:
    return e.spell or e.label or UNATTRIBUTED


def _element(e: CombatEvent) -> str:
    return (e.element or Element.NEUTRAL).value
