"""Base resistances of monsters, from the bundled copy of the Wakfu Wiki."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ELEMENTS = ("fire", "water", "earth", "air")

# Names of the Spanish client whose wiki page lacks a Spanish name. "Crújian Jerry" and the
# Zordfish names are confirmed by the item texts Ankama publishes; the others were paired by
# name within the same family.
SPANISH = {
    "Cruken polar": "Polar Crackern",
    "Crugmita": "Crackmite",
    "Cructita": "Cracktite",
    "Crújian Jerry": "Hagen Daz",
    "Arquero norteño": "Northern Archer",
    "Bárbaro norteño": "Northern Brute",
    "Guarda norteño": "Northern Guard",
    "Rastreador norteño": "Northern Tracker",
    "Kya, Mizz Frizz": "Kya, Missiz Freezz",
    "Pez zespadín": "Zordfish",
    "Zespadín Negro": "Black Zordfish",
    "Lágrima de Ogrest": "Ogrest's Tear (monster)",
}


@dataclass(frozen=True)
class Monster:
    name: str
    resistance: dict[str, float]  # flat points by element
    spanish: str | None = None
    family: str | None = None
    level: int | None = None


@cache
def monsters() -> dict[str, Monster]:
    path = Path(__file__).parents[1] / "data" / "monsters.json"
    if not path.is_file():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8"))["monsters"]
    return {
        name: Monster(name, row["resistance"], row.get("es"), row.get("family"), row.get("level"))
        for name, row in rows.items()
    }


@cache
def _by_name() -> dict[str, Monster]:
    catalog = monsters()
    names = {m.name.casefold(): m for m in catalog.values()}
    names |= {m.spanish.casefold(): m for m in catalog.values() if m.spanish}
    names |= {es.casefold(): catalog[en] for es, en in SPANISH.items() if en in catalog}
    return names


def find(name: str) -> Monster | None:
    """The monster with exactly this name; similar names are never guessed."""
    return _by_name().get(name.casefold())
