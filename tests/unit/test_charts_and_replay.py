from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from wakfu_insights.analytics import charts
from wakfu_insights.analytics.charts import Kind
from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.application.comparison import differences
from wakfu_insights.domain.events import EventType, Team
from wakfu_insights.domain.models import Combat, CombatState, Outcome
from wakfu_insights.platform.windows import parse_hotkey
from wakfu_insights.simulation.generator import demo_combat
from wakfu_insights.simulation.replay import ReplayController


def test_replay_ends_with_the_same_totals(demo: Combat) -> None:
    expected = StatsEngine.replay(demo)
    replay = ReplayController(demo)
    replay.playing = True
    replay.speed = 8
    steps = 0
    while not replay.finished:
        replay.advance(1)
        steps += 1
    length = (demo.events[-1].time - demo.events[0].time).total_seconds()
    assert steps == pytest.approx(length / 8, abs=1)
    assert not replay.playing
    assert replay.engine.ranking(Metric.DAMAGE) == expected.ranking(Metric.DAMAGE)
    assert replay.engine.combat.rounds == demo.rounds
    assert replay.engine.combat.state is demo.state


def test_replay_never_shows_the_future(demo: Combat) -> None:
    replay = ReplayController(demo)
    replay.playing = True
    replay.advance(60)
    shown = replay.engine.combat
    assert 0 < len(shown.events) < len(demo.events)
    assert shown.rounds < demo.rounds
    assert shown.state is CombatState.ACTIVE
    limit = demo.events[0].time + timedelta(seconds=60)
    assert all(e.time <= limit for e in shown.events)
    before = len(demo.events)
    replay.restart()
    assert len(demo.events) == before
    assert not replay.engine.combat.events


def test_replay_steps(demo: Combat) -> None:
    replay = ReplayController(demo)
    first = replay.next_event()
    assert first == demo.events[0]
    replay.next_round()
    replay.next_round()
    assert replay.engine.combat.events[-1].type is EventType.ROUND_STARTED
    replay.playing = False
    assert replay.advance(100) == []


def test_chart_totals_match_the_statistics(demo: Combat) -> None:
    engine = StatsEngine.replay(demo)
    total = engine.total(Metric.DAMAGE)
    by_id = {c.id: c for c in charts.combat_charts(engine)}
    assert len(by_id) == 12
    assert sum(by_id["damage_players"].series[0].y) == total
    assert sum(sum(s.y) for s in by_id["damage_rounds"].series) == total
    assert sum(s.y[-1] for s in by_id["cumulative"].series) == total
    assert sum(by_id["damage_targets"].series[0].y) == total
    for series in by_id["cumulative"].series:
        assert list(series.y) == sorted(series.y)
    name = engine.ranking(Metric.DAMAGE)[0].name
    turns = charts.damage_per_turn(engine, name)
    assert sum(turns.series[0].y) == engine.value(Metric.DAMAGE, name)


def test_effect_timeline_stays_inside_the_fight(demo: Combat) -> None:
    engine = StatsEngine.replay(demo)
    foe = engine.members(Team.ENEMY)[0].name
    chart = charts.effect_timeline(engine, foe)
    assert chart.kind is Kind.TIMELINE
    assert chart.spans
    assert all(0 <= s.start <= s.end <= engine.elapsed for s in chart.spans)


def test_comparison_warnings() -> None:
    base = demo_combat(1, datetime(2026, 1, 1), 8)
    assert differences([base, base.model_copy()]) == ["difficulty", "simulated"]
    short = demo_combat(1, datetime(2026, 1, 1), 2)
    short.outcome = Outcome.DEFEAT
    short.entities = {k: v for k, v in short.entities.items() if k != "Filobravo"}
    found = differences([base, short])
    assert {"duration", "composition", "outcome"} <= set(found)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ctrl+Alt+W", (0x3, 0x57)),
        ("shift+F5", (0x4, 0x74)),
        ("W", None),
        ("Ctrl+", None),
        ("Hyper+W", None),
        ("Ctrl+F13", None),
        ("Ctrl+ñ", None),
    ],
)
def test_parse_hotkey(text: str, expected: tuple[int, int] | None) -> None:
    assert parse_hotkey(text) == expected
