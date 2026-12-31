"""Small icons for tools, drawn from lines so that they are sharp at every size."""

from functools import cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

from ff4workshop.ui.kit import COLORS

_GRID = 16
_SHARP = 3
"""Pixels of the picture for each step of the grid, for screens with a high resolution."""
_SHAPES: dict[str, tuple] = {
    "pencil": (("closed", 3, 13, 4, 9.5, 10.5, 3, 13, 5.5, 6.5, 12), ("line", 9, 4.5, 11.5, 7)),
    "eraser": (("closed", 2.5, 10, 8.5, 4, 13, 8.5, 8.5, 13, 5.5, 13), ("line", 5.5, 7, 10, 11.5),
               ("line", 8.5, 13, 13.5, 13)),
    "line": (("line", 3, 13, 13, 3),),
    "rectangle": (("closed", 3, 4, 13, 4, 13, 12, 3, 12),),
    "ellipse": (("oval", 2.5, 4, 11, 8),),
    "fill": (("closed", 7.5, 2.5, 12.5, 7.5, 7, 13, 2, 8), ("line", 2.5, 8, 12, 8),
             ("line", 14, 9.5, 14, 13)),
    "replace": (("oval", 2, 2, 5.5, 5.5), ("solid", 8.5, 8.5, 5.5, 5.5),
                ("line", 9.5, 3.5, 12.5, 3.5, 12.5, 6.5), ("line", 6.5, 12.5, 3.5, 12.5, 3.5, 9.5)),
    "pick": (("line", 9, 4, 12, 7), ("line", 10, 6, 12.8, 3.2),
             ("closed", 9, 6, 10, 7, 5, 12, 3, 13, 4, 11)),
    "select": (("dashes", 3, 3, 10, 10),),
    "mirror_x": (("line", 8, 2.5, 8, 13.5), ("closed", 6, 4.5, 6, 11.5, 2, 11.5),
                 ("closed", 10, 4.5, 10, 11.5, 14, 11.5)),
    "mirror_y": (("line", 2.5, 8, 13.5, 8), ("closed", 4.5, 6, 11.5, 6, 11.5, 2),
                 ("closed", 4.5, 10, 11.5, 10, 11.5, 14)),
    "flip_x": (("line", 2.5, 8, 13.5, 8), ("line", 5, 5.5, 2.5, 8, 5, 10.5),
               ("line", 11, 5.5, 13.5, 8, 11, 10.5)),
    "flip_y": (("line", 8, 2.5, 8, 13.5), ("line", 5.5, 5, 8, 2.5, 10.5, 5),
               ("line", 5.5, 11, 8, 13.5, 10.5, 11)),
    "turn": (("arc", 3, 3, 10, 10, 60, 270), ("line", 7, 1.5, 10.5, 3.6, 8, 6.5)),
    "back": (("line", 10, 3, 5, 8, 10, 13),),
    "forward": (("line", 6, 3, 11, 8, 6, 13),),
    "grid": (("closed", 3, 3, 13, 3, 13, 13, 3, 13), ("line", 8, 3, 8, 13), ("line", 3, 8, 13, 8)),
    "one": (("closed", 5.5, 3, 13, 3, 13, 10.5, 5.5, 10.5), ("line", 3, 5.5, 3, 13, 10.5, 13)),
    "new": (("line", 8, 3, 8, 13), ("line", 3, 8, 13, 8)),
    "row": (("solid", 1.8, 6.2, 3.6, 3.6), ("solid", 6.2, 6.2, 3.6, 3.6),
            ("solid", 10.6, 6.2, 3.6, 3.6), ("line", 2, 3, 14, 3), ("line", 2, 13, 14, 13)),
    "eye": (("line", 1.5, 8, 4.5, 5, 8, 4, 11.5, 5, 14.5, 8, 11.5, 11, 8, 12, 4.5, 11, 1.5, 8),
            ("oval", 6, 6, 4, 4)),
}  # fmt: skip


def _points(numbers: tuple[float, ...]) -> QPolygonF:
    pairs = zip(numbers[::2], numbers[1::2], strict=True)
    return QPolygonF([QPointF(x, y) for x, y in pairs])


def _draw(name: str, colour: str) -> QPixmap:
    picture = QPixmap(_GRID * _SHARP, _GRID * _SHARP)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(_SHARP, _SHARP)
    pen = QPen(QColor(colour), 1.3)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    for kind, *numbers in _SHAPES[name]:
        if kind == "line":
            painter.drawPolyline(_points(tuple(numbers)))
        elif kind == "closed":
            painter.drawPolygon(_points(tuple(numbers)))
        elif kind == "arc":
            painter.drawArc(QRectF(*numbers[:4]), numbers[4] * 16, numbers[5] * 16)
        elif kind == "dashes":
            pen.setDashPattern((2.2, 2.2))
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.drawRect(QRectF(*numbers))
        else:
            painter.setBrush(QColor(colour) if kind == "solid" else Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(*numbers))
    painter.end()
    return picture


@cache
def icon(name: str) -> QIcon:
    """Needs a running application."""
    found = QIcon()
    for mode, colour in ((QIcon.Mode.Normal, "text"), (QIcon.Mode.Disabled, "text_off")):
        found.addPixmap(_draw(name, COLORS[colour]), mode)
    return found
