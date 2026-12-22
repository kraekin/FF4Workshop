"""Putting a tile together from four 8 by 8 graphics."""

from PySide6.QtGui import QColor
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
from ff4workshop.ui.map_picture import pattern_image
from ff4workshop.ui.square_grid import GRAPHIC_COLUMNS, SquareGrid, graphic_sheet

_ZOOM = 3
_CORNER = 64
_GRAPHIC, _COLOURS, _FRONT, _FLIP_X, _FLIP_Y = 0x3FF, 0x1C00, 0x2000, 0x4000, 0x8000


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
        self.corners = SquareGrid(2, _CORNER)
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
        self.graphics = SquareGrid(GRAPHIC_COLUMNS, 8 * _ZOOM)
        self.graphics.picked.connect(lambda number: self._change(_GRAPHIC, number))
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.graphics)
        self.scroll.setMinimumWidth(GRAPHIC_COLUMNS * 8 * _ZOOM + 20)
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
        pictures = (scene.tiles.graphic(each, row) for each in range(count))
        self.graphics.show_image(graphic_sheet(pictures, scene.colours), back, count, number)
        self.colours.setCurrentIndex(row)
        self.flip_x.setChecked(bool(word & _FLIP_X))
        self.flip_y.setChecked(bool(word & _FLIP_Y))
        self.front.setChecked(bool(word & _FRONT))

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
