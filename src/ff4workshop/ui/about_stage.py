"""The moving picture of the About window: a flight over the world, or the night sky."""

import math
import random

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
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

from ff4workshop.model.maps import Facing
from ff4workshop.services.flight import (
    PAGES,
    SHIP_SIZE,
    STEERING,
    WORLD_SIZE,
    Flight,
    letter_count,
)
from ff4workshop.ui.map_picture import colour_table, indexed_image
from ff4workshop.ui.world_picture import WorldPicture

ZOOM = 3
SIZE = QSize(256, 176) * ZOOM
_TICK = 16
_SECOND = 60
"""Everything counts in screen refreshes of the console, 60 each second."""
_LETTER_TIME = 2
_READING_TIME = 5 * _SECOND
_SEA_TIME = 8
"""The sea moves this often. More would only cost time."""
_LATE = 6
"""After a pause, do not catch up further than this."""
_SHIP_AT = QPoint(120, 40)
_WINDOW_AT = QPoint(8, 88)
_SHADOW = QPoint(5, 20)
_KEYS = {
    Qt.Key.Key_Up: Facing.UP, Qt.Key.Key_Right: Facing.RIGHT,
    Qt.Key.Key_Down: Facing.DOWN, Qt.Key.Key_Left: Facing.LEFT,
}  # fmt: skip


class Stage(QWidget):
    """Shows the pages of text one after another, letter by letter. A click goes on."""

    def __init__(self, pages: tuple[tuple[str, ...], ...] = PAGES) -> None:
        super().__init__()
        self.pages = pages
        self.setFixedSize(SIZE)
        self.setAccessibleName("About FF4Workshop")
        self.setAccessibleDescription(" ".join(row for page in pages for row in page if row))
        self.page, self.time, self._since, self._shown = 0, 0, 0, 0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, timerType=Qt.TimerType.PreciseTimer, interval=_TICK)
        self._timer.timeout.connect(self._tick)

    @property
    def rows(self) -> tuple[str, ...]:
        return self.pages[self.page]

    @property
    def letters(self) -> int:
        return self._since // _LETTER_TIME

    def advance(self, frames: int) -> None:
        self.time += frames
        self._since += frames
        if self._since >= letter_count(self.rows) * _LETTER_TIME + _READING_TIME:
            self.show_page(self.page + 1)
        self.update()

    def show_page(self, page: int) -> None:
        self.page, self._since = page % len(self.pages), 0

    def go_on(self) -> None:
        """Show the rest of the page at once, or the next one if all of it is there."""
        full = letter_count(self.rows) * _LETTER_TIME
        if self._since < full:
            self._since = full
        else:
            self.show_page(self.page + 1)
        self.update()

    def _tick(self) -> None:
        due = self._clock.elapsed() * _SECOND // 1000 - self._shown
        if due > 0:
            self._shown += due
            self.advance(min(due, _LATE))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.go_on()

    def showEvent(self, event) -> None:  # noqa: N802
        self._shown = 0
        self._clock.start()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)


class FlightStage(Stage):
    """The Enterprise over the overworld, drawn from the open ROM. Arrow keys steer it."""

    def __init__(self, flight: Flight) -> None:
        super().__init__((PAGES[0], STEERING, *PAGES[1:]))
        self.flight = flight
        self._world = WorldPicture(flight.world)
        self._ship_table = colour_table(flight.ship_colours)
        self._text_table = colour_table(flight.text_colours)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def advance(self, frames: int) -> None:
        self.flight.course.advance(frames)
        super().advance(frames)
        if self.flight.world.advance(self.time // _SEA_TIME * _SEA_TIME):
            self._world.draw()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if facing := _KEYS.get(event.key()):
            self.flight.course.steer(facing)
        elif event.key() == Qt.Key.Key_Space:
            self.go_on()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        self._paint_world(painter)
        ship = indexed_image(self.flight.ship(self.time), SHIP_SIZE, SHIP_SIZE, self._ship_table)
        shadow = ship.copy()
        dark = QPainter(shadow)
        dark.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        dark.fillRect(shadow.rect(), QColor(0, 0, 0, 90))
        dark.end()
        size = shadow.size() * ZOOM
        bob = round(math.sin(self.time / 24) * ZOOM)
        painter.drawImage(QRect((_SHIP_AT + _SHADOW) * ZOOM, size), shadow)
        painter.drawImage(QRect(_SHIP_AT * ZOOM + QPoint(0, bob), size), ship)
        pixels, width, height = self.flight.window(self.rows, self.letters)
        window = indexed_image(pixels, width, height, self._text_table)
        painter.drawImage(QRect(_WINDOW_AT * ZOOM, window.size() * ZOOM), window)
        painter.end()

    def _paint_world(self, painter: QPainter) -> None:
        """The world has no edge: what leaves on one side comes back on the other."""
        course = self.flight.course
        corner = QPoint(course.x, course.y) - _SHIP_AT
        first = QPoint(corner.x() % WORLD_SIZE, corner.y() % WORLD_SIZE) * -ZOOM
        whole = WORLD_SIZE * ZOOM
        for right in (0, whole):
            for down in (0, whole):
                origin = first + QPoint(right, down)
                if self.rect().intersects(QRect(origin, QSize(whole, whole))):
                    self._world.render(painter, origin, ZOOM, self.rect())


class NightStage(Stage):
    """Two moons over a dark land, painted here, for when no ROM is open."""

    def __init__(self) -> None:
        super().__init__()
        self._back = self._paint_back()
        chance = random.Random(4)
        self._stars = [
            (QPointF(chance.uniform(0, SIZE.width()), chance.uniform(0, 250)),
             chance.choice((1.0, 1.0, 1.5, 2.0)), chance.uniform(0, math.tau))
            for _ in range(110)
        ]  # fmt: skip

    def paintEvent(self, _: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#070a1c"))
        painter.setPen(Qt.PenStyle.NoPen)
        for place, size, phase in self._stars:
            bright = 150 + round(90 * math.sin(self.time / 40 + phase))
            painter.setBrush(QColor(225, 232, 255, bright))
            painter.drawEllipse(place, size, size)
        painter.drawImage(0, 0, self._back)
        self._paint_window(painter)
        painter.end()

    @staticmethod
    def _paint_back() -> QImage:
        image = QImage(SIZE, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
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

    def _paint_window(self, painter: QPainter) -> None:
        box = QRectF(QRect(_WINDOW_AT * ZOOM, QSize(240, 80) * ZOOM)).adjusted(4, 4, -4, -4)
        blue = QLinearGradient(box.topLeft(), box.bottomLeft())
        blue.setColorAt(0, QColor("#2a3f9e"))
        blue.setColorAt(1, QColor("#0c1550"))
        painter.setPen(QPen(QColor("#f4f6ff"), 5))
        painter.setBrush(blue)
        painter.drawRoundedRect(box, 9, 9)
        font = painter.font()
        font.setPixelSize(27)
        font.setBold(True)
        painter.setFont(font)
        left = self.letters
        for number, row in enumerate(self.rows):
            shown = ""
            for letter in row:
                left -= letter != " "
                if left < 0:
                    break
                shown += letter
            at = QPointF(box.left() + 34, box.top() + 58 + number * 46)
            for move, colour in ((2, "#050818"), (0, "#ffffff")):
                painter.setPen(QColor(colour))
                painter.drawText(at + QPointF(move, move), shown)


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
