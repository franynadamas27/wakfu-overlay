from __future__ import annotations

from datetime import date

from wakfu_insights.application.tracker import CombatTracker
from wakfu_insights.domain.models import Combat
from wakfu_insights.ingestion.source import LinePipeline

ROSTER = (
    ("Xel", 5, False),
    ("Yop", 8, False),
    ("Panda", 12, False),
    ("Boss", 500, True),
)


def chat(at: str, text: str) -> str:
    return f"{at},000 - [Información (combate)] {text}"


def join(at: str, name: str, breed: int, uid: int, ai: bool, fight: int = 1) -> str:
    return (
        f" INFO {at},000 [AWT-EventQueue-0] (abc:1) - [_FL_] fightId={fight} "
        f"{name} breed : {breed} "
        f"[{uid}] isControlledByAI={'true' if ai else 'false'} obstacleId : -1 join the fight"
    )


def roster(at: str = "20:00:00", fight: int = 1) -> list[str]:
    return [join(at, n, b, i, ai, fight) for i, (n, b, ai) in enumerate(ROSTER, 1)]


def end(at: str, fight: int = 1) -> str:
    return f" INFO {at},000 [AWT-EventQueue-0] (abc:1) - [FIGHT] End fight with id {fight}"


def run(lines: list[str], close: bool = True) -> list[Combat]:
    done: list[Combat] = []
    tracker = CombatTracker("test", on_finished=done.append)
    LinePipeline(tracker, date(2026, 1, 1)).feed(lines)
    if close:
        tracker.close()
    return done
