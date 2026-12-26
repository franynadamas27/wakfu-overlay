"""Translated names and number formats shared by every view."""

from __future__ import annotations

from wakfu_insights.analytics.engine import UNATTRIBUTED, Metric
from wakfu_insights.domain.events import EventType
from wakfu_insights.i18n import tr
from wakfu_insights.ingestion.source import SourceState


def metric_name(metric: Metric) -> str:
    return {
        Metric.DAMAGE: tr("Daño infligido"),
        Metric.DAMAGE_PER_TURN: tr("Daño por turno"),
        Metric.DAMAGE_PER_MINUTE: tr("Daño por minuto"),
        Metric.DAMAGE_TAKEN: tr("Daño recibido"),
        Metric.HEALING: tr("Curaciones"),
        Metric.ARMOR: tr("Armadura"),
        Metric.RESISTANCE: tr("Reducción de resistencias"),
        Metric.OFFENSIVE: tr("Bonificaciones ofensivas"),
        Metric.DEFENSIVE: tr("Soporte defensivo"),
        Metric.AP_MP_GIVEN: tr("PA y PM otorgados"),
        Metric.AP_MP_REMOVED: tr("PA y PM retirados"),
        Metric.INDIRECT: tr("Daño indirecto"),
        Metric.SUMMON: tr("Daño de invocaciones"),
        Metric.SUPPORT_DAMAGE: tr("Daño por soporte (estimación)"),
    }[metric]


def metric_short_name(metric: Metric) -> str:
    """Fits the title bar of a narrow overlay panel."""
    return {
        Metric.RESISTANCE: tr("Resistencias"),
        Metric.OFFENSIVE: tr("Bonif. ofensivas"),
        Metric.SUPPORT_DAMAGE: tr("Daño por soporte"),
        Metric.SUMMON: tr("Invocaciones"),
    }.get(metric, metric_name(metric))


def metric_unit(metric: Metric) -> str:
    return {
        Metric.RESISTANCE: tr("puntos de resistencia"),
        Metric.DEFENSIVE: tr("puntos de resistencia"),
        Metric.OFFENSIVE: tr("puntos de % de daños"),
    }.get(metric, "")


METRIC_COLOR = {
    Metric.HEALING: "healing",
    Metric.ARMOR: "armor",
    Metric.DEFENSIVE: "armor",
    Metric.RESISTANCE: "resistance",
    Metric.OFFENSIVE: "offensive",
    Metric.SUPPORT_DAMAGE: "offensive",
}


def element_name(element: str) -> str:
    return {
        "fire": tr("Fuego"), "water": tr("Agua"), "earth": tr("Tierra"), "air": tr("Aire"),
        "light": tr("Luz"), "stasis": tr("Stasis"), "neutral": tr("Neutral"),
    }.get(element, element)  # fmt: skip


def outcome_name(outcome: str) -> str:
    return {
        "victory": tr("Victoria"), "defeat": tr("Derrota"), "abandoned": tr("Abandono"),
    }.get(outcome, tr("Desconocido"))  # fmt: skip


def source_state_name(state: SourceState | None) -> str:
    if state is None:
        return tr("Sin fuente")
    return {
        SourceState.CONNECTED: tr("Conectada"),
        SourceState.WAITING: tr("Esperando combate"),
        SourceState.RECEIVING: tr("Recibiendo eventos"),
        SourceState.NOT_FOUND: tr("Archivo no encontrado"),
        SourceState.UNKNOWN_FORMAT: tr("Formato desconocido"),
        SourceState.ERROR: tr("Error de lectura"),
    }[state]


def warning_text(code: str) -> str:
    return {
        "no_roster": tr("Sin lista de participantes: los equipos se han deducido."),
        "no_end": tr("Combate incompleto: no se vio el final."),
    }.get(code, code)


def quality_name(quality: str) -> str:
    return {
        "observed": tr("Registrado"), "inferred": tr("Deducido"),
        "estimated": tr("Estimado"), "unknown": tr("Sin atribuir"),
    }[quality]  # fmt: skip


def event_name(kind: EventType) -> str:
    return {
        EventType.FIGHT_STARTED: tr("Inicio"),
        EventType.FIGHT_ENDED: tr("Final"),
        EventType.ROUND_STARTED: tr("Ronda"),
        EventType.TURN_STARTED: tr("Inicio de turno"),
        EventType.TURN_ENDED: tr("Fin de turno"),
        EventType.ENTITY_JOINED: tr("Entrada"),
        EventType.ENTITY_DIED: tr("Muerte"),
        EventType.ENTITY_REVIVED: tr("Resurrección"),
        EventType.SPELL_CAST: tr("Hechizo"),
        EventType.DAMAGE_DEALT: tr("Daño"),
        EventType.HEAL_RECEIVED: tr("Curación"),
        EventType.ARMOR_GRANTED: tr("Armadura"),
        EventType.ARMOR_ABSORBED: tr("Armadura absorbida"),
        EventType.EFFECT_APPLIED: tr("Efecto aplicado"),
        EventType.EFFECT_REMOVED: tr("Efecto retirado"),
        EventType.RESISTANCE_REDUCED: tr("Resistencia reducida"),
        EventType.RESISTANCE_INCREASED: tr("Resistencia aumentada"),
        EventType.DAMAGE_BUFF_APPLIED: tr("Aumento de daños"),
        EventType.DAMAGE_DEBUFF_APPLIED: tr("Reducción de daños"),
        EventType.SUMMON_CREATED: tr("Invocación"),
        EventType.SUMMON_REMOVED: tr("Fin de invocación"),
        EventType.RESOURCE_CHANGED: tr("PA, PM o PW"),
        EventType.STAT_CHANGED: tr("Característica"),
    }[kind]


def number(value: float) -> str:
    """Thousands with a thin space, e.g. 12 345."""
    return f"{value:,.0f}".replace(",", "\u202f")


def short(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    return f"{value / 1000:.1f}k" if abs(value) >= 10_000 else number(value)


def clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


def spell_name(name: str) -> str:
    return tr("Sin atribuir") if name == UNATTRIBUTED else name
