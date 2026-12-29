"""Pictures of monsters: one alone, and those of a battle at their places."""

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ff4workshop.services.data.battles import Formation
from ff4workshop.services.data.formation import FIRST_COLUMN, LAST_COLUMN, LAST_ROW, Placed
from ff4workshop.services.monster_pictures import TILE, Picture
from ff4workshop.ui.kit import ACCENT, COLORS, S, mark, set_margins
from ff4workshop.ui.map_picture import colour_table, indexed_image

_ZOOM = 2
_WIDTH = 256
_LATER = 0.45
_GROUND = "#3a4048"
_HINT = "Drag a monster, or choose one and use the arrow keys."
_KEYS = {
    Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}  # fmt: skip


def _image(picture: Picture) -> QImage:
    table = colour_table(list(picture.colours))
    return indexed_image(picture.pixels, picture.width, picture.height, table)


class MonsterView(QLabel):
    """One monster, as large as in a battle on a big screen."""

    wanted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._picture: Picture | None = None

    def load(self, picture: Picture) -> None:
        if picture is self._picture:
            return
        self._picture = picture
        image = _image(picture)
        ratio = self.devicePixelRatioF()
        size = QSize(picture.width, picture.height) * _ZOOM
        large = image.scaled(size * ratio, Qt.AspectRatioMode.KeepAspectRatio)
        large.setDevicePixelRatio(ratio)
        self.setPixmap(QPixmap.fromImage(large))


class _Field(QWidget):
    """The left part of the screen in a battle."""

    moved = Signal(int, int, int)
    chosen_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(_WIDTH * _ZOOM, LAST_ROW * TILE * _ZOOM)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)
        self.formation: Formation | None = None
        self.placed: list[Placed] = []
        self.chosen: int | None = None
        self._images: dict[int, QImage] = {}
        self._pictures: dict[int, Picture] = {}
        self._grip: QPoint | None = None
        self._at: tuple[int, int] | None = None
        """Where the dragged monster is now."""

    def load(self, formation: Formation) -> None:
        if self.formation is None or formation.battle != self.formation.battle:
            self.chosen = None
        self.formation, self.placed = formation, formation.placed
        self._grip = self._at = None
        for one in self.placed:
            picture = formation.picture(one.monster)
            if self._pictures.get(one.monster) is not picture:
                self._pictures[one.monster] = picture
                self._images[one.monster] = _image(picture)
        if self.chosen is not None and self.chosen >= len(self.placed):
            self.chosen = None
        self.update()
        self.chosen_changed.emit()

    def place_of(self, slot: int) -> tuple[int, int]:
        one = self.placed[slot]
        return self._at if self._at and slot == self.chosen else (one.column, one.row)

    def area(self, slot: int) -> QRect:
        """The monster on the widget."""
        column, row = self.place_of(slot)
        size = self._images[self.placed[slot].monster].size()
        return QRect(QPoint(column, row) * TILE * _ZOOM, size * _ZOOM)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(_GROUND))
        party = QRect(LAST_COLUMN * TILE * _ZOOM, 0, self.width(), self.height())
        painter.fillRect(party, QColor(COLORS["panel"]))
        painter.setPen(QColor(COLORS["text_dim"]))
        painter.drawText(party.intersected(self.rect()), Qt.AlignmentFlag.AlignCenter, "Party")
        hidden = self.formation.hidden if self.formation else set()
        for one in self.placed:
            painter.setOpacity(_LATER if one.kind in hidden else 1)
            painter.drawImage(self.area(one.slot), self._images[one.monster])
        painter.setOpacity(1)
        if self.chosen is not None:
            painter.setPen(QPen(QColor(ACCENT), 1))
            painter.drawRect(self.area(self.chosen).adjusted(0, 0, -1, -1))

    # Moving

    def _slot_at(self, point: QPoint) -> int | None:
        """The one in front, preferring one whose picture is really there."""
        under = [one for one in reversed(self.placed) if self.area(one.slot).contains(point)]
        for one in under:
            pixel = (point - self.area(one.slot).topLeft()) / _ZOOM
            image = self._images[one.monster]
            inside = image.rect().contains(pixel)
            if inside and image.pixelColor(pixel).alpha():
                return one.slot
        return under[0].slot if under else None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        point = event.position().toPoint()
        self.chosen = self._slot_at(point)
        if self.chosen is not None and not self.placed[self.chosen].fixed:
            self._grip = point - self.area(self.chosen).topLeft()
        self.update()
        self.chosen_changed.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        if self._grip is None:
            slot = self._slot_at(point)
            free = slot is not None and not self.placed[slot].fixed
            self.setCursor(Qt.CursorShape.SizeAllCursor if free else Qt.CursorShape.ArrowCursor)
            return
        corner, size = point - self._grip, TILE * _ZOOM
        self._at = self._inside(round(corner.x() / size), round(corner.y() / size))
        self.update()
        self.chosen_changed.emit()

    def _inside(self, column: int, row: int) -> tuple[int, int]:
        last_column, last_row = self.formation.limits(self.placed[self.chosen].monster)
        return max(FIRST_COLUMN, min(last_column, column)), max(0, min(last_row, row))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        at, self._grip = self._at, None
        if at is not None:
            self._move_to(*at)
        self._at = None

    def _move_to(self, column: int, row: int) -> None:
        one = self.placed[self.chosen]
        if (column, row) != (one.column, one.row):
            self.moved.emit(one.slot, column, row)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        way = _KEYS.get(event.key())
        if way is None or self.chosen is None or self.placed[self.chosen].fixed:
            event.ignore()
            return
        one = self.placed[self.chosen]
        self._move_to(*self._inside(one.column + way[0], one.row + way[1]))


class FormationView(QWidget):
    wanted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.field = _Field()
        self.hint = mark(QLabel(_HINT), role="hint")
        column = set_margins(QVBoxLayout(self), 0, S)
        column.addWidget(self.field)
        column.addWidget(self.hint)
        self.field.moved.connect(self._move)
        self.field.chosen_changed.connect(self._show_chosen)

    def load(self, formation: Formation) -> None:
        self.field.load(formation)

    def _move(self, slot: int, column: int, row: int) -> None:
        formation = self.field.formation
        self.wanted.emit(lambda: formation.move(slot, column, row))

    def _show_chosen(self) -> None:
        slot = self.field.chosen
        if slot is None:
            self.hint.setText(_HINT)
            return
        one, (column, row) = self.field.placed[slot], self.field.place_of(slot)
        text = f"{self.field.formation.name(one.monster)}: column {column}, row {row}"
        if one.fixed:
            text = f"{self.field.formation.name(one.monster)} always has this place."
        elif one.kind in self.field.formation.hidden:
            text += ". It appears later"
        self.hint.setText(text)
