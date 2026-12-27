"""Dialog to tell which wiki monster an enemy of the log is."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from wakfu_insights.analytics.monsters import ELEMENTS, Monster, monsters
from wakfu_insights.i18n import tr
from wakfu_insights.presentation import labels

from .common import label


def resistance_text(monster: Monster) -> str:
    values = " · ".join(
        f"{labels.element_name(e)} {labels.number(monster.resistance[e])}" for e in ELEMENTS
    )
    return f"{monster.name}: {values}"


class MonsterPicker(QDialog):
    def __init__(self, enemy: str, current: Monster | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Elegir monstruo…"))
        self.resize(680, 520)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Buscar por nombre en inglés, familia o nivel"))
        self.search.textChanged.connect(self._filter)
        self.list = QListWidget()
        self._add(tr("Ninguno de la lista"), "", "")
        for monster in sorted(monsters().values(), key=lambda m: m.name.casefold()):
            about = [monster.name, monster.spanish, monster.family]
            level = [] if monster.level is None else [tr("nivel {level}", level=monster.level)]
            extra = ", ".join([t for t in about[1:] if t] + level)
            text = resistance_text(monster) + (f"  ({extra})" if extra else "")
            words = " ".join([t for t in about if t] + [str(monster.level or "")])
            self._add(text, monster.name, words.casefold())
            if monster is current:
                self.list.setCurrentRow(self.list.count() - 1)
        self.list.itemDoubleClicked.connect(self.accept)
        self.buttons = QDialogButtonBox()
        choose = self.buttons.addButton(tr("Elegir"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton(tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        choose.setEnabled(self.list.currentItem() is not None)
        self.list.currentItemChanged.connect(lambda now, _: choose.setEnabled(now is not None))
        layout = QVBoxLayout(self)
        layout.addWidget(label(tr("¿Qué monstruo es {name}?", name=enemy), "section"))
        layout.addWidget(self.search)
        layout.addWidget(self.list)
        layout.addWidget(self.buttons)
        if current:
            self.list.scrollToItem(self.list.currentItem())

    def _add(self, text: str, name: str, words: str) -> None:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, (name, words))
        self.list.addItem(item)

    def _filter(self, text: str) -> None:
        wanted = text.casefold().split()
        for row in range(self.list.count()):
            item = self.list.item(row)
            words = item.data(Qt.ItemDataRole.UserRole)[1]
            hidden = not all(w in words for w in wanted)
            item.setHidden(hidden)
            if hidden and item is self.list.currentItem():
                self.list.setCurrentRow(-1)  # never accept a choice that cannot be seen

    def chosen(self) -> str:
        item = self.list.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)[0]) if item else ""
