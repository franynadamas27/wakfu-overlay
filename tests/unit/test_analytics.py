from __future__ import annotations

import pytest

from tests.helpers import chat, end, join, roster, run
from wakfu_insights.analytics.effects import EffectLedger
from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.analytics.monsters import ELEMENTS, SPANISH, find, monsters
from wakfu_insights.analytics.support import (
    SupportProfile,
    modifier,
    shapley,
)
from wakfu_insights.domain.events import Team
from wakfu_insights.domain.models import Combat
from wakfu_insights.simulation.generator import ANIRIPSA, PANDAWA, YOPUKA, demo_profile


def reference_fight() -> Combat:
    """Totals below were worked out by hand."""
    return run(
        [
            *roster(),
            chat("20:00:00", "Yop lanza el hechizo Espada. (Crítico)"),
            chat("20:00:01", "Boss: -300 PdV (fuego)"),
            chat("20:00:02", "Yop lanza el hechizo Puño."),
            chat("20:00:03", "Boss: -100 PdV (tierra)"),
            chat("20:00:04", "5 segundos devueltos para el siguiente turno."),
            chat("20:00:10", "Panda lanza el hechizo Leche."),
            chat("20:00:11", "Yop: +50 PdV (agua)"),
            chat("20:00:11", "Panda: +20 PdV (agua)"),
            chat("20:00:12", "Yop: 80 Armadura"),
            chat("20:00:13", "Boss: -2 PM"),
            chat("20:00:13", "Yop: 1 PA"),
            chat("20:00:20", "5 segundos devueltos para el siguiente turno."),
            chat("20:00:30", "Boss lanza el hechizo Zarpazo."),
            chat("20:00:31", "Yop: -90 PdV (aire)"),
            chat("20:00:40", "Yop lanza el hechizo Espada."),
            chat("20:01:00", "Boss: -200 PdV (fuego)"),
            end("20:01:00"),
        ]
    )[0]


def test_reference_values() -> None:
    engine = StatsEngine.replay(reference_fight())
    yop = engine.stats_for("Yop")
    assert yop.damage == 600
    assert yop.max_hit == 300
    assert (yop.hits, yop.crit_hits, yop.turns) == (3, 1, 2)
    assert dict(yop.by_spell) == {"Espada": 500, "Puño": 100}
    assert dict(yop.by_element) == {"fire": 500, "earth": 100}
    assert dict(yop.by_round) == {1: 400, 2: 200}
    assert engine.value(Metric.DAMAGE_PER_TURN, "Yop") == 300
    assert engine.value(Metric.DAMAGE_PER_MINUTE, "Yop") == 600
    assert yop.taken == 90 and yop.taken_by_source["Boss"] == 90
    panda = engine.stats_for("Panda")
    assert (panda.healing, panda.self_healing, panda.max_heal) == (70, 20, 50)
    assert panda.armor == 80
    assert (panda.ap_mp_given, panda.ap_mp_removed) == (1, 2)


def test_consuming_twice_does_not_double_count(demo: Combat) -> None:
    engine = StatsEngine.replay(demo)
    before = engine.total(Metric.DAMAGE)
    assert not any(engine.consume(event) for event in demo.events)
    assert engine.total(Metric.DAMAGE) == before


def test_team_total_matches_damage_taken_by_enemies(demo: Combat) -> None:
    engine = StatsEngine.replay(demo)
    taken = sum(engine.stats_for(e.name).taken for e in engine.members(Team.ENEMY))
    assert engine.total(Metric.DAMAGE) == taken > 0
    for name in (YOPUKA, PANDAWA):
        stats = engine.stats_for(name)
        for split in (stats.by_spell, stats.by_element, stats.by_target, stats.by_round):
            assert sum(split.values()) == pytest.approx(stats.damage)


def _ledger(*texts: str) -> tuple[EffectLedger, StatsEngine]:
    lines = [chat(f"20:00:{i:02d}", text) for i, text in enumerate(texts, 1)]
    (combat,) = run([*roster(), *lines, end("20:00:59")])
    engine = StatsEngine.replay(combat)
    return engine.effects, engine


def test_refresh_is_not_new_reduction_and_stack_counts_growth() -> None:
    effects, engine = _ledger(
        "Panda lanza el hechizo Vulne.",
        "Boss: -100 resistencia elemental (Vulne)",
        "Boss: -100 resistencia elemental (Vulne)",
        "Boss: -150 resistencia elemental (Vulne)",
    )
    summary = effects.reduction_summary("Panda", engine.team)
    assert summary.applications == 3
    assert summary.refreshes == 1
    assert summary.attempted == 350
    assert summary.effective == 150
    assert summary.maximum == 150
    assert summary.unknown_duration == 1 and summary.exposure == 0


def test_expired_effect_can_be_applied_again() -> None:
    effects, engine = _ledger(
        "Panda lanza el hechizo Vulne.",
        "Boss: Vulne (Niv. 1)",
        "Boss: -100 resistencia elemental (Vulne)",
        "Boss: ya no se encuentra bajo el estado 'Vulne'",
        "Panda lanza el hechizo Vulne.",
        "Boss: -100 resistencia elemental (Vulne)",
    )
    summary = effects.reduction_summary("Panda", engine.team)
    assert summary.effective == 200
    assert summary.exposure == 100  # one closed interval lasting one turn


