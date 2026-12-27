"""How much of each character's damage exists thanks to the support of the others."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.i18n import tr
from wakfu_insights.presentation import labels
from wakfu_insights.presentation.controller import AppController

from .common import label


class ShareBar(QWidget):
    """One total split in coloured parts."""

    def __init__(self, parts: Sequence[tuple[float, str]], outline: str) -> None:
        super().__init__()
        self.parts, self.outline = parts, outline
        self.setFixedHeight(22)

    def paintEvent(self, _: QPaintEvent) -> None:
        total = sum(value for value, _ in self.parts)
        if total <= 0:
            return
        painter = QPainter(self)
        x = 0.0
        for value, color in self.parts:
            width = self.width() * value / total
            painter.fillRect(QRectF(x, 0, max(1.0, width - 2), self.height()), QColor(color))
            x += width
        painter.setPen(QPen(QColor(self.outline)))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))


class SupportTab(QWidget):
    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 10, 0, 0)
        self.column.setSpacing(6)

    def _clear(self) -> None:
        while item := self.column.takeAt(0):
            if widget := item.widget():
                widget.hide()
                widget.deleteLater()

    def load(self, engine: StatsEngine) -> None:
        self._clear()
        theme, colors = self.controller.theme, self.controller.colors(engine.combat)
        number = labels.number
        for row in engine.ranking(Metric.DAMAGE):
            if row.value <= 0:
                continue
            given = engine.support.help.get(row.name, {})
            helpers = sorted(given.items(), key=lambda pair: -pair[1].total)
            helpers = [(name, h) for name, h in helpers if h.total >= 0.5]
            extra = sum(h.total for _, h in helpers)
            who = f"{row.name} ({row.class_name})" if row.class_name else row.name
            self.column.addWidget(label(f"{who}: {number(row.value)}", "section", wrap=True))
            if helpers:
                text = tr(
                    "{extra} de ese daño ({share} %) existe gracias a sus soportes. "
                    "Sin ellos habría hecho {own}.",
                    extra=number(extra),
                    share=f"{extra / row.value * 100:.0f}",
                    own=number(row.value - extra),
                )
            else:
                text = tr("Ningún soporte aumentó su daño, según el registro.")
            self.column.addWidget(label(text, wrap=True))
            if not helpers:
                continue
            parts = [(row.value - extra, theme["muted"])]
            parts += [(h.total, colors.get(name, theme["offensive"])) for name, h in helpers]
            self.column.addWidget(ShareBar(parts, theme["border"]))
            for name, h in helpers:
                ways = []
                if h.resistance >= 0.5:
                    ways.append(tr("{n} por bajar resistencias", n=number(h.resistance)))
                if h.inflicted >= 0.5:
                    ways.append(tr("{n} por subir sus daños infligidos", n=number(h.inflicted)))
                share = f"{h.total / row.value * 100:.0f}"
                line = label("", wrap=True)
                line.setTextFormat(Qt.TextFormat.RichText)
                color = colors.get(name, theme["offensive"])
                line.setText(
                    f'<span style="color:{color}">■</span> <b>{_safe(name)}</b>: '
                    f"{number(h.total)} ({share} %)  ·  {'  ·  '.join(ways)}"
                )
                self.column.addWidget(line)
        self._notes(engine)
        self.column.addStretch()

    def _notes(self, engine: StatsEngine) -> None:
        if assumed := sorted(engine.support.assumed):
            self.column.addWidget(
                label(
                    tr(
                        "Falta el % de daños infligidos de {names}. Se ha usado 0 %, así que la "
                        "parte de daños infligidos sale algo alta. Escríbelo en Configuración.",
                        names=", ".join(assumed),
                    ),
                    "warning",
                    wrap=True,
                )
            )
        self.column.addWidget(
            label(
                tr(
                    "Es una estimación. El registro no dice cuándo termina cada efecto, así que se "
                    "cuenta un turno completo desde la última vez que aparece. Entre todos se "
                    "pueden quitar 200 de resistencia como máximo. No incluye lo que aporta subir "
                    "el golpe crítico, el dominio o los PA."
                ),
                "muted",
                wrap=True,
            )
        )


def _safe(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;")
