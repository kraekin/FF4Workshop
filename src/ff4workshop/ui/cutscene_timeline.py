"""Everything that happens in a cutscene, from left to right, with a row for each thing."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import QAbstractScrollArea, QApplication

from ff4workshop.model.cutscene import SCREENS, Cutscene
from ff4workshop.services.cutscenes import editing
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, SCENE, Choice
from ff4workshop.services.cutscenes.tracks import Bar, Row, rows
from ff4workshop.services.labels import Labels
from ff4workshop.ui.kit import ACCENT, COLORS, M, S

_NAMES, _RULER, _ROW = 150, 24, 24
_END = 40
"""Room after the end of the cutscene."""
_KEY, _NEAR, _EDGE = 5, 6, 5
_MOST_SCALE = 12.0
"""Pixels for each screen of the game, at most."""
_MARKS = (6, 15, 30, 60, 120, 300, 600, 1800, 3600)
"""How many screens there can be between two marks of the ruler."""


@dataclass
class _Drag:
    start: QPoint
    scene: Cutscene
    """As it was before."""
    move: Callable[[int], tuple[Cutscene, str]]
    """Gives another version for a number of screens that the mouse has moved."""
    snaps: tuple[int, ...] = ()
    """Times that should stick to where the picture is."""
    key: tuple[Choice, int] | None = None
    """The point that is pulled. The picture shows its moment."""
    moves: bool = False


class Timeline(QAbstractScrollArea):
    changed = Signal(object, str)
    released = Signal()
    chosen = Signal(object)
    time_wanted = Signal(int)
    menu_wanted = Signal(object, QPoint)

    def __init__(self, labels: Labels) -> None:
        super().__init__()
        self._labels = labels
        self.scene: Cutscene | None = None
        self.rows: list[Row] = []
        self.choice, self.time = Choice(), 0
        self.scale: float | None = None
        """None fits the whole cutscene into the width."""
        self._drag: _Drag | None = None
        self._rules = False
        """Whether the mouse holds the ruler."""
        self._plays = False
        self.viewport().setMouseTracking(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setAccessibleName("Timeline")
        self.setMinimumHeight(_RULER + 5 * _ROW)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(700, _RULER + 9 * _ROW)

    def show_moment(
        self, scene: Cutscene | None, time: int, choice: Choice, playing: bool = False
    ) -> None:
        """While it plays, the view goes along unless the user has scrolled away from the moment.

        It goes along again once the moment is in view.
        """
        follow = playing and (not self._plays or self._in_view(self.time))
        self._plays = playing
        if scene is not self.scene:
            self.scene = scene
            self.rows = rows(scene, self._labels) if scene else []
            self._measure()
        if choice != self.choice:
            self.choice = choice
            self._show_row()
        self.time = time
        bar = self.horizontalScrollBar()
        if follow and not bar.isSliderDown() and not self._in_view(time):
            bar.setValue(bar.value() + round(self.x_of(time)) - _NAMES - _END)
        self.viewport().update()

    def names_changed(self) -> None:
        """Songs or sounds have other names now."""
        if self.scene:
            self.rows = rows(self.scene, self._labels)
            self.viewport().update()

    def _in_view(self, time: int) -> bool:
        return _NAMES <= self.x_of(time) <= self.viewport().width() - _END

    # Sizes

    @property
    def _pixels(self) -> float:
        """Pixels for each screen."""
        return self.scale or self._fitting

    @property
    def _fitting(self) -> float:
        length = self.scene.length if self.scene else 1
        return max(self.viewport().width() - _NAMES - _END, 50) / length

    def x_of(self, time: float) -> float:
        return _NAMES + time * self._pixels - self.horizontalScrollBar().value()

    def time_at(self, x: float) -> int:
        time = (x - _NAMES + self.horizontalScrollBar().value()) / self._pixels
        return max(0, min(round(time), self.scene.length - 1))

    def _measure(self) -> None:
        width, height = self.viewport().width(), self.viewport().height()
        length = self.scene.length if self.scene else 0
        full = round(length * self._pixels) + _NAMES + _END if self.scale else width
        self.horizontalScrollBar().setRange(0, max(0, full - width))
        self.horizontalScrollBar().setPageStep(width)
        rest = _RULER + len(self.rows) * _ROW + S - height
        self.verticalScrollBar().setRange(0, max(0, rest))
        self.verticalScrollBar().setPageStep(height)
        self.verticalScrollBar().setSingleStep(_ROW)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._measure()

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802
        self.viewport().update()

    def zoom_by(self, factor: float, x: float | None = None) -> None:
        """Show it longer or shorter. The moment at a place stays there."""
        if self.scene is None:
            return
        x = self.x_of(self.time) if x is None else max(x, _NAMES)
        time = (x - _NAMES + self.horizontalScrollBar().value()) / self._pixels
        scale = min(self._pixels * factor, _MOST_SCALE)
        self.scale = scale if scale > self._fitting else None
        self._measure()
        self.horizontalScrollBar().setValue(round(time * self._pixels - (x - _NAMES)))
        self.viewport().update()

    def _row_top(self, row: int) -> int:
        return _RULER + row * _ROW - self.verticalScrollBar().value()

    def _row_at(self, y: float) -> int | None:
        row = int(y - _RULER + self.verticalScrollBar().value()) // _ROW
        return row if y >= _RULER and 0 <= row < len(self.rows) else None

    def _show_row(self) -> None:
        """Scroll to the row of what is chosen."""
        for number, row in enumerate(self.rows):
            if any(bar.choice == self.choice for bar in row.bars):
                top, bar = self._row_top(number), self.verticalScrollBar()
                if top < _RULER:
                    bar.setValue(bar.value() + top - _RULER)
                elif top + _ROW > self.viewport().height():
                    bar.setValue(bar.value() + top + _ROW - self.viewport().height())

    # Drawing

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), QColor(COLORS["field"]))
        if self.scene is None:
            painter.end()
            return
        width, height = self.viewport().width(), self.viewport().height()
        end = self.x_of(self.scene.length)
        painter.fillRect(QRectF(end, 0, width, height), QColor(COLORS["window"]))
        step = self._mark_step()
        painter.setPen(QColor(COLORS["border"]))
        for time in range(0, self.scene.length + 1, step):
            x = round(self.x_of(time))
            painter.drawLine(x, _RULER, x, height)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for number, row in enumerate(self.rows):
            top = self._row_top(number)
            if top + _ROW > _RULER and top < height:
                self._draw_row(painter, row, top)
        self._draw_ruler(painter, step)
        x = self.x_of(self.time)
        if x >= _NAMES:
            painter.setPen(QPen(QColor("white"), 1.5))
            painter.drawLine(QPointF(x, _RULER - 8), QPointF(x, height))
            painter.setBrush(QColor("white"))
            painter.drawPolygon(QPolygonF([
                QPointF(x - 5, _RULER - 13), QPointF(x + 5, _RULER - 13), QPointF(x, _RULER - 6)
            ]))  # fmt: skip
        painter.end()

    def _mark_step(self) -> int:
        return next((s for s in _MARKS if s * self._pixels >= 48), _MARKS[-1])

    def _draw_ruler(self, painter: QPainter, step: int) -> None:
        painter.fillRect(0, 0, self.viewport().width(), _RULER, QColor(COLORS["panel"]))
        painter.setPen(QColor(COLORS["text_dim"]))
        for time in range(0, self.scene.length + 1, step):
            x = self.x_of(time)
            if x >= _NAMES - 1:
                text = f"{time / SCREENS:g}" if step >= SCREENS else f"{time / SCREENS:.2f}"
                area = QRectF(x + 4, 0, 60, _RULER - 4)
                painter.drawText(area, Qt.AlignmentFlag.AlignVCenter, text)
                painter.drawLine(QPointF(x, _RULER - 7), QPointF(x, _RULER))
        painter.fillRect(0, 0, _NAMES, _RULER, QColor(COLORS["panel"]))
        painter.drawText(
            QRect(M, 0, _NAMES - M, _RULER - 4), Qt.AlignmentFlag.AlignVCenter, "Seconds"
        )
        painter.setPen(QColor(COLORS["border"]))
        painter.drawLine(0, _RULER, self.viewport().width(), _RULER)

    def _draw_row(self, painter: QPainter, row: Row, top: int) -> None:
        chosen = any(bar.choice == self.choice for bar in row.bars)
        edge = 0.0
        for i, bar in enumerate(row.bars):
            after = self.x_of(row.bars[i + 1].start) if i + 1 < len(row.bars) else self.width()
            self._draw_bar(painter, bar, top, (edge, after))
            edge = self._box(bar, top).right()
        width = self.viewport().width()
        panel = QColor(COLORS["hover" if chosen else "panel"])
        painter.fillRect(0, top, _NAMES, _ROW, panel)
        painter.setPen(QColor(COLORS["border"]))
        painter.drawLine(0, top + _ROW, width, top + _ROW)
        painter.drawLine(_NAMES, top, _NAMES, top + _ROW)
        painter.setPen(QColor(COLORS["text" if row.bars else "text_off"]))
        name = self.fontMetrics().elidedText(row.name, Qt.TextElideMode.ElideRight,
                                             _NAMES - 2 * M)  # fmt: skip
        painter.drawText(QRect(M, top, _NAMES - M, _ROW), Qt.AlignmentFlag.AlignVCenter, name)

    def _box(self, bar: Bar, top: int) -> QRectF:
        start, end = self.x_of(bar.start), self.x_of(bar.end)
        if bar.is_moment:
            end = start + self.fontMetrics().horizontalAdvance(bar.text) + 2 * M
        return QRectF(start, top + 4, max(end - start, 6), _ROW - 7)

    def _draw_bar(self, painter: QPainter, bar: Bar, top: int, free: tuple[float, float]) -> None:
        box, chosen = self._box(bar, top), bar.choice == self.choice
        colour = QColor(ACCENT)
        colour.setAlpha(170 if chosen else 80)
        if bar.choice.what == CAMERA:
            colour.setAlpha(90 if chosen else 40)
        painter.setPen(QPen(QColor(ACCENT) if chosen else QColor(COLORS["border_hi"]), 1))
        painter.setBrush(colour)
        painter.drawRoundedRect(box, 3, 3)
        if bar.text:
            painter.setPen(QColor(COLORS["text"]))
            area, text = box.adjusted(M, 0, -2, 0), bar.text
            needed = self.fontMetrics().horizontalAdvance(text) + 2
            # A short bar has its name next to it.
            if not bar.is_moment and needed > area.width():
                if needed + M <= free[1] - box.right():
                    area = QRectF(box.right() + S, box.top(), needed, box.height())
                elif needed + M <= box.left() - free[0]:
                    area = QRectF(box.left() - S - needed, box.top(), needed, box.height())
                text = self.fontMetrics().elidedText(
                    text, Qt.TextElideMode.ElideRight, round(area.width())
                )
            painter.drawText(area, Qt.AlignmentFlag.AlignVCenter, text)
        for time in bar.keys:
            x, y = self.x_of(time), top + _ROW / 2
            here = chosen and time == self.time
            painter.setPen(QPen(QColor("black"), 1))
            painter.setBrush(QColor("white" if here else ACCENT if chosen else "#aeb4bc"))
            painter.drawPolygon(QPolygonF([
                QPointF(x - _KEY, y), QPointF(x, y - _KEY), QPointF(x + _KEY, y),
                QPointF(x, y + _KEY),
            ]))  # fmt: skip

    # The mouse

    def _bar_at(self, x: float, y: float) -> tuple[Bar, int | None, bool] | None:
        """The bar below the mouse, the point of it, and if it is the end of the bar."""
        number = self._row_at(y)
        if number is None or x < _NAMES - _KEY:
            return None
        top, found = self._row_top(number), None
        for bar in self.rows[number].bars:
            box = self._box(bar, top)
            near = [(abs(self.x_of(time) - x), i) for i, time in enumerate(bar.keys)]
            distance, key = min(near, default=(99, None))
            key = key if distance <= _NEAR else None
            edge = not bar.is_moment and bar.may_shift and abs(box.right() - x) <= _EDGE
            if key is not None or edge or box.contains(x, box.center().y()):
                found = bar, key, edge and key is None
                if bar.choice == self.choice:
                    break
        return found

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.scene is None or event.button() != Qt.MouseButton.LeftButton:
            return
        x, y = event.position().x(), event.position().y()
        if y < _RULER:
            self._rules = True
            self.time_wanted.emit(self.time_at(x))
            return
        if x < _NAMES - _KEY:
            number = self._row_at(y)
            row = self.rows[number] if number is not None else None
            self.chosen.emit(row.choice if row and row.choice else Choice(SCENE))
            return
        found = self._bar_at(x, y)
        if found is None:
            self.chosen.emit(Choice(SCENE))
            self.time_wanted.emit(self.time_at(x))
            return
        bar, key, edge = found
        self.chosen.emit(bar.choice)
        if key is not None:
            self.time_wanted.emit(bar.keys[key])
        self._drag = self._drag_of(event.position().toPoint(), bar, key, edge)

    def _drag_of(self, start: QPoint, bar: Bar, key: int | None, edge: bool) -> _Drag:
        scene, choice = self.scene, bar.choice

        def move(by: int) -> tuple[Cutscene, str]:
            if key is not None:
                return editing.move_key(scene, choice, key, bar.keys[key] + by), "Move a point"
            if choice.what == ACTOR:
                if edge:
                    return editing.set_until(scene, choice.index, bar.end + by), "Move the end"
                return editing.shift_actor(scene, choice.index, bar.start + by), "Move an object"
            if choice.what == CAMERA:
                return scene, ""
            if edge:
                return editing.resize_effect(scene, choice.index, bar.end + by), "Move the end"
            return editing.move_effect(scene, choice.index, bar.start + by), "Move an effect"

        if key is not None:
            snaps = ()
        else:
            snaps = (bar.end,) if edge else (bar.start, bar.end)
        return _Drag(start, scene, move, snaps, None if key is None else (choice, key))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.scene is None:
            return
        point = event.position()
        if self._rules:
            self.time_wanted.emit(self.time_at(point.x()))
            return
        drag = self._drag
        if drag is None:
            self._show_cursor(point.x(), point.y())
            return
        moved = point.x() - drag.start.x()
        if not drag.moves and abs(moved) < QApplication.startDragDistance() / 2:
            return
        drag.moves = True
        by = round(moved / self._pixels)
        for time in drag.snaps:
            if abs(time + by - self.time) * self._pixels <= _NEAR:
                by = self.time - time
                break
        scene, name = drag.move(by)
        if not name:
            return
        self.changed.emit(scene, name)
        if drag.key:
            choice, key = drag.key
            self.time_wanted.emit(editing.keys_of(scene, choice)[key].time)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._rules = False
        if self._drag is not None:
            self._drag = None
            self.released.emit()

    @property
    def is_dragging(self) -> bool:
        return self._drag is not None

    def _show_cursor(self, x: float, y: float) -> None:
        shapes, found = Qt.CursorShape, self._bar_at(x, y)
        shape, tip = shapes.ArrowCursor, ""
        if y < _RULER:
            tip = "Click or pull to see another moment"
        elif found and found[1] is not None:
            shape, tip = shapes.PointingHandCursor, "Pull the point to another time"
        elif found and found[2]:
            shape, tip = shapes.SizeHorCursor, "Pull the end to another time"
        elif found and found[0].text:
            tip = found[0].text
        self.viewport().setCursor(shape)
        self.viewport().setToolTip(tip)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        if self.scene is None:
            return
        x, y = event.pos().x(), event.pos().y()
        number, found = self._row_at(y), self._bar_at(x, y)
        choice = found[0].choice if found else self.rows[number].choice if number else None
        if choice is not None:
            self.chosen.emit(choice)
            self.menu_wanted.emit(choice, event.globalPos())

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(1.25 ** (event.angleDelta().y() / 120), event.position().x())
            event.accept()
            return
        super().wheelEvent(event)
