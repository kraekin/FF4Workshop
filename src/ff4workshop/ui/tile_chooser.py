"""The tiles of a map in a form, to choose which ones a cutscene puts there."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ff4workshop.services.cutscenes.effect_sections import TileChoice
from ff4workshop.services.painting import Pattern
from ff4workshop.ui.kit import set_margins
from ff4workshop.ui.tile_palette import TilePalette


class TileChooser(QWidget):
    wanted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._choice: TileChoice | None = None
        self._scene: object = None
        self.palette_view = TilePalette()
        self.palette_view.setToolTip("Click a tile to put it there, or drag over several")
        self.palette_view.picked.connect(self._picked)
        set_margins(QVBoxLayout(self), 0, 0).addWidget(self.palette_view)

    def load(self, choice: TileChoice) -> None:
        self._choice = choice
        if choice.tiles.scene is not self._scene:
            self._scene = choice.tiles.scene
            self.palette_view.set_scene(self._scene)

    def _picked(self, pattern: Pattern) -> None:
        put, tiles = self._choice.put, pattern.layers[0][1]
        self.wanted.emit(lambda: put(pattern.width, pattern.height, tiles))
