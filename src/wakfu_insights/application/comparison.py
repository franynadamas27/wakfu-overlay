"""Checks whether several combats can fairly be compared."""

from __future__ import annotations

from collections.abc import Sequence

from wakfu_insights.domain.events import Origin, Team
from wakfu_insights.domain.models import Combat, CombatState


def differences(combats: Sequence[Combat]) -> list[str]:
    """Codes of the differences that make a comparison unequal."""
    if len(combats) < 2:
        return []

    def enemies(c: Combat) -> frozenset[tuple[str, int]]:
        return frozenset(
            (e.name, e.count)
            for e in c.entities.values()
            if e.team is Team.ENEMY and e.owner is None
        )

    def players(c: Combat) -> frozenset[tuple[str, int | None]]:
        return frozenset((e.name, e.breed) for e in c.entities.values() if e.is_player)

    found = ["difficulty"]  # never present in the log, so it can never be ruled out
    durations = [c.duration for c in combats]
    if min(durations) <= 0 or max(durations) / min(durations) > 1.5:
        found.append("duration")
    if len({enemies(c) for c in combats}) > 1:
        found.append("enemies")
    if len({players(c) for c in combats}) > 1:
        found.append("composition")
    if len({c.outcome for c in combats}) > 1:
        found.append("outcome")
    if any(c.state is CombatState.INCOMPLETE for c in combats):
        found.append("incomplete")
    if len({c.origin for c in combats}) > 1 or any(c.origin is Origin.SIMULATED for c in combats):
        found.append("simulated")
    return found
