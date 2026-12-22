"""Choosing where a door leads, by clicking on the other map."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import (
    FIRST_WORLD_MAP,
    HALF,
    WORLD_COUNT,
    Door,
    Facing,
    GameMap,
    is_high,
    world_of,
)
from ff4workshop.services import records
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_tiles import ObjectTiles
from ff4workshop.services.records import FIRST_WORLD
from ff4workshop.services.scene import open_scene
from ff4workshop.ui.kit import XL, L, M, mark, set_margins
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_list import MapList

_BEHIND = {
    Facing.UP: (0, 1),
    Facing.RIGHT: (-1, 0),
    Facing.DOWN: (0, -1),
    Facing.LEFT: (1, 0),
}
"""Someone who comes through a door has it behind them."""


class DoorDialog(QDialog):
    def __init__(
        self, parent: QWidget, editor: ObjectEditor, tiles: ObjectTiles, number: int, door: Door
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Where the door leads")
        self._editor, self._tiles, self._maps = editor, tiles, editor.maps
        self._number = number
        self._map: GameMap | None = None
        self.arrival = (door.to_x, door.to_y)
        self.back = (0, 0)
        self._build()
        side = range(HALF, self._maps.count) if is_high(number) else range(FIRST_WORLD)
        numbers = [n for n in side if self._maps.is_used(n)]
        if world_of(number) is None:
            numbers = [*range(FIRST_WORLD_MAP, FIRST_WORLD_MAP + WORLD_COUNT), *numbers]
        self.list.load(self._maps, numbers)
        self.list.chosen.connect(self._open)
        self.facing.setCurrentIndex((door.facing or Facing.DOWN).value)
        target = door.to_map if door.to_world is None else FIRST_WORLD_MAP + door.to_world
        self.list.select(
            target if target in numbers else number if number in numbers else numbers[0]
        )
        self._refresh()

    def _build(self) -> None:
        layout = set_margins(QVBoxLayout(self), XL, L)
        self.facing = QComboBox()
        self.facing.addItems([facing.label for facing in Facing])
        self.facing.activated.connect(self._guess_back)
        self._facing_label = QLabel("Facing")
        top = set_margins(QHBoxLayout(), 0, M)
        self.target = mark(QLabel(), role="heading")
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        top.addWidget(self.target, 1)
        for widget in (self._facing_label, self.facing):
            top.addWidget(widget)
        layout.addLayout(top)

        self.list, self.canvas = MapList(), MapCanvas()
        self.list.setMinimumWidth(170)
        self.canvas.clicked.connect(self._clicked)
        split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        split.addWidget(self.list)
        split.addWidget(self.canvas)
        split.setStretchFactor(1, 1)
        split.setSizes([230, 560])
        layout.addWidget(split, 1)
        self.set_arrival = QRadioButton("Click sets where the party &arrives", checked=True)
        self.set_back = QRadioButton("Click sets the &door back")
        self.want_back = QCheckBox("Add a door &back")
        self.want_back.toggled.connect(self._back_wanted)
        row = set_margins(QHBoxLayout(), 0, L)
        for widget in (self.want_back, self.set_arrival, self.set_back):
            row.addWidget(widget)
        row.addStretch(1)
        layout.addLayout(row)
        self.note = mark(QLabel(wordWrap=True), role="hint")
        layout.addWidget(self.note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.use = buttons.addButton("Use this place", QDialogButtonBox.ButtonRole.AcceptRole)
        self.use.setDefault(True)
        # The default button has bolder text, which it does not plan for.
        self.use.setMinimumWidth(self.use.sizeHint().width() + 2 * L)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setMinimumSize(680, 480)
        self.resize(900, 680)

    # Choosing

    def _open(self, number: int) -> None:
        first = self._map is None
        self._map = self._maps.get(number)
        self.arrival = self._map.grid.nearest(*self.arrival)
        if self._map.world is not None and not first:
            self.arrival = self._place_outside()
        self.canvas.set_scene(open_scene(self._maps, self._map))
        self.canvas.set_markers(True)
        self.target.setText(f"Leads to {self._map.name}")
        world = self._map.world is not None
        for widget in (self.facing, self._facing_label):
            widget.setVisible(not world)
        possible = is_high(number) == is_high(self._number)
        self.want_back.setText("Add an &entrance" if world else "Add a door &back")
        self.set_back.setText(f"Click sets the {'entrance' if world else '&door back'}")
        self.want_back.setEnabled(possible)
        if not possible:
            self.want_back.setChecked(False)
        self.want_back.setToolTip(self._about_back(world, possible))
        self._guess_back()
        self.canvas.show_cell(*self.arrival)

    def _place_outside(self) -> tuple[int, int]:
        """Where to start looking on a world map: the way into this map, or any entrance."""
        doors = [item for item in self._map.objects if isinstance(item, Door)]
        same = [door for door in doors if door.to_map == self._number]
        return next(((door.x, door.y) for door in same or doors), self.arrival)

    def _about_back(self, world: bool, possible: bool) -> str:
        if not possible:
            return "Entrances on this world map cannot lead to the map that the door is on"
        if world:
            return "A town or cave on the world map, which leads to the map that the door is on"
        if world_of(self._number) is not None:
            return "Exit tiles bring the party back by themselves, so this is only for other tiles"
        return "A second door on that map, which leads back here"

    def _clicked(self, x: int, y: int) -> None:
        if self.set_back.isChecked():
            self.back = (x, y)
            self._refresh()
        else:
            self.arrival = (x, y)
            self._guess_back()

    def _guess_back(self) -> None:
        """The door back is behind the party, unless there is an unused door tile near.

        Whoever leaves a town stands on it on the world map, so there it is the same tile.
        """
        if self._map.world is not None:
            self.back = self.arrival
            self._refresh()
            return
        (x, y), (dx, dy) = self.arrival, _BEHIND[Facing(self.facing.currentIndex())]
        around = [(x + dx, y + dy), (x, y + 1), (x, y - 1), (x - 1, y), (x + 1, y)]
        places = [place for place in around if self._map.grid.contains(*place)]
        used = {(item.x, item.y) for item in self._map.objects}
        ready = [p for p in places if p not in used and self._tiles.runs(self._map, *p)]
        self.back = (ready or places)[0]
        self._refresh()

    def _back_wanted(self, on: bool) -> None:
        if not on:
            self.set_arrival.setChecked(True)
        self._refresh()

    def _refresh(self) -> None:
        back = self.want_back.isChecked()
        self.set_back.setEnabled(back)
        self.set_back.setToolTip(
            "" if back else f"Turn on {self.want_back.text().replace('&', '')} first"
        )
        world = self._map.world is not None
        name = "Entrance" if world else "Door back"
        same = back and self.back == self.arrival
        labels = [(*self.arrival, f"{name}, arrives here" if world and same else "Arrives here")]
        if back and not (world and same):
            labels.append((*self.back, name))
        self.canvas.set_labels(labels)
        x, y = self.arrival
        tile = self._map.layer1[self._map.grid.cell(x, y)]
        flags = self._maps.tile_flags(self._map.graphics)[tile]
        if not flags.walkable:
            text = "Nobody can walk on this tile. Choose another place to arrive."
        elif same and not world:
            text = "The door back is where the party arrives. Put it on another tile."
        elif back and not self._tiles.runs(self._map, *self.back) and not self._back_tile():
            text = (
                "The tile of the door back does not run doors, and no other looks the same. "
                "Paint a door there afterwards."
            )
        else:
            text = f"Arrives in {self._map.name} at {x}, {y}."
        self.note.setText(text)

    def _back_tile(self) -> dict[int, int]:
        """The tile to change for the door back, if that would change no other map."""
        if not self._editor.layout_is_own(self._map.number):
            return {}
        return self._tiles.placing(self._map, Door, *self.back)

    # Using it

    def apply(self, door: Door) -> Door:
        """Change a door on the map, and add the one back if it is wanted."""
        x, y, number = door.x, door.y, self._number
        target, world = self._map.number, self._map.world
        if world is None:
            facing = Facing(self.facing.currentIndex())
            record = records.door(x, y, number, target, *self.arrival, facing)
        else:
            record = records.world_door(x, y, world, *self.arrival)
        self._editor.change(number, door, record)
        changed = self._editor.find(number, door)
        if self.want_back.isChecked():
            cells = self._back_tile()
            self._editor.add_way_back(changed, number, *self.back)
            if cells:
                self._editor.set_tiles(target, cells)
        return changed