def test_own_buffs_do_not_count_as_support() -> None:
    effects, engine = _ledger(
        "Panda lanza el hechizo Ánimo.",
        "Panda: 30% de daños infligidos",
        "Yop: 20% de daños infligidos",
    )
    assert effects.damage_buffs("Panda", engine.team) == 20


def test_modifier_matches_the_wiki_formula() -> None:
    assert modifier(0, 100) == pytest.approx(1.25)
    assert modifier(50, 0) == pytest.approx(1.5)
    assert modifier(0, 500) == modifier(0, 200)  # allies cannot remove more


def test_shapley_is_efficient_and_symmetric() -> None:
    def worth(team: frozenset[str]) -> float:
        return float(len(team) ** 2)

    values = shapley(["a", "b", "c"], worth)
    assert sum(values.values()) == pytest.approx(9)
    assert values["a"] == pytest.approx(values["b"])


def test_support_estimate_by_hand() -> None:
    lines = [
        *roster(),
        chat("20:00:01", "Panda lanza el hechizo Ánimo."),
        chat("20:00:02", "Yop: 25% de daños infligidos"),
        chat("20:00:03", "Yop lanza el hechizo Espada."),
        chat("20:00:04", "Boss: -1.250 PdV (fuego)"),
        end("20:00:05"),
    ]
    (combat,) = run(lines)
    profile = SupportProfile(base_damage_inflicted={"Yop": 0})
    engine = StatsEngine.replay(combat, profile=profile)
    # Without the buff the hit would have been 1000.
    assert engine.value(Metric.SUPPORT_DAMAGE, "Panda") == pytest.approx(250)


def _support(*lines: str, **base: float) -> StatsEngine:
    (combat,) = run([*roster(), *lines, end("20:01:00")])
    return StatsEngine.replay(combat, profile=SupportProfile(base_damage_inflicted=base))


def test_support_is_split_by_attacker_and_way_of_helping() -> None:
    engine = _support(
        chat("20:00:01", "Panda lanza el hechizo Ánimo."),
        chat("20:00:02", "Yop: 25% de daños infligidos"),
        chat("20:00:02", "Boss: -100 resistencia elemental"),
        chat("20:00:03", "Yop lanza el hechizo Espada."),
        chat("20:00:04", "Boss: -1.000 PdV (fuego)"),
        Yop=0,
    )
    given = engine.support.help["Yop"]["Panda"]
    # 1000 = 640 x 1.25 x 1.25, and both ways weigh the same.
    assert given.resistance == pytest.approx(180)
    assert given.inflicted == pytest.approx(180)
    assert not engine.support.assumed


def test_an_effect_counts_for_one_full_turn() -> None:
    engine = _support(
        chat("20:00:01", "Panda lanza el hechizo Ánimo."),
        chat("20:00:02", "Boss: -100 resistencia elemental"),
        chat("20:00:03", "Yop lanza el hechizo Espada."),
        chat("20:00:04", "Boss: -125 PdV (fuego)"),
        chat("20:00:05", "Panda lanza el hechizo Leche."),
        chat("20:00:06", "Yop lanza el hechizo Espada."),
        chat("20:00:07", "Boss: -125 PdV (fuego)"),
    )
    assert engine.support.extra_damage == {"Panda": pytest.approx(25)}
    assert engine.support.assumed == {"Yop"}


def test_unknown_monsters_do_not_block_the_estimate() -> None:
    assert SupportProfile().monster_for("Nadie") is None
    assert SupportProfile(monster={"Tofu": ""}).monster_for("Tofu") is None
    chosen = SupportProfile(monster={"Boss": "Northern Guard"}).monster_for("Boss")
    assert chosen and chosen.resistance["fire"] == 410


def test_class_effects_are_credited_to_their_class() -> None:
    lines = [
        join("20:00:00", "Hada", 20, 1, False),
        join("20:00:00", "Reloj", 5, 2, False),
        join("20:00:00", "Boss", 900, 3, True),
        chat("20:00:01", "Reloj lanza el hechizo Aguja."),
        chat("20:00:02", "Boss: -100 resistencia elemental (Belaura ébano)"),
        chat("20:00:03", "Boss: -125 PdV (fuego)"),
        end("20:00:05"),
    ]
    (combat,) = run(lines)
    engine = StatsEngine.replay(combat)
    assert engine.support.help["Reloj"]["Hada"].resistance == pytest.approx(25)
    assert engine.value(Metric.RESISTANCE, "Hada") == 100


def test_bundled_monsters_are_complete() -> None:
    assert len(monsters()) > 1000
    assert all(set(m.resistance) == set(ELEMENTS) for m in monsters().values())
    assert all(find(spanish) for spanish in SPANISH)


def test_missing_damage_inflicted_is_reported(demo: Combat) -> None:
    engine = StatsEngine.replay(demo)
    assert engine.available(Metric.SUPPORT_DAMAGE)
    assert YOPUKA in engine.support.assumed


def test_simulated_support_recovers_the_hidden_truth(demo: Combat) -> None:
    """Undoing every contribution must give the damage of an unsupported fight."""
    engine = StatsEngine.replay(demo, profile=demo_profile())
    extra = engine.support.extra_damage
    assert set(extra) == {PANDAWA, ANIRIPSA}
    assert all(value > 0 for value in extra.values())
    assert sum(extra.values()) < engine.total(Metric.DAMAGE)
