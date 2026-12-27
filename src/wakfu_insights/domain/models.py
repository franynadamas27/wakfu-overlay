"""Combat entities and aggregate."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from .events import CombatEvent, Origin, Team

# Breed ids printed by the client when a fighter joins. Verified against real logs for
# 3, 5, 7, 8 and 20; the remaining ids follow the public class order.
CLASS_BY_BREED: dict[int, str] = {
    1: "Feca",
    2: "Osamodas",
    3: "Anutrof",
    4: "Sram",
    5: "Xelor",
    6: "Zurcarák",
    7: "Aniripsa",
    8: "Yopuka",
    9: "Ocra",
    10: "Sadida",
    11: "Sacrógrito",
    12: "Pandawa",
    13: "Tymador",
    14: "Zobal",
    15: "Uginak",
    16: "Steamer",
    18: "Selotrop",
    19: "Hipermago",
    20: "Belíade",
}


class Outcome(StrEnum):
    VICTORY = "victory"
    DEFEAT = "defeat"
    UNKNOWN = "unknown"
    ABANDONED = "abandoned"


class CombatState(StrEnum):
    IDLE = "idle"
    PREPARATION = "preparation"
    ACTIVE = "active"
    FINISHED = "finished"
    INCOMPLETE = "incomplete"


class Entity(BaseModel):
    name: str
    team: Team = Team.UNKNOWN
    is_player: bool = False
    breed: int | None = None
    owner: str | None = None
    count: int = 1  # fighters sharing this name; the log cannot tell them apart

    @property
    def class_name(self) -> str | None:
        return CLASS_BY_BREED.get(self.breed or 0) if self.is_player else None


class Combat(BaseModel):
    id: str
    started_at: datetime
    ended_at: datetime | None = None
    state: CombatState = CombatState.PREPARATION
    outcome: Outcome = Outcome.UNKNOWN
    origin: Origin = Origin.REAL
    source_name: str = ""
    entities: dict[str, Entity] = Field(default_factory=dict)
    events: list[CombatEvent] = Field(default_factory=list)
    rounds: int = 0
    warnings: list[str] = Field(default_factory=list)

    @property
    def duration(self) -> float:
        end = self.ended_at or (self.events[-1].time if self.events else self.started_at)
        return max(0.0, (end - self.started_at).total_seconds())

    @property
    def title(self) -> str:
        """Enemy with the most damage taken; no boss flag exists in the log."""
        from .events import EventType

        taken: dict[str, float] = {}
        for event in self.events:
            if event.type is EventType.DAMAGE_DEALT and event.target and event.value:
                entity = self.entities.get(event.target)
                if entity and entity.team is Team.ENEMY and not entity.owner:
                    share = event.value / max(1, entity.count)
                    taken[event.target] = taken.get(event.target, 0) + share
        if taken:
            return max(taken, key=lambda name: taken[name])
        enemies = [e.name for e in self.entities.values() if e.team is Team.ENEMY]
        return enemies[0] if enemies else "?"
