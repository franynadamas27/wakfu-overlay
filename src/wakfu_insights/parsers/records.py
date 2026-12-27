"""Typed records produced by parsers, one per relevant log line."""

from __future__ import annotations

from dataclasses import dataclass

from wakfu_insights.domain.events import Element, Stat


@dataclass(frozen=True, slots=True)
class FighterJoined:
    fight_id: str
    name: str
    breed: int
    fighter_id: str
    ai: bool


@dataclass(frozen=True, slots=True)
class FightEnded:
    fight_id: str | None


@dataclass(frozen=True, slots=True)
class SpellCast:
    caster: str
    spell: str
    critical: bool


@dataclass(frozen=True, slots=True)
class HpChange:
    target: str
    amount: float  # negative for damage
    element: Element | None
    secondary: Element | None
    label: str | None
    marked: bool  # the client printed an (unexplained) empty marker before the element


@dataclass(frozen=True, slots=True)
class StatChange:
    target: str
    amount: float
    percent: bool
    stat: Stat
    stat_name: str
    element: Element | None
    label: str | None


@dataclass(frozen=True, slots=True)
class ArmorGained:
    target: str
    amount: float
    label: str | None


@dataclass(frozen=True, slots=True)
class StateApplied:
    target: str
    state: str
    level: int
    label: str | None


@dataclass(frozen=True, slots=True)
class StateRemoved:
    target: str
    state: str


@dataclass(frozen=True, slots=True)
class MechanismPlaced:
    owner: str
    name: str
    label: str | None


@dataclass(frozen=True, slots=True)
class Summoned:
    owner: str
    name: str


@dataclass(frozen=True, slots=True)
class Transformed:
    name: str
    into: str


@dataclass(frozen=True, slots=True)
class Died:
    name: str
    knocked_out: bool


@dataclass(frozen=True, slots=True)
class Revived:
    name: str


@dataclass(frozen=True, slots=True)
class TurnEnded:
    """End of a player's turn. ``name`` is only known when the player passed."""

    name: str | None


@dataclass(frozen=True, slots=True)
class RewardGained:
    """Kamas awarded; only seen right before a won fight closes."""


@dataclass(frozen=True, slots=True)
class Note:
    """Understood but purely descriptive line (movement, flavour text...)."""

    target: str | None
    text: str


@dataclass(frozen=True, slots=True)
class Unknown:
    """Combat line that no rule matched."""

    shape: str


Record = (
    FighterJoined
    | FightEnded
    | SpellCast
    | HpChange
    | StatChange
    | ArmorGained
    | StateApplied
    | StateRemoved
    | MechanismPlaced
    | Summoned
    | Transformed
    | Died
    | Revived
    | TurnEnded
    | RewardGained
    | Note
    | Unknown
)
