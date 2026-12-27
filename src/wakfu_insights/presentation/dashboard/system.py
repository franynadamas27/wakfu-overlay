"""Settings and data diagnostics."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from wakfu_insights import __version__
from wakfu_insights.analytics.engine import Metric
from wakfu_insights.domain.events import Team
from wakfu_insights.i18n import LANGUAGES, tr
from wakfu_insights.platform import windows
from wakfu_insights.presentation import labels
from wakfu_insights.presentation.controller import AppController

from .common import Page, Table, label
from .monster_picker import MonsterPicker, resistance_text


class SettingsPage(Page):
    def __init__(self, controller: AppController) -> None:
        super().__init__(tr("Configuración"))
        self.controller = controller
        s = controller.settings
        self.restart_note = label("", "warning")
        self.body.addWidget(self.restart_note)

        look = self._section(tr("Apariencia"))
        language = QComboBox()
        for code, name in LANGUAGES.items():
            language.addItem(name, code)
        language.setCurrentIndex(language.findData(s.language))
        language.currentIndexChanged.connect(
            lambda _: self._set("language", language.currentData(), restart=True)
        )
        look.addRow(tr("Idioma"), language)
        theme = QComboBox()
        theme.addItem(tr("Oscuro"), "dark")
        theme.addItem(tr("Claro"), "light")
        theme.setCurrentIndex(theme.findData(s.theme))
        theme.currentIndexChanged.connect(
            lambda _: self._set("theme", theme.currentData(), restart=True)
        )
        look.addRow(tr("Tema"), theme)
        look.addRow(self._check("colorblind", tr("Paleta para daltonismo"), restart=True))
        look.addRow(self._check("animations", tr("Animaciones")))
        look.addRow(tr("Tamaño de letra"), self._spin("font_size", 11, 20, " px", restart=True))

        overlay = self._section(tr("Overlay"))
        opacity = self._spin_percent("overlay_opacity")
        overlay.addRow(tr("Opacidad del fondo"), opacity)
        overlay.addRow(tr("Personajes visibles"), self._spin("overlay_max_rows", 1, 20))
        overlay.addRow(tr("Actualización"), self._spin("refresh_ms", 50, 2000, " ms"))
        overlay.addRow(self._check("overlay_locked", tr("Bloquear posición")))
        overlay.addRow(self._check("merge_summons", tr("Sumar las invocaciones a su dueño")))
        overlay.addRow(self._check("show_enemies", tr("Mostrar enemigos")))
        self.metric_box = QComboBox()
        for metric in Metric:
            self.metric_box.addItem(labels.metric_name(metric), metric.value)
        self.metric_box.setCurrentIndex(self.metric_box.findData(s.panels[0].metric))
        self.metric_box.currentIndexChanged.connect(lambda _: self._default_metric())
        overlay.addRow(tr("Métrica del primer panel"), self.metric_box)
        self.hotkey_note = label("", "warning", wrap=True)
        for field, text in (
            ("hotkey_toggle", tr("Atajo para mostrar u ocultar")),
            ("hotkey_click_through", tr("Atajo para dejar pasar los clics")),
        ):
            edit = QLineEdit(getattr(s, field))
            edit.editingFinished.connect(lambda f=field, e=edit: self._hotkey(f, e))
            overlay.addRow(text, edit)
        overlay.addRow(self.hotkey_note)

        source = self._section(tr("Datos"))
        self.log = QLineEdit(s.log_path or "")
        detected = controller.log_path()
        self.log.setPlaceholderText(str(detected or tr("No se ha encontrado Wakfu")))
        self.log.editingFinished.connect(self._log_changed)
        pick = QPushButton(tr("Elegir…"))
        pick.clicked.connect(self._pick_log)
        row = QHBoxLayout()
        row.addWidget(self.log)
        row.addWidget(pick)
        source.addRow(tr("Registro del juego"), row)
        source.addRow(
            self._check("follow_from_end", tr("Al abrir, seguir solo los eventos nuevos"))
        )
        source.addRow(self._check("autosave", tr("Guardar los combates automáticamente")))
        source.addRow(
            tr("Conservar el historial (0 = siempre)"),
            self._spin("keep_days", 0, 3650, f" {tr('días')}"),
        )
        self.autostart = self._check("start_with_windows", tr("Iniciar con Windows"))
        self.autostart.setEnabled(bool(getattr(sys, "frozen", False)))
        self.autostart.setToolTip(tr("Solo disponible en la versión instalable."))
        self.autostart.toggled.connect(windows.set_autostart)
        source.addRow(self.autostart)

        self.colors = self._section(tr("Colores de los personajes"))
        self._color_rows: list[QPushButton] = []

        self._section(tr("Estimación de soporte"))
        self.body.addWidget(
            label(
                tr(
                    "Para estimar el daño que aporta cada soporte, escribe el % de daños "
                    "infligidos que muestra la ficha de cada personaje. Las resistencias de los "
                    "enemigos salen de la wiki de Wakfu; si un enemigo no se reconoce, elige su "
                    "monstruo."
                ),
                "muted",
                wrap=True,
            )
        )
        self._enemies: set[str] = set()
        self.profile = QTableWidget(0, 4)
        self.profile.setHorizontalHeaderLabels(
            [
                tr("Nombre"),
                tr("% de daños infligidos"),
                tr("Resistencia (puntos)"),
                tr("Resistencias según la wiki"),
            ]
        )
        self.profile.horizontalHeader().setStretchLastSection(True)
        self.profile.setColumnWidth(0, 200)
        self.profile.setColumnWidth(1, 170)
        self.profile.setColumnWidth(2, 160)
        self.profile.setMinimumHeight(220)
        self.body.addWidget(self.profile)
        save = QPushButton(tr("Guardar valores"))
        save.clicked.connect(self._save_profile)
        buttons = QHBoxLayout()
        self.pick_monster = QPushButton(tr("Elegir monstruo…"))
        self.pick_monster.setEnabled(False)
        self.pick_monster.clicked.connect(self._pick_monster)
        self.profile.currentCellChanged.connect(self._profile_row_changed)
        buttons.addWidget(save)
        buttons.addWidget(self.pick_monster)
        buttons.addStretch()
        self.body.addLayout(buttons)
        self.body.addWidget(
            label(
                tr(
                    "Datos de monstruos: wakfu.wiki.gg, CC BY-SA 4.0. Los escriben jugadores y "
                    "pueden contener errores. Un valor escrito a mano tiene prioridad."
                ),
                "muted",
                wrap=True,
            )
        )
        self.update_on(self._load_colors, controller.selected_changed)
        self.update_on(self._load_profile, controller.selected_changed)
        self.update_on(self._show_failed_hotkeys, controller.hotkeys_changed)
        self.body.addStretch()

    # -- builders -----------------------------------------------------------------

    def _section(self, title: str) -> QFormLayout:
        self.body.addWidget(label(title, "section"))
        holder = QWidget()
        holder.setMaximumWidth(760)
        form = QFormLayout(holder)
        form.setContentsMargins(0, 0, 0, 8)
        form.setHorizontalSpacing(24)
        self.body.addWidget(holder)
        return form

    def _check(self, field: str, text: str, restart: bool = False) -> QCheckBox:
        box = QCheckBox(text)
        box.setChecked(getattr(self.controller.settings, field))
        box.toggled.connect(lambda on: self._set(field, on, restart))
        return box

    def _spin(
        self, field: str, low: int, high: int, suffix: str = "", restart: bool = False
    ) -> QSpinBox:
        spin = QSpinBox()
        spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        spin.setRange(low, high)
        spin.setSuffix(suffix)
        spin.setValue(getattr(self.controller.settings, field))
        spin.valueChanged.connect(lambda value: self._set(field, value, restart))
        return spin

    def _spin_percent(self, field: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        spin.setRange(20, 100)
        spin.setDecimals(0)
        spin.setSingleStep(5)
        spin.setSuffix(" %")
        spin.setValue(getattr(self.controller.settings, field) * 100)
        spin.valueChanged.connect(lambda value: self._set(field, value / 100))
        return spin

    def _set(self, field: str, value: object, restart: bool = False) -> None:
        setattr(self.controller.settings, field, value)
        self.controller.save_settings()
        if restart:
            self.restart_note.setText(tr("Reinicia la aplicación para aplicar este cambio."))

    # -- actions ------------------------------------------------------------------

    def _default_metric(self) -> None:
        self.controller.settings.panels[0].metric = self.metric_box.currentData()
        self.controller.save_settings()

    def _hotkey(self, field: str, edit: QLineEdit) -> None:
        if windows.parse_hotkey(edit.text()) is None:
            self.hotkey_note.setText(tr("Atajo no válido. Usa por ejemplo Ctrl+Alt+W."))
            edit.setText(getattr(self.controller.settings, field))
            return
        self.hotkey_note.clear()
        self._set(field, edit.text())

    def _show_failed_hotkeys(self) -> None:
        names = ", ".join(self.controller.failed_hotkeys)
        self.hotkey_note.setText(
            tr("Otro programa ya usa este atajo: {names}", names=names) if names else ""
        )

    def _pick_log(self) -> None:
        start = self.controller.log_path()
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Registro del juego"), str(start.parent) if start else "", "*.log"
        )
        if path:
            self.log.setText(path)
            self._log_changed()

    def _log_changed(self) -> None:
        chosen = self.log.text().strip() or None
        if chosen != self.controller.settings.log_path:
            self._set("log_path", chosen)
            self.controller.start_source()

    def _load_colors(self) -> None:
        while self.colors.rowCount():
            self.colors.removeRow(0)
        engine = self.controller.selected
        if engine is None:
            self.colors.addRow(label(tr("Abre un combate para elegir colores."), "muted"))
            return
        current = self.controller.colors(engine.combat)
        for member in engine.members():
            button = QPushButton()
            button.setFixedWidth(60)
            button.setStyleSheet(f"background: {current.get(member.name)};")
            button.clicked.connect(lambda _=False, n=member.name: self._pick_color(n))
            self.colors.addRow(member.name, button)

    def _pick_color(self, name: str) -> None:
        engine = self.controller.selected
        assert engine
        now = QColor(self.controller.colors(engine.combat).get(name, "#ffffff"))
        color = QColorDialog.getColor(now, self, name)
        if color.isValid():
            self.controller.settings.player_colors[name] = color.name()
            self.controller.save_settings()
            self.controller.selected_changed.emit()

    def _load_profile(self) -> None:
        profile = self.controller.settings.support_profile
        engine = self.controller.selected
        names = dict.fromkeys(engine.combat.entities) if engine else {}
        names |= dict.fromkeys(
            [*profile.base_damage_inflicted, *profile.base_resistance, *profile.monster]
        )
        self._enemies = set(profile.monster)
        if engine:
            entities = engine.combat.entities.values()
            self._enemies |= {e.name for e in entities if e.team is Team.ENEMY}
        self.profile.setRowCount(len(names))
        for row, name in enumerate(names):
            self.profile.setItem(row, 0, QTableWidgetItem(name))
            for column, source in (
                (1, profile.base_damage_inflicted), (2, profile.base_resistance),
            ):  # fmt: skip
                value = source.get(name)
                self.profile.setItem(
                    row, column, QTableWidgetItem("" if value is None else f"{value:g}")
                )
            found = profile.monster_for(name) if name in self._enemies else None
            missing = tr("Sin reconocer") if name in self._enemies else ""
            cell = QTableWidgetItem(resistance_text(found) if found else missing)
            cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
            cell.setToolTip(cell.text())
            self.profile.setItem(row, 3, cell)

    def _profile_row_changed(self, row: int, *_: int) -> None:
        name = self.profile.item(row, 0)
        self.pick_monster.setEnabled(name is not None and name.text() in self._enemies)

    def _pick_monster(self) -> None:
        cell = self.profile.item(self.profile.currentRow(), 0)
        if cell is None:
            return
        name = cell.text()
        profile = self.controller.settings.support_profile
        picker = MonsterPicker(name, profile.monster_for(name), self)
        if picker.exec():
            self.set_monster(name, picker.chosen())

    def set_monster(self, name: str, chosen: str) -> None:
        """Remember the wiki page of an enemy; an empty text means none."""
        self.controller.settings.support_profile.monster[name] = chosen
        self._save_profile()
        self._load_profile()

    def _save_profile(self) -> None:
        profile = self.controller.settings.support_profile
        for column, target in (
            (1, profile.base_damage_inflicted), (2, profile.base_resistance),
        ):  # fmt: skip
            target.clear()
            for row in range(self.profile.rowCount()):
                name, cell = self.profile.item(row, 0), self.profile.item(row, column)
                try:
                    value = float(cell.text().replace(",", ".")) if cell and cell.text() else None
                except ValueError:
                    value = None
                if name and name.text() and value is not None:
                    target[name.text()] = value
        self.controller.save_settings()
        if engine := self.controller.selected:
            self.controller.select(engine.combat)


class DiagnosticsPage(Page):
    def __init__(self, controller: AppController) -> None:
        super().__init__(tr("Diagnóstico de datos"))
        self.controller = controller
        self.state = label("", "section")
        self.facts = label("", "mono", wrap=True)
        self.quality = label("", "", wrap=True)
        self.table = Table([tr("Líneas de combate no reconocidas (anonimizadas)"), tr("Veces")])
        self.table.setMinimumHeight(260)
        copy = QPushButton(tr("Copiar diagnóstico"))
        copy.clicked.connect(self._copy)
        retry = QPushButton(tr("Volver a conectar"))
        retry.clicked.connect(controller.start_source)
        row = QHBoxLayout()
        row.addWidget(retry)
        row.addWidget(copy)
        row.addStretch()
        for widget in (self.state, self.facts):
            self.body.addWidget(widget)
        self.body.addLayout(row)
        self.body.addWidget(label(tr("Calidad de los datos del combate abierto"), "section"))
        self.body.addWidget(self.quality)
        self.body.addWidget(self.table)
        self.body.addWidget(
            label(
                tr(
                    "Solo se leen las líneas de combate. Los mensajes de chat se descartan sin "
                    "guardarse y nada sale de este equipo."
                ),
                "muted",
                wrap=True,
            )
        )
        self.body.addStretch()
        self.update_on(self.refresh, controller.source_changed, controller.selected_changed)

    def refresh(self) -> None:
        r = self.controller.report
        self.state.setText(labels.source_state_name(r.state))
        self.facts.setText(
            f"{tr('Archivo')}: {r.path or '—'}\n{tr('Formato')}: {r.parser or '—'}\n"
            f"{tr('Líneas leídas')}: {r.lines}\n{tr('Líneas de combate')}: {r.records}"
        )
        self.table.fill([[shape, (str(n), n)] for shape, n in r.unknown])
        engine = self.controller.selected
        if engine is None:
            self.quality.setText(tr("Ningún combate abierto."))
            return
        counts = Counter(e.quality.value for e in engine.combat.events)
        total = sum(counts.values()) or 1
        lines = [
            f"{labels.quality_name(q)}: {counts.get(q, 0)} ({counts.get(q, 0) / total * 100:.0f} %)"
            for q in ("observed", "inferred", "unknown")
        ]
        lines.append(f"{tr('Daño sin atribuir')}: {labels.number(engine.unattributed_damage)}")
        self.quality.setText("\n".join(lines))

    def diagnostics(self) -> str:
        """Safe to paste in a public issue: no names, chat or full paths."""
        r = self.controller.report
        return json.dumps(
            {
                "app": __version__,
                "file": Path(r.path).name if r.path else None,
                "state": r.state.value if r.state else None,
                "parser": r.parser,
                "lines": r.lines,
                "records": r.records,
                "unknown": dict(r.unknown),
            },
            ensure_ascii=False,
            indent=2,
        )

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.diagnostics())
