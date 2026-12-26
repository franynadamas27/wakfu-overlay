"""Database tables. Changes need an Alembic migration in ``migrations/versions``."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, LargeBinary
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class CombatRow(Base):
    __tablename__ = "combats"

    id: Mapped[str] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(index=True)
    ended_at: Mapped[datetime | None]
    duration: Mapped[float]
    title: Mapped[str] = mapped_column(index=True)
    state: Mapped[str]
    outcome: Mapped[str] = mapped_column(index=True)
    origin: Mapped[str] = mapped_column(index=True)
    source_name: Mapped[str]
    rounds: Mapped[int]
    warnings: Mapped[list[str]] = mapped_column(JSON)
    favorite: Mapped[bool] = mapped_column(default=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(default="")

    participants: Mapped[list[ParticipantRow]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )
    events: Mapped[EventLogRow] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class ParticipantRow(Base):
    """An entity of a combat with its totals; owned summons are included in their owner."""

    __tablename__ = "combat_participants"

    id: Mapped[int] = mapped_column(primary_key=True)
    combat_id: Mapped[str] = mapped_column(ForeignKey("combats.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(index=True)
    team: Mapped[str]
    is_player: Mapped[bool]
    breed: Mapped[int | None]
    owner: Mapped[str | None]
    count: Mapped[int]
    turns: Mapped[int]
    damage: Mapped[float]
    taken: Mapped[float]
    healing: Mapped[float]
    armor: Mapped[float]
    resistance_reduced: Mapped[float]
    damage_buffs: Mapped[float]

    spells: Mapped[list[SpellRow]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class SpellRow(Base):
    __tablename__ = "spell_statistics"

    id: Mapped[int] = mapped_column(primary_key=True)
    participant_id: Mapped[int] = mapped_column(
        ForeignKey("combat_participants.id", ondelete="CASCADE"), index=True
    )
    spell: Mapped[str] = mapped_column(index=True)
    casts: Mapped[int]
    damage: Mapped[float]


class EventLogRow(Base):
    """All events of a combat as gzip-compressed JSON lines (about 25x smaller than rows)."""

    __tablename__ = "combat_events"

    combat_id: Mapped[str] = mapped_column(
        ForeignKey("combats.id", ondelete="CASCADE"), primary_key=True
    )
    count: Mapped[int]
    payload: Mapped[bytes] = mapped_column(LargeBinary)
