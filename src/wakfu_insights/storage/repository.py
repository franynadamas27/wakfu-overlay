"""Combat history on SQLite."""

from __future__ import annotations

import gzip
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import Engine, create_engine, delete, event, func, inspect, select, text
from sqlalchemy.orm import Session, selectinload

from wakfu_insights.analytics.engine import StatsEngine
from wakfu_insights.application.settings import resource_dir
from wakfu_insights.domain.events import CombatEvent, Origin, Team
from wakfu_insights.domain.models import Combat, CombatState, Entity, Outcome

from .schema import Base, CombatRow, EventLogRow, ParticipantRow, SpellRow

HEAD = "0001"  # newest migration; a test keeps it in step
_EVENTS = TypeAdapter(list[CombatEvent])


@dataclass(frozen=True, slots=True)
class HistoryFilter:
    text: str = ""
    character: str = ""
    outcome: str = ""
    tag: str = ""
    since: datetime | None = None
    until: datetime | None = None
    min_duration: float | None = None
    max_duration: float | None = None
    favorites: bool = False
    include_simulated: bool = True


@dataclass(frozen=True, slots=True)
class CombatSummary:
    id: str
    title: str
    started_at: datetime
    duration: float
    rounds: int
    outcome: str
    origin: str
    favorite: bool
    tags: tuple[str, ...]
    notes: str
    players: tuple[str, ...]
    enemies: tuple[str, ...]
    damage: float


@dataclass(frozen=True, slots=True)
class HistoryPoint:
    """One player's result in one combat."""

    combat_id: str
    title: str
    started_at: datetime
    outcome: str
    tags: tuple[str, ...]
    damage: float
    turns: int
    healing: float
    resistance_reduced: float
    damage_buffs: float
    spells: dict[str, tuple[int, float]] = field(default_factory=dict)

    @property
    def damage_per_turn(self) -> float:
        return self.damage / self.turns if self.turns else 0.0


def _enable_foreign_keys(connection: Any, _record: Any) -> None:
    connection.execute("PRAGMA foreign_keys=ON")


def migrate(engine: Engine) -> None:
    if inspect(engine).has_table("alembic_version"):
        with engine.connect() as connection:
            if connection.scalar(text("SELECT version_num FROM alembic_version")) == HEAD:
                return
    # Imported only when there is something to do: it costs memory and start-up time.
    from alembic import command
    from alembic.config import Config

    config = Config()
    config.set_main_option("script_location", str(resource_dir() / "storage" / "migrations"))
    config.set_main_option("path_separator", "os")
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


