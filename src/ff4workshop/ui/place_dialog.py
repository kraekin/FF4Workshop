"""Choosing where an event takes the party, by clicking on the map."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import Facing, GameMap
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import open_scene
from ff4workshop.services.step_fields import place_of, with_place
from ff4workshop.ui.fields import narrow_combo
from ff4workshop.ui.kit import XL, L, M, mark, set_margins
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_list import MapList


class PlaceDialog(QDialog):
    def __init__(self, parent: QWidget, maps: Maps, data: bytes) -> None:
        super().__init__(parent)
        self.setWindowTitle("Where the party goes")
        self._maps, self._data = maps, data
        self._map: GameMap | None = None
        number, x, y = place_of(data) or (0, 0, 0)
        self.place = (x, y)
        self._build()
        numbers = [n for n in maps.numbers if maps.is_used(n)]
        self.facing.setCurrentIndex(data[2] >> 6)
        self.list.load(maps, numbers)
        self.list.chosen.connect(self._open)
        self.list.select(number if number in numbers else numbers[0])
        if self._map is None:
            self._open(number if number in numbers else numbers[0])

    def _build(self) -> None:
        layout = set_margins(QVBoxLayout(self), XL, L)
        self.target = mark(QLabel(), role="heading")
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        self.facing = narrow_combo()
        self.facing.addItems([facing.label for facing in Facing])
        self._facing_label = QLabel("Facing")
        top = set_margins(QHBoxLayout(), 0, M)
        top.addWidget(self.target, 1)
        top.addWidget(self._facing_label)
        top.addWidget(self.facing)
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
        self.setMinimumSize(640, 480)
        self.resize(900, 680)

    def _open(self, number: int) -> None:
        self._map = self._maps.get(number)
        self.place = self._map.grid.nearest(*self.place)
        self.canvas.set_scene(open_scene(self._maps, self._map))
        self.canvas.set_markers(True)
        for widget in (self.facing, self._facing_label):
            widget.setVisible(self._map.world is None)
        self._refresh()
        self.canvas.show_cell(*self.place)

    def _clicked(self, x: int, y: int) -> None:
        self.place = (x, y)
        self._refresh()

    def _refresh(self) -> None:
        x, y = self.place
        self.target.setText(f"Goes to {self._map.name}")
        self.canvas.set_labels([(x, y, "Arrives here")])
        tile = self._map.layer1[self._map.grid.cell(x, y)]
        walkable = self._maps.tile_flags(self._map.graphics)[tile].walkable
        self.note.setText(
            f"Arrives at {x}, {y}. Click the map to change it."
            if walkable
            else "Nobody can walk on this tile. That is fine if the event moves the party on."
        )

    @property
    def data(self) -> bytes:
        """The step with the chosen place."""
        return with_place(self._data, self._map.number, *self.place, self.facing.currentIndex())
