"""Replay a finished combat, simulated or real, at an adjustable speed."""

from __future__ import annotations

from datetime import timedelta

from wakfu_insights.analytics.engine import StatsEngine
from wakfu_insights.analytics.support import SupportProfile
from wakfu_insights.domain.events import CombatEvent, EventType
from wakfu_insights.domain.models import Combat, CombatState


class ReplayController:
    def __init__(self, combat: Combat, profile: SupportProfile | None = None) -> None:
        self.combat = combat
        self.profile = profile
        self.speed = 1.0
        self.playing = False
        self.restart()

    def restart(self) -> None:
        self.index = 0
        # The engine gets its own growing copy, so no view can show events from the future.
        shown = self.combat.model_copy(
            update={"events": [], "rounds": 0, "state": CombatState.ACTIVE}
        )
        self.engine = StatsEngine(shown, self.profile)
        events = self.combat.events
        self._cursor = events[0].time if events else self.combat.started_at

    @property
    def finished(self) -> bool:
        return self.index >= len(self.combat.events)

    def advance(self, seconds: float) -> list[CombatEvent]:
        """Let ``seconds`` of wall time pass."""
        if not self.playing:
            return []
        self._cursor += timedelta(seconds=seconds * self.speed)
        shown = []
        while not self.finished and self.combat.events[self.index].time <= self._cursor:
            shown.append(self._step())
        if self.finished:
            self.playing = False
        return shown

    def next_event(self) -> CombatEvent | None:
        return None if self.finished else self._step()

    def next_round(self) -> None:
        while not self.finished:
            following = self.combat.events[self.index]
            self._step()
            if following.type is EventType.ROUND_STARTED and self.index > 2:
                return

    def _step(self) -> CombatEvent:
        event = self.combat.events[self.index]
        combat = self.engine.combat
        combat.events.append(event)
        if event.type is EventType.ROUND_STARTED:
            combat.rounds += 1
        self.engine.consume(event)
        self.index += 1
        if self.finished:
            combat.state = self.combat.state
        self._cursor = max(self._cursor, event.time)
        return event
