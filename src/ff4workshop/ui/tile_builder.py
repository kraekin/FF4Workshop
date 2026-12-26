"""Putting a tile together from four pieces of 8 by 8 pixels. World maps add their own rules."""

from collections.abc import Iterable, Sequence

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.data_refs import DataRef
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.painting import Pattern
from ff4workshop.services.pictures.pages import PIECES, some_names
from ff4workshop.services.pictures.tile_pieces import tileset_of
from ff4workshop.services.scene import Scene
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.map_form import Apply
from ff4workshop.ui.map_picture import pattern_image
from ff4workshop.ui.square_grid import GRAPHIC_COLUMNS, SquareGrid, graphic_sheet
from ff4workshop.ui.swatches import STRIP, strip_icon

_ZOOM = 3
_CORNER = 64
_LEFT = 230


class TileBuilder(QDialog):
    picture_wanted = Signal(object, str, str)
    """A page of the graphics window, a way to lay it out, and a tile or piece."""
    ROW = 8
    """How many colours a set has."""

    def __init__(
        self, editor: MapEditor, apply: Apply, state: str, sets: Iterable[str], parent: QWidget
    ) -> None:
        super().__init__(parent)
        self._editor, self._apply = editor, apply
        self._scene: Scene | WorldScene | None = None
        self._tile = self._corner = 0
        self._state = WindowState(state)
        self.setWindowTitle("Change how a tile looks")
        self._build(sets)
        self.setMinimumSize(690, 460)
        self.resize(690, 620)
        self._state.restore(self)

    def _build(self, sets: Iterable[str]) -> None:
        self.name = mark(QLabel(), role="heading")
        self.corners = SquareGrid(2, _CORNER)
        self.corners.picked.connect(self._choose_corner)
        self.colours = QComboBox()
        self.colours.setIconSize(STRIP)
        self.colours.addItems(sets)
        self.colours.setToolTip("The colours of this corner")
        self.colours.activated.connect(self._set_colours)
        self.shared = mark(QLabel(wordWrap=True), role="hint")
        self.draw = QPushButton("Draw this piece...", autoDefault=False)
        self.draw.clicked.connect(self._draw_piece)
        self.own = QPushButton("Give the tile its own copy", autoDefault=False)
        self.own.clicked.connect(self._own_copy)
        holder = QWidget()
        left = set_margins(QVBoxLayout(holder), 0, M)
        left.addWidget(self.name)
        left.addWidget(self.corners)
        left.addWidget(mark(QLabel("Click a corner, then a piece.", wordWrap=True), role="hint"))
        left.addWidget(self.colours)
        for widget in self._more():
            left.addWidget(widget)
        left.addWidget(self.shared)
        left.addWidget(self.draw)
        left.addWidget(self.own)
        left.addStretch(1)
        holder.setFixedWidth(_LEFT)
        self.graphics = SquareGrid(GRAPHIC_COLUMNS, 8 * _ZOOM)
        self.graphics.picked.connect(self._set_piece)
        self.graphics.describe = self._describe
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.graphics)
        self.scroll.setMinimumWidth(GRAPHIC_COLUMNS * 8 * _ZOOM + 20)
        right = set_margins(QVBoxLayout(), 0, M)
        right.addWidget(self.scroll, 1)
        right.addWidget(mark(QLabel("No tile uses the pieces with a white corner."), role="hint"))
        layout = set_margins(QHBoxLayout(self), XL, L)
        layout.addWidget(holder)
        layout.addLayout(right, 1)

    # What differs between the maps

    def _more(self) -> Sequence[QWidget]:
        """More to choose for a corner."""
        return ()

    @property
    def _piece(self) -> int:
        raise NotImplementedError

    @property
    def _set(self) -> int:
        """The set of colours of the corner."""
        raise NotImplementedError

    def _pieces(self) -> list[bytes]:
        raise NotImplementedError

    def _set_piece(self, piece: int) -> None:
        raise NotImplementedError

    def _set_colours(self, number: int) -> None:
        raise NotImplementedError

    # Showing

    @property
    def _ref(self) -> DataRef:
        return tileset_of(self._scene.map.graphics, self._scene.map.world)

    def load(self, scene: Scene | WorldScene, tile: int | None = None) -> None:
        self._scene = scene
        if tile is not None:
            self._tile = tile
        back, pictures = QColor(*scene.colours[0]), self._pieces()
        piece = min(self._piece, len(pictures) - 1)
        self.name.setText(f"Tile {self._tile}")
        whole = pattern_image(scene, Pattern.single(self._tile))
        self.corners.show_image(whole, back, 4, self._corner)
        self.graphics.marked = set(self._editor.pieces.free(self._ref))
        sheet = graphic_sheet(pictures, scene.colours)
        self.graphics.show_image(sheet, back, len(pictures), piece)
        for number in range(self.colours.count()):
            at = number * self._row_step
            self.colours.setItemIcon(number, strip_icon(scene.colours[at : at + self.ROW]))
        self.colours.setCurrentIndex(self._set)
        self.shared.setText(self._sharing(piece))
        self._show_button(self.draw, self._editor.pieces.why_no_drawing(self._ref, piece),
                          "Open it in the window for graphics")  # fmt: skip
        self._show_button(
            self.own, self._editor.pieces.why_no_copy(self._ref, self._tile),
            "Copy its shared pieces to free places, so that drawing them changes only this tile",
        )  # fmt: skip

    @property
    def _row_step(self) -> int:
        return 16

    @staticmethod
    def _show_button(button: QPushButton, why_not: str, tip: str) -> None:
        button.setEnabled(not why_not)
        button.setToolTip(f"{why_not}." if why_not else tip)

    def _users(self, piece: int) -> list[str]:
        """The other tiles of this tileset that show a piece."""
        mine = {t for ref, t in self._editor.pieces.users(self._ref, piece) if ref == self._ref}
        return [str(tile) for tile in sorted(mine - {self._tile})]

    def _sharing(self, piece: int) -> str:
        others = self._users(piece)
        if not others:
            return "No other tile uses this piece."
        return f"This piece is also in tile{'s' * (len(others) > 1)} {some_names(others)}."

    def _describe(self, piece: int) -> str:
        users = self._users(piece)
        if piece == self._piece:
            return f"Piece {piece}. It is in this corner"
        return f"Piece {piece}. " + (f"In tile {some_names(users)}" if users else "Not used")

    # Changing

    def _choose_corner(self, corner: int) -> None:
        self._corner = corner
        self.load(self._scene)
        chosen = self.graphics.rect_of(self.graphics.selected)
        self.scroll.ensureVisible(0, chosen.center().y(), 0, 60)

    def _own_copy(self) -> None:
        place = self._scene.map.number
        self._apply(lambda: self._editor.pieces.own_copy(self._ref, self._tile, place))

    def _draw_piece(self) -> None:
        self.picture_wanted.emit(self._ref, PIECES, f"Piece {self._piece}")

    def done(self, result: int) -> None:
        self._state.save(self)
        super().done(result)
