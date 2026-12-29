"""Putting a tile together from four pieces of 8 by 8 pixels."""

from PySide6.QtWidgets import QCheckBox, QWidget

from ff4workshop.services.map_editing import MapEditor
from ff4workshop.ui.map_form import Apply
from ff4workshop.ui.tile_builder import TileBuilder

_PIECE, _COLOURS, _FRONT, _FLIP_X, _FLIP_Y = 0x3FF, 0x1C00, 0x2000, 0x4000, 0x8000


class TilesetDialog(TileBuilder):
    def __init__(self, editor: MapEditor, apply: Apply, parent: QWidget) -> None:
        names = ["Text windows", *(f"Colours {row}" for row in range(1, 8))]
        super().__init__(editor, apply, "tileset", names, parent)

    def _more(self) -> tuple[QWidget, ...]:
        self.flip_x = QCheckBox("Mirror left to right")
        self.flip_y = QCheckBox("Mirror top to bottom")
        self.front = QCheckBox("In front of people")
        self._bits = {self.flip_x: _FLIP_X, self.flip_y: _FLIP_Y, self.front: _FRONT}
        for box, bit in self._bits.items():
            box.clicked.connect(lambda on, bit=bit: self._change(bit, bit if on else 0))
        return tuple(self._bits)

    @property
    def _word(self) -> int:
        return self._editor.tile_words(self._scene.map.graphics, self._tile)[self._corner]

    @property
    def _piece(self) -> int:
        return self._word & _PIECE

    @property
    def _set(self) -> int:
        return (self._word & _COLOURS) >> 10

    def _pieces(self) -> list[bytes]:
        tiles, row = self._scene.tiles, self._set
        for box, bit in self._bits.items():
            box.setChecked(bool(self._word & bit))
        return [tiles.graphic(piece, row) for piece in range(tiles.graphic_count)]

    def _set_piece(self, piece: int) -> None:
        self._change(_PIECE, piece)

    def _set_colours(self, number: int) -> None:
        self._change(_COLOURS, number << 10)

    def _change(self, mask: int, value: int) -> None:
        old = self._word
        word = old & ~mask | value
        if word != old:
            here = self._scene.map
            self._apply(
                lambda: self._editor.set_tile_word(
                    here.graphics, self._tile, self._corner, word, here.number
                )
            )
