"""Normalized, source-independent combat events."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class EventType(StrEnum):
    FIGHT_STARTED = "FIGHT_STARTED"
    FIGHT_ENDED = "FIGHT_ENDED"
    ROUND_STARTED = "ROUND_STARTED"
    TURN_STARTED = "TURN_STARTED"
    TURN_ENDED = "TURN_ENDED"
    ENTITY_JOINED = "ENTITY_JOINED"
    ENTITY_DIED = "ENTITY_DIED"
    ENTITY_REVIVED = "ENTITY_REVIVED"
    SPELL_CAST = "SPELL_CAST"
    DAMAGE_DEALT = "DAMAGE_DEALT"
    HEAL_RECEIVED = "HEAL_RECEIVED"
    ARMOR_GRANTED = "ARMOR_GRANTED"
    ARMOR_ABSORBED = "ARMOR_ABSORBED"
    EFFECT_APPLIED = "EFFECT_APPLIED"
    EFFECT_REMOVED = "EFFECT_REMOVED"
    RESISTANCE_REDUCED = "RESISTANCE_REDUCED"
    RESISTANCE_INCREASED = "RESISTANCE_INCREASED"
    DAMAGE_BUFF_APPLIED = "DAMAGE_BUFF_APPLIED"
    DAMAGE_DEBUFF_APPLIED = "DAMAGE_DEBUFF_APPLIED"
    SUMMON_CREATED = "SUMMON_CREATED"
    SUMMON_REMOVED = "SUMMON_REMOVED"
    RESOURCE_CHANGED = "RESOURCE_CHANGED"
    STAT_CHANGED = "STAT_CHANGED"


class Quality(StrEnum):
    """How much a value can be trusted."""

    OBSERVED = "observed"  # stated literally by the source
    INFERRED = "inferred"  # deduced from context, e.g. who dealt a hit
    ESTIMATED = "estimated"  # result of a model
    UNKNOWN = "unknown"  # could not be attributed


class Origin(StrEnum):
    REAL = "real"
    SIMULATED = "simulated"


class Element(StrEnum):
    FIRE = "fire"
    WATER = "water"
    EARTH = "earth"
    AIR = "air"
    LIGHT = "light"
    STASIS = "stasis"
    NEUTRAL = "neutral"
    ALL = "all"


class Stat(StrEnum):
    AP = "ap"
    MP = "mp"
    WP = "wp"
    RANGE = "range"
    RESISTANCE = "resistance"
    DAMAGE_INFLICTED = "damage_inflicted"
    DAMAGE_RECEIVED = "damage_received"
    CRITICAL_HIT = "critical_hit"
    MASTERY = "mastery"
    HEALS_PERFORMED = "heals_performed"
    LOCK = "lock"
    DODGE = "dodge"
    WILL = "will"
    BLOCK = "block"
    OTHER = "other"


class Team(StrEnum):
    ALLY = "ally"
    ENEMY = "enemy"
    UNKNOWN = "unknown"


class CombatEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    combat_id: str
    seq: int
    time: datetime
    type: EventType
    round: int = 0
    turn: int = 0
    turn_owner: str | None = None
    source: str | None = None
    target: str | None = None
    # Player that controls ``source`` when it is a summon or mechanism.
    owner: str | None = None
    spell: str | None = None
    # Label printed by the game after the value: the state, aura or item responsible.
    label: str | None = None
    value: float | None = None
    unit: str | None = None  # "hp", "points" or "percent"
    element: Element | None = None
    secondary_element: Element | None = None
    critical: bool | None = None
    indirect: bool = False
    stat: Stat | None = None
    stat_name: str | None = None
    text: str | None = None
    quality: Quality = Quality.OBSERVED
    origin: Origin = Origin.REAL

    @property
    def id(self) -> str:
        return f"{self.combat_id}:{self.seq}"
