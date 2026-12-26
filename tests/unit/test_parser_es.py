from __future__ import annotations

import pytest

from tests.helpers import chat
from wakfu_insights.domain.events import Element, Stat
from wakfu_insights.parsers import records as r
from wakfu_insights.parsers.registry import detect
from wakfu_insights.parsers.spanish import SpanishParser


def parse(text: str) -> r.Record:
    parsed = SpanishParser().parse(chat("20:00:01", text))
    assert parsed is not None
    return parsed.record


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ana lanza el hechizo Aguja.", r.SpellCast("Ana", "Aguja", False)),
        ("Sir Pepe lanza el hechizo Aguja. (Crítico)", r.SpellCast("Sir Pepe", "Aguja", True)),
        ("Boss: -1.555 PdV (aire)", r.HpChange("Boss", -1555, Element.AIR, None, None, False)),
        ("Boss: -571 PdV  (fuego)", r.HpChange("Boss", -571, Element.FIRE, None, None, True)),
        (
            "Boss: -98 PdV (luz) (Fuego) (Distorsión)",
            r.HpChange("Boss", -98, Element.LIGHT, Element.FIRE, "Distorsión", False),
        ),
        (
            "Ana: +12 PdV (neutral - robo de vida) (Deja Vu)",
            r.HpChange("Ana", 12, Element.NEUTRAL, None, "Deja Vu", False),
        ),
        ("Ana: 477 Armadura (Valentía)", r.ArmorGained("Ana", 477, "Valentía")),
        ("Ana: Juicio (Niv. 15)", r.StateApplied("Ana", "Juicio", 15, None)),
        (
            "Ana: Furia (+1 niv.) (Concentración)",
            r.StateApplied("Ana", "Furia", 1, "Concentración"),
        ),
        ("Ana: ya no se encuentra bajo el estado 'Juicio'", r.StateRemoved("Ana", "Juicio")),
        ("Ana: Invoca un(a) Cunejo ", r.Summoned("Ana", "Cunejo")),
        ("¡Ana está K.O.!", r.Died("Ana", True)),
        ("¡Boss está fuera de combate!", r.Died("Boss", False)),
        ("Ana ha resucitado", r.Revived("Ana")),
        ("32 segundos devueltos para el siguiente turno.", r.TurnEnded(None)),
        ("Ana: Pasa su turno", r.TurnEnded("Ana")),
        ("Combate terminado, haz clic aquí para abrir la pantalla. ", r.FightEnded(None)),
    ],
)
def test_lines_seen_in_real_logs(text: str, expected: r.Record) -> None:
    assert parse(text) == expected


@pytest.mark.parametrize(
    ("text", "amount", "percent", "stat", "element"),
    [
        ("Boss: -100 resistencia elemental", -100, False, Stat.RESISTANCE, Element.ALL),
        ("Boss: -40 resistencia al fuego", -40, False, Stat.RESISTANCE, Element.FIRE),
        ("Ana: 20% de daños infligidos", 20, True, Stat.DAMAGE_INFLICTED, None),
        ("Boss: -15% de daños causados", -15, True, Stat.DAMAGE_INFLICTED, None),
        ("Ana: 3 PM (Amplificación)", 3, False, Stat.MP, None),
        ("Boss: -2 PA", -2, False, Stat.AP, None),
        ("Ana: 30 Dominio crítico", 30, False, Stat.MASTERY, None),
        ("Ana: 3% de golpe crítico", 3, True, Stat.CRITICAL_HIT, None),
    ],
)
def test_stat_changes(
    text: str, amount: float, percent: bool, stat: Stat, element: Element | None
) -> None:
    record = parse(text)
    assert isinstance(record, r.StatChange)
    assert (record.amount, record.percent, record.stat, record.element) == (
        amount, percent, stat, element,
    )  # fmt: skip


def test_private_chat_is_never_parsed() -> None:
    parser = SpanishParser()
    assert parser.parse("20:00:00,000 - [Privado] Ana : hola Boss: -10 PdV (fuego)") is None
    spoof = "20:00:00,000 - [Grupo] Ana : [Información (combate)] Boss: -10 PdV (fuego)"
    assert parser.parse(spoof) is None


def test_unknown_lines_are_reported_without_names_or_numbers() -> None:
    record = parse("Ana Secreta: 12 rarezas de Boss 99")
    text = parse("algo inesperado con Ana 42")
    assert isinstance(text, r.Unknown)
    assert "Ana" not in text.shape and "42" not in text.shape
    assert "Secreta" not in repr(getattr(record, "shape", ""))


def test_detect_only_accepts_verified_formats() -> None:
    assert detect(["20:00:00,000 - [Fight Log] Ana casts Needle."]) is None
    assert detect([chat("20:00:00", "x")]) is not None
