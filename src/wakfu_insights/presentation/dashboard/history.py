"""History, comparison and long-term statistics."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, time, timedelta
from pathlib import Path
from statistics import fmean

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from wakfu_insights.analytics import charts
from wakfu_insights.analytics.charts import Chart, Kind, Series
from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.application.comparison import differences
from wakfu_insights.domain.events import Origin
from wakfu_insights.domain.models import Combat
from wakfu_insights.export import data
from wakfu_insights.i18n import tr
from wakfu_insights.presentation import labels
from wakfu_insights.presentation.controller import AppController
from wakfu_insights.presentation.themes.theme import Theme
from wakfu_insights.presentation.widgets.chart_view import ChartView, chart_title
from wakfu_insights.storage.repository import CombatSummary, HistoryFilter, HistoryPoint

from .common import Page, StatCard, Table, label

_SMALL_SAMPLE = 5


class ExportDialog(QDialog):
    """Choose formats, charts, resolution, theme and destination."""

    def __init__(self, controller: AppController, combat: Combat, parent: QWidget) -> None:
        super().__init__(parent)
        self.controller, self.combat = controller, combat
        self.setWindowTitle(tr("Exportar combate"))
        self.formats = {
            "pdf": QCheckBox(tr("Informe PDF")),
            "png": QCheckBox(tr("Gráficas PNG")),
            "svg": QCheckBox(tr("Gráficas SVG")),
            "csv": QCheckBox(tr("Estadísticas CSV")),
            "events": QCheckBox(tr("Eventos JSON")),
            "session": QCheckBox(tr("Combate para compartir (JSON)")),
        }
        self.formats["pdf"].setChecked(True)
        self.charts = QListWidget()
        for chart in charts.combat_charts(StatsEngine.replay(combat)):
            if chart.empty:
                continue
            item = QListWidgetItem(chart_title(chart.id))
            item.setData(Qt.ItemDataRole.UserRole, chart.id)
            item.setCheckState(Qt.CheckState.Checked)
            self.charts.addItem(item)
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 600)
        self.dpi.setValue(150)
        self.theme = QComboBox()
        self.theme.addItem(tr("Oscuro"), "dark")
        self.theme.addItem(tr("Claro"), "light")
        self.anonymous = QCheckBox(tr("Ocultar los nombres de los jugadores"))
        folder = controller.settings.export_dir or str(Path.home() / "Documents")
        self.folder = QLineEdit(folder)
        browse = QPushButton(tr("Elegir…"))
        browse.clicked.connect(self._browse)
        where = QHBoxLayout()
        where.addWidget(self.folder)
        where.addWidget(browse)
        form = QFormLayout(self)
        for box in self.formats.values():
            form.addRow(box)
        form.addRow(tr("Gráficas"), self.charts)
        form.addRow(tr("Resolución (ppp)"), self.dpi)
        form.addRow(tr("Tema"), self.theme)
        form.addRow(self.anonymous)
        form.addRow(tr("Carpeta"), where)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self) -> None:
        if path := QFileDialog.getExistingDirectory(self, tr("Carpeta"), self.folder.text()):
            self.folder.setText(path)

    def chosen_charts(self) -> list[str]:
        items = (self.charts.item(i) for i in range(self.charts.count()))
        return [
            i.data(Qt.ItemDataRole.UserRole)
            for i in items
            if i.checkState() == Qt.CheckState.Checked
        ]

    def _save(self) -> None:
        try:
            written = self.export(Path(self.folder.text()))
        except OSError as error:
            QMessageBox.warning(self, tr("Exportar"), tr("No se pudo guardar: {e}", e=error))
            return
        self.controller.settings.export_dir = self.folder.text()
        self.controller.save_settings(notify=False)
        QMessageBox.information(
            self, tr("Exportar"), tr("Se han guardado {n} archivos.", n=len(written))
        )
        self.accept()

    def export(self, folder: Path) -> list[Path]:
        # Matplotlib is heavy, so it is only loaded when something is exported.
        from wakfu_insights.export import static_charts

        folder.mkdir(parents=True, exist_ok=True)
        combat = data.anonymize(self.combat) if self.anonymous.isChecked() else self.combat
        engine = StatsEngine.replay(combat, profile=self.controller.profile_for(combat))
        theme = Theme(self.theme.currentData(), self.controller.settings.colorblind)
        colors = theme.player_colors(combat, self.controller.settings.player_colors)
        slug = re.sub(r"[^\w-]+", "_", combat.title).strip("_") or "combat"
        base = f"{combat.started_at:%Y%m%d_%H%M%S}_{slug}"
        wanted = {name for name, box in self.formats.items() if box.isChecked()}
        chosen = self.chosen_charts()
        written: list[Path] = []

        def target(suffix: str) -> Path:
            written.append(folder / f"{base}{suffix}")
            return written[-1]

        if "pdf" in wanted:
            static_charts.write_report(engine, target(".pdf"), theme, colors, chosen)
        for kind in ("png", "svg"):
            if kind in wanted:
                for chart in charts.combat_charts(engine):
                    if chart.id in chosen and not chart.empty:
                        path = target(f"_{chart.id}.{kind}")
                        static_charts.save_chart(chart, path, theme, colors, self.dpi.value())
        if "csv" in wanted:
            data.write_csv(engine, target(".csv"))
        if "events" in wanted:
            data.write_events(combat, target("_events.json"))
        if "session" in wanted:
            data.write_session(combat, target(".wci.json"))
        return written


class HistoryPage(Page):
    open_requested = Signal()
    replay_requested = Signal()
    compare_requested = Signal(list)

    def __init__(self, controller: AppController) -> None:
        super().__init__(tr("Historial"))
        self.controller = controller
        self.summaries: dict[str, CombatSummary] = {}
        self.text = QLineEdit()
        self.text.setPlaceholderText(tr("Buscar jefe o enemigo"))
        self.text.setClearButtonEnabled(True)
        self.character, self.outcome, self.tag = QComboBox(), QComboBox(), QComboBox()
        self.period, self.length = QComboBox(), QComboBox()
        self.since = QDateEdit(QDate.currentDate().addMonths(-1))
        self.since.setCalendarPopup(True)
        self.favorites = QCheckBox(tr("Favoritos"))
        self.simulated = QCheckBox(tr("Incluir simulados"))
        self.simulated.setChecked(True)
        for name, value in (
            (tr("Cualquier resultado"), ""), (tr("Victoria"), "victory"),
            (tr("Derrota"), "defeat"), (tr("Desconocido"), "unknown"),
        ):  # fmt: skip
            self.outcome.addItem(name, value)
        for name, days in (
            (tr("Cualquier fecha"), 0), (tr("Hoy"), 1), (tr("Últimos 7 días"), 7),
            (tr("Últimos 30 días"), 30), (tr("Desde una fecha…"), -1),
        ):  # fmt: skip
            self.period.addItem(name, days)
        for name, limits in (
            (tr("Cualquier duración"), (None, None)), (tr("Menos de 5 min"), (None, 300)),
            (tr("De 5 a 15 min"), (300, 900)), (tr("Más de 15 min"), (900, None)),
        ):  # fmt: skip
            self.length.addItem(name, limits)
        search, filters = QHBoxLayout(), QHBoxLayout()
        search.addWidget(self.text, 1)
        for check in (self.favorites, self.simulated):
            search.addWidget(check)
        for box in (
            self.character, self.outcome, self.period, self.since, self.length, self.tag,
        ):  # fmt: skip
            filters.addWidget(box)
        filters.addStretch()
        self.body.addLayout(search)
        self.body.addLayout(filters)
        self.text.textChanged.connect(lambda _: self.refresh())
        self.since.dateChanged.connect(lambda _: self.refresh())
        for combo in (self.character, self.outcome, self.period, self.length, self.tag):
            combo.currentIndexChanged.connect(lambda _: self.refresh())
        for check in (self.favorites, self.simulated):
            check.toggled.connect(lambda _: self.refresh())

        self.table = Table(
            [
                tr("Combate"), tr("Fecha"), tr("Resultado"), tr("Duración"), tr("Rondas"),
                tr("Daño del equipo"), tr("Personajes"), tr("Etiquetas"),
            ],
            multi=True,
        )  # fmt: skip
        self.table.setMinimumHeight(380)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(6, header.ResizeMode.Stretch)
        self.table.doubleClicked.connect(lambda _: self._open())
        self.table.itemSelectionChanged.connect(self._selection)
        self.body.addWidget(self.table, 1)
        self.count = label("", "muted")
        self.body.addWidget(self.count)

        self.button_row = QHBoxLayout()
        self.buttons = {
            name: self._button(text, action)
            for name, text, action in (
                ("open", tr("Analizar"), self._open),
                ("replay", tr("Reproducir"), self._replay),
                ("compare", tr("Comparar"), self._compare),
                ("favorite", tr("Marcar favorito"), self._favorite),
                ("notes", tr("Etiquetas y notas"), self._annotate),
                ("export", tr("Exportar"), self._export),
                ("delete", tr("Eliminar"), self._delete),
            )
        }
        self.button_row.addStretch()
        self.body.addLayout(self.button_row)
        self.button_row = QHBoxLayout()
        self._button(tr("Importar combate compartido"), self._import_session)
        self._button(tr("Importar registro del juego"), self._import_log)
        self.button_row.addStretch()
        self.body.addLayout(self.button_row)
        controller.imported.connect(self._imported)
        self.update_on(self.reload, controller.history_changed)

    def _button(self, text: str, action) -> QPushButton:  # type: ignore[no-untyped-def]
        button = QPushButton(text)
        button.clicked.connect(lambda: action())
        self.button_row.addWidget(button)
        return button

    def reload(self) -> None:
        """Rebuild the filter choices, keeping the current ones."""
        everything = self.controller.repository.list()
        tags = sorted({t for s in everything for t in s.tags})
        for box, first, values in (
            (self.character, tr("Cualquier personaje"), self.controller.repository.characters()),
            (self.tag, tr("Cualquier etiqueta"), tags),
        ):
            current = box.currentData()
            box.blockSignals(True)
            box.clear()
            box.addItem(first, "")
            for value in values:
                box.addItem(value, value)
            box.setCurrentIndex(max(0, box.findData(current)))
            box.blockSignals(False)
        self.refresh()

    def criteria(self) -> HistoryFilter:
        days = self.period.currentData()
        since = None
        if days > 0:
            since = datetime.combine(datetime.now().date(), time()) - timedelta(days=days - 1)
        elif days < 0:
            chosen = self.since.date()
            since = datetime(chosen.year(), chosen.month(), chosen.day())
        shortest, longest = self.length.currentData()
        return HistoryFilter(
            text=self.text.text().strip(), character=self.character.currentData() or "",
            outcome=self.outcome.currentData(), tag=self.tag.currentData() or "", since=since,
            min_duration=shortest, max_duration=longest, favorites=self.favorites.isChecked(),
            include_simulated=self.simulated.isChecked(),
        )  # fmt: skip

    def refresh(self) -> None:
        self.since.setVisible(self.period.currentData() == -1)
        found = self.controller.repository.list(self.criteria())
        self.summaries = {s.id: s for s in found}
        self.table.fill(
            [
                [
                    f"{'★ ' if s.favorite else ''}{s.title}"
                    + (f"  [{tr('simulado')}]" if s.origin == Origin.SIMULATED.value else ""),
                    (f"{s.started_at:%d/%m/%Y %H:%M}", s.started_at.timestamp()),
                    labels.outcome_name(s.outcome),
                    (labels.clock(s.duration), s.duration),
                    (str(s.rounds), s.rounds),
                    (labels.number(s.damage), s.damage),
                    ", ".join(s.players),
                    ", ".join(s.tags),
                ]
                for s in found
            ],
            [s.id for s in found],
        )
        self.table.sortItems(1, Qt.SortOrder.DescendingOrder)
        self.count.setText(tr("{n} combates", n=len(found)))
        self._selection()

    def _selection(self) -> None:
        chosen = self.table.selected_ids()
        for name in ("open", "replay", "notes", "export"):
            self.buttons[name].setEnabled(len(chosen) == 1)
        self.buttons["compare"].setEnabled(2 <= len(chosen) <= 6)
        for name in ("favorite", "delete"):
            self.buttons[name].setEnabled(bool(chosen))

    def _open(self) -> None:
        if chosen := self.table.selected_ids():
            self.controller.open_combat(chosen[0])
            self.open_requested.emit()

    def _replay(self) -> None:
        combat = self.controller.repository.load(self.table.selected_ids()[0])
        self.controller.start_replay(combat)
        self.replay_requested.emit()

    def _compare(self) -> None:
        self.compare_requested.emit(self.table.selected_ids())

    def _favorite(self) -> None:
        chosen = self.table.selected_ids()
        value = not all(self.summaries[i].favorite for i in chosen)
        for combat_id in chosen:
            self.controller.repository.annotate(combat_id, favorite=value)
        self.refresh()

    def _annotate(self) -> None:
        summary = self.summaries[self.table.selected_ids()[0]]
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Etiquetas y notas"))
        tags = QLineEdit(", ".join(summary.tags))
        tags.setPlaceholderText(tr("Separadas por comas, por ejemplo: nivel 155"))
        notes = QPlainTextEdit(summary.notes)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form = QFormLayout(dialog)
        form.addRow(tr("Etiquetas"), tags)
        form.addRow(tr("Notas"), notes)
        form.addRow(buttons)
        if dialog.exec():
            self.controller.repository.annotate(
                summary.id, tags=tags.text().split(","), notes=notes.toPlainText()
            )
            self.reload()

    def _export(self) -> None:
        combat = self.controller.repository.load(self.table.selected_ids()[0])
        ExportDialog(self.controller, combat, self).exec()

    def _delete(self) -> None:
        chosen = self.table.selected_ids()
        answer = QMessageBox.question(
            self, tr("Eliminar"),
            tr("¿Eliminar {n} combates del historial? No se puede deshacer.", n=len(chosen)),
        )  # fmt: skip
        if answer is QMessageBox.StandardButton.Yes:
            for combat_id in chosen:
                self.controller.repository.delete(combat_id)
            self.controller.history_changed.emit()

    def _import_session(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Importar"), "", "*.wci.json *.json")
        if not path:
            return
        try:
            session = data.read_session(Path(path))
        except (OSError, data.UnsupportedSession):
            QMessageBox.warning(
                self, tr("Importar"), tr("El archivo no es un combate exportado compatible.")
            )
            return
        added = self.controller.repository.save(session.combat, session.tags, session.notes)
        self.controller.history_changed.emit()
        self._imported(1, int(added))

    def _import_log(self) -> None:
        start = self.controller.log_path()
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Importar"), str(start.parent) if start else "", "*.log *.log.*"
        )
        if path:
            self.controller.import_file(Path(path))

    def _imported(self, found: int, added: int) -> None:
        if self.isVisible():
            QMessageBox.information(
                self, tr("Importar"),
                tr("Combates encontrados: {found}. Nuevos: {added}.", found=found, added=added),
            )  # fmt: skip


def difference_text(code: str) -> str:
    return {
        "difficulty": tr("La dificultad (Stasis, nivel) no consta en el registro."),
        "duration": tr("Las duraciones difieren más de un 50 %."),
        "enemies": tr("Los enemigos no son los mismos."),
        "composition": tr("La composición del equipo es distinta."),
        "outcome": tr("Los resultados son distintos."),
        "incomplete": tr("Algún combate está incompleto."),
        "simulated": tr("Hay datos simulados."),
    }[code]


class ComparePage(Page):
    def __init__(self, controller: AppController) -> None:
        super().__init__(tr("Comparador"))
        self.controller = controller
        self.engines: list[StatsEngine] = []
        self.info = label(
            tr("Selecciona entre 2 y 6 combates en el historial y pulsa Comparar."), "muted"
        )
        self.warnings = label("", "warning", wrap=True)
        self.choice = QComboBox()
        self.choice.currentIndexChanged.connect(lambda _: self._draw())
        self.table = Table([tr("Métrica")], sortable=False)
        self.table.setMinimumHeight(420)
        self.chart = ChartView(controller.theme, 320)
        for widget in (self.info, self.warnings):
            self.body.addWidget(widget)
        self.body.addWidget(self.choice, 0, Qt.AlignmentFlag.AlignLeft)
        self.body.addWidget(self.table)
        self.body.addWidget(self.chart)
        self.body.addStretch()
        self._visible(False)

    def _visible(self, on: bool) -> None:
        for widget in (self.warnings, self.choice, self.table, self.chart):
            widget.setVisible(on)

    def compare(self, ids: list[str]) -> None:
        combats = sorted(
            (self.controller.repository.load(i) for i in ids), key=lambda c: c.started_at
        )
        self.engines = [
            StatsEngine.replay(c, profile=self.controller.profile_for(c)) for c in combats
        ]
        self.info.setText(tr("Cada columna es un combate, del más antiguo al más reciente."))
        self.warnings.setText(
            tr("Antes de comparar ten en cuenta:")
            + "".join(f"\n• {difference_text(code)}" for code in differences(combats))
        )
        self.choice.blockSignals(True)
        self.choice.clear()
        self.choice.addItem(tr("Todo el equipo"), None)
        for name in sorted({m.name for e in self.engines for m in e.members()}):
            self.choice.addItem(name, name)
        self.choice.blockSignals(False)
        self._visible(True)
        self._draw()

    def _draw(self) -> None:
        name = self.choice.currentData()
        heads = [f"{e.combat.title}\n{e.combat.started_at:%d/%m %H:%M}" for e in self.engines]
        self.table.setColumnCount(len(heads) + 1)
        self.table.setHorizontalHeaderLabels([tr("Métrica"), *heads])
        rows: list[list[str | tuple[str, float]]] = [
            [tr("Resultado"), *(labels.outcome_name(e.combat.outcome) for e in self.engines)],
            [tr("Duración"), *(labels.clock(e.combat.duration) for e in self.engines)],
            [tr("Rondas"), *(str(e.combat.rounds) for e in self.engines)],
        ]
        for metric in Metric:
            row: list[str | tuple[str, float]] = [labels.metric_name(metric)]
            for engine in self.engines:
                present = name is None or name in engine.combat.entities
                if not present or not engine.available(metric):
                    row.append("—")
                    continue
                value = engine.total(metric) if name is None else engine.value(metric, name)
                row.append((labels.number(value), value))
            rows.append(row)
        self.table.fill(rows)

        series = []
        for head, engine in zip(heads, self.engines, strict=True):
            if name is None:
                totals: dict[int, float] = defaultdict(float)
                for member in engine.members():
                    for number, value in engine.stats_for(member.name).by_round.items():
                        totals[number] += value
                y = [totals.get(n, 0.0) for n in range(1, engine.combat.rounds + 1)]
            else:
                y = list(charts.damage_per_turn(engine, name).series[0].y)
            x = tuple(float(i) for i in range(1, len(y) + 1))
            series.append(Series(head.replace("\n", " · "), x, tuple(y)))
        title = tr("Daño del equipo por ronda") if name is None else None
        self.chart.set_chart(Chart("comparison", Kind.LINES, series=tuple(series)), {}, title)


class GlobalPage(Page):
    """Evolution of one character across saved combats."""

    def __init__(self, controller: AppController) -> None:
        super().__init__(tr("Estadísticas globales"))
        self.controller = controller
        self.character, self.boss, self.group = QComboBox(), QComboBox(), QComboBox()
        for text, value in (
            (tr("Cada combate"), "combat"), (tr("Por semana"), "week"), (tr("Por mes"), "month"),
        ):  # fmt: skip
            self.group.addItem(text, value)
        self.simulated = QCheckBox(tr("Incluir simulados"))
        row = QHBoxLayout()
        for widget in (self.character, self.boss, self.group, self.simulated):
            row.addWidget(widget)
        row.addStretch()
        self.body.addLayout(row)
        self.sample = label("", "warning", wrap=True)
        self.body.addWidget(self.sample)
        theme = controller.theme
        self.cards = {
            "damage": StatCard(tr("Daño medio por combate"), theme["damage"]),
            "turn": StatCard(tr("Daño medio por turno"), theme["damage"]),
            "reduction": StatCard(tr("Resistencia reducida por combate"), theme["resistance"]),
            "buffs": StatCard(tr("Aumento de daños a aliados por combate"), theme["offensive"]),
        }
        cards = QHBoxLayout()
        for card in self.cards.values():
            cards.addWidget(card)
        self.body.addLayout(cards)
        self.trend = ChartView(theme, 300)
        self.support = ChartView(theme, 260)
        self.spell_chart = ChartView(theme, 260)
        grid = QGridLayout()
        grid.addWidget(self.trend, 0, 0, 1, 2)
        grid.addWidget(self.spell_chart, 1, 0)
        grid.addWidget(self.support, 1, 1)
        self.body.addLayout(grid)
        self.tables = {
            "best": Table([tr("Mejores combates"), tr("Fecha"), tr("Daño"), tr("Daño por turno")]),
            "boss": Table([tr("Jefe"), tr("Combates"), tr("Daño medio por turno")]),
            "tag": Table([tr("Etiqueta (build)"), tr("Combates"), tr("Daño medio por turno")]),
            "spell": Table([tr("Hechizo"), tr("Lanzamientos"), tr("Daño")]),
        }
        lists = QGridLayout()
        for index, table in enumerate(self.tables.values()):
            table.setMinimumHeight(240)
            lists.addWidget(table, index // 2, index % 2)
        self.body.addLayout(lists)
        self.character.currentIndexChanged.connect(lambda _: self._character())
        self.boss.currentIndexChanged.connect(lambda _: self._draw())
        self.group.currentIndexChanged.connect(lambda _: self._draw())
        self.simulated.toggled.connect(lambda _: self._character())
        self.points: list[HistoryPoint] = []
        self.update_on(self.reload, controller.history_changed)

    def reload(self) -> None:
        current = self.character.currentData()
        self.character.blockSignals(True)
        self.character.clear()
        for name in self.controller.repository.characters():
            self.character.addItem(name, name)
        self.character.setCurrentIndex(max(0, self.character.findData(current)))
        self.character.blockSignals(False)
        self._character()

    def _character(self) -> None:
        name = self.character.currentData()
        self.points = (
            list(self.controller.repository.history_of(name, self.simulated.isChecked()))
            if name
            else []
        )
        self.boss.blockSignals(True)
        self.boss.clear()
        self.boss.addItem(tr("Todos los jefes"), None)
        for title in sorted({p.title for p in self.points}):
            self.boss.addItem(title, title)
        self.boss.blockSignals(False)
        self._draw()

    def _draw(self) -> None:
        boss = self.boss.currentData()
        points = [p for p in self.points if boss is None or p.title == boss]
        n = len(points)
        text = tr("Muestra: {n} combates.", n=n)
        if n < _SMALL_SAMPLE:
            text += " " + tr("Es demasiado pequeña para hablar de tendencias.")
        self.sample.setText(text)
        token = "warning" if n < _SMALL_SAMPLE else "muted"
        self.sample.setStyleSheet(f"color: {self.controller.theme[token]};")
        turns = sum(p.turns for p in points)

        def mean(values: list[float]) -> str:
            return labels.number(fmean(values)) if values else "—"

        note = f"n = {n}"
        per_turn = labels.number(sum(p.damage for p in points) / turns) if turns else "—"
        self.cards["damage"].set(mean([p.damage for p in points]), note)
        self.cards["turn"].set(per_turn, tr("{n} turnos", n=turns))
        self.cards["reduction"].set(mean([p.resistance_reduced for p in points]), note)
        self.cards["buffs"].set(mean([p.damage_buffs for p in points]), note)

        periods = _group(points, self.group.currentData())
        x = tuple(float(i) for i in range(1, len(periods) + 1))
        name = self.character.currentData() or ""
        trend = tuple(_per_turn(group) for _, group in periods)
        self.trend.set_chart(
            Chart("history", Kind.LINES, series=(Series(name, x, trend),)),
            {},
            f"{chart_title('history')} (n = {n})",
        )
        self.support.set_chart(
            Chart(
                "support", Kind.LINES,
                series=(
                    Series(tr("Resistencia reducida"), x,
                           tuple(fmean(p.resistance_reduced for p in g) for _, g in periods)),
                    Series(tr("Aumento de daños (%)"), x,
                           tuple(fmean(p.damage_buffs for p in g) for _, g in periods)),
                ),
            ),
            {},
            tr("Soporte medio por combate (puntos)"),
        )  # fmt: skip
        self._tables(points)

    def _tables(self, points: list[HistoryPoint]) -> None:
        best = sorted(points, key=lambda p: -p.damage_per_turn)[:10]
        self.tables["best"].fill(
            [
                [p.title, (f"{p.started_at:%d/%m/%Y}", p.started_at.timestamp()),
                 (labels.number(p.damage), p.damage),
                 (labels.number(p.damage_per_turn), p.damage_per_turn)]
                for p in best
            ]
        )  # fmt: skip
        bosses: dict[str, list[HistoryPoint]] = defaultdict(list)
        tags: dict[str, list[HistoryPoint]] = defaultdict(list)
        casts: dict[str, int] = defaultdict(int)
        damage: dict[str, float] = defaultdict(float)
        for p in points:
            bosses[p.title].append(p)
            for tag in p.tags:
                tags[tag].append(p)
            for spell, (count, value) in p.spells.items():
                casts[spell] += count
                damage[spell] += value
        for key, groups in (("boss", bosses), ("tag", tags)):
            self.tables[key].fill(
                [
                    [name, (str(len(g)), len(g)), (labels.number(_per_turn(g)), _per_turn(g))]
                    for name, g in groups.items()
                ]
            )
        self.tables["spell"].fill(
            [
                [
                    labels.spell_name(s),
                    (str(casts[s]), casts[s]),
                    (labels.number(damage[s]), damage[s]),
                ]
                for s in casts
            ]
        )
        self.spell_chart.set_chart(charts.bars("damage_spells", dict(damage), 10), {})


def _per_turn(points: list[HistoryPoint]) -> float:
    turns = sum(p.turns for p in points)
    return sum(p.damage for p in points) / turns if turns else 0.0


def _group(points: list[HistoryPoint], period: str) -> list[tuple[str, list[HistoryPoint]]]:
    groups: dict[str, list[HistoryPoint]] = {}
    for p in points:
        key = {
            "week": f"{p.started_at:%G-W%V}",
            "month": f"{p.started_at:%Y-%m}",
        }.get(period, p.combat_id)
        groups.setdefault(key, []).append(p)
    return list(groups.items())
