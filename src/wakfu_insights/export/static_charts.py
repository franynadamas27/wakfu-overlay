"""Matplotlib rendering of charts and the PDF report."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from wakfu_insights import __version__
from wakfu_insights.analytics.charts import Chart, Kind, combat_charts
from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.domain.events import Origin, Team
from wakfu_insights.i18n import tr
from wakfu_insights.presentation import labels
from wakfu_insights.presentation.themes.theme import Theme
from wakfu_insights.presentation.widgets.chart_view import (
    _CHART_TOKEN,
    MIN_ROWS,
    category_name,
    chart_title,
)


def _figure(theme: Theme, size: tuple[float, float]) -> Figure:
    figure = Figure(figsize=size, facecolor=theme["panel"], layout="constrained")
    FigureCanvasAgg(figure)
    return figure


def draw(chart: Chart, axes: Axes, theme: Theme, colors: Mapping[str, str]) -> None:
    axes.set_facecolor(theme["panel"])
    axes.set_title(chart_title(chart.id), color=theme["text"], loc="left", fontsize=12)
    axes.tick_params(colors=theme["muted"], length=0)
    for spine in axes.spines.values():
        spine.set_visible(False)
    thousands = FuncFormatter(lambda v, _: labels.short(v))

    def color(name: str, index: int) -> str:
        if chart.by_player:
            return colors.get(name) or theme.slot(index)
        token = _CHART_TOKEN.get(chart.id)
        return theme[token] if token else theme.slot(index)

    if chart.kind is Kind.BARS:
        values = chart.series[0].y
        names = [category_name(n) for n in chart.categories]
        positions = range(len(names))
        axes.barh(
            positions, values, 0.62, color=[color(n, i) for i, n in enumerate(chart.categories)]
        )
        axes.set_yticks(positions, names)
        axes.set_ylim(max(len(names), MIN_ROWS) - 0.5, -0.5)
        axes.xaxis.set_visible(False)
        axes.set_xlim(0, max(values) * 1.15)
        for index, value in enumerate(values):
            axes.text(value, index, f" {labels.number(value)}", va="center", color=theme["text"])
        return
    if chart.kind is Kind.HEATMAP:
        ramp = LinearSegmentedColormap.from_list("ramp", [theme["raised"], theme["damage"]])
        axes.imshow([s.y for s in chart.series], aspect="auto", cmap=ramp)
        axes.set_yticks(range(len(chart.series)), [s.name for s in chart.series])
        axes.set_xticks(range(len(chart.categories)), chart.categories)
        return
    if chart.kind is Kind.TIMELINE:
        for span in chart.spans:
            axes.barh(
                chart.categories.index(span.row), span.end - span.start, 0.55, span.start,
                color=theme["resistance" if span.harmful else "offensive"],
                alpha=0.35 if span.open_end else 1,
            )  # fmt: skip
        axes.set_yticks(range(len(chart.categories)), chart.categories)
        axes.invert_yaxis()
        axes.xaxis.set_major_formatter(FuncFormatter(lambda v, _: labels.clock(max(0, v))))
        return
    axes.yaxis.set_major_formatter(thousands)
    axes.grid(axis="y", color=theme["border"], linewidth=0.6, alpha=0.6)
    axes.set_axisbelow(True)
    if chart.kind is Kind.LINES:
        dots = chart.id != "cumulative"
        for index, series in enumerate(chart.series):
            axes.plot(
                series.x, series.y, color=color(series.name, index), linewidth=2,
                marker="o" if dots and len(series.x) <= 40 else None, markersize=5,
                label=series.name,
            )  # fmt: skip
        if chart.id == "cumulative":
            axes.xaxis.set_major_formatter(FuncFormatter(lambda v, _: labels.clock(max(0, v))))
    else:
        width = 0.8 / max(1, len(chart.series))
        for index, series in enumerate(chart.series):
            offsets = [i - 0.4 + width * (index + 0.5) for i in range(len(series.y))]
            axes.bar(
                offsets, series.y, width * 0.86, color=color(series.name, index), label=series.name
            )
        axes.set_xticks(range(len(chart.categories)), chart.categories)
        axes.set_xlabel(tr("Ronda"), color=theme["muted"])
    axes.set_ylim(bottom=0)
    if len(chart.series) > 1 or chart.kind is Kind.GROUPED:
        axes.legend(frameon=False, labelcolor=theme["text"], ncols=3, fontsize=8, loc="best")


def save_chart(
    chart: Chart, path: Path, theme: Theme, colors: Mapping[str, str], dpi: int = 150
) -> None:
    figure = _figure(theme, (9, 5))
    draw(chart, figure.add_subplot(), theme, colors)
    figure.savefig(path, dpi=dpi)


def _cover(engine: StatsEngine, theme: Theme) -> Figure:
    combat = engine.combat
    figure = _figure(theme, (8.27, 11.69))
    axes = figure.add_subplot()
    axes.axis("off")
    lines = [
        (combat.title, 20, "text"),
        (f"{combat.started_at:%d/%m/%Y %H:%M}", 11, "muted"),
        ("", 6, "text"),
        (f"{tr('Resultado')}: {labels.outcome_name(combat.outcome)}", 11, "text"),
        (f"{tr('Duración')}: {labels.clock(combat.duration)}", 11, "text"),
        (f"{tr('Rondas')}: {combat.rounds}", 11, "text"),
        (f"{tr('Dificultad')}: {tr('no consta en el registro')}", 11, "text"),
    ]
    if combat.origin is Origin.SIMULATED:
        lines.append((tr("DATOS SIMULADOS"), 12, "warning"))
    lines += [(labels.warning_text(code), 10, "warning") for code in combat.warnings]
    lines.append(("", 6, "text"))
    lines.append((tr("Participantes"), 14, "text"))
    lines += [
        (f"{e.name}{f' ({e.class_name})' if e.class_name else ''}", 10, "text")
        for e in engine.members()
    ]
    enemies = ", ".join(
        f"{e.name}{f' ×{e.count}' if e.count > 1 else ''}" for e in engine.members(Team.ENEMY)
    )
    lines.append((f"{tr('Enemigos')}: {enemies}", 10, "text"))
    lines += [("", 6, "text"), (tr("Métricas del equipo"), 14, "text")]
    for metric in (
        Metric.DAMAGE, Metric.DAMAGE_TAKEN, Metric.HEALING, Metric.ARMOR, Metric.RESISTANCE,
        Metric.OFFENSIVE,
    ):  # fmt: skip
        total = labels.number(engine.total(metric))
        lines.append(
            (f"{labels.metric_name(metric)}: {total} {labels.metric_unit(metric)}", 10, "text")
        )
    lines += [("", 6, "text"), (tr("Metodología"), 14, "text")]
    lines += [(text, 9, "muted") for text in methodology(engine)]
    y = 0.98
    for text, size, token in lines:
        axes.text(0.02, y, text, fontsize=size, color=theme[token], va="top", wrap=True)
        y -= 0.0021 * size + 0.004 + 0.016 * (len(text) // 105)
    axes.text(
        0.02, 0.0, f"Wakfu Combat Insights {__version__} · {tr('Proyecto no oficial')}",
        fontsize=8, color=theme["muted"],
    )  # fmt: skip
    return figure


def methodology(engine: StatsEngine) -> list[str]:
    notes = [
        tr("El registro no nombra al autor de cada golpe: se deduce del último hechizo lanzado."),
        tr("Las rondas se deducen del orden de los turnos."),
    ]
    if engine.unattributed_damage:
        amount = labels.number(engine.unattributed_damage)
        notes.append(tr("Daño sin atribuir: {amount}.", amount=amount))
    if engine.available(Metric.SUPPORT_DAMAGE):
        amount = labels.number(engine.total(Metric.SUPPORT_DAMAGE))
        notes.append(
            tr(
                "Daño por soporte: {amount} (estimación; {share} % de los golpes).",
                amount=amount,
                share=f"{engine.support.coverage * 100:.0f}",
            )
        )
    else:
        notes.append(tr("Daño por soporte: no disponible, faltan datos de los personajes."))
    return notes


def write_report(
    engine: StatsEngine, path: Path, theme: Theme, colors: Mapping[str, str],
    chart_ids: Sequence[str] | None = None,
) -> None:  # fmt: skip
    charts = [
        c for c in combat_charts(engine) if not c.empty and (chart_ids is None or c.id in chart_ids)
    ]
    with PdfPages(path) as pdf:
        pdf.savefig(_cover(engine, theme))
        for start in range(0, len(charts), 3):
            page = _figure(theme, (8.27, 11.69))
            for slot, chart in enumerate(charts[start : start + 3], 1):
                draw(chart, page.add_subplot(3, 1, slot), theme, colors)
            pdf.savefig(page)
