from __future__ import annotations

from tests.helpers import chat, end, join, roster, run
from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.domain.events import EventType, Quality, Team
from wakfu_insights.domain.models import CombatState, Outcome


def test_life_cycle_and_teams() -> None:
    (combat,) = run(
        [
            *roster(),
            chat("20:00:10", "Yop lanza el hechizo Espada."),
            chat("20:00:11", "Boss: -100 PdV (fuego)"),
            "20:00:12,000 - [Información (juego)] Has ganado 10 kamas.",
            end("20:00:12"),
            chat("20:00:12", "Combate terminado, haz clic aquí."),
        ]
    )
    assert combat.state is CombatState.FINISHED
    assert combat.outcome is Outcome.VICTORY
    assert combat.entities["Yop"].class_name == "Yopuka"
    assert combat.entities["Boss"].team is Team.ENEMY
    assert combat.duration == 2  # the placement phase does not count


def test_late_end_line_does_not_close_the_next_fight() -> None:
    combats = run(
        [
            *roster("20:00:00", 1),
            chat("20:00:01", "Yop lanza el hechizo Espada."),
            end("20:00:05", 1),
            *roster("20:00:05", 2),
            chat("20:00:06", "Combate terminado, haz clic aquí."),
            chat("20:00:09", "Yop lanza el hechizo Espada."),
            end("20:00:20", 2),
        ]
    )
    assert [c.state for c in combats] == [CombatState.FINISHED] * 2


def test_defeat_when_every_player_is_down() -> None:
    lines = [*roster(), chat("20:00:01", "Boss lanza el hechizo Zarpazo.")]
    lines += [chat("20:00:02", f"¡{name} está K.O.!") for name in ("Xel", "Yop", "Panda")]
    (combat,) = run([*lines, end("20:00:03")])
    assert combat.outcome is Outcome.DEFEAT


def test_victory_when_the_fight_ends_on_the_killing_blow() -> None:
    hit = [
        chat("20:00:01", "Yop lanza el hechizo Espada."),
        chat("20:00:02", "Boss: -50 PdV (fuego)"),
    ]
    (combat,) = run([*roster(), *hit, end("20:00:03")])
    assert combat.outcome is Outcome.VICTORY
    (later,) = run([*roster(), *hit, end("20:00:30")])
    assert later.outcome is Outcome.UNKNOWN


def test_unfinished_fight_is_flagged_incomplete() -> None:
    (combat,) = run([*roster(), chat("20:00:01", "Yop lanza el hechizo Espada.")])
    assert combat.state is CombatState.INCOMPLETE
    assert "no_end" in combat.warnings


def test_concurrent_fight_roster_is_kept_apart() -> None:
    combats = run(
        [
            *roster("20:00:00", 1),
            chat("20:00:01", "Yop lanza el hechizo Espada."),
            join("20:00:02", "Otro", 9, 77, False, fight=2),
            end("20:00:03", 1),
            chat("20:00:06", "Otro lanza el hechizo Flecha."),
            end("20:00:09", 2),
        ]
    )
    assert "Otro" not in combats[0].entities
    assert set(combats[1].entities) == {"Otro"}


def test_rounds_turns_and_midnight() -> None:
    lines = roster("23:59:00")
    for at in ("23:59:10", "23:59:50", "00:00:20"):
        lines += [
            chat(at, "Yop lanza el hechizo Espada."),
            chat(at, "Boss: -10 PdV (fuego)"),
            chat(at, "5 segundos devueltos para el siguiente turno."),
        ]
    (combat,) = run([*lines, end("00:00:30")])
    assert combat.rounds == 3
    assert combat.duration == 80
    assert StatsEngine.replay(combat).stats_for("Yop").turns == 3


