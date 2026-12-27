"""Design tokens, series colours and the application style sheet."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

from wakfu_insights.domain.models import Combat

DARK = {
    "background": "#10141C", "panel": "#181E29", "raised": "#232B38", "border": "#30394A",
    "text": "#E9EDF5", "muted": "#96A2B5", "accent": "#62D5CA", "damage": "#F07178",
    "healing": "#58CA8B", "armor": "#61A8E8", "resistance": "#BC91F4", "offensive": "#E9BC65",
    "warning": "#F2A65A", "error": "#EF6464",
}  # fmt: skip
LIGHT = {
    "background": "#F3F5F9", "panel": "#FFFFFF", "raised": "#E9EDF4", "border": "#CBD3E0",
    "text": "#1B2230", "muted": "#566275", "accent": "#0B7F76", "damage": "#C23B45",
    "healing": "#1F8A50", "armor": "#1F6FB5", "resistance": "#7A4BC4", "offensive": "#946200",
    "warning": "#A85B0B", "error": "#C62F2F",
}  # fmt: skip

# Checked for adjacent-pair colour-vision separation on the panel surface.
_SERIES_DARK = (
    "#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263",
)  # fmt: skip
_SERIES_LIGHT = (
    "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647",
)  # fmt: skip
# Okabe-Ito, the usual reference for colour-blind readers.
_SERIES_SAFE = ("#56B4E9", "#E69F00", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7")
OTHER = "#7C879A"


class Theme:
    def __init__(self, name: str = "dark", colorblind: bool = False) -> None:
        self.name = name
        self.tokens = LIGHT if name == "light" else DARK
        base = _SERIES_LIGHT if name == "light" else _SERIES_DARK
        self.series = _SERIES_SAFE if colorblind else base

    def __getitem__(self, token: str) -> str:
        return self.tokens[token]

    def slot(self, index: int) -> str:
        return self.series[index] if index < len(self.series) else OTHER

    def player_colors(self, combat: Combat, custom: dict[str, str]) -> dict[str, str]:
        """Colour follows the character, never its rank. Summons share their owner's."""
        players = [e.name for e in combat.entities.values() if e.is_player]
        colors = {name: custom.get(name, self.slot(i)) for i, name in enumerate(players)}
        for entity in combat.entities.values():
            if entity.owner in colors:
                colors[entity.name] = colors[entity.owner]
        return colors


def palette(theme: Theme) -> QPalette:
    """For the parts Fusion draws itself, such as check boxes."""
    roles = QPalette.ColorRole
    result = QPalette(QColor(theme["raised"]), QColor(theme["background"]))
    for role, token in (
        (roles.Base, "raised"), (roles.Text, "text"), (roles.WindowText, "text"),
        (roles.ButtonText, "text"), (roles.PlaceholderText, "muted"),
        (roles.Highlight, "accent"), (roles.Accent, "accent"),
    ):  # fmt: skip
        result.setColor(role, QColor(theme[token]))
    return result


def stylesheet(theme: Theme, font_size: int) -> str:
    t = theme.tokens
    return f"""
* {{ font-family: "Inter", "Segoe UI", sans-serif; font-size: {font_size}px; color: {t["text"]}; }}
QMainWindow, QDialog, #page {{ background: {t["background"]}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel {{ background: transparent; }}
#muted {{ color: {t["muted"]}; }}
#warning {{ color: {t["warning"]}; }}
#title {{ font-size: 22px; font-weight: 600; }}
#section {{ font-size: 16px; font-weight: 600; }}
#kpi {{ font-size: 28px; font-weight: 600; }}
#card {{ background: {t["panel"]}; border: 1px solid {t["border"]}; border-radius: 8px; }}
#sidebar {{ background: {t["panel"]}; border: none; border-right: 1px solid {t["border"]};
    outline: 0; padding: 8px 0; }}
#sidebar::item {{ padding: 10px 16px; border-left: 3px solid transparent; }}
#sidebar::item:hover {{ background: {t["raised"]}; }}
#sidebar::item:selected {{ background: {t["raised"]}; color: {t["text"]};
    border-left: 3px solid {t["accent"]}; }}
QPushButton, QToolButton {{ background: {t["raised"]}; border: 1px solid {t["border"]};
    border-radius: 6px; padding: 6px 12px; }}
QToolButton {{ padding: 4px 8px; }}
QPushButton:hover, QToolButton:hover {{ border-color: {t["accent"]}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {t["accent"]}; }}
QPushButton:disabled {{ color: {t["muted"]}; }}
QPushButton:checked {{ border-color: {t["accent"]}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit {{
    background: {t["raised"]}; border: 1px solid {t["border"]}; border-radius: 6px;
    padding: 5px 8px; selection-background-color: {t["accent"]}; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {t["accent"]}; }}
QComboBox QAbstractItemView, QMenu {{ background: {t["raised"]}; border: 1px solid {t["border"]};
    selection-background-color: {t["border"]}; }}
QMenu::item {{ padding: 6px 20px; }}
QMenu::item:selected {{ background: {t["border"]}; }}
QMenu::item:disabled {{ color: {t["muted"]}; }}
QTableWidget, QTreeWidget, QListWidget {{ background: {t["panel"]}; border: 1px solid {t["border"]};
    border-radius: 6px; gridline-color: {t["border"]}; alternate-background-color: {t["raised"]};
    selection-background-color: {t["border"]}; selection-color: {t["text"]}; }}
QTableWidget::item {{ padding: 0 8px; }}
QHeaderView::section {{ background: {t["raised"]}; color: {t["muted"]}; border: none;
    padding: 6px 8px; }}
QTableCornerButton::section {{ background: {t["raised"]}; border: none; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ padding: 8px 14px; color: {t["muted"]}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {t["text"]}; border-bottom-color: {t["accent"]}; }}
QToolTip {{ background: {t["raised"]}; color: {t["text"]}; border: 1px solid {t["border"]}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle {{ background: {t["border"]}; border-radius: 4px; min-height: 24px;
    min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
#mono {{ font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace; }}
"""
