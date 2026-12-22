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
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import Door, Facing, GameMap
from ff4workshop.services import records
from ff4workshop.services.maps import WORLDS
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_tiles import ObjectTiles
from ff4workshop.services.records import FIRST_WORLD, HALF
from ff4workshop.services.scene import CELLS, Scene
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
        self.arrival = (min(door.to_x, CELLS - 1), min(door.to_y, CELLS - 1))
        self.back = (0, 0)
        self._build()
        side = range(HALF, self._maps.count) if number >= HALF else range(FIRST_WORLD)
        self.list.load(self._maps, [n for n in side if self._maps.is_used(n)])
        self.list.chosen.connect(self._open)
        self.facing.setCurrentIndex((door.facing or Facing.DOWN).value)
        self.kind.setCurrentIndex(0 if door.to_world is None else door.to_world + 1)
        self.pages.setCurrentIndex(min(self.kind.currentIndex(), 1))
        if door.to_world is not None:
            self.world_x.setValue(door.to_x)
            self.world_y.setValue(door.to_y)
        known = door.to_map is not None and door.to_map < self._maps.count
        self.list.select(door.to_map if known and self._maps.is_used(door.to_map) else number)
        self._refresh()

    def _build(self) -> None:
        layout = set_margins(QVBoxLayout(self), XL, L)
        self.kind = QComboBox()
        self.kind.addItems(["Another map", *(name[0].upper() + name[1:] for name in WORLDS)])
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self.facing = QComboBox()
        self.facing.addItems([facing.label for facing in Facing])
        self.facing.activated.connect(self._guess_back)
        self._facing_label = QLabel("Facing")
        top = set_margins(QHBoxLayout(), 0, M)
        for widget in (QLabel("Leads to"), self.kind, self._facing_label, self.facing):
            top.addWidget(widget)
        top.insertSpacing(2, L)
        top.addStretch(1)
        layout.addLayout(top)

        self.list, self.canvas = MapList(), MapCanvas()
        self.list.setMinimumWidth(170)
        self.canvas.clicked.connect(self._clicked)
        split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        split.addWidget(self.list)
        split.addWidget(self.canvas)
        split.setStretchFactor(1, 1)
        split.setSizes([230, 560])
        maps = QWidget()
        column = set_margins(QVBoxLayout(maps), 0, M)
        column.addWidget(split, 1)
        self.set_arrival = QRadioButton("Click sets where the party &arrives", checked=True)
        self.set_back = QRadioButton("Click sets the &door back")
        self.want_back = QCheckBox("Add a door &back")
        self.want_back.setToolTip("A second door on that map, which leads back here")
        self.want_back.toggled.connect(self._back_wanted)
        row = set_margins(QHBoxLayout(), 0, L)
        for widget in (self.want_back, self.set_arrival, self.set_back):
            row.addWidget(widget)
        row.addStretch(1)
        column.addLayout(row)
        self.note = mark(QLabel(wordWrap=True), role="hint")
        column.addWidget(self.note)

        world = QWidget()
        spins = set_margins(QHBoxLayout(world), 0, M)
        self.world_x, self.world_y = QSpinBox(maximum=255), QSpinBox(maximum=255)
        spins.addWidget(QLabel("Arrives at column"))
        spins.addWidget(self.world_x)
        spins.addWidget(QLabel("row"))
        spins.addWidget(self.world_y)
        spins.addStretch(1)
        spins.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.pages = QStackedWidget()
        self.pages.addWidget(maps)
        self.pages.addWidget(world)
        layout.addWidget(self.pages, 1)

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

    def _kind_changed(self, index: int) -> None:
        self.pages.setCurrentIndex(min(index, 1))
        for widget in (self.facing, self._facing_label):
            widget.setVisible(index == 0)

    def _open(self, number: int) -> None:
        self._map = self._maps.get(number)
        self.canvas.set_scene(Scene(self._maps, self._map))
        self.canvas.set_markers(True)
        self._guess_back()
        self.canvas.show_cell(*self.arrival)

    def _clicked(self, x: int, y: int) -> None:
        if self.set_back.isChecked():
            self.back = (x, y)
            self._refresh()
        else:
            self.arrival = (x, y)
            self._guess_back()

    def _guess_back(self) -> None:
        """The door back is behind the party, unless there is an unused door tile near."""
        (x, y), (dx, dy) = self.arrival, _BEHIND[Facing(self.facing.currentIndex())]
        around = [(x + dx, y + dy), (x, y + 1), (x, y - 1), (x - 1, y), (x + 1, y)]
        places = [(a, b) for a, b in around if 0 <= a < CELLS and 0 <= b < CELLS]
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
        self.set_back.setToolTip("" if back else "Only with a door back")
        labels = [(*self.arrival, "Arrives here")]
        if back:
            labels.append((*self.back, "Door back"))
        self.canvas.set_labels(labels)
        x, y = self.arrival
        tile = self._map.layer1[y * CELLS + x]
        flags = self._maps.tile_flags(self._map.graphics)[tile]
        if not flags.walkable:
            text = "The party would arrive inside a wall. Choose a tile that can be walked on."
        elif back and self.back == self.arrival:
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
        if self.kind.currentIndex():
            place = (self.kind.currentIndex() - 1, self.world_x.value(), self.world_y.value())
            self._editor.change(number, door, records.world_door(x, y, *place))
            return self._editor.find(number, door)
        facing, target = Facing(self.facing.currentIndex()), self._map.number
        record = records.door(x, y, number, target, *self.arrival, facing)
        self._editor.change(number, door, record)
        changed = self._editor.find(number, door)
        if self.want_back.isChecked():
            cells = self._back_tile()
            self._editor.add_way_back(changed, number, *self.back)
            if cells:
                self._editor.set_tiles(target, cells)
        return changed
