"""Painting pictures of the game, and the frames around their parts."""

from collections.abc import Mapping, Sequence

from PySide6.QtCore import QLine, QRect, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, qRgb

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.services.pictures.drawing import Drawing, Place
from ff4workshop.ui.kit import ACCENT, COLORS
from ff4workshop.ui.map_picture import indexed_image

_CLEAR = 0
_BACK, _BACK_DOTS = "#2b2d31", "#3a3d42"


def picture_colours(values: Sequence[int]) -> list[int]:
    """For showing a drawing. Its number 0 is always see-through."""
    return [_CLEAR, *(qRgb(*to_rgb(value)) for value in values[1:])]


def drawing_image(drawing: Drawing, table: list[int]) -> QImage:
    picture = drawing.picture
    return indexed_image(bytes(drawing.pixels), picture.width, picture.height, table)


def paint_back(painter: QPainter, area: QRect) -> None:
    """The pattern that stands for see-through."""
    painter.fillRect(area, QColor(_BACK))
    painter.setBrushOrigin(area.topLeft())
    painter.fillRect(area, QBrush(QColor(_BACK_DOTS), Qt.BrushStyle.Dense4Pattern))


def dimmed(colour: int) -> int:
    """A quarter of a colour, to make others stand out."""
    if not colour:
        return colour
    parts = QColor(colour), QColor(COLORS["window"])
    mixed = ((a + 5 * b) // 6 for a, b in zip(*(c.getRgb()[:3] for c in parts), strict=True))
    return qRgb(*mixed)


def paint_frame(painter: QPainter, area: QRect, colour: str = "#ffffff", width: int = 1) -> None:
    """A frame that can be seen on bright and dark pictures."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(0, 0, 0, 200), width + 2))
    painter.drawRect(area)
    painter.setPen(QPen(QColor(colour), width))
    painter.drawRect(area)


def paint_tiles(painter: QPainter, areas: Mapping[Place, QRect], side: int) -> None:
    """A frame around tiles that need not be next to each other."""
    lines = []
    for (x, y), area in areas.items():
        left, top, right, bottom = area.x(), area.y(), area.right() + 1, area.bottom() + 1
        for near, line in (
            ((x, y - side), QLine(left, top, right, top)),
            ((x, y + side), QLine(left, bottom, right, bottom)),
            ((x - side, y), QLine(left, top, left, bottom)),
            ((x + side, y), QLine(right, top, right, bottom)),
        ):
            if near not in areas:
                lines.append(line)
    for colour, width in ((QColor(0, 0, 0, 200), 4), (QColor(ACCENT), 2)):
        painter.setPen(QPen(colour, width))
        painter.drawLines(lines)
