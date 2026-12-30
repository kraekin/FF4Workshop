"""The moving picture of the About window: airships bring the credits, box by box."""

import math
import random

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from ff4workshop.services.credits import PAGES, PLACE, CreditPictures, Drawing, Parade
from ff4workshop.ui.map_picture import colour_table, indexed_image
from ff4workshop.ui.world_picture import WorldPicture

ZOOM = 3
SIZE = QSize(256, 176) * ZOOM
_TICK = 16
_SECOND = 60
"""Everything counts in screen refreshes of the console, 60 each second."""
_SEA_TIME = 8
"""The sea moves this often. More would only cost time."""
_LATE = 6
"""After a pause, do not catch up further than this."""
_SHIP_ZOOM = 6
_DECK = 190
"""How far down the bottom of a ship is."""
_ROPE = 46
_SHADOW = QPoint(40, 70)


class Stage(QWidget):
    """One ship after another comes in with a box, waits, and flies off. A click sends it on."""

    has_shadow = False

    def __init__(self) -> None:
        super().__init__()
        self.parade = Parade()
        self.setFixedSize(SIZE)
        self.setAccessibleName("About FF4Workshop")
        self.setAccessibleDescription(" ".join(row for page in PAGES for row in page if row))
        self.time, self._shown = 0, 0
        self._boxes: dict[int, QImage] = {}
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, timerType=Qt.TimerType.PreciseTimer, interval=_TICK)
        self._timer.timeout.connect(self._tick)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def advance(self, frames: int) -> None:
        self.time += frames
        self.parade.advance(frames)
        self.update()

    def _tick(self) -> None:
        due = self._clock.elapsed() * _SECOND // 1000 - self._shown
        if due > 0:
            self._shown += due
            self.advance(min(due, _LATE))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.parade.hurry()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space:
            self.parade.hurry()
        else:
            super().keyPressEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        self._shown = 0
        self._clock.start()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, _: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        self._paint_back(painter)
        self._paint_ship(painter)
        painter.end()

    def _paint_ship(self, painter: QPainter) -> None:
        page = self.parade.page
        if page not in self._boxes:
            self._boxes[page] = self._box(PAGES[page])
        ship, box = self._ship(), self._boxes[page]
        # Whatever is wider has to be outside at the ends of the way.
        way = (self.width() + max(ship.width(), box.width()) + _SHADOW.x() * 2) // 2
        middle = self.width() // 2 + round(self.parade.place * way)
        bob = round(math.sin(self.time / 24) * ZOOM)
        at = QPoint(middle - ship.width() // 2, _DECK - ship.height() + bob)
        hung = QPoint(middle - box.width() // 2, _DECK + _ROPE + bob)
        if self.has_shadow:
            painter.drawImage(at + _SHADOW, _shadow(ship))
        for side in (-1, 1):
            deck = QPoint(middle + side * ship.width() // 4, _DECK + bob - ship.height() // 4)
            corner = QPoint(middle + side * (box.width() // 2 - 24), hung.y() + ZOOM * 2)
            for colour, width in (("#20160e", ZOOM * 2), ("#d8b878", ZOOM)):
                painter.setPen(QPen(QColor(colour), width))
                painter.drawLine(deck, corner)
        painter.drawImage(hung, box)
        painter.drawImage(at, ship)

    def _paint_back(self, painter: QPainter) -> None:
        raise NotImplementedError

    def _ship(self) -> QImage:
        raise NotImplementedError

    def _box(self, rows: tuple[str, ...]) -> QImage:
        raise NotImplementedError


class DayStage(Stage):
    """The airships of the game over its overworld, drawn from the open ROM."""

    has_shadow = True

    def __init__(self, pictures: CreditPictures) -> None:
        super().__init__()
        self.pictures = pictures
        self._world = WorldPicture(pictures.world)

    def advance(self, frames: int) -> None:
        super().advance(frames)
        if self.pictures.world.advance(self.time // _SEA_TIME * _SEA_TIME):
            self._world.draw()

    def _paint_back(self, painter: QPainter) -> None:
        self._world.render(painter, QPoint(*PLACE) * -ZOOM, ZOOM, self.rect())

    def _ship(self) -> QImage:
        parade = self.parade
        return _image(self.pictures.ship(parade.page, parade.to_right, self.time), _SHIP_ZOOM)

    def _box(self, rows: tuple[str, ...]) -> QImage:
        return _image(self.pictures.box(rows), ZOOM)


class NightStage(Stage):
    """Two moons over a dark land and a ship, painted here, for when no ROM is open."""

    def __init__(self) -> None:
        super().__init__()
        self._back = self._paint_land()
        chance = random.Random(4)
        self._stars = [
            (QPointF(chance.uniform(0, SIZE.width()), chance.uniform(0, 250)),
             chance.choice((1.0, 1.0, 1.5, 2.0)), chance.uniform(0, math.tau))
            for _ in range(110)
        ]  # fmt: skip

    def _paint_back(self, painter: QPainter) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#070a1c"))
        painter.setPen(Qt.PenStyle.NoPen)
        for place, size, phase in self._stars:
            bright = 150 + round(90 * math.sin(self.time / 40 + phase))
            painter.setBrush(QColor(225, 232, 255, bright))
            painter.drawEllipse(place, size, size)
        painter.drawImage(0, 0, self._back)
        painter.restore()

    @staticmethod
    def _paint_land() -> QImage:
        image = _empty(SIZE)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        _paint_moon(painter, QPointF(560, 96), 46, QColor("#f3efd8"), QColor("#8d8a86"))
        _paint_moon(painter, QPointF(664, 150), 24, QColor("#e8705c"), QColor("#7a2430"))
        for base, height, colour in ((262, 46, "#111a3a"), (284, 30, "#0a1026")):
            hills = QPainterPath(QPointF(0, SIZE.height()))
            for x in range(0, SIZE.width() + 8, 8):
                wave = math.sin(x / 71 + height) + math.sin(x / 29 + base) * 0.45
                hills.lineTo(x, base - height * wave / 1.45)
            hills.lineTo(SIZE.width(), SIZE.height())
            painter.fillPath(hills, QColor(colour))
        painter.end()
        return image

    def _ship(self) -> QImage:
        """A wooden ship with two propellers above it, seen from the side."""
        image = _empty(QSize(168, 110))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.parade.to_right:
            painter.translate(image.width(), 0)
            painter.scale(-1, 1)
        painter.setPen(QPen(QColor("#5a3b22"), 5))
        for x, top in ((50, 22), (104, 14)):
            painter.drawLine(x, top, x, 66)
        painter.setPen(QPen(QColor("#dfe6f5"), 5, c=Qt.PenCapStyle.RoundCap))
        for x, top in ((50, 22), (104, 14)):
            reach = 8 + 24 * abs(math.cos(self.time / 3 + x))
            painter.drawLine(QPointF(x - reach, top), QPointF(x + reach, top))
        hull = QPainterPath(QPointF(8, 52))
        hull.lineTo(32, 64)
        hull.lineTo(128, 64)
        hull.lineTo(162, 50)
        hull.quadTo(146, 102, 104, 104)
        hull.lineTo(44, 104)
        hull.quadTo(14, 96, 8, 52)
        wood = QLinearGradient(0, 50, 0, 104)
        wood.setColorAt(0, QColor("#c98b4e"))
        wood.setColorAt(1, QColor("#5e3519"))
        painter.setPen(QPen(QColor("#2c190c"), 3))
        painter.setBrush(wood)
        painter.drawPath(hull)
        painter.drawLine(20, 78, 146, 78)
        painter.setBrush(QColor("#ffe08a"))
        for x in (56, 80, 104):
            painter.drawEllipse(QPointF(x, 90), 5, 5)
        painter.end()
        return image

    def _box(self, rows: tuple[str, ...]) -> QImage:
        font = QFont(self.font())
        font.setPixelSize(27)
        font.setBold(True)
        metrics = QFontMetrics(font)
        wide = max(metrics.horizontalAdvance(row) for row in rows)
        image = _empty(QSize(wide + 76, len(rows) * 44 + 44))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(image.rect()).adjusted(4, 4, -4, -4)
        blue = QLinearGradient(area.topLeft(), area.bottomLeft())
        blue.setColorAt(0, QColor("#2a3f9e"))
        blue.setColorAt(1, QColor("#0c1550"))
        painter.setPen(QPen(QColor("#f4f6ff"), 5))
        painter.setBrush(blue)
        painter.drawRoundedRect(area, 9, 9)
        painter.setFont(font)
        for number, row in enumerate(rows):
            line = QRect(0, 22 + number * 44, image.width(), 44)
            for move, colour in ((2, "#050818"), (0, "#ffffff")):
                painter.setPen(QColor(colour))
                painter.drawText(line.translated(move, move), Qt.AlignmentFlag.AlignCenter, row)
        painter.end()
        return image


def _empty(size: QSize) -> QImage:
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    return image


def _image(drawing: Drawing, zoom: int) -> QImage:
    table = colour_table(drawing.colours)
    image = indexed_image(drawing.pixels, drawing.width, drawing.height, table)
    return image.scaled(image.size() * zoom)


def _shadow(ship: QImage) -> QImage:
    shadow = ship.copy()
    painter = QPainter(shadow)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(shadow.rect(), QColor(0, 0, 0, 90))
    painter.end()
    return shadow


def _paint_moon(painter: QPainter, at: QPointF, size: float, light: QColor, dark: QColor) -> None:
    glow = QRadialGradient(at, size * 2)
    glow.setColorAt(0.45, QColor(light.red(), light.green(), light.blue(), 70))
    glow.setColorAt(1, QColor(light.red(), light.green(), light.blue(), 0))
    painter.setBrush(glow)
    painter.drawEllipse(at, size * 2, size * 2)
    ball = QRadialGradient(at, size * 1.7, at - QPointF(size, size) * 0.45)
    ball.setColorAt(0, light)
    ball.setColorAt(1, dark)
    painter.setBrush(ball)
    painter.drawEllipse(at, size, size)
