"""Parser for the Spanish client (line format verified on client 1.94, December 2026).

Only combat lines, the reward line and structural fight lines are ever interpreted. Every
other chat channel is dropped before its text is looked at.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import time

from wakfu_insights.domain.events import Element, Stat

from . import records as r

_CHAT = re.compile(r"^(\d\d):(\d\d):(\d\d),(\d{3}) - (.*)$", re.S)
_MAIN = re.compile(r"^\s*[A-Z]+ (\d\d):(\d\d):(\d\d),(\d{3}) \[[^\]]*\] \([^)]*\) - (.*)$", re.S)
_COMBAT_TAG = "[Información (combate)] "
_GAME_TAG = "[Información (juego)] "

_JOIN = re.compile(
    r"^\[_FL_\] fightId=(\d+) (.+?) breed : (\d+) \[(-?\d+)\] isControlledByAI=(true|false)"
)
_END = re.compile(r"^\[FIGHT\] End fight with id (\d+)")
_KAMAS = re.compile(r"^Has ganado [\d.]+ kamas\.")

_CAST = re.compile(r"^(.+?) lanza el hechizo (.+?)\.?( \(Crítico\))?\.?\s*$")
_HP = re.compile(r"^([+-])([\d.]+) PdV( ?)\s*((?:\([^()]*\)\s*)*)$")
_ARMOR = re.compile(r"^([\d.]+) Armadura((?: \([^()]*\))*)$")
_STATE = re.compile(r"^(.+?) \((?:Niv\. |\+)([\d.]+)(?: niv\.)?\)((?: \([^()]*\))*)$")
_STATE_OFF = re.compile(r"^ya no se encuentra bajo el estado '(.+)'")
_STAT = re.compile(r"^(-?)([\d.]+)(%?)(?: de)? ?([^()\d]+?)((?: \([^()]*\))*)$")
_PLACE = re.compile(r"^(?:Pone el glifo|Pone la trampa|Aplica el aura) (.+?)(?: \(([^()]+)\))?\s*$")
_SUMMON = re.compile(r"^(?:Invoca|Pone) un\(a\) (.+?)\s*$")
_DEAD = re.compile(r"^¡(.+) está (fuera de combate|K\.O\.)!")
_DEAD_SELF = re.compile(r"^(está fuera de combate|muere \(de verdad\)|ha sido destruido)$")
_REVIVED = re.compile(r"^(.+?) ha resucitado")
_TIME_BACK = re.compile(r"^\d+ segundos? devueltos? para el siguiente turno")
_XP = re.compile(r"^\+[\d.]+ puntos? de XP")
_GROUPS = re.compile(r"\(([^()]*)\)")

_ELEMENTS = {
    "fuego": Element.FIRE,
    "agua": Element.WATER,
    "tierra": Element.EARTH,
    "aire": Element.AIR,
    "luz": Element.LIGHT,
    "stasis": Element.STASIS,
    "neutral": Element.NEUTRAL,
    "neutral - robo de vida": Element.NEUTRAL,
}
_STATS: tuple[tuple[str, Stat], ...] = (
    ("pa", Stat.AP),
    ("pm", Stat.MP),
    ("pw", Stat.WP),
    ("alcance", Stat.RANGE),
    ("resistencia de cura", Stat.OTHER),
    ("resistencia", Stat.RESISTANCE),
    ("daños infligidos", Stat.DAMAGE_INFLICTED),
    ("daños causados", Stat.DAMAGE_INFLICTED),
    ("daños recibidos", Stat.DAMAGE_RECEIVED),
    ("golpe crítico", Stat.CRITICAL_HIT),
    ("dominio", Stat.MASTERY),
    ("curas realizadas", Stat.HEALS_PERFORMED),
    ("placaje", Stat.LOCK),
    ("esquiva", Stat.DODGE),
    ("voluntad", Stat.WILL),
    ("anticipación", Stat.BLOCK),
)


@dataclass(frozen=True, slots=True)
class ParsedLine:
    at: time
    record: r.Record


def _number(text: str) -> float:
    return float(text.replace(".", ""))


def _label(groups: str) -> str | None:
    found = _GROUPS.findall(groups)
    return found[-1].strip() if found else None


class SpanishParser:
    """Stateless converter from one raw line to a typed record."""

    id = "es-1"
    language = "es"
    game_version = "1.94"

    @staticmethod
    def recognizes(line: str) -> bool:
        return _COMBAT_TAG in line or _GAME_TAG in line

    def parse(self, line: str) -> ParsedLine | None:
        """Return the record of a relevant line, or ``None`` for anything else."""
        match = _CHAT.match(line) or _MAIN.match(line)
        if not match:
            return None
        hour, minute, second, millis, body = match.groups()
        record = self._body(body)
        if record is None:
            return None
        at = time(int(hour), int(minute), int(second), int(millis) * 1000)
        return ParsedLine(at, record)

    def _body(self, body: str) -> r.Record | None:
        if body.startswith(_COMBAT_TAG):
            return self._combat(body[len(_COMBAT_TAG) :].strip("\r\n"))
        if body.startswith(_GAME_TAG):
            return r.RewardGained() if _KAMAS.match(body[len(_GAME_TAG) :]) else None
        if match := _JOIN.match(body):
            fight, name, breed, fighter, ai = match.groups()
            return r.FighterJoined(fight, name, int(breed), fighter, ai == "true")
        if match := _END.match(body):
            return r.FightEnded(match[1])
        return None

    def _combat(self, text: str) -> r.Record:
        if text.startswith("Combate terminado"):
            return r.FightEnded(None)
        if _TIME_BACK.match(text):
            return r.TurnEnded(None)
        if match := _CAST.match(text):
            return r.SpellCast(match[1], match[2], match[3] is not None)
        if match := _DEAD.match(text):
            return r.Died(match[1], match[2] == "K.O.")
        if match := _REVIVED.match(text):
            return r.Revived(match[1])
        name, separator, detail = text.partition(": ")
        if not separator:
            return r.Unknown(anonymize_shape(text))
        return self._detail(name.rstrip(), detail)

    def _detail(self, name: str, detail: str) -> r.Record:
        if match := _HP.match(detail):
            return self._hp(name, match)
        if match := _ARMOR.match(detail):
            return r.ArmorGained(name, _number(match[1]), _label(match[2]))
        if match := _STATE_OFF.match(detail):
            return r.StateRemoved(name, match[1])
        if _XP.match(detail):
            return r.Note(name, "xp")
        if match := _SUMMON.match(detail):
            return r.Summoned(name, match[1])
        if match := _PLACE.match(detail):
            return r.MechanismPlaced(name, match[1], match[2])
        if match := _STATE.match(detail):
            level = int(_number(match[2]))
            return r.StateApplied(name, match[1], level, _label(match[3]))
        if _DEAD_SELF.match(detail):
            return r.Died(name, False)
        if detail.startswith("transformado en "):
            return r.Transformed(name, detail.removeprefix("transformado en ").strip())
        if detail.startswith("ha sido reanimado"):
            return r.Revived(name)
        if detail.startswith("Pasa su turno"):
            return r.TurnEnded(name)
        if match := _STAT.match(detail):
            return self._stat(name, match)
        if not re.search(r"\d", detail) or re.match(r"^(es|se|La hora|No |¡)", detail):
            return r.Note(name, detail.strip())
        return r.Unknown(anonymize_shape(detail))

    @staticmethod
    def _hp(name: str, match: re.Match[str]) -> r.HpChange:
        sign, amount, extra_space, groups = match.groups()
        element: Element | None = None
        secondary: Element | None = None
        label: str | None = None
        for group in _GROUPS.findall(groups):
            known = _ELEMENTS.get(group.strip().lower())
            if known is None:
                label = group.strip()
            elif element is None:
                element = known
            else:
                secondary = known
        value = _number(amount)
        marked = bool(extra_space) and "PdV  (" in match.string
        return r.HpChange(name, -value if sign == "-" else value, element, secondary, label, marked)

    @staticmethod
    def _stat(name: str, match: re.Match[str]) -> r.Record:
        sign, amount, percent, raw_name, groups = match.groups()
        stat_name = raw_name.strip()
        lowered = stat_name.lower()
        stat = next(
            (s for prefix, s in _STATS if lowered == prefix or lowered.startswith(prefix + " ")),
            Stat.OTHER,
        )
        element: Element | None = None
        if stat is Stat.RESISTANCE:
            words = lowered.split()
            element = next((_ELEMENTS[w] for w in words if w in _ELEMENTS), Element.ALL)
        value = _number(amount)
        return r.StatChange(
            name,
            -value if sign else value,
            bool(percent),
            stat,
            stat_name,
            element,
            _label(groups),
        )


def anonymize_shape(text: str) -> str:
    """Keep only the grammatical shape: numbers and capitalised words are masked."""
    text = re.sub(r"\d[\d.]*", "N", text)
    return re.sub(r"\b[A-ZÁÉÍÓÚÑ][\w'-]+(?: [A-ZÁÉÍÓÚÑ][\w'-]+)*", "<X>", text)[:160]
