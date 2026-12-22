"""Putting a tile together from four 8 by 8 graphics."""

from PySide6.QtCore import QRect, QSize, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.painting import Pattern
from ff4workshop.services.scene import Scene
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.map_form import Apply
from ff4workshop.ui.map_picture import colour_table, indexed_image, pattern_image

_COLUMNS = 16
_ZOOM = 3
_CORNER = 64
_GRAPHIC, _COLOURS, _FRONT, _FLIP_X, _FLIP_Y = 0x3FF, 0x1C00, 0x2000, 0x4000, 0x8000


class _Grid(QWidget):
    """A picture made of equal squares, one of which is chosen."""

    picked = Signal(int)

    def __init__(self, columns: int, size: int) -> None:
        super().__init__()
        self._columns, self._size = columns, size
        self._image = QImage()
        self._back = QColor(0, 0, 0)
        self.selected = 0

    def show_image(self, image: QImage, back: QColor, count: int, selected: int) -> None:
        self._image, self._back, self.selected = image, back, selected
        self.setFixedSize(
            QSize(self._columns * self._size, -(-count // self._columns) * self._size)
        )
        self.update()

    def rect_of(self, index: int) -> QRect:
        size = self._size
        return QRect(index % self._columns * size, index // self._columns * size, size, size)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        if self.rect().contains(point):
            row = point.y() // self._size
            self.picked.emit(row * self._columns + point.x() // self._size)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._back)
        painter.drawImage(self.rect(), self._image)
        mark_at = self.rect_of(self.selected)
        painter.setPen(QPen(QColor(0, 0, 0, 200), 4))
        painter.drawRect(mark_at.adjusted(2, 2, -2, -2))
        painter.setPen(QPen(QColor("#ffffff"), 2))
        painter.drawRect(mark_at.adjusted(2, 2, -2, -2))


class TilesetDialog(QDialog):
    def __init__(self, editor: MapEditor, apply: Apply, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._editor, self._apply = editor, apply
        self._scene: Scene | None = None
        self._tile = 0
        self._corner = 0
        self._state = WindowState("tileset")
        self.setWindowTitle("Change how a tile looks")
        self._build()
        self.setMinimumSize(660, 420)
        self.resize(680, 560)
        self._state.restore(self)

    def _build(self) -> None:
        self.name = mark(QLabel(), role="heading")
        self.corners = _Grid(2, _CORNER)
        self.corners.picked.connect(self._choose_corner)
        self.colours = QComboBox()
        self.colours.addItems([f"Set {row}" for row in range(8)])
        self.colours.setItemText(0, "Set 0 (text windows)")
        self.colours.activated.connect(lambda row: self._change(_COLOURS, row << 10))
        self.flip_x = QCheckBox("Mirror left to right")
        self.flip_y = QCheckBox("Mirror top to bottom")
        self.front = QCheckBox("In front of people")
        for box, bit in ((self.flip_x, _FLIP_X), (self.flip_y, _FLIP_Y), (self.front, _FRONT)):
            box.clicked.connect(lambda on, bit=bit: self._change(bit, bit if on else 0))
        form = set_margins(QFormLayout(), 0, M)
        form.addRow("Colours", self.colours)
        left = set_margins(QVBoxLayout(), 0, M)
        left.addWidget(self.name)
        left.addWidget(self.corners)
        left.addWidget(mark(QLabel("Click a corner, then a graphic.", wordWrap=True), role="hint"))
        left.addSpacing(M)
        left.addLayout(form)
        for box in (self.flip_x, self.flip_y, self.front):
            left.addWidget(box)
        left.addStretch(1)
        self.graphics = _Grid(_COLUMNS, 8 * _ZOOM)
        self.graphics.picked.connect(lambda number: self._change(_GRAPHIC, number))
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.graphics)
        self.scroll.setMinimumWidth(_COLUMNS * 8 * _ZOOM + 20)
        layout = set_margins(QHBoxLayout(self), XL, L)
        layout.addLayout(left)
        layout.addWidget(self.scroll, 1)

    def load(self, scene: Scene, tile: int | None = None) -> None:
        self._scene = scene
        if tile is not None:
            self._tile = tile
        word = self._word()
        back = QColor(*scene.colours[0])
        row = (word & _COLOURS) >> 10
        self.name.setText(f"Tile {self._tile}")
        whole = pattern_image(scene, Pattern.single(self._tile))
        self.corners.show_image(whole, back, 4, self._corner)
        count = scene.tiles.graphic_count
        number = min(word & _GRAPHIC, count - 1)
        self.graphics.show_image(self._sheet(row, count), back, count, number)
        self.colours.setCurrentIndex(row)
        self.flip_x.setChecked(bool(word & _FLIP_X))
        self.flip_y.setChecked(bool(word & _FLIP_Y))
        self.front.setChecked(bool(word & _FRONT))

    def _sheet(self, row: int, count: int) -> QImage:
        rows = -(-count // _COLUMNS)
        sheet = QImage(_COLUMNS * 8, rows * 8, QImage.Format.Format_ARGB32_Premultiplied)
        sheet.fill(0)
        table = colour_table(self._scene.colours)
        painter = QPainter(sheet)
        for number in range(count):
            image = indexed_image(self._scene.tiles.graphic(number, row), 8, 8, table)
            painter.drawImage(number % _COLUMNS * 8, number // _COLUMNS * 8, image)
        painter.end()
        return sheet

    def _word(self) -> int:
        return self._editor.tile_words(self._scene.map.graphics, self._tile)[self._corner]

    def _choose_corner(self, corner: int) -> None:
        self._corner = corner
        self.load(self._scene)
        self.scroll.ensureVisible(
            0, self.graphics.rect_of(self.graphics.selected).center().y(), 0, 60
        )

    def _change(self, mask: int, value: int) -> None:
        old = self._word()
        word = old & ~mask | value
        if word != old:
            game_map = self._scene.map
            self._apply(
                lambda: self._editor.set_tile_word(
                    game_map.graphics, self._tile, self._corner, word, game_map.number
                )
            )

    def done(self, result: int) -> None:
        self._state.save(self)
        super().done(result)