def test_summon_damage_goes_to_its_owner_once() -> None:
    (combat,) = run(
        [
            *roster(),
            chat("20:00:01", "Xel: Invoca un(a) Esfera "),
            join("20:00:01", "Esfera", 3791, 50, True),
            chat("20:00:02", "Xel lanza el hechizo Aguja."),
            chat("20:00:03", "Boss: -100 PdV (fuego)"),
            chat("20:00:04", "Esfera lanza el hechizo Pulso."),
            chat("20:00:05", "Boss: -40 PdV (fuego)"),
            end("20:00:06"),
        ]
    )
    engine = StatsEngine.replay(combat)
    assert engine.value(Metric.DAMAGE, "Xel") == 140
    assert engine.value(Metric.DAMAGE, "Xel", merge_summons=False) == 100
    assert engine.value(Metric.SUMMON, "Xel") == 40
    assert engine.total(Metric.DAMAGE) == 140
    assert engine.stats_for("Boss").taken == 140


def test_labelled_damage_is_credited_to_whoever_applied_it() -> None:
    (combat,) = run(
        [
            *roster(),
            chat("20:00:01", "Xel lanza el hechizo Trampa."),
            chat("20:00:01", "Boss: Veneno (Niv. 3)"),
            chat("20:00:02", "5 segundos devueltos para el siguiente turno."),
            chat("20:00:10", "Yop lanza el hechizo Espada."),
            chat("20:00:11", "Boss: -70 PdV (agua) (Veneno)"),
            end("20:00:12"),
        ]
    )
    engine = StatsEngine.replay(combat)
    assert engine.value(Metric.DAMAGE, "Xel") == 70
    assert engine.value(Metric.INDIRECT, "Xel") == 70
    assert engine.value(Metric.DAMAGE, "Yop") == 0


def test_damage_after_a_closed_turn_is_not_invented() -> None:
    (combat,) = run(
        [
            *roster(),
            chat("20:00:01", "Yop lanza el hechizo Espada."),
            chat("20:00:02", "5 segundos devueltos para el siguiente turno."),
            chat("20:00:09", "Boss: -70 PdV (agua)"),
            end("20:00:12"),
        ]
    )
    event = next(e for e in combat.events if e.type is EventType.DAMAGE_DEALT)
    assert event.source is None and event.quality is Quality.UNKNOWN
    assert StatsEngine.replay(combat).unattributed_damage == 70


def test_monster_passives_are_not_credited_to_the_attacker() -> None:
    (combat,) = run(
        [
            *roster(),
            chat("20:00:01", "Yop lanza el hechizo Espada."),
            chat("20:00:01", "Boss: 20% de daños infligidos"),
            end("20:00:12"),
        ]
    )
    event = next(e for e in combat.events if e.type is EventType.DAMAGE_BUFF_APPLIED)
    assert event.source == "Boss"


def test_self_and_friendly_damage_stay_out_of_the_ranking() -> None:
    (combat,) = run(
        [
            *roster(),
            chat("20:00:01", "Yop lanza el hechizo Espada."),
            chat("20:00:01", "Yop: -10 PdV (fuego)"),
            chat("20:00:01", "Panda: -20 PdV (fuego)"),
            chat("20:00:01", "Boss: -30 PdV (fuego)"),
            end("20:00:12"),
        ]
    )
    stats = StatsEngine.replay(combat).stats_for("Yop")
    assert (stats.self_damage, stats.ally_damage, stats.damage) == (10, 20, 30)


def test_chat_log_without_roster_infers_teams() -> None:
    lines: list[str] = []
    for minute in range(3):
        lines += [
            chat(f"20:0{minute}:01", "Yop lanza el hechizo Espada."),
            chat(f"20:0{minute}:02", "Boss: -30 PdV (fuego)"),
            chat(f"20:0{minute}:03", "5 segundos devueltos para el siguiente turno."),
            chat(f"20:0{minute}:10", "Boss lanza el hechizo Zarpazo."),
            chat(f"20:0{minute}:11", "Yop: -5 PdV (fuego)"),
        ]
    (combat,) = run([*lines, chat("20:03:00", "Combate terminado, haz clic aquí.")])
    assert combat.entities["Yop"].team is Team.ALLY
    assert combat.entities["Boss"].team is Team.ENEMY
    assert "no_roster" in combat.warnings
    assert StatsEngine.replay(combat).value(Metric.DAMAGE, "Yop") == 90
