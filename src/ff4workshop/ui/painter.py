"""The drawing tools: what the mouse does on the map in Tiles mode."""

from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

from ff4workshop.errors import WorkshopError
from ff4workshop.model.maps import FIELD, Grid
from ff4workshop.services import painting, room_styles
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.painting import LAYER1, Layers, Pattern
from ff4workshop.services.scene import Scene
from ff4workshop.services.stamps import Stamp
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_picture import pattern_image
from ff4workshop.ui.tile_selection import TileSelection
from ff4workshop.ui.tools import Tool

_NAMES = {
    Tool.FILL: "Fill tiles", Tool.RECTANGLE: "Paint rectangle", Tool.ROOM: "Paint room",
}  # fmt: skip
_MOST_SHOWN = 4096
"""Bigger brushes are only outlined, because a picture of them would be too large."""


class Painter(QObject, TileSelection):
    changed = Signal()
    """The tool, layer, tiles or selection is different."""
    edited = Signal()
    """The project has changed."""
    picked = Signal(int)
    """A single tile was chosen on the map."""
    failed = Signal(str)
    hint = Signal(str)
    """What to do next, for the status bar."""

    def __init__(self, canvas: MapCanvas, may_edit: Callable[[int], tuple[bool, bool]]) -> None:
        """may_edit says whether a layer may change, and whether it had to ask the user."""
        QObject.__init__(self, canvas)
        TileSelection.__init__(self)
        self._canvas = canvas
        self._may_edit = may_edit
        self.ask_about_tiles: Callable[[], bool] = lambda: True
        """Asks before tiles are pasted into a map that would show others for them."""
        self.editor: MapEditor | None = None
        self._scene: Scene | WorldScene | None = None
        self.tool = Tool.SELECT
        self._before_pick = Tool.PENCIL
        self.layer = LAYER1
        self.both = False
        self.pattern = Pattern.single(0)
        self.room: Stamp | None = None
        """What the Room tool draws."""
        self._base: Layers | None = None
        """The layers as they were when the stroke began."""
        self._start = self._last = (0, 0)
        self._cells: set[int] = set()

    # State

    def load(self, editor: MapEditor, scene: Scene | WorldScene) -> None:
        """Work on a scene. A changed scene of the same map keeps the selection."""
        same = self._scene is not None and self._scene.map.number == scene.map.number
        self.editor, self._scene = editor, scene
        self._base, self._selecting, self._carrying = None, False, False
        if not same:
            self._carried = self._pasted = None
        self.select(self.selection if same and self.usable else None)

    @property
    def usable(self) -> bool:
        """False for a map number without a map."""
        return self._scene is not None and self._scene.map.layer1 is not None

    @property
    def _grid(self) -> Grid:
        return self._scene.map.grid if self._scene else FIELD

    @property
    def on_world(self) -> bool:
        return bool(self._scene and self._scene.map.world is not None)

    @property
    def one_layer(self) -> bool:
        """World maps only have the first layer, and so do a few others."""
        return self.usable and self._scene.map.layer2 is None

    @property
    def active(self) -> int:
        """The layer that is painted on."""
        return LAYER1 if self.one_layer else self.layer

    def _targets(self, pattern: Pattern) -> list[int]:
        targets = pattern.targets(self.active)
        return sorted(targets & {LAYER1} if self.one_layer else targets)

    def _stays(self, pattern: Pattern, layer: int) -> bool:
        """Whether a layer is already full of the only tile it would get."""
        layers = dict(pattern.layers)
        tiles, now = layers.get(layer, layers.get(None, b"")), self._scene.layer(layer)
        return now is not None and len(set(tiles)) == 1 and set(now) == set(tiles)

    def set_tool(self, tool: Tool) -> None:
        self.cancel()
        if tool is Tool.PICK and self.tool is not Tool.PICK:
            self._before_pick = self.tool
        if tool is not Tool.SELECT:
            self.placing = False
        self.tool = tool
        self._refresh()

    def set_layer(self, layer: int) -> None:
        self.cancel()
        self.layer = layer
        self._refresh()

    def set_pattern(self, pattern: Pattern) -> None:
        """Choose tiles to paint with. This starts the pencil if nothing would be painted."""
        self.pattern = pattern
        if self.tool in (Tool.SELECT, Tool.PICK):
            self.tool = Tool.PENCIL
            self.placing = False
        self._refresh()

    def set_room(self, room: Stamp) -> None:
        """Choose a room, and begin to draw such rooms."""
        self.room = room
        self.set_tool(Tool.ROOM)

    def _refresh(self) -> None:
        image, size = None, (1, 1)
        pattern = self.pattern if self.tool is Tool.PENCIL else None
        if self.placing:
            pattern = self.clipboard
        if pattern and self.usable:
            size = (pattern.width, pattern.height)
            if size[0] * size[1] <= _MOST_SHOWN:
                image = pattern_image(self._scene, pattern)
        shown = self.placing or self.tool is not Tool.SELECT
        self._canvas.set_brush(image, shown, size, whole=self.placing)
        self.changed.emit()

    # Mouse

    def press(self, x: int, y: int) -> None:
        keys = QApplication.keyboardModifiers()
        self.release()
        self._start = self._last = (x, y)
        if self.tool is Tool.PICK or keys & Qt.KeyboardModifier.AltModifier:
            self._pick(x, y)
            return
        if self.tool is Tool.SELECT:
            self._press_select(x, y, keys)
            return
        if self.tool is Tool.ROOM and self.room is None:
            self.hint.emit("There is no room for this tileset yet. See the Rooms page")
            return
        asked = False
        brush = self.room.pattern if self.tool is Tool.ROOM else self.pattern
        for layer in self._targets(brush):
            if self._stays(brush, layer):
                continue
            allowed, had_to_ask = self._may_edit(layer)
            if not allowed:
                return
            asked = asked or had_to_ask
        self._base = self._layers()
        self._cells = set()
        everywhere = bool(keys & Qt.KeyboardModifier.ShiftModifier)
        if self.tool is Tool.FILL:
            tiles = self._base.get(self.active) or next(iter(self._base.values()))
            self._cells = painting.same_area(tiles, x, y, everywhere, self._grid)
            self._show()
        else:
            self.drag(x, y)
        if asked:
            # The question took the mouse release, so the stroke ends here.
            self.release()

    def drag(self, x: int, y: int) -> None:
        if self._selecting:
            self._drag_select(x, y)
            return
        if self._base is None or self.tool is Tool.FILL:
            return
        if self.tool is Tool.RECTANGLE:
            area = painting.between(self._start, (x, y), self._grid)
            self._cells = painting.block(*area, self._grid)
            self._show(area[:2])
            return
        if self.tool is Tool.ROOM:
            sample, grid = self.room.pattern, self._grid
            left, top, width, height = room_styles.dragged(self._start, (x, y), sample, grid)
            self._cells = painting.block(left, top, width, height, grid)
            self._show((left, top), room_styles.sized(sample, self.room.border, width, height))
            self.hint.emit(f"{width} by {height} tiles")
            return
        size = self.pattern.width, self.pattern.height
        for point in painting.line(self._last, (x, y)):
            corner = painting.snap(point, self._start, self.pattern)
            self._cells |= painting.block(*corner, *size, self._grid)
        self._last = (x, y)
        self._show()

    def release(self) -> None:
        self._release_select()
        if self._base is None:
            return
        base, self._base = self._base, None
        now = self._layers()
        changed = {layer: tiles for layer, tiles in now.items() if tiles != base[layer]}
        if not changed:
            return
        name = _NAMES.get(self.tool, "Paint tiles")
        try:
            self.editor.set_layers(self._scene.map.number, changed, name)
        except WorkshopError as error:
            self._put(base)
            self.failed.emit(str(error))
            return
        self.edited.emit()

    def cancel(self) -> None:
        """Take back a stroke that is not finished."""
        self._selecting = self._held = False
        self._put_back()
        if self._base is not None:
            base, self._base = self._base, None
            self._put(base)

    # Painting

    def _layers(self) -> Layers:
        found = {layer: self._scene.layer(layer) for layer in (0, 1)}
        return {layer: tiles for layer, tiles in found.items() if tiles is not None}

    def _show(self, corner: tuple[int, int] | None = None, pattern: Pattern | None = None) -> None:
        brush, start = pattern or self.pattern, corner or self._start
        self._put(painting.paint(self._base, brush, self.active, self._cells, start, self._grid))

    def _put(self, layers: Layers) -> None:
        for layer, tiles in layers.items():
            now = self._scene.layer(layer)
            if tiles != now:
                self._canvas.paint(layer, painting.differences(now, tiles))

    # Choosing

    def tile_at(self, x: int, y: int) -> int | None:
        tiles = self._scene.layer(self.active) if self._scene else None
        return tiles[self._grid.cell(x, y)] if tiles else None

    def _choose(self, x: int, y: int) -> None:
        tile = self.tile_at(x, y)
        if tile is not None:
            self.pattern = Pattern.single(tile)
            self.changed.emit()
            self.picked.emit(tile)

    def take(self, x: int, y: int) -> None:
        """Choose the tile here, and begin to paint with it. An unfinished stroke ends first."""
        self.release()
        if self.tool is Tool.ROOM:
            self.set_tool(Tool.PENCIL)
        tile = self.tile_at(x, y)
        self.set_pattern(Pattern.single(tile))
        self.picked.emit(tile)

    def _pick(self, x: int, y: int) -> None:
        self._choose(x, y)
        if self.tool is Tool.PICK:
            back = self._before_pick
            self.set_tool(Tool.PENCIL if back is Tool.SELECT else back)
        else:
            self._refresh()

    # Keys

    def escape(self) -> None:
        """Take back an unfinished stroke, or else go back to selecting."""
        if self._base is not None or self._carrying:
            self.cancel()
            return
        self.set_tool(Tool.SELECT)
        self.deselect()
