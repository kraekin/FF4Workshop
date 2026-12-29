"""The picture of a cutscene at one moment. Objects and the camera can be moved with the mouse.

Around the screen is some room, because most objects come from outside.
"""

from dataclasses import dataclass, replace

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import Actor, Cutscene
from ff4workshop.services.cutscenes import editing, effect_places
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, SCENE, Choice
from ff4workshop.services.cutscenes.effect_places import Spot
from ff4workshop.services.cutscenes.kinds import object_kinds
from ff4workshop.services.cutscenes.motion import (
    camera_at,
    own_place,
    place_at,
    to_screen,
)
from ff4workshop.services.cutscenes.picture import HEIGHT, WIDTH, Frame
from ff4workshop.ui.kit import ACCENT, COLORS
from ff4workshop.ui.map_picture import indexed_image

ROOM = 44
"""Pixels of the game around the screen."""
_DOT, _NEAR = 3.5, 7
_ARROWS = {
    Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}  # fmt: skip
_EVERY = 4
"""Screens between two places of a path that is drawn."""


@dataclass
class _Drag:
    choice: Choice
    scene: Cutscene
    """As it was before."""
    start: tuple[int, int]
    spot: int = 0
    """Which place of an effect it is."""
    moves: bool = False


class CutsceneStage(QWidget):
    changed = Signal(object, str)
    """Another version of the cutscene, and what was done. The mouse is still down."""
    released = Signal()
    chosen = Signal(object)
    time_wanted = Signal(int)

    def __init__(self, book: CutsceneBook) -> None:
        super().__init__()
        self._book = book
        self.scene: Cutscene | None = None
        self.time = 0
        self.choice = Choice()
        self.marks = True
        """Whether to show the paths. They would only disturb while it plays."""
        self._image = QImage()
        self._drag: _Drag | None = None
        self._things: dict[tuple, QImage] = {}
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(WIDTH + 2 * ROOM, HEIGHT + 2 * ROOM)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Picture of the cutscene")

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(2 * (WIDTH + 2 * ROOM), 2 * (HEIGHT + 2 * ROOM))

    def show_moment(self, scene: Cutscene | None, time: int, choice: Choice) -> None:
        if scene is None:
            self.scene, self._image = None, QImage()
            self.update()
            return
        self.scene, self.time, self.choice = scene, time, choice
        try:
            frame = self._book.pictures.draw(scene, time)
        except DataError:  # Too many colours, which the window explains.
            frame = self._book.pictures.draw(replace(scene, actors=()), time)
        self._image = frame_image(frame, WIDTH, HEIGHT)
        self.update()

    # Places

    @property
    def scale(self) -> float:
        scale = min(self.width() / (WIDTH + 2 * ROOM), self.height() / (HEIGHT + 2 * ROOM))
        # Whole numbers keep every pixel the same size.
        return int(scale) if scale >= 2 else max(scale, 1)

    @property
    def screen(self) -> QRect:
        """The screen of the game in the widget."""
        size = QSize(round(WIDTH * self.scale), round(HEIGHT * self.scale))
        return QRect((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                     size.width(), size.height())  # fmt: skip

    def _at(self, point: QPointF) -> tuple[int, int]:
        """The pixel of the game below the mouse."""
        screen = self.screen
        return (
            round((point.x() - screen.x()) // self.scale),
            round((point.y() - screen.y()) // self.scale),
        )

    def point_of(self, x: float, y: float) -> QPointF:
        """Where a pixel of the game is in the widget."""
        screen = self.screen
        return QPointF(screen.x() + x * self.scale, screen.y() + y * self.scale)

    def box_of(self, index: int) -> QRect | None:
        """The box around an object, in pixels of the game."""
        actor = self.scene.actors[index]
        place = place_at(self._book.zoom, self.scene, actor, self.time)
        if place is None:
            return None
        left, top, right, bottom = object_kinds()[actor.kind].picture(place.turn).box
        return QRect(place.x + left, place.y + top, right - left, bottom - top)

    def _object_at(self, x: int, y: int) -> int | None:
        found = []
        for index in range(len(self.scene.actors)):
            box = self.box_of(index)
            if box and box.adjusted(-1, -1, 1, 1).contains(x, y):
                found.append(index)
        if self.choice.what == ACTOR and self.choice.index in found:
            return self.choice.index
        return found[0] if found else None

    def _dots(self) -> list[tuple[int, QPointF]]:
        """The points of the chosen object, with their times."""
        if self.choice.what != ACTOR:
            return []
        actor = self.scene.actors[self.choice.index]
        return [(key.time, self._way_point(actor, key.time)) for key in actor.keys]

    def _way_point(self, actor: Actor, time: int) -> QPointF:
        """The middle of an object at a time, on the picture that is shown now."""
        x, y = own_place(actor, time)
        if actor.on_ground:
            x, y = to_screen(self._book.zoom, self.scene, camera_at(self.scene, self.time), x, y)
        left, top, right, bottom = object_kinds()[actor.kind].pictures[0].box
        return self.point_of(x + (left + right) / 2, y + (top + bottom) / 2)

    # Drawing

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(COLORS["window"]))
        if self.scene is None:
            painter.end()
            return
        screen = self.screen
        room = round(ROOM * self.scale)
        painter.fillRect(screen.adjusted(-room, -room, room, room), QColor(COLORS["field"]))
        painter.save()
        painter.setOpacity(0.4)
        for index in reversed(range(len(self.scene.actors))):
            box = self.box_of(index)
            if box and not QRect(0, 0, WIDTH, HEIGHT).contains(box):
                corner = self.point_of(box.x(), box.y())
                size = QSize(round(box.width() * self.scale), round(box.height() * self.scale))
                painter.drawImage(QRectF(corner, size), self._thing(index))
        painter.restore()
        painter.drawImage(screen, self._image)
        if self.marks:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.choice.what == ACTOR:
                self._draw_way(painter)
            elif self.choice.what == EFFECT:
                self._draw_effect(painter)
        painter.end()

    def _thing(self, index: int) -> QImage:
        """An object by itself, for outside the screen."""
        actor = self.scene.actors[index]
        place = place_at(self._book.zoom, self.scene, actor, self.time)
        key = actor.kind, actor.colours, place.turn, self.scene.room
        if key not in self._things:
            picture = object_kinds()[actor.kind].picture(place.turn)
            left, top, right, bottom = picture.box
            frame = self._book.pictures.object_picture(actor, picture, self.scene)
            self._things[key] = frame_image(frame, right - left, bottom - top, clear=True)
        return self._things[key]

    def forget_pictures(self) -> None:
        self._things.clear()

    def _draw_way(self, painter: QPainter) -> None:
        actor = self.scene.actors[self.choice.index]
        last = min(actor.keys[-1].time, self.scene.length)
        times = sorted({*range(actor.start, last, _EVERY), *(key.time for key in actor.keys)})
        line = QPolygonF([self._way_point(actor, time) for time in times])
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for pen in (QPen(QColor(0, 0, 0, 140), 3.5), QPen(QColor(ACCENT), 1.5)):
            painter.setPen(pen)
            painter.drawPolyline(line)
        for time, point in self._dots():
            painter.setPen(QPen(QColor(0, 0, 0), 1))
            painter.setBrush(QColor("white" if time == self.time else ACCENT))
            painter.drawEllipse(point, _DOT, _DOT)
        if box := self.box_of(self.choice.index):
            self._draw_box(painter, box)

    def _draw_box(self, painter: QPainter, box: QRect) -> None:
        a, b = self.point_of(box.x(), box.y()), self.point_of(box.x() + box.width(),
                                                              box.y() + box.height())  # fmt: skip
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for pen in (QPen(QColor(0, 0, 0, 160), 3), QPen(QColor("white"), 1)):
            painter.setPen(pen)
            painter.drawRect(QRectF(a, b).adjusted(-2, -2, 2, 2))

    def _draw_effect(self, painter: QPainter) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for spot in self._spots():
            x, y, right, below = spot.x, spot.y, spot.right, spot.below
            a, b = self.point_of(x - right, y - below), self.point_of(x + right, y + below)
            middle = self.point_of(x, y)
            for pen in (QPen(QColor(0, 0, 0, 160), 3), QPen(QColor("white"), 1)):
                painter.setPen(pen)
                (painter.drawEllipse if spot.is_round else painter.drawRect)(QRectF(a, b))
                for dx, dy in ((6, 0), (0, 6)):
                    step = QPointF(dx, dy)
                    painter.drawLine(middle - step, middle + step)

    def _spots(self) -> list[Spot]:
        """Where the chosen effect is."""
        if self.choice.what != EFFECT:
            return []
        return effect_places.spots(self._book.zoom, self.scene, self.choice.index, self.time)

    # The mouse

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.scene is None or event.button() != Qt.MouseButton.LeftButton:
            return
        point = event.position()
        x, y = self._at(point)
        found = self._object_at(x, y)
        if spot := self._spot_at(x, y):
            choice = self.choice
        elif found is not None:
            choice = Choice(ACTOR, found)
        elif (time := self._dot_near(point)) is not None:
            self.time_wanted.emit(time)
            return
        elif 0 <= x < WIDTH and 0 <= y < HEIGHT:
            choice = Choice(CAMERA)
        else:
            choice = Choice(SCENE)
        self.chosen.emit(choice)
        self._drag = _Drag(choice, self.scene, (x, y), spot.at if spot else 0)

    def _dot_near(self, point: QPointF) -> int | None:
        near = [
            (distance, time) for time, dot in self._dots()
            if (distance := (dot - point).manhattanLength()) <= _NEAR
        ]  # fmt: skip
        return min(near)[1] if near else None

    def _spot_at(self, x: int, y: int) -> Spot | None:
        """The place of the chosen effect below the mouse. If there are more, the nearest one."""
        found = [
            (max(abs(x - spot.x), abs(y - spot.y)), spot.at, spot) for spot in self._spots()
            if abs(x - spot.x) <= max(spot.right, 8) and abs(y - spot.y) <= max(spot.below, 8)
        ]  # fmt: skip
        return min(found)[2] if found else None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.scene is None:
            return
        x, y = self._at(event.position())
        drag = self._drag
        if drag is None:
            self._show_cursor(x, y, event.position())
            return
        if not drag.moves:
            distance = max(abs(x - drag.start[0]), abs(y - drag.start[1])) * self.scale
            if distance < QApplication.startDragDistance() / 2:
                return
            drag.moves = True
        self._move(drag, x, y)

    def _move(self, drag: _Drag, x: int, y: int) -> None:
        zoom, before, time = self._book.zoom, drag.scene, self.time
        right, down = x - drag.start[0], y - drag.start[1]
        index = drag.choice.index
        if drag.choice.what == ACTOR:
            scene = editing.drag_actor(zoom, before, index, time, right, down)
            self.changed.emit(scene, "Move an object")
        elif drag.choice.what == CAMERA:
            scene = editing.drag_camera(zoom, before, time, drag.start, (x, y))
            self.changed.emit(scene, "Move the camera")
        elif drag.choice.what == EFFECT:
            scene = effect_places.drag(zoom, before, index, drag.spot, time, right, down)
            self.changed.emit(scene, "Move an effect")

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag is not None:
            self._drag = None
            self.released.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """The arrow keys move the chosen object by one pixel, and with Shift by eight."""
        step = _ARROWS.get(Qt.Key(event.key()))
        there = self.scene and self.choice.what == ACTOR and self.box_of(self.choice.index)
        if step is None or not there:
            super().keyPressEvent(event)
            return
        far = 8 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        right, down = (part * far for part in step)
        index, time = self.choice.index, self.time
        scene = editing.drag_actor(self._book.zoom, self.scene, index, time, right, down)
        self.changed.emit(scene, "Move an object")

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if Qt.Key(event.key()) in _ARROWS and not event.isAutoRepeat():
            self.released.emit()
        super().keyReleaseEvent(event)

    def _show_cursor(self, x: int, y: int, point: QPointF) -> None:
        shapes = Qt.CursorShape
        if self._spot_at(x, y) or self._object_at(x, y) is not None:
            shape, tip = shapes.SizeAllCursor, "Pull it to where it is at this moment"
        elif self._dot_near(point) is not None:
            shape, tip = shapes.PointingHandCursor, "Go to this point"
        elif 0 <= x < WIDTH and 0 <= y < HEIGHT:
            shape, tip = shapes.OpenHandCursor, "Pull the map to move the camera"
        else:
            shape, tip = shapes.ArrowCursor, "Outside the screen. Objects can come from here"
        self.setCursor(shape)
        self.setToolTip(tip)

    @property
    def is_dragging(self) -> bool:
        return self._drag is not None


def frame_image(frame: Frame, width: int, height: int, *, clear: bool = False) -> QImage:
    table = [0xFF000000 | r << 16 | g << 8 | b for r, g, b in frame.colours]
    if clear:
        table[0] = 0
    return indexed_image(frame.pixels, width, height, table)