class CombatRepository:
    def __init__(self, path: Path | str) -> None:
        self._engine = create_engine(f"sqlite:///{path}")
        event.listen(self._engine, "connect", _enable_foreign_keys)
        migrate(self._engine)

    def close(self) -> None:
        self._engine.dispose()

    # -- writing ------------------------------------------------------------------

    def save(self, combat: Combat, tags: Sequence[str] = (), notes: str = "") -> bool:
        """Store a combat. Returns False when it was already there."""
        with Session(self._engine) as session, session.begin():
            if session.get(CombatRow, combat.id):
                return False
            stats = StatsEngine.replay(combat)
            row = CombatRow(
                id=combat.id, started_at=combat.started_at, ended_at=combat.ended_at,
                duration=combat.duration, title=combat.title, state=combat.state.value,
                outcome=combat.outcome.value, origin=combat.origin.value,
                source_name=combat.source_name, rounds=combat.rounds,
                warnings=combat.warnings, favorite=False, tags=list(tags), notes=notes,
            )  # fmt: skip
            row.participants = [self._participant(stats, e) for e in combat.entities.values()]
            payload = gzip.compress(
                _EVENTS.dump_json(combat.events, exclude_none=True, exclude_defaults=True), 6
            )
            row.events = EventLogRow(count=len(combat.events), payload=payload)
            session.add(row)
        return True

    @staticmethod
    def _participant(stats: StatsEngine, entity: Entity) -> ParticipantRow:
        merge = entity.owner is None
        totals = stats.stats_for(entity.name, merge)
        row = ParticipantRow(
            name=entity.name, team=entity.team.value, is_player=entity.is_player,
            breed=entity.breed, owner=entity.owner, count=entity.count, turns=totals.turns,
            damage=totals.damage, taken=totals.taken, healing=totals.healing,
            armor=totals.armor,
            resistance_reduced=stats.effects.resistance_reduced(entity.name, stats.team),
            damage_buffs=stats.effects.damage_buffs(entity.name, stats.team),
        )  # fmt: skip
        spells = set(totals.by_spell) | set(totals.casts_by_spell)
        row.spells = [
            SpellRow(
                spell=spell,
                casts=int(totals.casts_by_spell.get(spell, 0)),
                damage=totals.by_spell.get(spell, 0.0),
            )
            for spell in sorted(spells)
        ]
        return row

    def annotate(
        self, combat_id: str, *, favorite: bool | None = None,
        tags: Sequence[str] | None = None, notes: str | None = None,
    ) -> None:  # fmt: skip
        with Session(self._engine) as session, session.begin():
            row = session.get_one(CombatRow, combat_id)
            if favorite is not None:
                row.favorite = favorite
            if tags is not None:
                row.tags = sorted({t.strip() for t in tags if t.strip()})
            if notes is not None:
                row.notes = notes

    def delete(self, combat_id: str) -> None:
        with Session(self._engine) as session, session.begin():
            session.execute(delete(CombatRow).where(CombatRow.id == combat_id))

    def apply_retention(self, days: int, now: datetime | None = None) -> int:
        """Drop old combats, never favourites. 0 days keeps everything."""
        if days <= 0:
            return 0
        limit = (now or datetime.now()) - timedelta(days=days)
        old = (CombatRow.started_at < limit) & CombatRow.favorite.is_(False)
        with Session(self._engine) as session, session.begin():
            count = session.scalar(select(func.count()).select_from(CombatRow).where(old)) or 0
            session.execute(delete(CombatRow).where(old))
        return count

    # -- reading ------------------------------------------------------------------

    def load(self, combat_id: str) -> Combat:
        with Session(self._engine) as session:
            row = session.get_one(CombatRow, combat_id)
            combat = Combat(
                id=row.id, started_at=row.started_at, ended_at=row.ended_at,
                state=CombatState(row.state), outcome=Outcome(row.outcome),
                origin=Origin(row.origin), source_name=row.source_name, rounds=row.rounds,
                warnings=row.warnings,
            )  # fmt: skip
            combat.entities = {
                p.name: Entity(
                    name=p.name, team=Team(p.team), is_player=p.is_player, breed=p.breed,
                    owner=p.owner, count=p.count,
                )
                for p in row.participants
            }  # fmt: skip
            combat.events = _EVENTS.validate_json(gzip.decompress(row.events.payload))
            return combat

    def list(self, criteria: HistoryFilter | None = None) -> Sequence[CombatSummary]:
        f = criteria or HistoryFilter()
        query = (
            select(CombatRow)
            .options(selectinload(CombatRow.participants))
            .order_by(CombatRow.started_at.desc())
        )
        if f.text:
            enemy = CombatRow.participants.any(
                ParticipantRow.name.icontains(f.text, autoescape=True)
            )
            query = query.where(CombatRow.title.icontains(f.text, autoescape=True) | enemy)
        if f.character:
            query = query.where(
                CombatRow.participants.any(
                    ParticipantRow.is_player & (ParticipantRow.name == f.character)
                )
            )
        if f.outcome:
            query = query.where(CombatRow.outcome == f.outcome)
        if f.since:
            query = query.where(CombatRow.started_at >= f.since)
        if f.until:
            query = query.where(CombatRow.started_at <= f.until)
        if f.min_duration is not None:
            query = query.where(CombatRow.duration >= f.min_duration)
        if f.max_duration is not None:
            query = query.where(CombatRow.duration <= f.max_duration)
        if f.favorites:
            query = query.where(CombatRow.favorite.is_(True))
        if not f.include_simulated:
            query = query.where(CombatRow.origin == Origin.REAL.value)
        with Session(self._engine) as session:
            rows = session.scalars(query).all()
            return [self._summary(row) for row in rows if not f.tag or f.tag in row.tags]

    @staticmethod
    def _summary(row: CombatRow) -> CombatSummary:
        players = [p for p in row.participants if p.is_player]
        enemies = [p for p in row.participants if p.team == Team.ENEMY.value and not p.owner]
        return CombatSummary(
            id=row.id, title=row.title, started_at=row.started_at, duration=row.duration,
            rounds=row.rounds, outcome=row.outcome, origin=row.origin, favorite=row.favorite,
            tags=tuple(row.tags), notes=row.notes, players=tuple(p.name for p in players),
            enemies=tuple(sorted(p.name for p in enemies)),
            damage=sum(p.damage for p in players),
        )  # fmt: skip

    def characters(self) -> Sequence[str]:
        with Session(self._engine) as session:
            query = select(ParticipantRow.name).where(ParticipantRow.is_player).distinct()
            return sorted(session.scalars(query))

    def history_of(self, character: str, include_simulated: bool = False) -> Sequence[HistoryPoint]:
        query = (
            select(ParticipantRow, CombatRow)
            .join(CombatRow, ParticipantRow.combat_id == CombatRow.id)
            .options(selectinload(ParticipantRow.spells))
            .where(ParticipantRow.name == character, ParticipantRow.is_player)
            .order_by(CombatRow.started_at)
        )
        if not include_simulated:
            query = query.where(CombatRow.origin == Origin.REAL.value)
        with Session(self._engine) as session:
            return [
                HistoryPoint(
                    combat_id=c.id, title=c.title, started_at=c.started_at, outcome=c.outcome,
                    tags=tuple(c.tags), damage=p.damage, turns=p.turns, healing=p.healing,
                    resistance_reduced=p.resistance_reduced, damage_buffs=p.damage_buffs,
                    spells={s.spell: (s.casts, s.damage) for s in p.spells},
                )
                for p, c in session.execute(query)
            ]  # fmt: skip


__all__ = ["Base", "CombatRepository", "CombatSummary", "HistoryFilter", "HistoryPoint"]
