"""Counterfactual estimate of the damage enabled by buffs and resistance reductions.

Formula (https://wakfu.wiki.gg/wiki/Damage)::

    damage = base * mastery * orientation * critical * (1 + DI/100) * (1 - resistance)
    1 - resistance = 0.8 ** (flat / 100)

Only the ratio between the observed and the counterfactual damage matters, so everything
that support does not change cancels out. That includes the base resistance of the target:
``0.8 ** ((base - removed) / 100) / 0.8 ** (base / 100)`` is ``0.8 ** (-removed / 100)``.
Allies can remove at most 200 points from a target. What is still needed is the attacker's own
damage inflicted (DI), which the log lacks and the user enters; without it 0 % is assumed.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from itertools import combinations
from math import factorial

from pydantic import BaseModel, Field

from wakfu_insights.domain.events import CombatEvent, EventType, Quality, Stat

from .effects import EffectLedger, Interval
from .monsters import Monster, find, monsters

MAX_REMOVED = 200.0  # flat points, all allies together
_MAX_PARTS = 10  # Shapley is exponential in the number of contributions


class SupportProfile(BaseModel):
    """Values the log does not contain."""

    base_damage_inflicted: dict[str, float] = Field(default_factory=dict)  # percent
    monster: dict[str, str] = Field(default_factory=dict)  # chosen wiki page; "" for none

    def monster_for(self, name: str) -> Monster | None:
        chosen = self.monster.get(name)
        return find(name) if chosen is None else monsters().get(chosen)


@dataclass
class Help:
    """Extra damage one supporter gave to one attacker."""

    resistance: float = 0.0  # by lowering the target's resistance
    inflicted: float = 0.0  # by raising the attacker's damage inflicted

    @property
    def total(self) -> float:
        return self.resistance + self.inflicted


def modifier(damage_inflicted: float, removed_resistance: float) -> float:
    """Damage relative to no damage inflicted and no resistance removed."""
    removed = min(MAX_REMOVED, removed_resistance)
    return float(max(0.0, 1 + damage_inflicted / 100) * 0.8 ** (-removed / 100))


def shapley[K: Hashable](
    players: Iterable[K], worth: Callable[[frozenset[K]], float]
) -> dict[K, float]:
    """Exact Shapley values; they add up to ``worth(all) - worth(nobody)``."""
    names = list(dict.fromkeys(players))
    n = len(names)
    cache = {
        frozenset(c): worth(frozenset(c)) for k in range(n + 1) for c in combinations(names, k)
    }
    values = dict.fromkeys(names, 0.0)
    for name in names:
        others = [other for other in names if other != name]
        for k in range(n):
            weight = factorial(k) * factorial(n - k - 1) / factorial(n)
            for chosen in combinations(others, k):
                without = frozenset(chosen)
                values[name] += weight * (cache[without | {name}] - cache[without])
    return values


class SupportEstimator:
    def __init__(self, profile: SupportProfile | None = None) -> None:
        self.profile = profile or SupportProfile()
        self.help: dict[str, dict[str, Help]] = {}  # attacker, then supporter
        self.assumed: set[str] = set()  # attackers whose own damage inflicted is unknown
        self.estimated_hits = 0
        self.skipped_hits = 0

    @property
    def available(self) -> bool:
        return self.estimated_hits > 0

    @property
    def extra_damage(self) -> dict[str, float]:
        """Total by supporter."""
        result: dict[str, float] = {}
        for supporters in self.help.values():
            for name, given in supporters.items():
                result[name] = result.get(name, 0.0) + given.total
        return result

    @property
    def coverage(self) -> float:
        total = self.estimated_hits + self.skipped_hits
        return self.estimated_hits / total if total else 0.0

    def observe_hit(
        self, hit: CombatEvent, effects: EffectLedger, ally: Callable[[str | None], str | None]
    ) -> None:
        """``ally`` gives the player behind a name of the attacker's team, or None."""
        parts = self.estimate(hit, effects, ally)
        if parts is None:
            self.skipped_hits += 1
            return
        self.estimated_hits += 1
        attacker = ally(hit.source) or ""
        for (name, stat), value in parts.items():
            given = self.help.setdefault(attacker, {}).setdefault(name, Help())
            if stat is Stat.RESISTANCE:
                given.resistance += value
            else:
                given.inflicted += value

    def estimate(
        self, hit: CombatEvent, effects: EffectLedger, ally: Callable[[str | None], str | None]
    ) -> dict[tuple[str, Stat], float] | None:
        """Extra damage of one hit by supporter and way of helping; None if unknown."""
        attacker = ally(hit.source)
        if not attacker or not hit.source or not hit.target or hit.quality is Quality.UNKNOWN:
            return None
        if not hit.value:
            return {}
        base = self.profile.base_damage_inflicted
        own_di = base.get(hit.source, base.get(attacker))
        if own_di is None:
            self.assumed.add(attacker)
            own_di = 0.0

        own_removed = 0.0
        parts: dict[tuple[str, Stat], float] = {}
        for effect in effects.active_on(hit.source):
            if effect.stat is not Stat.DAMAGE_INFLICTED or effect.unit != "percent":
                continue
            signed = effect.value if effect.kind is EventType.DAMAGE_BUFF_APPLIED else -effect.value
            author = ally(effect.source)
            if signed > 0 and author and author != attacker:
                key = (author, Stat.DAMAGE_INFLICTED)
                parts[key] = parts.get(key, 0.0) + signed
            else:
                own_di += signed
        for effect in effects.active_on(hit.target):
            if effect.kind is not EventType.RESISTANCE_REDUCED or not _applies(effect, hit):
                continue
            author = ally(effect.source)
            if author == attacker:
                own_removed += effect.value
            elif author:
                key = (author, Stat.RESISTANCE)
                parts[key] = parts.get(key, 0.0) + effect.value

        if not parts:
            return {}
        if len(parts) > _MAX_PARTS:
            return None

        def worth(chosen: frozenset[tuple[str, Stat]]) -> float:
            di, removed = own_di, own_removed
            for key in chosen:
                if key[1] is Stat.RESISTANCE:
                    removed += parts[key]
                else:
                    di += parts[key]
            return modifier(di, removed)

        full = worth(frozenset(parts))
        if full <= 0:
            return None
        return {key: hit.value * part / full for key, part in shapley(parts, worth).items()}


def _applies(effect: Interval, hit: CombatEvent) -> bool:
    element = hit.secondary_element or hit.element
    return effect.element in (None, "all") or (
        element is not None and effect.element == element.value
    )
