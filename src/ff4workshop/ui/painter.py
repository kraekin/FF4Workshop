"""The drawing tools: what the mouse does on the map in Tiles mode."""

from collections.abc import Callable
from enum import Enum

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

from ff4workshop.errors import WorkshopError
from ff4workshop.model.maps import FIELD, Grid
from ff4workshop.services import painting
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.painting import LAYER1, Layers, Pattern
from ff4workshop.services.scene import Scene
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_picture import pattern_image

_MOST_SHOWN = 4096
"""Bigger brushes are only outlined, because a picture of them would be too large."""


class Tool(Enum):
    SELECT = "Select"
    PENCIL = "Pencil"
    RECTANGLE = "Rectangle"
    FILL = "Fill"
    PICK = "Pick"


class Painter(QObject):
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
        super().__init__(canvas)
        self._canvas = canvas
        self._may_edit = may_edit
        self.editor: MapEditor | None = None
        self._scene: Scene | WorldScene | None = None
        self.tool = Tool.SELECT
        self._before_pick = Tool.PENCIL
        self.layer = LAYER1
        self.both = False
        self.pattern = Pattern.single(0)
        self.clipboard: Pattern | None = None
        self.selection: tuple[int, int, int, int] | None = None
        self._base: Layers | None = None
        """The layers as they were when the stroke began."""
        self._start = self._last = (0, 0)
        self._cells: set[int] = set()
        self._selecting = False
        self._placing = False
        """After copying, a click with Select moves a box of that size instead of selecting."""

    # State

    def load(self, editor: MapEditor, scene: Scene | WorldScene) -> None:
        """Work on a scene. A changed scene of the same map keeps the selection."""
        same = self._scene is not None and self._scene.map.number == scene.map.number
        self.editor, self._scene = editor, scene
        self._base, self._selecting = None, False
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

    def set_tool(self, tool: Tool) -> None:
        self.cancel()
        if tool is Tool.PICK and self.tool is not Tool.PICK:
            self._before_pick = self.tool
        if tool is not Tool.SELECT:
            self._placing = False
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
            self._placing = False
        self._refresh()

    def select(self, area: tuple[int, int, int, int] | None) -> None:
        self.selection = area
        self._canvas.set_selection(area)
        self._refresh()

    def _refresh(self) -> None:
        image, size = None, (1, 1)
        if self._scene and self._scene.map.layer1 is not None and self.tool is Tool.PENCIL:
            size = (self.pattern.width, self.pattern.height)
            if size[0] * size[1] <= _MOST_SHOWN:
                image = pattern_image(self._scene, self.pattern)
        self._canvas.set_brush(image, self.tool is not Tool.SELECT, size)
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
            self._selecting = True
            self.select(self._paste_area(x, y) if self._placing else (x, y, 1, 1))
            self._choose(x, y)
            return
        asked = False
        for layer in self._targets(self.pattern):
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
            self._placing = False
            self.select(painting.between(self._start, (x, y), self._grid))
        if self._base is None or self.tool is Tool.FILL:
            return
        if self.tool is Tool.RECTANGLE:
            area = painting.between(self._start, (x, y), self._grid)
            self._cells = painting.block(*area, self._grid)
            self._show(area[:2])
            return
        size = self.pattern.width, self.pattern.height
        for point in painting.line(self._last, (x, y)):
            corner = painting.snap(point, self._start, self.pattern)
            self._cells |= painting.block(*corner, *size, self._grid)
        self._last = (x, y)
        self._show()

    def release(self) -> None:
        self._selecting = False
        if self._base is None:
            return
        base, self._base = self._base, None
        now = self._layers()
        changed = {layer: tiles for layer, tiles in now.items() if tiles != base[layer]}
        if not changed:
            return
        name = {Tool.FILL: "Fill tiles", Tool.RECTANGLE: "Paint rectangle"}.get(self.tool)
        try:
            self.editor.set_layers(self._scene.map.number, changed, name or "Paint tiles")
        except WorkshopError as error:
            self._put(base)
            self.failed.emit(str(error))
            return
        self.edited.emit()

    def cancel(self) -> None:
        """Take back a stroke that is not finished."""
        self._selecting = False
        if self._base is not None:
            base, self._base = self._base, None
            self._put(base)

    # Painting

    def _layers(self) -> Layers:
        found = {layer: self._scene.layer(layer) for layer in (0, 1)}
        return {layer: tiles for layer, tiles in found.items() if tiles is not None}

    def _show(self, corner: tuple[int, int] | None = None) -> None:
        start = corner or self._start
        self._put(
            painting.paint(self._base, self.pattern, self.active, self._cells, start, self._grid)
        )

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

    def _pick(self, x: int, y: int) -> None:
        self._choose(x, y)
        if self.tool is Tool.PICK:
            back = self._before_pick
            self.set_tool(Tool.PENCIL if back is Tool.SELECT else back)
        else:
            self._refresh()

    # Copy and paste

    def selected_pattern(self) -> Pattern | None:
        if self.selection is None or not self._scene:
            return None
        layers = self._layers()
        if self.active not in layers:
            return None
        return painting.copy(layers, self.selection, self.active, self.both, self._grid)

    def copy(self) -> None:
        pattern = self.selected_pattern()
        if pattern:
            self.clipboard = pattern
            self._placing = self.tool is Tool.SELECT
            self.changed.emit()
            size = f"{pattern.width} by {pattern.height}"
            self.hint.emit(f"Copied {size} tiles. Click where they should go, then paste (Ctrl+V)")

    @property
    def pastes_in_place(self) -> bool:
        """Whether pasting fills the selected area, or else gives the pencil the tiles."""
        return self.tool is Tool.SELECT and self.selection is not None

    def paste(self) -> None:
        if not self.clipboard or not self.usable:
            return
        if self.pastes_in_place:
            self._paste_at(*self.selection[:2])
        else:
            self.set_tool(Tool.PENCIL)
            self.set_pattern(self.clipboard)

    def _paste_area(self, x: int, y: int) -> tuple[int, int, int, int]:
        """Where the copied tiles go for a click. They stay whole, unless the map is smaller."""
        grid = self._grid
        width = min(self.clipboard.width, grid.width)
        height = min(self.clipboard.height, grid.height)
        return min(x, grid.width - width), min(y, grid.height - height), width, height

    def _paste_at(self, x: int, y: int) -> None:
        self.cancel()
        for layer in self._targets(self.clipboard):
            if not self._may_edit(layer)[0]:
                return
        area = self._paste_area(x, y)
        before = self._layers()
        cells = painting.block(*area, self._grid)
        after = painting.paint(before, self.clipboard, self.active, cells, area[:2], self._grid)
        self._placing = True
        self.select(area)
        changed = {layer: tiles for layer, tiles in after.items() if tiles != before[layer]}
        if not changed:
            return
        try:
            self.editor.set_layers(self._scene.map.number, changed, "Paste tiles")
        except WorkshopError as error:
            self.failed.emit(str(error))
            return
        self.edited.emit()

    def deselect(self) -> None:
        self._selecting = self._placing = False
        self.select(None)

    def select_all(self) -> None:
        if not self.usable:
            return
        self.set_tool(Tool.SELECT)
        self._placing = False
        self.select((0, 0, *self._grid))

    def escape(self) -> None:
        """Take back an unfinished stroke, or else go back to selecting."""
        if self._base is not None:
            self.cancel()
            return
        self.set_tool(Tool.SELECT)
        self.deselect()
