"""One half of the window for building tilesets: a tileset, colours to see it in, its tiles."""

from collections.abc import Iterable, Sequence

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ff4workshop.services.map_choices import options
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import usual_room
from ff4workshop.services.own_graphics import COLOURS, TILESET
from ff4workshop.services.tiles import TileSet
from ff4workshop.ui.fields import fill_combo, narrow_combo
from ff4workshop.ui.kit import L, M, mark, set_margins
from ff4workshop.ui.map_picture import tileset_image
from ff4workshop.ui.tile_sheet import TileSheet


class TilesetPane(QWidget):
    changed = Signal()
    """Another tileset or other colours were chosen."""

    def __init__(self, title: str, sheet: TileSheet, buttons: Sequence[QPushButton] = ()) -> None:
        """The buttons stand next to the two lists."""
        super().__init__()
        self.sheet = sheet
        self.combos = {TILESET: narrow_combo(), COLOURS: narrow_combo()}
        self._maps: Maps | None = None
        form = set_margins(QGridLayout(), 0, M)
        form.setHorizontalSpacing(L)
        form.setColumnStretch(1, 1)
        names = "Tileset", "Colours"
        for row, (name, combo) in enumerate(zip(names, self.combos.values(), strict=True)):
            form.addWidget(QLabel(name), row, 0)
            form.addWidget(combo, row, 1)
            combo.setAccessibleName(f"{title}: {name}")
            if buttons:
                form.addWidget(buttons[row], row, 2)
        self.combos[TILESET].activated.connect(self._tileset_chosen)
        self.combos[COLOURS].activated.connect(lambda: self.changed.emit())
        self.column = set_margins(QVBoxLayout(self), 0, L)
        self.column.addWidget(mark(QLabel(title), role="heading"))
        self.column.addLayout(form)
        self.column.addWidget(sheet, 1)

    @property
    def tileset(self) -> int:
        return self.combos[TILESET].currentData()

    @property
    def colours(self) -> int:
        return self.combos[COLOURS].currentData()

    def choose(self, tileset: int, colours: int | None = None) -> None:
        """Without colours, take those that go with the tileset."""
        if colours is None:
            colours = usual_room(self._maps, tileset).palette
        self.choose_colours(colours)
        combo = self.combos[TILESET]
        combo.setCurrentIndex(max(combo.findData(tileset), 0))
        self.sheet.select(())

    def choose_colours(self, colours: int) -> None:
        combo = self.combos[COLOURS]
        combo.setCurrentIndex(max(combo.findData(colours), 0))

    def _tileset_chosen(self) -> None:
        self.choose(self.tileset)
        self.changed.emit()

    def fill(self, maps: Maps) -> None:
        """Name everything there is now. One that is gone makes room for the first."""
        self._maps = maps
        for what, combo in self.combos.items():
            now, names = combo.currentData(), options(maps, what)
            if {combo.itemData(i): combo.itemText(i) for i in range(combo.count())} != names:
                fill_combo(combo, names)
                combo.setCurrentIndex(max(combo.findData(now), 0))

    def show_tiles(self, marked: Iterable[int] = (), empty: Iterable[int] = ()) -> None:
        tiles = TileSet(self._maps.session, self.tileset, self.colours)
        self.sheet.show_image(tileset_image(tiles), QColor(*tiles.colours(0)[0]), marked, empty)
