"""Editing how a tile works: walking, exits, battles and so on."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.map_choices import EFFECTS, WALKING
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import Scene
from ff4workshop.ui.kit import L, M, S, mark, set_margins
from ff4workshop.ui.map_form import Apply
from ff4workshop.ui.side_panels import Technical
from ff4workshop.ui.tile_head import TileHead


class TileForm(QScrollArea):
    change_look = Signal(int)
    draw = Signal(int)

    def __init__(self, apply: Apply) -> None:
        super().__init__()
        self._apply = apply
        self._maps: Maps | None = None
        self._editor: MapEditor | None = None
        self._scene: Scene | None = None
        self.tile: int | None = None
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        layout = set_margins(QVBoxLayout(body), L, M)
        self.head = TileHead()
        self.head.change_look.connect(lambda: self.change_look.emit(self.tile))
        self.head.draw.connect(lambda: self.draw.emit(self.tile))
        layout.addWidget(self.head)
        self.boxes: dict[int, QCheckBox] = {}
        for title, group in (("Walking", WALKING), ("What it does", EFFECTS)):
            layout.addSpacing(S)
            layout.addWidget(mark(QLabel(title), role="heading"))
            for bit, text, tip in group:
                self.boxes[bit] = box = QCheckBox(text)
                box.setToolTip(tip)
                box.clicked.connect(lambda on, bit=bit: self._set(bit, on))
                layout.addWidget(box)
        self.technical = Technical()
        layout.addSpacing(S)
        layout.addWidget(self.technical)
        layout.addStretch(1)
        self.setWidget(body)

    def set_project(self, maps: Maps, editor: MapEditor) -> None:
        self._maps, self._editor = maps, editor

    def load(self, scene: Scene, tile: int) -> None:
        self._scene, self.tile = scene, tile
        graphics = scene.map.graphics
        count = len(self._editor.maps_with(graphics))
        self.head.show_tile(
            scene,
            tile,
            f"Changes here affect all {count} maps with the {self._maps.tileset_name(graphics)} "
            "tileset."
            if count != 1
            else "Only this map has this tileset.",
        )
        raw = scene.flags[tile].raw
        bits = raw[0] | raw[1] << 8
        for bit, box in self.boxes.items():
            box.setChecked(bool(bits >> bit & 1))
        words = self._editor.tile_words(graphics, tile)
        self.technical.set_rows(
            (
                ("Tile", f"{tile} (${tile:02X})"),
                ("Properties", raw.hex(" ").upper()),
                ("Corners", " ".join(f"{word:04X}" for word in words)),
            )
        )

    def _set(self, bit: int, on: bool) -> None:
        graphics, tile, place = self._scene.map.graphics, self.tile, self._scene.map.number
        self._apply(lambda: self._editor.set_tile_flag(graphics, tile, bit, on, place))
