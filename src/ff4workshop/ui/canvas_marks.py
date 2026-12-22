"""What the map view draws over the tiles: grid, markers, outlines and names."""

from collections.abc import Iterable

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from ff4workshop.model.maps import Chest, Door, EventTrigger, MapObject, Npc
from ff4workshop.ui.kit import ACCENT, COLORS

MARKER_COLOURS = {Chest: "#e3b341", Door: "#58a6ff", EventTrigger: "#d773e0", Npc: "#56d364"}
PATH_COLOUR = "#ffd166"
_SMALLEST = 9.0
"""Marks stay at least this big when the map is zoomed out."""


def at_least(rect: QRectF, size: float = _SMALLEST) -> QRectF:
    """The same place, but big enough to see."""
    if rect.width() >= size:
        return rect
    big = QRectF(0, 0, size, size)
    big.moveCenter(rect.center())
    return big


def outline(painter: QPainter, rect: QRectF) -> None:
    """Dark and light lines together show up on any background."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for colour, width in ((QColor(0, 0, 0, 200), 4), (QColor("#ffffff"), 2)):
        pen = QPen(colour, width)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        painter.drawRect(at_least(rect))


def paint_label(painter: QPainter, rect: QRectF, name: str, above: bool) -> None:
    """A named place, with its name above or below it."""
    outline(painter, rect)
    size = painter.fontMetrics().size(0, name)
    box = QRectF(0, 0, size.width() + 8, size.height() + 2)
    box.moveCenter(rect.center())
    if above:
        box.moveBottom(rect.top() - 3)
    else:
        box.moveTop(rect.bottom() + 3)
    painter.fillRect(box, QColor(0, 0, 0, 200))
    painter.setPen(QColor("#ffffff"))
    painter.drawText(box, Qt.AlignmentFlag.AlignCenter, name)


def paint_grid(painter: QPainter, target: QRect, size: int, clip: QRect) -> None:
    """Lines between the tiles, only where they can be seen."""
    painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
    shown = target.intersected(clip)
    if shown.isEmpty():
        return
    right, bottom = target.left() + target.width(), target.top() + target.height()
    first = target.left() + (shown.left() - target.left()) // size * size
    for x in range(first, shown.right() + size + 1, size):
        if x <= right:
            painter.drawLine(x, shown.top(), x, shown.bottom())
    first = target.top() + (shown.top() - target.top()) // size * size
    for y in range(first, shown.bottom() + size + 1, size):
        if y <= bottom:
            painter.drawLine(shown.left(), y, shown.right(), y)


def paint_path(painter: QPainter, points: list[QPointF], strong: bool) -> None:
    """The way someone walks, with an arrow at the end if it is the chosen step."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    colour = QColor(PATH_COLOUR)
    widths = (6, 3) if strong else (4, 1.5)
    for line, width in zip((QColor(0, 0, 0, 200), colour), widths, strict=True):
        pen = QPen(line, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if not strong and line is colour:
            pen.setStyle(Qt.PenStyle.DotLine)
        painter.setPen(pen)
        painter.drawPolyline(points)
        if strong and len(points) > 1:
            painter.drawPolyline(_arrow(points[-2], points[-1]))


def paint_stop(painter: QPainter, rect: QRectF) -> None:
    """Where someone in the chosen step stands."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    circle = at_least(rect.adjusted(2, 2, -2, -2))
    for colour, width in ((QColor(0, 0, 0, 200), 5), (QColor(PATH_COLOUR), 2)):
        painter.setPen(QPen(colour, width))
        painter.drawEllipse(circle)


def _arrow(start: QPointF, end: QPointF) -> list[QPointF]:
    dx, dy = end.x() - start.x(), end.y() - start.y()
    length = max((dx * dx + dy * dy) ** 0.5, 1)
    size = max(min(length * 0.35, 14), 5)
    dx, dy = dx / length * size, dy / length * size
    back = QPointF(end.x() - dx, end.y() - dy)
    side = QPointF(-dy * 0.8, dx * 0.8)
    return [back + side, end, back - side]


def paint_marker(painter: QPainter, item: MapObject, rect: QRectF, zoom: float) -> None:
    colour = QColor(MARKER_COLOURS[type(item)])
    pen = QPen(colour, 1.5 if zoom < 3 else 2)
    if isinstance(item, Npc) and not item.visible_at_start:
        pen.setStyle(Qt.PenStyle.DotLine)
    painter.setPen(pen)
    fill = QColor(colour)
    fill.setAlpha(0 if isinstance(item, Npc) else 55)
    painter.setBrush(fill)
    painter.drawRect(at_least(rect.adjusted(1.5, 1.5, -1.5, -1.5)))


def paint_problem(painter: QPainter, rect: QRectF) -> None:
    painter.setPen(QPen(QColor(COLORS["danger"]), 2))
    painter.setBrush(QColor(229, 83, 75, 90))
    painter.drawRect(at_least(rect.adjusted(1, 1, -1, -1)))


def paint_brush(painter: QPainter, rect: QRectF, image: QImage | None) -> None:
    if image:
        painter.setOpacity(0.8)
        painter.drawImage(rect, image)
        painter.setOpacity(1)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(ACCENT), 2))
    painter.drawRect(rect)


def paint_areas(painter: QPainter, areas: Iterable[QRectF], chosen: QRectF | None) -> None:
    """Areas side by side, such as those for random battles."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    rects = list(areas)
    for colour, width in ((QColor(0, 0, 0, 150), 3), (QColor(255, 255, 255, 200), 1)):
        painter.setPen(QPen(colour, width))
        for rect in rects:
            painter.drawRect(rect)
    if chosen:
        painter.setPen(QPen(QColor(ACCENT), 3))
        painter.drawRect(chosen.adjusted(1, 1, -1, -1))


def paint_places(painter: QPainter, places: Iterable[QRectF]) -> None:
    """Dotted outlines around places that the game treats in a special way."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for colour, style in ((QColor(0, 0, 0, 200), Qt.PenStyle.SolidLine),
                          (QColor("#ffffff"), Qt.PenStyle.DotLine)):  # fmt: skip
        painter.setPen(QPen(colour, 1.5, style))
        for rect in places:
            painter.drawRect(rect)
