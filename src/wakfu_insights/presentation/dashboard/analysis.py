"""Pages that analyse one combat: summary, live fight and characters."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from wakfu_insights.analytics import charts
from wakfu_insights.analytics.engine import UNATTRIBUTED, Metric, StatsEngine
from wakfu_insights.domain.events import CombatEvent, EventType, Origin, Team
from wakfu_insights.i18n import tr
from wakfu_insights.presentation import labels
from wakfu_insights.presentation.controller import AppController
from wakfu_insights.presentation.themes.theme import OTHER
from wakfu_insights.presentation.widgets.bar_list import BarItem, BarList, apply_colors
from wakfu_insights.presentation.widgets.chart_view import ChartView

from .common import Page, StatCard, Table, label
from .monster_picker import resistance_text
from .support_tab import SupportTab

_CARDS = (
    Metric.DAMAGE, Metric.HEALING, Metric.ARMOR, Metric.RESISTANCE, Metric.OFFENSIVE,
)  # fmt: skip


def describe(engine: StatsEngine) -> str:
    combat = engine.combat
    parts = [
        f"{combat.started_at:%d/%m/%Y %H:%M}",
        labels.outcome_name(combat.outcome),
        labels.clock(combat.duration),
        tr("{n} rondas", n=combat.rounds),
    ]
    if combat.origin is Origin.SIMULATED:
        parts.append(tr("DATOS SIMULADOS"))
    return "  ·  ".join(parts)


class FilterBar(QWidget):
    """Restricts the charts to a target and a range of rounds."""

    def __init__(self, on_change) -> None:  # type: ignore[no-untyped-def]
        super().__init__()
        self._on_change = on_change
        self.target = QComboBox()
        self.first, self.last = QComboBox(), QComboBox()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for text, box in (
            (tr("Objetivo"), self.target), (tr("Desde la ronda"), self.first),
            (tr("Hasta la ronda"), self.last),
        ):  # fmt: skip
            layout.addWidget(label(text, "muted"))
            layout.addWidget(box)
            box.currentIndexChanged.connect(lambda _: self._on_change())
        layout.addStretch()

    def load(self, engine: StatsEngine) -> None:
        for box in (self.target, self.first, self.last):
            box.blockSignals(True)
            box.clear()
        self.target.addItem(tr("Todos"), None)
        for enemy in engine.members(Team.ENEMY, merge_summons=False):
            self.target.addItem(enemy.name, enemy.name)
        for n in range(1, max(1, engine.combat.rounds) + 1):
            self.first.addItem(str(n), n)
            self.last.addItem(str(n), n)
        self.last.setCurrentIndex(self.last.count() - 1)
        for box in (self.target, self.first, self.last):
            box.blockSignals(False)

    def apply(self, engine: StatsEngine) -> StatsEngine:
        target = self.target.currentData()
        first, last = self.first.currentData() or 1, self.last.currentData() or 1
        everything = first == 1 and last >= engine.combat.rounds
        if target is None and everything:
            return engine

        def keep(e: CombatEvent) -> bool:
            aimed = e.type in (EventType.DAMAGE_DEALT, EventType.RESISTANCE_REDUCED)
            return first <= max(1, e.round) <= last and (
                target is None or not aimed or e.target == target
            )

        events = [e for e in engine.combat.events if keep(e)]
        combat = engine.combat.model_copy(update={"events": events})
        filtered = StatsEngine.replay(combat, profile=engine.support.profile)
        filtered.started_at = engine.started_at
        return filtered


class SummaryPage(Page):
    def __init__(self, controller: AppController) -> None:
        super().__init__(tr("Resumen"))
        self.controller = controller
        self.info = label("", "muted")
        self.warnings = label("", "warning", wrap=True)
        self.people = label("", "", wrap=True)
        for widget in (self.info, self.warnings, self.people):
            self.body.addWidget(widget)
        cards = QHBoxLayout()
        self.cards: dict[Metric, StatCard] = {}
        for metric in _CARDS:
            token = labels.METRIC_COLOR.get(metric, "damage")
            card = StatCard(labels.metric_name(metric), controller.theme[token])
            self.cards[metric] = card
            cards.addWidget(card)
        self.body.addLayout(cards)
        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs)

        graphs = QWidget()
        column = QVBoxLayout(graphs)
        column.setContentsMargins(0, 10, 0, 0)
        self.filters = FilterBar(self._draw)
        column.addWidget(self.filters)
        grid = QGridLayout()
        grid.setSpacing(14)
        column.addLayout(grid)
        self.views = [ChartView(controller.theme) for _ in range(12)]
        for index, view in enumerate(self.views):
            grid.addWidget(view, index // 2, index % 2)
        self.tabs.addTab(graphs, tr("Gráficas"))
        self.support = SupportTab(controller)
        self.tabs.addTab(self.support, tr("Soportes"))
        self.enemies = EnemyTab(controller)
        self.tabs.addTab(self.enemies, tr("Enemigos"))
        self.effects = EffectTab(controller)
        self.tabs.addTab(self.effects, tr("Efectos"))
        self.timeline = TimelineTab(controller)
        self.tabs.addTab(self.timeline, tr("Cronología"))
        self.update_on(self.refresh, controller.selected_changed)

    def refresh(self) -> None:
        engine = self.controller.selected
        self.tabs.setVisible(engine is not None)
        if engine is None:
            self.heading.setText(tr("Resumen"))
            self.info.setText(
                tr("Aún no hay ningún combate. Abre uno del historial o inicia la demostración.")
            )
            return
        combat = engine.combat
        self.heading.setText(combat.title)
        self.info.setText(describe(engine))
        self.warnings.setText("\n".join(labels.warning_text(code) for code in combat.warnings))
        self.warnings.setVisible(bool(combat.warnings))
        team = ", ".join(
            f"{e.name} ({e.class_name})" if e.class_name else e.name for e in engine.members()
        )
        foes = ", ".join(
            f"{e.name} ×{e.count}" if e.count > 1 else e.name for e in engine.members(Team.ENEMY)
        )
        self.people.setText(f"{tr('Equipo')}: {team}\n{tr('Enemigos')}: {foes}")
        for metric, card in self.cards.items():
            total = engine.total(metric)
            note = labels.metric_unit(metric)
            if metric is Metric.DAMAGE:
                per_round = labels.number(total / max(1, combat.rounds))
                note = tr("{value} por ronda", value=per_round)
            card.set(labels.number(total), note)
        self.filters.load(engine)
        self._draw()
        self.support.load(engine)
        self.enemies.load(engine)
        self.effects.load(engine)
        self.timeline.load(engine)

    def _draw(self) -> None:
        if self.controller.selected is None:
            return
        engine = self.filters.apply(self.controller.selected)
        colors = self.controller.colors(engine.combat)
        for view, chart in zip(self.views, charts.combat_charts(engine), strict=True):
            view.set_chart(chart, colors)


class EnemyTab(QWidget):
    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller
        self.engine: StatsEngine | None = None
        self.choice = QComboBox()
        self.choice.currentIndexChanged.connect(lambda _: self._draw())
        self.facts = label("", "", wrap=True)
        self.by_player = ChartView(controller.theme, 220)
        self.by_spell = ChartView(controller.theme, 220)
        self.by_element = ChartView(controller.theme, 220)
        self.by_effect = ChartView(controller.theme, 220)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.addWidget(self.choice, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.facts)
        layout.addWidget(label(tr("La vida de los enemigos no consta en el registro."), "muted"))
        grid = QGridLayout()
        for index, view in enumerate(
            (self.by_player, self.by_spell, self.by_element, self.by_effect)
        ):
            grid.addWidget(view, index // 2, index % 2)
        layout.addLayout(grid)

    def load(self, engine: StatsEngine) -> None:
        self.engine = engine
        self.choice.blockSignals(True)
        self.choice.clear()
        foes = engine.members(Team.ENEMY, merge_summons=False)
        for foe in sorted(foes, key=lambda e: -engine.stats_for(e.name, False).taken):
            self.choice.addItem(foe.name, foe.name)
        self.choice.blockSignals(False)
        self._draw()

    def _draw(self) -> None:
        engine, name = self.engine, self.choice.currentData()
        if engine is None or name is None:
            return
        stats = engine.stats_for(name, merge_summons=False)
        by_player: dict[str, float] = {}
        for source, value in stats.taken_by_source.items():
            owner = engine.owner_of(source) if source != UNATTRIBUTED else source
            by_player[owner] = by_player.get(owner, 0.0) + value
        by_spell: dict[str, float] = {}
        for e in engine.combat.events:
            if e.type is EventType.DAMAGE_DEALT and e.target == name and e.value:
                key = e.spell or e.label or UNATTRIBUTED
                by_spell[key] = by_spell.get(key, 0.0) + e.value
        reduced = {
            m.name: engine.effects.reduction_summary(m.name, engine.team).targets.get(name, 0.0)
            for m in engine.members()
        }
        entity = engine.combat.entities[name]
        note = tr("{n} enemigos comparten este nombre y se suman.", n=entity.count)
        monster = engine.support.profile.monster_for(name)
        resistances = (
            f"{tr('Resistencias según la wiki')}: {resistance_text(monster)}" if monster else ""
        )
        self.facts.setText(
            f"{tr('Daño recibido')}: {labels.number(stats.taken)}   "
            f"{tr('Daño infligido')}: {labels.number(stats.damage)}   "
            f"{tr('Resistencia reducida')}: {labels.number(sum(reduced.values()))}"
            + (f"\n{resistances}" if resistances else "")
            + (f"\n{note}" if entity.count > 1 else "")
        )
        colors = self.controller.colors(engine.combat)
        self.by_player.set_chart(charts.bars("damage_players", by_player, by_player=True), colors)
        self.by_spell.set_chart(charts.bars("damage_spells", by_spell), colors)
        self.by_element.set_chart(charts.bars("damage_elements", stats.taken_by_element), colors)
        self.by_effect.set_chart(charts.bars("reductions", reduced, by_player=True), colors)


class EffectTab(QWidget):
    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller
        self.engine: StatsEngine | None = None
        self.choice = QComboBox()
        self.choice.currentIndexChanged.connect(lambda _: self._draw())
        self.chart = ChartView(controller.theme, 380)
        self.table = Table(
            [
                tr("Personaje"), tr("Puntos netos"), tr("Puntos aplicados"), tr("Aplicaciones"),
                tr("Refrescos"), tr("Media"), tr("Máxima"), tr("Enemigos"),
                tr("Exposición (puntos × turnos)"), tr("Sin final observado"),
            ]
        )  # fmt: skip
        self.table.setFixedHeight(260)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, header.ResizeMode.ResizeToContents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.addWidget(label(tr("Reducción de resistencias"), "section"))
        layout.addWidget(self.table)
        layout.addWidget(self.choice, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(
            label(tr("Barras tenues: el final del efecto no aparece en el registro."), "muted")
        )
        layout.addWidget(self.chart)

    def load(self, engine: StatsEngine) -> None:
        self.engine = engine
        rows: list[list[str | tuple[str, float]]] = []
        for member in engine.members():
            s = engine.effects.reduction_summary(member.name, engine.team)
            values = (
                s.effective, s.attempted, s.applications, s.refreshes, s.average, s.maximum,
                len(s.targets), s.exposure, s.unknown_duration,
            )  # fmt: skip
            rows.append([member.name, *((labels.number(v), float(v)) for v in values)])
        self.table.fill(rows)
        self.choice.blockSignals(True)
        self.choice.clear()
        for entity in [*engine.members(Team.ENEMY), *engine.members()]:
            self.choice.addItem(entity.name, entity.name)
        index = self.choice.findData(engine.combat.title)
        self.choice.setCurrentIndex(max(0, index))
        self.choice.blockSignals(False)
        self._draw()

    def _draw(self) -> None:
        name = self.choice.currentData()
        if self.engine and name:
            self.chart.set_chart(charts.effect_timeline(self.engine, name), {})


class TimelineTab(QWidget):
    """Chronological log with search, type filter and grouping."""

    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller
        self.engine: StatsEngine | None = None
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Buscar personaje, hechizo o efecto"))
        self.search.setClearButtonEnabled(True)
        self.kind = QComboBox()
        self.kind.addItem(tr("Todos los eventos"), None)
        for kind in EventType:
            self.kind.addItem(labels.event_name(kind), kind)
        self.group = QComboBox()
        for text, attribute in (
            (tr("Sin agrupar"), ""), (tr("Por ronda"), "round"), (tr("Por personaje"), "source"),
            (tr("Por hechizo"), "spell"), (tr("Por objetivo"), "target"), (tr("Por tipo"), "type"),
        ):  # fmt: skip
            self.group.addItem(text, attribute)
        row = QHBoxLayout()
        row.addWidget(self.search, 1)
        row.addWidget(self.kind)
        row.addWidget(self.group)
        self.tree = QTreeWidget()
        self.tree.setUniformRowHeights(True)
        self.tree.setMinimumHeight(420)
        self.tree.setHeaderLabels(
            [tr("Tiempo"), tr("Evento"), tr("Origen"), tr("Objetivo"), tr("Hechizo o efecto"),
             tr("Valor"), tr("Dato")]
        )  # fmt: skip
        for column, width in enumerate((110, 170, 160, 160, 220, 90, 90)):
            self.tree.setColumnWidth(column, width)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setObjectName("mono")
        self.detail.setMaximumHeight(200)
        self.detail.setPlaceholderText(tr("Selecciona un evento para ver todos sus campos."))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self.tree)
        layout.addWidget(self.detail)
        self.search.textChanged.connect(lambda _: self._draw())
        self.kind.currentIndexChanged.connect(lambda _: self._draw())
        self.group.currentIndexChanged.connect(lambda _: self._draw())
        self.tree.currentItemChanged.connect(lambda item, _: self._inspect(item))

    def load(self, engine: StatsEngine) -> None:
        self.engine = engine
        self._draw()

    def _draw(self) -> None:
        self.tree.clear()
        if self.engine is None:
            return
        needle = self.search.text().strip().casefold()
        kind, attribute = self.kind.currentData(), self.group.currentData()
        groups: dict[str, QTreeWidgetItem] = {}
        loose: list[QTreeWidgetItem] = []
        for e in self.engine.combat.events:
            if kind and e.type != kind:
                continue
            words = " ".join(filter(None, (e.source, e.target, e.spell, e.label))).casefold()
            if needle and needle not in words:
                continue
            item = self._item(e)
            if not attribute:
                loose.append(item)
                continue
            raw = getattr(e, attribute)
            if attribute == "type":
                name = labels.event_name(raw)
            elif attribute == "round":
                name = tr("Ronda {n}", n=raw)
            else:
                name = str(raw or "—")
            groups.setdefault(name, QTreeWidgetItem([name])).addChild(item)
        for name, group in groups.items():
            group.setText(0, f"{name} ({group.childCount()})")
        self.tree.addTopLevelItems([*groups.values(), *loose])
        for index in range(len(groups)):
            self.tree.setFirstColumnSpanned(index, self.tree.rootIndex(), True)

    def _item(self, e: CombatEvent) -> QTreeWidgetItem:
        assert self.engine
        value = ""
        if e.value is not None:
            sign = "%" if e.unit == "percent" else ""
            value = f"{labels.number(e.value)}{sign}"
        seconds = (e.time - self.engine.started_at).total_seconds()
        item = QTreeWidgetItem(
            [
                labels.clock(max(0, seconds)), labels.event_name(e.type), e.source or "—",
                e.target or "", " · ".join(dict.fromkeys(filter(None, (e.spell, e.label)))),
                value, labels.quality_name(e.quality),
            ]
        )  # fmt: skip
        item.setData(0, Qt.ItemDataRole.UserRole, e.seq)
        item.setTextAlignment(5, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return item

    def _inspect(self, item: QTreeWidgetItem | None) -> None:
        seq = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if self.engine is None or seq is None:
            self.detail.clear()
            return
        event = next(e for e in self.engine.combat.events if e.seq == seq)
        self.detail.setPlainText(event.model_dump_json(indent=2, exclude_none=True))


class LivePage(Page):
    def __init__(self, controller: AppController) -> None:
        super().__init__(tr("Combate actual"))
        self.controller = controller
        self.info = label("", "muted")
        self.body.addWidget(self.info)
        row = QHBoxLayout()
        self.demo = QPushButton(tr("Iniciar demostración"))
        self.demo.clicked.connect(controller.start_demo)
        self.pause = QPushButton(tr("Pausar"))
        self.pause.clicked.connect(self._pause)
        self.restart = QPushButton(tr("Reiniciar"))
        self.restart.clicked.connect(controller.restart_replay)
        self.step = QPushButton(tr("Siguiente evento"))
        self.step.clicked.connect(lambda: controller.step_replay(False))
        self.round = QPushButton(tr("Siguiente ronda"))
        self.round.clicked.connect(lambda: controller.step_replay(True))
        self.speed = QComboBox()
        for factor in (1, 2, 4, 8, 16, 32):
            self.speed.addItem(f"×{factor}", factor)
        self.speed.currentIndexChanged.connect(lambda _: self._speed())
        self.stop = QPushButton(tr("Salir de la reproducción"))
        self.stop.clicked.connect(controller.stop_replay)
        for widget in (
            self.demo, self.pause, self.restart, self.step, self.round, self.speed, self.stop,
        ):  # fmt: skip
            row.addWidget(widget)
        row.addStretch()
        self.body.addLayout(row)
        self.metric_box = QComboBox()
        for metric in Metric:
            self.metric_box.addItem(labels.metric_name(metric), metric)
        self.metric_box.currentIndexChanged.connect(lambda _: self.refresh())
        self.body.addWidget(self.metric_box, 0, Qt.AlignmentFlag.AlignLeft)
        self.bars = BarList(30)
        self.body.addWidget(self.bars)
        self.chart = ChartView(controller.theme, 320)
        self.body.addWidget(self.chart)
        self.body.addStretch()
        self.update_on(
            self.refresh,
            controller.stats_changed,
            controller.live_combat_changed,
            controller.source_changed,
        )

    def _pause(self) -> None:
        if self.controller.replay:
            self.controller.replay.playing = not self.controller.replay.playing
            self.refresh()

    def _speed(self) -> None:
        if self.controller.replay:
            self.controller.replay.speed = float(self.speed.currentData())

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        if not self.isVisible():
            return  # do not redraw charts nobody is looking at
        replay, engine = self.controller.replay, self.controller.engine
        for widget in (self.pause, self.restart, self.step, self.round, self.speed, self.stop):
            widget.setVisible(replay is not None)
        self._speed()
        if replay:
            self.pause.setText(tr("Pausar") if replay.playing else tr("Reanudar"))
        theme = self.controller.theme
        apply_colors(self.bars, theme["text"], theme["muted"], theme["raised"])
        self.bars.animated = self.controller.settings.animations
        if engine is None:
            self.info.setText(labels.source_state_name(self.controller.report.state))
            self.bars.set_items([])
            self.chart.hide()
            return
        parts = [tr("Ronda {n}", n=engine.combat.rounds), labels.clock(engine.elapsed)]
        if engine.combat.origin is Origin.SIMULATED:
            parts.append(tr("DATOS SIMULADOS"))
        self.info.setText("  ·  ".join(parts))
        metric: Metric = self.metric_box.currentData()
        colors = self.controller.colors(engine.combat)
        self.bars.set_items(
            [
                BarItem(
                    row.name, row.value, labels.number(row.value), colors.get(row.name, OTHER),
                    "" if row.share is None else f"{row.share * 100:.0f} %",
                )
                for row in engine.ranking(metric)
            ]
            if engine.available(metric)
            else []
        )  # fmt: skip
        self.chart.show()
        self.chart.set_chart(charts.cumulative_damage(engine), colors)


class PlayersPage(Page):
    def __init__(self, controller: AppController) -> None:
        super().__init__(tr("Jugadores"))
        self.controller = controller
        self.info = label("", "muted")
        self.choice = QComboBox()
        self.choice.currentIndexChanged.connect(lambda _: self._draw())
        self.body.addWidget(self.info)
        self.body.addWidget(self.choice, 0, Qt.AlignmentFlag.AlignLeft)
        self.facts = Table([tr("Estadística"), tr("Valor"), tr("Dato")], sortable=False)
        self.facts.setMinimumHeight(560)
        self.body.addWidget(self.facts)
        grid = QGridLayout()
        self.views = [ChartView(controller.theme, 240) for _ in range(6)]
        for index, view in enumerate(self.views):
            grid.addWidget(view, index // 2, index % 2)
        self.body.addLayout(grid)
        self.spells = Table([tr("Hechizo"), tr("Lanzamientos"), tr("Daño"), tr("Daño medio")])
        self.spells.setMinimumHeight(300)
        self.body.addWidget(self.spells)
        self.update_on(self.load, controller.selected_changed)
        self.load()

    def load(self) -> None:
        engine = self.controller.selected
        self.choice.blockSignals(True)
        self.choice.clear()
        if engine:
            for row in engine.ranking(Metric.DAMAGE):
                text = f"{row.name} · {row.class_name}" if row.class_name else row.name
                self.choice.addItem(text, row.name)
        self.choice.blockSignals(False)
        self.info.setText(
            f"{engine.combat.title}  ·  {describe(engine)}"
            if engine
            else tr("Abre un combate para analizar a sus personajes.")
        )
        for widget in (self.choice, self.facts, self.spells, *self.views):
            widget.setVisible(engine is not None)
        self._draw()

    def _draw(self) -> None:
        engine, name = self.controller.selected, self.choice.currentData()
        if engine is None or name is None:
            return
        s = engine.stats_for(name)
        reduction = engine.effects.reduction_summary(name, engine.team)
        number, observed = labels.number, labels.quality_name("observed")
        inferred, estimated = labels.quality_name("inferred"), labels.quality_name("estimated")
        per_turn = engine.value(Metric.DAMAGE_PER_TURN, name)
        crit = f"{s.crit_hits} ({s.crit_hits / s.hits * 100:.0f} %)" if s.hits else "—"
        support = (
            number(engine.value(Metric.SUPPORT_DAMAGE, name))
            if engine.available(Metric.SUPPORT_DAMAGE)
            else tr("No disponible")
        )
        helped = sum(h.total for h in engine.support.help.get(name, {}).values())
        self.facts.fill(
            [
                [tr("Daño infligido"), number(s.damage), inferred],
                [tr("Parte debida a sus soportes"), number(helped), estimated],
                [tr("Daño directo"), number(s.damage - s.indirect), inferred],
                [tr("Daño indirecto"), number(s.indirect), inferred],
                [tr("Daño de invocaciones"), number(s.summon), inferred],
                [tr("Daño a aliados"), number(s.ally_damage), inferred],
                [tr("Daño a sí mismo"), number(s.self_damage), inferred],
                [tr("Daño por turno"), number(per_turn), inferred],
                [tr("Daño medio por lanzamiento"), number(s.damage / max(1, s.casts)), inferred],
                [tr("Mayor golpe"), number(s.max_hit), inferred],
                [tr("Golpes"), number(s.hits), inferred],
                [tr("Golpes de hechizos críticos"), crit, inferred],
                [tr("Daño recibido"), number(s.taken), observed],
                [tr("Mayor golpe recibido"), number(s.max_taken), observed],
                [tr("Curación realizada"), number(s.healing), inferred],
                [tr("Autocuración"), number(s.self_healing), inferred],
                [tr("Mayor curación"), number(s.max_heal), inferred],
                [tr("Armadura otorgada"), number(s.armor), inferred],
                [tr("Resistencia reducida"), number(reduction.effective), inferred],
                [tr("Aumento de daños a aliados"),
                 f"{number(engine.value(Metric.OFFENSIVE, name))} %", inferred],
                [tr("Daño que añade a sus compañeros"), support, estimated],
                [tr("Muertes"), number(s.deaths), observed],
            ]
        )  # fmt: skip
        colors = self.controller.colors(engine.combat)
        taken = {
            name if source == UNATTRIBUTED else source: value
            for source, value in s.taken_by_source.items()
        }
        taken = {tr("Sin atribuir") if k == name else k: v for k, v in taken.items()}
        for view, chart in zip(
            self.views,
            (
                charts.bars("damage_spells", s.by_spell),
                charts.damage_per_turn(engine, name),
                charts.bars("damage_elements", s.by_element),
                charts.bars("damage_targets", s.by_target),
                charts.bars("taken_sources", taken),
                charts.effect_timeline(engine, name, 10),
            ),
            strict=True,
        ):
            view.set_chart(chart, colors)
        spells = set(s.by_spell) | set(s.casts_by_spell)
        rows: list[list[str | tuple[str, float]]] = []
        for spell in sorted(spells, key=lambda k: -s.by_spell.get(k, 0)):
            casts, damage = s.casts_by_spell.get(spell, 0), s.by_spell.get(spell, 0.0)
            mean = damage / casts if casts else 0.0
            rows.append(
                [labels.spell_name(spell), (number(casts), casts), (number(damage), damage),
                 (number(mean) if casts else "—", mean)]
            )  # fmt: skip
        self.spells.fill(rows)
