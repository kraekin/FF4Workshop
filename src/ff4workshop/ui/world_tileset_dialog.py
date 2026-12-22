"""Putting a tile of a world map together from four 8 by 8 graphics."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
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
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.services.world_tiles import COLOUR_SETS, GRAPHIC_COUNT
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.map_form import Apply
from ff4workshop.ui.map_picture import pattern_image
from ff4workshop.ui.square_grid import GRAPHIC_COLUMNS, SquareGrid, graphic_sheet

_ZOOM = 3
_CORNER = 64


class WorldTilesetDialog(QDialog):
    def __init__(self, editor: MapEditor, apply: Apply, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._editor, self._apply = editor.worlds, apply
        self._scene: WorldScene | None = None
        self._tile = 0
        self._corner = 0
        self._state = WindowState("world_tileset")
        self.setWindowTitle("Change how a tile looks")
        self._build()
        self.setMinimumSize(660, 420)
        self.resize(680, 440)
        self._state.restore(self)

    def _build(self) -> None:
        self.name = mark(QLabel(), role="heading")
        self.corners = SquareGrid(2, _CORNER)
        self.corners.picked.connect(self._choose_corner)
        self.colours = QComboBox()
        self.colours.addItems([f"Set {number}" for number in range(COLOUR_SETS)])
        self.colours.activated.connect(self._set_colours)
        self.shared = mark(QLabel(wordWrap=True), role="hint")
        form = set_margins(QFormLayout(), 0, M)
        form.addRow("Colours", self.colours)
        left = set_margins(QVBoxLayout(), 0, M)
        left.addWidget(self.name)
        left.addWidget(self.corners)
        left.addWidget(mark(QLabel("Click a corner, then a graphic.", wordWrap=True), role="hint"))
        left.addSpacing(M)
        left.addLayout(form)
        left.addWidget(self.shared)
        left.addStretch(1)
        self.graphics = SquareGrid(GRAPHIC_COLUMNS, 8 * _ZOOM)
        self.graphics.picked.connect(self._set_graphic)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.graphics)
        self.scroll.setMinimumWidth(GRAPHIC_COLUMNS * 8 * _ZOOM + 20)
        holder = QWidget()
        holder.setLayout(left)
        holder.setMaximumWidth(220)
        layout = set_margins(QHBoxLayout(self), XL, L)
        layout.addWidget(holder)
        layout.addWidget(self.scroll, 1)

    @property
    def _graphic(self) -> int:
        return self._editor.corners(self._scene.map.world, self._tile)[self._corner]

    def load(self, scene: WorldScene, tile: int | None = None) -> None:
        self._scene = scene
        if tile is not None:
            self._tile = tile
        world, graphic, back = scene.map.world, self._graphic, QColor(*scene.colours[0])
        self.name.setText(f"Tile {self._tile}")
        whole = pattern_image(scene, Pattern.single(self._tile))
        self.corners.show_image(whole, back, 4, self._corner)
        sheet = graphic_sheet(map(scene.tiles.graphic, range(GRAPHIC_COUNT)), scene.colours)
        self.graphics.show_image(sheet, back, GRAPHIC_COUNT, graphic)
        self.colours.setCurrentIndex(self._editor.colours(world, graphic))
        others = len(self._editor.tiles_with(world, graphic)) - 1
        self.shared.setText(
            "The colours belong to the graphic. "
            + (
                f"Changing them also changes {others} other tile{'s' * (others != 1)}."
                if others
                else "No other tile uses it."
            )
        )

    def _choose_corner(self, corner: int) -> None:
        self._corner = corner
        self.load(self._scene)
        self.scroll.ensureVisible(
            0, self.graphics.rect_of(self.graphics.selected).center().y(), 0, 60
        )

    def _set_graphic(self, graphic: int) -> None:
        world = self._scene.map.world
        if graphic != self._graphic:
            self._apply(lambda: self._editor.set_corner(world, self._tile, self._corner, graphic))

    def _set_colours(self, colours: int) -> None:
        world, graphic = self._scene.map.world, self._graphic
        if colours != self._editor.colours(world, graphic):
            self._apply(lambda: self._editor.set_colours(world, graphic, colours))

    def done(self, result: int) -> None:
        self._state.save(self)
        super().done(result)
