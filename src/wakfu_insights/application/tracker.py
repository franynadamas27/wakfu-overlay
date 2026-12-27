"""Combat life cycle and attribution.

Turns parser records into normalized events. The log never names the author of a hit, so
every attribution made here is flagged as inferred, or unknown when no rule applies.
The rules are documented in METRICS.md.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from wakfu_insights.domain.events import (
    CombatEvent,
    EventType,
    Origin,
    Quality,
    Stat,
    Team,
)
from wakfu_insights.domain.models import Combat, CombatState, Entity, Outcome
from wakfu_insights.parsers import records as r

# Start/end of turn effects are printed just after the end-of-turn line.
_GRACE = timedelta(seconds=1)
# An unlabelled hit between allies this long after the cast is not credited to the caster.
_CAST_WINDOW = timedelta(seconds=4)
_REWARD_WINDOW = timedelta(seconds=5)
# The kill that ends a fight gets no death line of its own.
_FINAL_HIT_WINDOW = timedelta(seconds=3)

Listener = Callable[[Combat, CombatEvent], None]


@dataclass
class _Context:
    """Who is acting right now."""

    actor: str | None = None
    spell: str | None = None
    critical: bool = False
    cast_at: datetime | None = None
    closed_at: datetime | None = None


@dataclass
class _Session:
    combat: Combat
    fight_id: str | None = None
    context: _Context = field(default_factory=_Context)
    label_owner: dict[str, str] = field(default_factory=dict)
    pending_summons: dict[str, str] = field(default_factory=dict)
    fighters: set[str] = field(default_factory=set)
    round_done: set[str] = field(default_factory=set)
    turn_owner: str | None = None
    turn: int = 0
    turns: dict[str, int] = field(default_factory=dict)
    closed_turns: dict[str, int] = field(default_factory=dict)
    down: set[str] = field(default_factory=set)
    deaths: dict[str, int] = field(default_factory=dict)
    reward_at: datetime | None = None
    started: bool = False


class CombatTracker:
    """State machine for one log source."""

    def __init__(
        self,
        source_name: str = "",
        origin: Origin = Origin.REAL,
        on_event: Listener | None = None,
        on_finished: Callable[[Combat], None] | None = None,
    ) -> None:
        self.source_name = source_name
        self.origin = origin
        self.on_event = on_event
        self.on_finished = on_finished
        self._session: _Session | None = None
        # Joins of another fight that appear while the current one is still open.
        self._parked: dict[str, list[tuple[datetime, r.FighterJoined]]] = {}
        self._last_end: tuple[str | None, datetime] | None = None

    @property
    def state(self) -> CombatState:
        return self._session.combat.state if self._session else CombatState.IDLE

    @property
    def combat(self) -> Combat | None:
        return self._session.combat if self._session else None

    # -- public API ---------------------------------------------------------------

    def feed(self, at: datetime, record: r.Record) -> None:
        if isinstance(record, r.FighterJoined):
            self._join(at, record)
            return
        if isinstance(record, r.FightEnded):
            self._end(at, record)
            return
        if isinstance(record, r.RewardGained):
            if self._session:
                self._session.reward_at = at
            return
        if isinstance(record, r.Note | r.Unknown) and self._session is None:
            return
        # Lines trailing the end of a fight must not open a new one.
        if (
            self._session is None
            and self._last_end
            and at - self._last_end[1] < timedelta(seconds=2)
        ):
            return
        session = self._session or self._open(at, None)
        if not session.started and not isinstance(record, r.Note):
            self._start(session, at)
        self._dispatch(session, at, record)

    def start_manually(self, at: datetime) -> None:
        if self._session is None:
            self._start(self._open(at, None), at)

    def close(self, at: datetime | None = None) -> None:
        """Close an unfinished fight; it is kept and flagged as incomplete."""
        session = self._session
        if session is None:
            return
        combat = session.combat
        moment = at or (combat.events[-1].time if combat.events else combat.started_at)
        combat.warnings.append("no_end")
        self._finish(session, moment, CombatState.INCOMPLETE)

    # -- life cycle ---------------------------------------------------------------

    def _open(self, at: datetime, fight_id: str | None) -> _Session:
        seed = f"{fight_id or 'chat'}|{at.date() if fight_id else at.isoformat()}"
        uid = hashlib.sha256(f"{self.origin}|{seed}".encode()).hexdigest()[:16]
        combat = Combat(id=uid, started_at=at, origin=self.origin, source_name=self.source_name)
        if fight_id is None:
            combat.warnings.append("no_roster")
        self._session = _Session(combat=combat, fight_id=fight_id)
        return self._session

    def _start(self, session: _Session, at: datetime) -> None:
        session.started = True
        session.combat.state = CombatState.ACTIVE
        # Placement phase is not combat time.
        session.combat.started_at = at
        self._emit(session, at, EventType.FIGHT_STARTED)
        session.combat.rounds = 1
        self._emit(session, at, EventType.ROUND_STARTED, value=1, quality=Quality.INFERRED)

    def _join(self, at: datetime, record: r.FighterJoined) -> None:
        session = self._session
        if session and session.fight_id is None and not session.started:
            session = None
        if session and session.fight_id != record.fight_id:
            if session.fight_id is None:
                self.close(at)
            else:
                self._parked.setdefault(record.fight_id, []).append((at, record))
                return
        if self._session is None:
            session = self._open(at, record.fight_id)
        assert session is not None
        if record.fighter_id in session.fighters:
            return  # resynchronisation repeats fighters
        session.fighters.add(record.fighter_id)
        existing = session.combat.entities.get(record.name)
        owner = session.pending_summons.get(record.name)
        if existing and existing.breed is not None:
            existing.count += 1
            return
        if owner:
            team = self._team(session, owner)
        elif record.ai:
            # Mid-fight arrivals without a summoning line could belong to either side.
            team = Team.UNKNOWN if session.started else Team.ENEMY
        else:
            team = Team.ALLY
        entity = existing or Entity(name=record.name)
        entity.breed = record.breed
        entity.is_player = not record.ai
        entity.team = team
        entity.owner = owner or entity.owner
        session.combat.entities[record.name] = entity
        self._emit(session, at, EventType.ENTITY_JOINED, source=record.name)

    def _end(self, at: datetime, record: r.FightEnded) -> None:
        session = self._session
        if record.fight_id:
            self._parked.pop(record.fight_id, None)
        if session is None:
            return
        if record.fight_id and session.fight_id and record.fight_id != session.fight_id:
            return
        # The client prints two end lines up to half a second apart; the second one may
        # not close a fight that has only just been opened by its roster.
        if (
            record.fight_id is None
            and not session.started
            and self._last_end
            and at - self._last_end[1] < timedelta(seconds=2)
        ):
            return
        self._finish(session, at, CombatState.FINISHED)

    def _finish(self, session: _Session, at: datetime, state: CombatState) -> None:
        combat = session.combat
        self._classify(session)
        combat.ended_at = at
        combat.state = state
        combat.outcome = self._outcome(session, at, state)
        if session.started:
            self._emit(
                session,
                at,
                EventType.FIGHT_ENDED,
                text=combat.outcome.value,
                quality=Quality.INFERRED,
            )
        self._session = None
        self._last_end = (session.fight_id, at)
        if session.started and self.on_finished:
            self.on_finished(combat)
        parked, self._parked = self._parked, {}
        for joins in parked.values():
            for moment, record in joins:
                self._join(moment, record)

    @staticmethod
    def _classify(s: _Session) -> None:
        """Settle teams the roster did not provide, once the whole fight is known."""
        entities = s.combat.entities
        for name, entity in entities.items():
            if entity.breed is not None or entity.owner:
                continue
            turns = s.turns.get(name, 0)
            ally = turns > 0 and s.closed_turns.get(name, 0) >= turns / 2
            entity.team = Team.ALLY if ally else Team.ENEMY
            entity.is_player = ally
        for entity in entities.values():
            if entity.owner and entity.owner in entities:
                entity.team = entities[entity.owner].team

    @staticmethod
    def _outcome(session: _Session, at: datetime, state: CombatState) -> Outcome:
        if state is CombatState.INCOMPLETE:
            return Outcome.UNKNOWN
        players = {e.name for e in session.combat.entities.values() if e.is_player}
        if players and players <= session.down:
            return Outcome.DEFEAT
        if session.reward_at and at - session.reward_at <= _REWARD_WINDOW:
            return Outcome.VICTORY
        enemies = [
            e for e in session.combat.entities.values() if e.team is Team.ENEMY and e.owner is None
        ]
        if enemies and all(session.deaths.get(e.name, 0) >= e.count for e in enemies):
            return Outcome.VICTORY
        last = next(
            (e for e in reversed(session.combat.events) if e.type is EventType.DAMAGE_DEALT), None
        )
        if last and at - last.time <= _FINAL_HIT_WINDOW:
            for enemy in enemies:
                if enemy.name == last.target and session.deaths.get(enemy.name, 0) < enemy.count:
                    return Outcome.VICTORY
        return Outcome.UNKNOWN

    # -- records ------------------------------------------------------------------

    def _dispatch(self, s: _Session, at: datetime, record: r.Record) -> None:
        match record:
            case r.SpellCast():
                self._cast(s, at, record)
            case r.TurnEnded():
                self._turn_end(s, at, record)
            case r.HpChange():
                self._hp(s, at, record)
            case r.ArmorGained():
                source, quality = self._author(s, at, record.target, record.label, True)
                self._emit(
                    s,
                    at,
                    EventType.ARMOR_GRANTED,
                    source=source,
                    target=record.target,
                    label=record.label,
                    value=record.amount,
                    unit="points",
                    spell=self._spell(s, record.label),
                    quality=quality,
                )
            case r.StatChange():
                self._stat(s, at, record)
            case r.StateApplied():
                self._state(s, at, record)
            case r.StateRemoved():
                self._entity(s, record.target)
                self._emit(
                    s, at, EventType.EFFECT_REMOVED, target=record.target, label=record.state
                )
            case r.MechanismPlaced():
                self._entity(s, record.owner)
                for name in (record.name, record.label):
                    if name:
                        s.label_owner[name] = record.owner
                self._emit(
                    s,
                    at,
                    EventType.SUMMON_CREATED,
                    source=record.owner,
                    label=record.name,
                    text="mechanism",
                )
            case r.Summoned():
                owner = self._entity(s, record.owner)
                s.pending_summons[record.name] = owner.owner or record.owner
                if not (known := s.combat.entities.get(record.name)) or not known.is_player:
                    summon = self._entity(s, record.name)
                    # Monsters that also stand on the field on their own keep their identity.
                    if summon.breed is None or summon.owner:
                        summon.owner = owner.owner or record.owner
                        summon.team = owner.team
                self._emit(s, at, EventType.SUMMON_CREATED, source=record.owner, target=record.name)
            case r.Transformed():
                if owner_name := self._entity(s, record.name).owner:
                    s.pending_summons[record.into] = owner_name
                    form = self._entity(s, record.into)
                    form.owner, form.team = owner_name, self._team(s, owner_name)
            case r.Died():
                entity = self._entity(s, record.name)
                s.down.add(record.name)
                s.deaths[record.name] = s.deaths.get(record.name, 0) + 1
                kind = EventType.SUMMON_REMOVED if entity.owner else EventType.ENTITY_DIED
                self._emit(s, at, kind, target=record.name)
            case r.Revived():
                self._entity(s, record.name)
                s.down.discard(record.name)
                self._emit(s, at, EventType.ENTITY_REVIVED, target=record.name)
            case _:
                pass

    def _cast(self, s: _Session, at: datetime, record: r.SpellCast) -> None:
        entity = self._entity(s, record.caster)
        if s.turn_owner != record.caster and not (
            entity.owner is not None and entity.owner == s.turn_owner
        ):
            self._turn_start(s, at, record.caster)
        s.context = _Context(record.caster, record.spell, record.critical, at)
        s.label_owner[record.spell] = record.caster
        self._emit(
            s,
            at,
            EventType.SPELL_CAST,
            source=record.caster,
            spell=record.spell,
            critical=record.critical,
        )

    def _turn_start(self, s: _Session, at: datetime, name: str) -> None:
        if s.turn_owner is not None:
            self._emit(s, at, EventType.TURN_ENDED, source=s.turn_owner, quality=Quality.INFERRED)
        # Several fighters may share a name, so only unique ones can prove a new round.
        entity = s.combat.entities[name]
        if name in s.round_done and entity.count == 1 and entity.owner is None:
            s.round_done.clear()
            s.combat.rounds += 1
            self._emit(
                s, at, EventType.ROUND_STARTED, value=s.combat.rounds, quality=Quality.INFERRED
            )
        s.round_done.add(name)
        s.turn += 1
        s.turns[name] = s.turns.get(name, 0) + 1
        s.turn_owner = name
        self._emit(s, at, EventType.TURN_STARTED, source=name, quality=Quality.INFERRED)

    def _turn_end(self, s: _Session, at: datetime, record: r.TurnEnded) -> None:
        if record.name and s.turn_owner != record.name:
            self._entity(s, record.name)
            self._turn_start(s, at, record.name)
        if s.turn_owner:
            closed = s.closed_turns[s.turn_owner] = s.closed_turns.get(s.turn_owner, 0) + 1
            entity = s.combat.entities[s.turn_owner]
            if entity.team is Team.UNKNOWN and closed >= 2 * s.turns[s.turn_owner] / 3:
                # Without a roster: this line follows player turns. A single one may belong
                # to a player who did nothing after a monster's turn, hence the ratio.
                entity.team = Team.ALLY
                entity.is_player = entity.owner is None
            enemy = entity.team is Team.ENEMY
            self._emit(
                s,
                at,
                EventType.TURN_ENDED,
                source=s.turn_owner,
                quality=Quality.INFERRED if enemy else Quality.OBSERVED,
            )
        s.context.closed_at = at
        s.turn_owner = None

    def _hp(self, s: _Session, at: datetime, record: r.HpChange) -> None:
        damage = record.amount < 0 or (record.amount == 0 and str(record.amount) == "-0.0")
        source, quality = self._author(s, at, record.target, record.label, not damage)
        spell = self._spell(s, record.label)
        self._emit(
            s,
            at,
            EventType.DAMAGE_DEALT if damage else EventType.HEAL_RECEIVED,
            source=source,
            target=record.target,
            label=record.label,
            spell=spell,
            value=abs(record.amount),
            unit="hp",
            element=record.element,
            secondary_element=record.secondary,
            critical=s.context.critical if spell and quality is not Quality.UNKNOWN else None,
            indirect=record.label is not None and record.label != spell,
            text="marker" if record.marked else None,
            quality=quality,
        )

    def _stat(self, s: _Session, at: datetime, record: r.StatChange) -> None:
        gain = record.amount >= 0
        if record.stat is Stat.DAMAGE_RECEIVED:
            gain = not gain
        source, quality = self._author(s, at, record.target, record.label, gain)
        kind = EventType.STAT_CHANGED
        if record.stat is Stat.RESISTANCE:
            kind = EventType.RESISTANCE_INCREASED if gain else EventType.RESISTANCE_REDUCED
        elif record.stat is Stat.DAMAGE_INFLICTED:
            kind = EventType.DAMAGE_BUFF_APPLIED if gain else EventType.DAMAGE_DEBUFF_APPLIED
        elif record.stat in (Stat.AP, Stat.MP, Stat.WP):
            # Changes of the maximum are printed next to the change itself.
            maximum = record.stat_name.endswith("máx.")
            kind = EventType.STAT_CHANGED if maximum else EventType.RESOURCE_CHANGED
        self._emit(
            s,
            at,
            kind,
            source=source,
            target=record.target,
            label=record.label,
            spell=self._spell(s, record.label),
            value=record.amount,
            unit="percent" if record.percent else "points",
            stat=record.stat,
            stat_name=record.stat_name,
            element=record.element,
            quality=quality,
        )

    def _state(self, s: _Session, at: datetime, record: r.StateApplied) -> None:
        source, quality = self._author(s, at, record.target, record.label or record.state, None)
        if source:
            s.label_owner.setdefault(record.state, source)
        self._emit(
            s,
            at,
            EventType.EFFECT_APPLIED,
            source=source,
            target=record.target,
            label=record.state,
            spell=self._spell(s, record.label),
            value=record.level,
            unit="level",
            quality=quality,
        )

    # -- attribution --------------------------------------------------------------

    def _author(
        self, s: _Session, at: datetime, target: str, label: str | None, good: bool | None
    ) -> tuple[str | None, Quality]:
        """Best explanation of who caused an effect on ``target``.

        ``good`` says whether the effect helps the target (None when unknown).
        """
        self._entity(s, target)
        context = s.context
        actor = context.actor
        if label and label == context.spell and actor:
            return actor, Quality.INFERRED
        if (
            label
            and (owner := s.label_owner.get(label))
            and self._plausible(s, owner, target, good)
        ):
            return owner, Quality.INFERRED
        if context.closed_at and at - context.closed_at > _GRACE:
            actor = None
        if actor is None:
            return None, Quality.UNKNOWN
        if not self._plausible(s, actor, target, good):
            # e.g. a monster gaining rage while it is being hit: its own passive.
            if good:
                return target, Quality.INFERRED
            recent = context.cast_at is not None and at - context.cast_at <= _CAST_WINDOW
            return (actor, Quality.INFERRED) if recent else (None, Quality.UNKNOWN)
        return actor, Quality.INFERRED

    def _plausible(self, s: _Session, source: str, target: str, good: bool | None) -> bool:
        if good is None or source == target:
            return True
        a, b = self._team(s, source), self._team(s, target)
        if Team.UNKNOWN in (a, b):
            return True
        return (a == b) == good

    @staticmethod
    def _spell(s: _Session, label: str | None) -> str | None:
        if s.context.closed_at is not None:
            return None
        if label and label != s.context.spell and label in s.label_owner:
            return None  # belongs to an older spell, state or mechanism
        return s.context.spell

    @staticmethod
    def _team(s: _Session, name: str) -> Team:
        entity = s.combat.entities.get(name)
        return entity.team if entity else Team.UNKNOWN

    @staticmethod
    def _entity(s: _Session, name: str) -> Entity:
        return s.combat.entities.setdefault(name, Entity(name=name))

    def _emit(self, s: _Session, at: datetime, kind: EventType, **fields: Any) -> None:
        source = fields.get("source")
        entity = s.combat.entities.get(source) if source else None
        event = CombatEvent(
            combat_id=s.combat.id,
            seq=len(s.combat.events),
            time=at,
            type=kind,
            round=s.combat.rounds,
            turn=s.turn,
            turn_owner=s.turn_owner,
            owner=entity.owner if entity else None,
            origin=self.origin,
            **fields,
        )
        s.combat.events.append(event)
        if self.on_event:
            self.on_event(s.combat, event)
