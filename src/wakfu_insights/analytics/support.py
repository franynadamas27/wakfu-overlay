"""Counterfactual estimate of the damage enabled by buffs and resistance reductions.

Formula (https://wakfu.wiki.gg/wiki/Damage, revision of June 2026)::

    damage = base * mastery * orientation * critical * (1 + DI/100) * (1 - resistance)
    resistance(flat) = 1 - 0.8 ** (flat / 100), capped at 90 %; floor -200 flat by spells

For a hit, base, mastery, orientation and critical cancel out in the ratio between the
observed and the counterfactual damage, so only the attacker's total damage inflicted (DI)
and the target's flat resistance are needed. The log contains neither. The first comes from
a profile entered by the user (or the simulator). The second comes from the same profile or,
failing that, from the bundled wiki data. Without both nothing is estimated.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from itertools import combinations
from math import factorial

from pydantic import BaseModel, Field

from wakfu_insights.domain.events import CombatEvent, Element, EventType, Quality, Stat

from .effects import EffectLedger, Interval
from .monsters import Monster, find, monsters

FORMULA_VERSION = "wiki-2026-06"
RESISTANCE_CAP = 0.90
RESISTANCE_FLOOR = -200.0
_MAX_PLAYERS = 8  # Shapley is exponential in the number of contributors


class SupportProfile(BaseModel):
    """Values the log does not contain."""

    base_damage_inflicted: dict[str, float] = Field(default_factory=dict)  # percent
    base_resistance: dict[str, float] = Field(default_factory=dict)  # flat points, wins
    monster: dict[str, str] = Field(default_factory=dict)  # chosen wiki page; "" for none

    def monster_for(self, name: str) -> Monster | None:
        chosen = self.monster.get(name)
        return find(name) if chosen is None else monsters().get(chosen)

    def resistance(self, name: str, element: Element | None) -> float | None:
        if name in self.base_resistance:
            return self.base_resistance[name]
        monster = self.monster_for(name)
        return monster.resistance.get(element.value) if monster and element else None


def resistance_ratio(flat: float) -> float:
    """Fraction of damage removed. Negative flat resistance increases damage."""
    return float(min(RESISTANCE_CAP, 1 - 0.8 ** (flat / 100)))


def modifier(damage_inflicted: float, flat_resistance: float) -> float:
    flat = max(RESISTANCE_FLOOR, flat_resistance)
    return max(0.0, 1 + damage_inflicted / 100) * (1 - resistance_ratio(flat))


def shapley(players: Iterable[str], worth: Callable[[frozenset[str]], float]) -> dict[str, float]:
    """Exact Shapley values; they add up to ``worth(all) - worth(nobody)``."""
    names = sorted(set(players))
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
        self.extra_damage: dict[str, float] = {}
        self.estimated_hits = 0
        self.skipped_hits = 0

    @property
    def available(self) -> bool:
        return self.estimated_hits > 0

    @property
    def coverage(self) -> float:
        total = self.estimated_hits + self.skipped_hits
        return self.estimated_hits / total if total else 0.0

    def observe_hit(self, hit: CombatEvent, effects: EffectLedger) -> None:
        result = self.estimate(hit, effects)
        if result is None:
            self.skipped_hits += 1
            return
        self.estimated_hits += 1
        for name, value in result.items():
            self.extra_damage[name] = self.extra_damage.get(name, 0.0) + value

    def estimate(self, hit: CombatEvent, effects: EffectLedger) -> dict[str, float] | None:
        """Extra damage per supporter for one hit, or None when data is missing."""
        if not hit.source or not hit.target or not hit.value or hit.quality is Quality.UNKNOWN:
            return None
        attacker = hit.owner or hit.source
        base_di = self.profile.base_damage_inflicted.get(hit.source)
        base_resistance = self.profile.resistance(hit.target, hit.secondary_element or hit.element)
        if base_di is None or base_resistance is None:
            return None

        own_di = base_di
        own_resistance = base_resistance
        buffs: dict[str, float] = {}
        reductions: dict[str, float] = {}
        for effect in effects.active_on(hit.source):
            if effect.stat is not Stat.DAMAGE_INFLICTED or effect.unit != "percent":
                continue
            signed = effect.value if effect.kind is EventType.DAMAGE_BUFF_APPLIED else -effect.value
            if signed > 0 and effect.source and effect.source != attacker:
                buffs[effect.source] = buffs.get(effect.source, 0.0) + signed
            else:
                own_di += signed
        for effect in effects.active_on(hit.target):
            if effect.stat is not Stat.RESISTANCE or not _applies(effect, hit):
                continue
            if effect.kind is EventType.RESISTANCE_REDUCED and effect.source != attacker:
                author = effect.source or "?"
                reductions[author] = reductions.get(author, 0.0) + effect.value
            else:
                sign = -1 if effect.kind is EventType.RESISTANCE_REDUCED else 1
                own_resistance += sign * effect.value

        contributors = set(buffs) | set(reductions)
        if not contributors:
            return {}
        if len(contributors) > _MAX_PLAYERS:
            return None

        def worth(coalition: frozenset[str]) -> float:
            di = own_di + sum(buffs.get(name, 0.0) for name in coalition)
            flat = own_resistance - sum(reductions.get(name, 0.0) for name in coalition)
            return modifier(di, flat)

        full = worth(frozenset(contributors))
        if full <= 0:
            return None
        return {
            name: hit.value * share / full for name, share in shapley(contributors, worth).items()
        }


def _applies(effect: Interval, hit: CombatEvent) -> bool:
    element = hit.secondary_element or hit.element
    return effect.element in (None, "all") or (
        element is not None and effect.element == element.value
    )
