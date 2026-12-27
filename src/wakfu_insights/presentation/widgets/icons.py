"""Small original line icons, drawn here so that no third-party artwork is bundled."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_PATHS = {
    "chart": "M4 20V4M4 20H20M9 16V11M13 16V7M17 16V13",
    "settings": "M4 7H13M17 7H20M4 17H7M11 17H20M15 5V9M9 15V19",
    "minimize": "M5 12H19",
    "lock": "M6 11H18V20H6ZM9 11V8A3 3 0 0 1 15 8V11",
    "unlock": "M6 11H18V20H6ZM9 11V8A3 3 0 0 1 14.6 6.4",
    "plus": "M12 5V19M5 12H19",
    "close": "M6 6L18 18M18 6L6 18",
    "app": "M5 19L10 12L14 15L20 5M20 5H15M20 5V10",
    "history": "M12 7V12L15 14M4 12A8 8 0 1 0 7 5.8M7 3V6.5H10.5",
}


def pixmap(name: str, color: str, size: int = 16) -> QPixmap:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        f'<path d="{_PATHS[name]}"/></svg>'
    )
    image = QPixmap(size * 2, size * 2)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    image.setDevicePixelRatio(2)
    return image


def icon(name: str, color: str, size: int = 16) -> QIcon:
    return QIcon(pixmap(name, color, size))
