"""Synthetic fights, written in the format of the real log.

Going through the real parser and tracker means the demo exercises the same code as a
live fight. Names are invented and every resulting combat is flagged as simulated.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from wakfu_insights.analytics.support import SupportProfile, modifier
from wakfu_insights.application.tracker import CombatTracker
from wakfu_insights.domain.events import Origin
from wakfu_insights.domain.models import Combat
from wakfu_insights.ingestion.source import LinePipeline

XELOR, YOPUKA, PANDAWA = "Relojín", "Filobravo", "Barrilín"
BELIADE, ANIRIPSA, FECA = "Alalunar", "Plumiela", "Escudín"
BOSS, MINION, DIAL = "Coloso de Práctica", "Esbirro de Práctica", "Esfera de Práctica"

_BREEDS = {XELOR: 5, YOPUKA: 8, PANDAWA: 12, BELIADE: 20, ANIRIPSA: 7, FECA: 1}
_DAMAGE_INFLICTED = {
    XELOR: 40.0, YOPUKA: 55.0, PANDAWA: 20.0, BELIADE: 35.0, ANIRIPSA: 10.0, FECA: 15.0,
    DIAL: 40.0, BOSS: 0.0, MINION: 0.0,
}  # fmt: skip
_RESISTANCE = {BOSS: 300.0, MINION: 150.0}
_ELEMENT_TEXT = ("fuego", "agua", "tierra", "aire")


def demo_profile() -> SupportProfile:
    """The hidden values of the simulated fighters, so estimates can be demonstrated."""
    return SupportProfile(base_damage_inflicted=_DAMAGE_INFLICTED, base_resistance=_RESISTANCE)


@dataclass
class _Fighter:
    name: str
    hp: float
    alive: bool = True


@dataclass
class DemoFight:
    seed: int = 7
    rounds: int = 8
    start: datetime = field(default_factory=lambda: datetime.now().replace(microsecond=0))

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)
        self._now = self.start
        self._lines: list[str] = []
        self._buffs: dict[str, dict[str, float]] = {}
        self._reductions: dict[str, dict[str, float]] = {}
        self._critical = False
        self._boss = _Fighter(BOSS, 16_000 * self.rounds)
        self._minion = _Fighter(MINION, 5_600 * self.rounds)

    # -- line helpers -------------------------------------------------------------

    def _raw(self, body: str, wait: float = 0.05) -> None:
        self._now += timedelta(seconds=wait)
        stamp = self._now.strftime("%H:%M:%S,") + f"{self._now.microsecond // 1000:03d}"
        self._lines.append(f" INFO {stamp} [AWT-EventQueue-0] (sim:1) - {body}")

    def _say(self, text: str, wait: float = 0.05) -> None:
        self._raw(f"[Información (combate)] {text}", wait)

    def _join(self, name: str, breed: int, uid: int, ai: bool) -> None:
        flag = "true" if ai else "false"
        self._raw(
            f"[_FL_] fightId={self.seed} {name} breed : {breed} [{uid}] isControlledByAI={flag} "
            "obstacleId : -1 join the fight at {Point3 : (0, 0, 0)}"
        )

    def _cast(self, name: str, spell: str) -> None:
        self._critical = self._rng.random() < 0.3
        self._say(f"{name} lanza el hechizo {spell}.{' (Crítico)' if self._critical else ''}", 1.4)

    def _hit(
        self, source: str, target: _Fighter, base: float, element: str, label: str = ""
    ) -> None:
        damage_inflicted = _DAMAGE_INFLICTED[source] + sum(self._buffs.get(source, {}).values())
        flat = _RESISTANCE.get(target.name, 200) - sum(
            self._reductions.get(target.name, {}).values()
        )
        value = base * self._rng.uniform(0.9, 1.1) * modifier(damage_inflicted, flat)
        if self._critical:
            value *= 1.25
        amount = f"{round(value):,}".replace(",", ".")
        suffix = f" ({label})" if label else ""
        self._say(f"{target.name}: -{amount} PdV ({element}){suffix}", 0.3)
        target.hp -= value
        if target.hp <= 0 and target.alive:
            target.alive = False
            self._say(f"¡{target.name} está fuera de combate!")

    def _buff(self, target: str, label: str, value: float) -> None:
        self._buffs.setdefault(target, {})[label] = value
        self._say(f"{target}: {label} (Niv. 1)")
        self._say(f"{target}: {value:.0f}% de daños infligidos ({label})")

    def _reduce(self, target: _Fighter, label: str, value: float) -> None:
        if not target.alive:
            return
        self._reductions.setdefault(target.name, {})[label] = value
        self._say(f"{target.name}: {label} (Niv. 1)")
        self._say(f"{target.name}: -{value:.0f} resistencia elemental ({label})")

    def _expire(self, table: dict[str, dict[str, float]], label: str) -> None:
        for target, effects in table.items():
            if effects.pop(label, None) is not None:
                self._say(f"{target}: ya no se encuentra bajo el estado '{label}'")

    def _end_turn(self) -> None:
        self._say(f"{self._rng.randint(5, 40)} segundos devueltos para el siguiente turno.", 0.6)
        self._now += timedelta(seconds=2)

    @property
    def _target(self) -> _Fighter:
        return self._minion if self._minion.alive else self._boss

    # -- turns --------------------------------------------------------------------

    def _pandawa(self, number: int) -> None:
        self._expire(self._reductions, "Vulnerabilidad de Práctica")
        self._cast(PANDAWA, "Vulnerabilidad de Práctica")
        self._reduce(self._boss, "Vulnerabilidad de Práctica", 100)
        self._reduce(self._minion, "Vulnerabilidad de Práctica", 100)
        self._cast(PANDAWA, "Puño Lechoso")
        self._hit(PANDAWA, self._target, 1500, "agua")
        self._end_turn()

    def _aniripsa(self, number: int) -> None:
        self._expire(self._buffs, "Marca Alentadora")
        self._cast(ANIRIPSA, "Marca Alentadora")
        for name in (XELOR, YOPUKA):
            self._buff(name, "Marca Alentadora", 20)
        self._cast(ANIRIPSA, "Palabra Curativa")
        for name in (FECA, YOPUKA, XELOR):
            self._say(f"{name}: +{self._rng.randint(500, 1400)} PdV (agua)", 0.2)
        self._end_turn()

    def _feca(self, number: int) -> None:
        self._cast(FECA, "Escudo de Práctica")
        for name in (FECA, ANIRIPSA):
            self._say(f"{name}: {self._rng.randint(500, 900)} Armadura")
        if number % 3 == 1:
            self._say(f"{ANIRIPSA}: 50 Resistencia elemental")
        self._cast(FECA, "Ataque Natural")
        self._hit(FECA, self._target, 1300, "tierra")
        self._end_turn()

    def _xelor(self, number: int) -> None:
        if number == 1:
            self._cast(XELOR, "Esfera de Práctica")
            self._say(f"{XELOR}: Invoca un(a) {DIAL} ")
            self._join(DIAL, 3791, -900, True)
        self._cast(XELOR, "Aguja de Práctica")
        self._hit(XELOR, self._target, 2600, "fuego")
        self._cast(XELOR, "Ralentización")
        self._hit(XELOR, self._target, 1900, "agua")
        self._say(f"{self._target.name}: -2 PA")
        self._hit(XELOR, self._target, 700, "luz", "Resonancia")
        self._cast(DIAL, "Pulso Horario")
        self._hit(DIAL, self._target, 1400, "fuego")
        self._end_turn()

    def _yopuka(self, number: int) -> None:
        for spell, base, element in (
            ("Espada Vibrante", 3200, "fuego"),
            ("Golpe Sísmico", 2800, "tierra"),
            ("Fulgor de Práctica", 2400, "aire"),
        ):
            self._cast(YOPUKA, spell)
            self._hit(YOPUKA, self._target, base, element)
        self._end_turn()

    def _beliade(self, number: int) -> None:
        self._cast(BELIADE, "Portal de Práctica")
        self._say(f"{YOPUKA}: 2 PM")
        self._cast(BELIADE, "Rayo de Wakfu")
        self._hit(BELIADE, self._target, 2300, "aire")
        self._end_turn()

    def _enemies(self, number: int) -> None:
        for foe, base in ((self._boss, 1500), (self._minion, 800)):
            if not foe.alive:
                continue
            victim = self._rng.choice((FECA, FECA, YOPUKA, XELOR, ANIRIPSA))
            self._cast(foe.name, "Zarpazo de Práctica")
            self._hit(foe.name, _Fighter(victim, 1e9), base, self._rng.choice(_ELEMENT_TEXT))
            self._now += timedelta(seconds=2)

    def lines(self) -> list[str]:
        self._raw("CREATION DU COMBAT")
        self._join(BOSS, 9001, -1, True)
        self._join(MINION, 9002, -2, True)
        for index, (name, breed) in enumerate(_BREEDS.items(), 1):
            self._join(name, breed, index, False)
        self._now += timedelta(seconds=10)
        turns = (
            self._pandawa, self._aniripsa, self._feca,
            self._xelor, self._yopuka, self._beliade, self._enemies,
        )  # fmt: skip
        for number in range(1, self.rounds + 1):
            for turn in turns:
                if self._boss.alive:
                    turn(number)
        if not self._boss.alive:
            self._raw("[Información (juego)] Has ganado 100 kamas.")
        self._say("Combate terminado, haz clic aquí para abrir la pantalla de fin de combate. ")
        self._raw(f"[FIGHT] End fight with id {self.seed}")
        return self._lines


def demo_combat(seed: int = 7, start: datetime | None = None, rounds: int = 8) -> Combat:
    fight = DemoFight(seed, rounds, start or datetime.now().replace(microsecond=0))
    done: list[Combat] = []
    tracker = CombatTracker("demo", Origin.SIMULATED, on_finished=done.append)
    LinePipeline(tracker, fight.start.date()).feed(fight.lines())
    combat = done[0]
    combat.id = f"demo-{seed}-{fight.start:%Y%m%d%H%M%S}"
    combat.events = [e.model_copy(update={"combat_id": combat.id}) for e in combat.events]
    return combat
