"""Interactive rendering of ``Chart`` with PyQtGraph."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QStackedLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wakfu_insights.analytics.charts import Chart, Kind
from wakfu_insights.analytics.engine import UNATTRIBUTED
from wakfu_insights.i18n import tr
from wakfu_insights.presentation import labels
from wakfu_insights.presentation.themes.theme import Theme

_LEGEND_CHARS = 48
MIN_ROWS = 5  # so that one or two bars do not fill the whole chart
_ELEMENT_IDS = {"fire", "water", "earth", "air", "light", "stasis", "neutral"}
_CHART_TOKEN = {
    "reductions": "resistance", "buffs": "offensive", "damage_spells": "damage",
    "damage_targets": "damage", "damage_elements": "damage", "taken_sources": "damage",
}  # fmt: skip


def chart_title(chart_id: str) -> str:
    return {
        "damage_players": tr("Daño por personaje"),
        "cumulative": tr("Daño acumulado"),
        "damage_rounds": tr("Daño por ronda"),
        "damage_heatmap": tr("Mapa de daño por ronda"),
        "damage_targets": tr("Daño por objetivo"),
        "damage_spells": tr("Daño por hechizo"),
        "damage_elements": tr("Daño por elemento"),
        "damage_turns": tr("Daño por turno propio"),
        "healing_rounds": tr("Curación por ronda"),
        "armor_rounds": tr("Armadura por ronda"),
        "taken_rounds": tr("Daño recibido por ronda"),
        "taken_sources": tr("Daño recibido por origen"),
        "reductions": tr("Reducción de resistencias (puntos netos)"),
        "buffs": tr("Aumentos de daño a aliados (puntos de %)"),
        "effects": tr("Efectos activos"),
        "comparison": tr("Daño por turno en cada combate"),
        "history": tr("Daño por turno a lo largo del tiempo"),
    }.get(chart_id, chart_id)


def category_name(name: str) -> str:
    if name == UNATTRIBUTED:
        return tr("Sin atribuir")
    return labels.element_name(name) if name in _ELEMENT_IDS else name


def ramp(theme: Theme) -> list[tuple[int, int, int]]:
    """Single-hue sequential scale from the panel colour to the damage colour."""
    low, high = QColor(theme["raised"]), QColor(theme["damage"])
    return [(c.red(), c.green(), c.blue()) for c in (low, high)]


class _ClockAxis(pg.AxisItem):  # type: ignore[misc]
    """Bottom axis that can show seconds as minutes and seconds."""

    clocked = False

    def tickStrings(self, values, scale, spacing):  # type: ignore[no-untyped-def]
        if self.clocked:
            return [labels.clock(v) if v >= 0 else "" for v in values]
        return super().tickStrings(values, scale, spacing)


class _Plot(pg.PlotWidget):  # type: ignore[misc]
    """Zooms with Ctrl+wheel; the plain wheel keeps scrolling the page."""

    def wheelEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            super().wheelEvent(event)
        else:
            event.ignore()


class ChartView(QWidget):
    item_clicked = Signal(str)

    def __init__(self, theme: Theme, height: int = 260) -> None:
        super().__init__()
        self.theme = theme
        self.chart: Chart | None = None
        self.colors: Mapping[str, str] = {}
        self._hidden: set[str] = set()
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.title = QLabel()
        self.title.setObjectName("section")
        self.title.setMinimumWidth(60)
        self.legend = QVBoxLayout()
        self.legend.setSpacing(4)
        self._legend_boxes: list[QCheckBox] = []
        reset = QToolButton()
        reset.setText(tr("Restaurar"))
        reset.setToolTip(
            tr("Volver a la vista original. Ctrl + rueda amplía y arrastrar desplaza.")
        )
        reset.clicked.connect(self.reset)
        export = QToolButton()
        export.setText(tr("Exportar"))
        export.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(export)
        menu.addAction("PNG", lambda: self._ask("png"))
        menu.addAction("SVG", lambda: self._ask("svg"))
        export.setMenu(menu)
        top = QHBoxLayout()
        top.addWidget(self.title)
        top.addStretch()
        top.addWidget(reset)
        top.addWidget(export)

        self.bottom = _ClockAxis("bottom")
        self.plot = _Plot(background=theme["panel"], axisItems={"bottom": self.bottom})
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.setMinimumHeight(height)
        self.plot.scene().sigMouseMoved.connect(self._hover)
        self.plot.scene().sigMouseClicked.connect(self._click)
        self.tip = QLabel(self.plot)
        self.tip.setStyleSheet(
            f"background: {theme['raised']}; border: 1px solid {theme['border']};"
            "border-radius: 4px; padding: 4px 6px;"
        )
        self.tip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.tip.hide()
        self.blank = QLabel(tr("Sin datos para esta gráfica."))
        self.blank.setObjectName("muted")
        self.blank.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack = QStackedLayout()
        self.stack.addWidget(self.plot)
        self.stack.addWidget(self.blank)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addLayout(top)
        layout.addLayout(self.legend)
        layout.addLayout(self.stack)

    # -- content ------------------------------------------------------------------

    def set_chart(self, chart: Chart, colors: Mapping[str, str], title: str | None = None) -> None:
        self.chart, self.colors = chart, colors
        self._hidden &= {s.name for s in chart.series}
        self.title.setText(title or chart_title(chart.id))
        self._fill_legend()
        self._draw()
        self.reset()

    def _color(self, name: str, index: int = 0) -> QColor:
        assert self.chart
        if self.chart.by_player:
            return QColor(self.colors.get(name) or self.theme.slot(index))
        token = _CHART_TOKEN.get(self.chart.id)
        return QColor(self.theme[token] if token else self.theme.slot(index))

    def _fill_legend(self) -> None:
        for old in self._legend_boxes:
            old.deleteLater()
        self._legend_boxes = []
        while item := self.legend.takeAt(0):
            if row := item.layout():
                row.deleteLater()
        assert self.chart
        single = len(self.chart.series) < 2 and self.chart.kind is not Kind.GROUPED
        if single or self.chart.kind not in (Kind.LINES, Kind.GROUPED):
            return
        used = _LEGEND_CHARS
        for index, series in enumerate(self.chart.series):
            box = QCheckBox(series.name)
            box.setChecked(series.name not in self._hidden)
            color = self._color(series.name, index).name()
            box.setStyleSheet(
                f"QCheckBox::indicator {{ width: 10px; height: 10px; border-radius: 3px;"
                f" border: 2px solid {color}; }}"
                f"QCheckBox::indicator:checked {{ background: {color}; }}"
            )
            box.toggled.connect(lambda on, name=series.name: self._toggle(name, on))
            self._legend_boxes.append(box)
            used += len(series.name) + 5
            if used > _LEGEND_CHARS:  # wrap, so long names never widen the page
                used = len(series.name) + 5
                line = QHBoxLayout()
                line.setSpacing(10)
                line.addStretch()
                self.legend.addLayout(line)
            line.insertWidget(line.count() - 1, box)

    def _toggle(self, name: str, on: bool) -> None:
        (self._hidden.discard if on else self._hidden.add)(name)
        self._draw()

    def reset(self) -> None:
        item, chart = self.plot.getPlotItem(), self.chart
        if chart is None or chart.empty:
            return
        item.enableAutoRange()
        item.autoRange(padding=0.03)
        # Magnitudes start at zero, otherwise small differences look dramatic.
        if chart.kind is Kind.BARS:
            item.setXRange(0, max(chart.series[0].y) * 1.14 or 1, padding=0)
            item.setYRange(-0.5, max(len(chart.categories), MIN_ROWS) - 0.5, padding=0)
        elif chart.kind in (Kind.LINES, Kind.GROUPED):
            top = max((max(s.y) for s in chart.series if s.y), default=0)
            item.setYRange(0, top * 1.06 or 1, padding=0)

    def _draw(self) -> None:
        chart = self.chart
        assert chart
        self.tip.hide()
        item = self.plot.getPlotItem()
        item.clear()
        if chart.empty:
            self.stack.setCurrentWidget(self.blank)
            return
        self.stack.setCurrentWidget(self.plot)
        item.invertY(chart.kind in (Kind.BARS, Kind.TIMELINE, Kind.HEATMAP))
        item.showGrid(x=False, y=chart.kind in (Kind.LINES, Kind.GROUPED), alpha=0.12)
        self.bottom.clocked = chart.kind is Kind.TIMELINE or chart.id == "cumulative"
        for side in ("left", "bottom"):
            axis = item.getAxis(side)
            axis.setTicks(None)
            axis.setPen(self.theme["border"])
            axis.setTextPen(self.theme["muted"])
            axis.enableAutoSIPrefix(False)
        {
            Kind.BARS: self._bars, Kind.LINES: self._lines, Kind.GROUPED: self._grouped,
            Kind.HEATMAP: self._heatmap, Kind.TIMELINE: self._timeline,
        }[chart.kind](chart, item)  # fmt: skip

    @staticmethod
    def _ticks(item: pg.PlotItem, side: str, names: list[str]) -> None:
        shortened = [n if len(n) <= 24 else n[:23] + "…" for n in names]
        item.getAxis(side).setTicks([list(enumerate(shortened))])

    def _bars(self, chart: Chart, item: pg.PlotItem) -> None:
        values = chart.series[0].y
        colors = [self._color(n, i) for i, n in enumerate(chart.categories)]
        item.addItem(
            pg.BarGraphItem(
                x0=0, y=list(range(len(values))), height=0.62, width=list(values),
                brushes=colors, pens=[None] * len(values),
            )
        )  # fmt: skip
        for index, value in enumerate(values):
            text = pg.TextItem(labels.short(value), color=self.theme["text"], anchor=(0, 0.5))
            text.setPos(value, index)
            item.addItem(text)
        self._ticks(item, "left", [category_name(n) for n in chart.categories])

    def _lines(self, chart: Chart, item: pg.PlotItem) -> None:
        longest = max((len(s.x) for s in chart.series), default=0)
        if chart.id != "cumulative" and longest <= 15:
            self.bottom.setTicks([[(i, str(i)) for i in range(1, longest + 1)]])
        dots = chart.id != "cumulative" and all(len(s.x) <= 40 for s in chart.series)
        for index, series in enumerate(chart.series):
            if series.name in self._hidden:
                continue
            color = self._color(series.name, index)
            item.addItem(
                pg.PlotDataItem(
                    list(series.x), list(series.y), pen=pg.mkPen(color, width=2),
                    symbol="o" if dots else None, symbolSize=8, symbolBrush=color,
                    symbolPen=pg.mkPen(self.theme["panel"], width=2),
                )
            )  # fmt: skip

    def _grouped(self, chart: Chart, item: pg.PlotItem) -> None:
        shown = [(i, s) for i, s in enumerate(chart.series) if s.name not in self._hidden]
        width = 0.8 / max(1, len(shown))
        for slot, (index, series) in enumerate(shown):
            x = [i - 0.4 + width * (slot + 0.5) for i in range(len(series.y))]
            item.addItem(
                pg.BarGraphItem(
                    x=x, height=list(series.y), width=width * 0.86,
                    brush=self._color(series.name, index), pen=None,
                )
            )  # fmt: skip
        self._ticks(item, "bottom", list(chart.categories))

    def _heatmap(self, chart: Chart, item: pg.PlotItem) -> None:
        matrix = np.array([s.y for s in chart.series], dtype=float)
        image = pg.ImageItem(matrix, axisOrder="row-major")
        image.setRect(-0.5, -0.5, matrix.shape[1], matrix.shape[0])
        image.setColorMap(pg.ColorMap([0.0, 1.0], ramp(self.theme)))
        item.addItem(image)
        self._ticks(item, "left", [s.name for s in chart.series])
        self._ticks(item, "bottom", list(chart.categories))

    def _timeline(self, chart: Chart, item: pg.PlotItem) -> None:
        rows = {name: i for i, name in enumerate(chart.categories)}
        for span in chart.spans:
            color = QColor(self.theme["resistance" if span.harmful else "offensive"])
            if span.open_end:
                color.setAlphaF(0.35)
            item.addItem(
                pg.BarGraphItem(
                    x0=[span.start], width=[span.end - span.start], y=[rows[span.row]],
                    height=0.55, brush=color, pen=None,
                )
            )  # fmt: skip
        self._ticks(item, "left", list(chart.categories))

    # -- interaction --------------------------------------------------------------

    def _describe(self, point: QPointF) -> tuple[str, str] | None:
        """(key, text) of whatever lies under the cursor."""
        chart = self.chart
        if chart is None or chart.empty:
            return None
        x, y = point.x(), point.y()
        if chart.kind is Kind.BARS:
            row = round(y)
            if 0 <= row < len(chart.categories):
                name = chart.categories[row]
                return name, f"{category_name(name)}: {labels.number(chart.series[0].y[row])}"
        elif chart.kind is Kind.HEATMAP:
            row, column = round(y), round(x)
            if 0 <= row < len(chart.series) and 0 <= column < len(chart.categories):
                series = chart.series[row]
                place = tr("Ronda {n}", n=chart.categories[column])
                return series.name, f"{series.name} · {place}: {labels.number(series.y[column])}"
        elif chart.kind is Kind.TIMELINE:
            for span in chart.spans:
                if chart.categories.index(span.row) == round(y) and span.start <= x <= span.end:
                    times = f"{labels.clock(span.start)} – {labels.clock(span.end)}"
                    note = f" ({tr('final no observado')})" if span.open_end else ""
                    return span.row, f"{span.label}: {times}{note}"
        else:
            return self._describe_series(chart, x)
        return None

    def _describe_series(self, chart: Chart, x: float) -> tuple[str, str] | None:
        shown = [s for s in chart.series if s.name not in self._hidden and s.x]
        if not shown:
            return None
        if chart.kind is Kind.GROUPED:
            column = round(x)
            if not 0 <= column < len(chart.categories):
                return None
            head = tr("Ronda {n}", n=chart.categories[column])
            values = [(s.name, s.y[column]) for s in shown]
        else:
            clocked = chart.id == "cumulative"
            head = labels.clock(max(0, x)) if clocked else f"{round(x)}"
            values = []
            for s in shown:
                index = max(0, int(np.searchsorted(s.x, x if clocked else round(x), "right")) - 1)
                values.append((s.name, s.y[index]))
        body = "\n".join(f"{n}: {labels.number(v)}" for n, v in sorted(values, key=lambda p: -p[1]))
        return shown[0].name, f"{head}\n{body}"

    def _view_point(self, scene: QPointF) -> QPointF | None:
        box = self.plot.getPlotItem().getViewBox()
        return box.mapSceneToView(scene) if box.sceneBoundingRect().contains(scene) else None

    def _hover(self, scene: QPointF) -> None:
        point = self._view_point(scene)
        found = self._describe(point) if point is not None else None
        if found is None:
            self.tip.hide()
            return
        self.tip.setText(found[1])
        self.tip.adjustSize()
        position = self.plot.mapFromScene(scene)
        x = min(position.x() + 14, self.plot.width() - self.tip.width() - 4)
        y = min(position.y() + 14, self.plot.height() - self.tip.height() - 4)
        self.tip.move(max(0, x), max(0, y))
        self.tip.show()

    def _click(self, event) -> None:  # type: ignore[no-untyped-def]
        point = self._view_point(event.scenePos())
        found = self._describe(point) if point is not None else None
        if found and self.chart and self.chart.kind in (Kind.BARS, Kind.HEATMAP):
            self.item_clicked.emit(found[0])

    # -- export -------------------------------------------------------------------

    def _ask(self, kind: str) -> None:
        name = f"{self.chart.id if self.chart else 'chart'}.{kind}"
        path, _ = QFileDialog.getSaveFileName(self, tr("Exportar"), name, f"*.{kind}")
        if path:
            self.export(Path(path))

    def export(self, path: Path) -> None:
        self.tip.hide()
        if path.suffix.lower() == ".svg":
            # pyqtgraph's own SVG exporter fails on symbols with current Qt versions.
            from wakfu_insights.export.static_charts import save_chart

            assert self.chart
            shown = tuple(s for s in self.chart.series if s.name not in self._hidden)
            save_chart(replace(self.chart, series=shown), path, self.theme, self.colors)
        else:
            self.grab().save(str(path))
