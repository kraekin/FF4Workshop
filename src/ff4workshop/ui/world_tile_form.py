"""Editing what a tile of a world map lets people and vehicles do."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import WORLD_COUNT
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import WORLDS
from ff4workshop.services.world_rules import BACKGROUNDS, EFFECTS, TRAVEL
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui.kit import L, M, S, mark, set_margins
from ff4workshop.ui.map_form import Apply
from ff4workshop.ui.side_panels import Technical
from ff4workshop.ui.tile_head import TileHead


class WorldTileForm(QScrollArea):
    change_look = Signal(int)
    draw = Signal(int)

    def __init__(self, apply: Apply) -> None:
        super().__init__()
        self._apply = apply
        self._editor: MapEditor | None = None
        self._scene: WorldScene | None = None
        self.tile: int | None = None
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        layout = set_margins(QVBoxLayout(body), L, M)
        self.head = TileHead()
        self.head.change_look.connect(lambda: self.change_look.emit(self.tile))
        self.head.draw.connect(lambda: self.draw.emit(self.tile))
        layout.addWidget(self.head)
        layout.addSpacing(S)
        layout.addWidget(mark(QLabel("Who can go here"), role="heading"))
        self.boxes: list[dict[int, QCheckBox]] = [{} for _ in range(WORLD_COUNT)]
        self._travel: list[QWidget] = []
        for world in range(WORLD_COUNT):
            page = QWidget()
            column = set_margins(QVBoxLayout(page), 0, M)
            for bit, text, tip in TRAVEL[world]:
                column.addWidget(self._box(self.boxes[world], bit, text, tip))
            self._travel.append(page)
            layout.addWidget(page)
        layout.addSpacing(S)
        layout.addWidget(mark(QLabel("What it does"), role="heading"))
        self._effects: dict[int, QCheckBox] = {}
        for bit, text, tip in EFFECTS:
            layout.addWidget(self._box(self._effects, bit, text, tip))
        for boxes in self.boxes:
            boxes |= self._effects
        self.background = QComboBox()
        self.background.addItems(BACKGROUNDS)
        self.background.setToolTip("The picture behind battles that start on this tile")
        self.background.activated.connect(self._set_background)
        form = set_margins(QFormLayout(), 0, M)
        form.setHorizontalSpacing(L)
        form.addRow("Battle scene", self.background)
        layout.addLayout(form)
        self.technical = Technical()
        layout.addSpacing(S)
        layout.addWidget(self.technical)
        layout.addStretch(1)
        self.setWidget(body)

    def _box(self, boxes: dict[int, QCheckBox], bit: int, text: str, tip: str) -> QCheckBox:
        boxes[bit] = box = QCheckBox(text)
        box.setToolTip(tip)
        box.clicked.connect(lambda on: self._set(bit, on))
        return box

    def set_project(self, editor: MapEditor) -> None:
        self._editor = editor

    def load(self, scene: WorldScene, tile: int) -> None:
        self._scene, self.tile = scene, tile
        world, worlds = scene.map.world, self._editor.worlds
        count = scene.map.layer1.count(tile)
        name = WORLDS[world].lower()
        used = f"It is used {count:,} times." if count != 1 else "It is used once."
        self.head.show_tile(scene, tile, f"Changes here affect the whole {name}. {used}")
        for number, page in enumerate(self._travel):
            page.setVisible(number == world)
        raw = scene.flags[tile].raw
        bits = raw[0] | raw[1] << 8
        for bit, box in self.boxes[world].items():
            box.setChecked(bool(bits >> bit & 1))
        background = worlds.background(world, tile)
        self.background.setCurrentIndex(background if background < len(BACKGROUNDS) else -1)
        corners = bytes(worlds.corners(world, tile))
        self.technical.set_rows(
            (
                ("Tile", f"{tile} (${tile:02X})"),
                ("Properties", raw.hex(" ").upper()),
                ("Corners", corners.hex(" ").upper()),
            )
        )

    def _set(self, bit: int, on: bool) -> None:
        world, tile = self._scene.map.world, self.tile
        self._apply(lambda: self._editor.worlds.set_tile_flag(world, tile, bit, on))

    def _set_background(self, background: int) -> None:
        world, tile = self._scene.map.world, self.tile
        if background != self._editor.worlds.background(world, tile):
            self._apply(lambda: self._editor.worlds.set_background(world, tile, background))
