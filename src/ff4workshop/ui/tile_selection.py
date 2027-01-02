"""The Select tool: choosing an area of tiles, and copying, moving and clearing it."""

from itertools import count

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ff4workshop.errors import WorkshopError
from ff4workshop.services import painting
from ff4workshop.services.carrying import Carried, kept_on, without
from ff4workshop.services.map_areas import Area
from ff4workshop.services.painting import Layers, Pattern
from ff4workshop.ui.tools import Tool

_PLACE = "Click where they should go. With Shift you can put them down several times. Esc stops."


class TileSelection:
    """A part of Painter. It uses the painter's canvas, scene and editor."""

    def __init__(self) -> None:
        self.selection: Area | None = None
        self.clipboard: Pattern | None = None
        self._clipboard_keys: tuple[int, ...] = ()
        """The tilesets that the copied tiles belong to."""
        self._agreed: set[tuple[int, ...]] = set()
        """Other tilesets that the user wants to paste them into anyway."""
        self.placing = False
        """Whether the copied tiles follow the mouse, so that a click puts them down."""
        self._pasted: Area | None = None
        """Where tiles were copied from or put down last."""
        self._selecting = False
        self._held = False
        """The mouse went down inside the selected area."""
        self._carried: Carried | None = None
        self._carrying = self._copying = False
        self._carries = count()
        self._carry_number = 0

    # Selecting

    def select(self, area: Area | None) -> None:
        self.selection = area
        self._canvas.set_selection(area)
        self._refresh()

    def deselect(self) -> None:
        self._selecting = self.placing = False
        self.select(None)

    def select_all(self) -> None:
        if not self.usable:
            return
        self.set_tool(Tool.SELECT)
        self.placing = False
        self.select((0, 0, *self._grid))

    @property
    def has_block(self) -> bool:
        """Whether more than one tile is selected, so that dragging moves them."""
        return self.selection is not None and self.selection[2:] != (1, 1)

    def _is_inside(self, x: int, y: int) -> bool:
        if not self.has_block:
            return False
        left, top, width, height = self.selection
        return left <= x < left + width and top <= y < top + height

    # Mouse

    def _press_select(self, x: int, y: int, keys: Qt.KeyboardModifier) -> None:
        self._selecting = True
        self._held = not self.placing and self._is_inside(x, y)
        self._copying = bool(keys & Qt.KeyboardModifier.ControlModifier)
        if not self._held and not self.placing:
            self.select((x, y, 1, 1))
            self._choose(x, y)

    def _drag_select(self, x: int, y: int) -> None:
        if self._held:
            self._carry(x, y)
            return
        self.placing = False
        self.select(painting.between(self._start, (x, y), self._grid))

    def _release_select(self) -> None:
        if not self._selecting:
            return
        self._selecting = False
        if self._carrying:
            self._put_down("Copy tiles" if self._copying else "Move tiles")
        elif self.placing:
            again = QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier
            self._paste_at(*self._start)
            self.placing = bool(again)
            self._refresh()
        elif self._held:
            self.select((*self._start, 1, 1))
            self._choose(*self._start)
        self._held = False

    # Moving

    def _lift(self, leave: bool) -> Carried | None:
        """Take the selected tiles off the map, or go on with those that were moved last."""
        now, known, pattern = self._layers(), self._carried, self.selected_pattern()
        if pattern is None:
            return None
        same = known and (known.area, known.active, known.pattern) == (
            self.selection, self.active, pattern,
        )  # fmt: skip
        if same and known.shown == now and not leave:
            return known
        under = now if leave else self._cleared(now, pattern)
        self._carry_number = next(self._carries)
        self._carried = Carried(pattern, self.active, under, now, self.selection)
        return self._carried

    def _may_change(self, pattern: Pattern) -> tuple[bool, bool]:
        """Whether the layers of a block may change, and whether the user had to be asked."""
        asked = False
        for layer in self._targets(pattern):
            allowed, had_to_ask = self._may_edit(layer)
            asked = asked or had_to_ask
            if not allowed:
                return False, asked
        return True, asked

    def _carry(self, x: int, y: int) -> None:
        """Show the selected tiles in another place while the mouse drags them."""
        if not self._carrying:
            pattern = self.selected_pattern()
            if pattern is None:
                return
            allowed, asked = self._may_change(pattern)
            if not allowed or asked:
                # The question took the mouse, so the drag ends here.
                self._selecting = self._held = False
                if allowed:
                    self.hint.emit("Now drag the tiles to where they should go")
                return
            self._lift(self._copying)
            self._carrying = True
            self._from = self.selection[0] - self._start[0], self.selection[1] - self._start[1]
        layers, area = self._carried.at(x + self._from[0], y + self._from[1], self._grid)
        self._put(layers)
        self.select(area)

    def _put_back(self) -> None:
        """Stop a drag without changing anything."""
        if self._carrying:
            self._carrying = False
            self._put(self._carried.shown)
            self.select(self._carried.area)

    def _put_down(self, name: str) -> None:
        self._carrying = False
        layers, area = self._carried.at(*self.selection[:2], self._grid)
        self._store(layers, area, name)

    def _store(self, layers: Layers, area: Area, name: str, merge: object = None) -> None:
        carried, before = self._carried, self._carried.shown
        carried.put_down(layers, area)
        self._pasted = area
        self.select(area)
        if not self._change(before, layers, name, merge):
            self._put(before)
            carried.find(before)
            self.select(carried.area)

    def nudge(self, across: int, down: int) -> bool:
        """Move the selected tiles by one. False if there are none."""
        if self.tool is not Tool.SELECT or not self.has_block or not self.usable:
            return False
        pattern = self.selected_pattern()
        if self._selecting or pattern is None or not self._may_change(pattern)[0]:
            return True
        carried = self._lift(False)
        layers, area = carried.at(self.selection[0] + across, self.selection[1] + down, self._grid)
        if area != self.selection:
            self._store(layers, area, "Move tiles", ("nudge", self._carry_number))
        return True

    def follow_undo(self) -> None:
        """Select tiles that were moved where they are after undo or redo."""
        known = self._carried
        if known and self.selection == known.area and self.usable:
            if known.find(self._layers()):
                self.select(known.area)

    # Clearing

    def _cleared(self, layers: Layers, pattern: Pattern) -> Layers:
        flags = self._scene.flags
        never = {tile for tile, flag in enumerate(flags) if flag.trigger or flag.exit}
        targets = self._targets(pattern)
        return without(layers, self.selection, targets, self._scene.map, never)

    def clear(self, name: str = "Clear tiles") -> bool:
        """Fill the selected area with the tile that is most common around it."""
        pattern = self.selected_pattern()
        if pattern is None or not self._may_change(pattern)[0]:
            return False
        before = self._layers()
        done = self._change(before, self._cleared(before, pattern), name)
        if done and not self.placing:
            self.hint.emit("Filled with the tile that is most common around it")
        return done

    def cut(self) -> None:
        if self.selected_pattern() is None:
            return
        self.copy()
        if not self.clear("Cut tiles"):
            self.placing = False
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
            self.clipboard, self._clipboard_keys = pattern, self._scene.stamp_keys
            self._agreed.clear()
            self._pasted = self.selection
            self._place(f"Copied {pattern.width} by {pattern.height} tiles. ")

    def _place(self, before: str = "") -> None:
        """Let the copied tiles follow the mouse."""
        self.placing = self.tool is Tool.SELECT
        self._refresh()
        self.hint.emit(before + _PLACE)

    @property
    def pastes_in_place(self) -> bool:
        """Whether pasting fills the area that was selected for it."""
        chosen = self.selection is not None and self.selection != self._pasted
        return self.tool is Tool.SELECT and chosen and not self.placing

    def paste(self) -> None:
        if not self.clipboard or not self.usable:
            return
        if self.tool is not Tool.SELECT:
            if self._tiles_fit():
                self.set_tool(Tool.PENCIL)
                self.set_pattern(self.clipboard)
        elif self.placing and self._canvas.hovered_cell:
            self._paste_at(*self._canvas.hovered_cell)
            self.placing = False
            self._refresh()
        elif self.pastes_in_place:
            self._paste_at(*self.selection[:2])
        else:
            self._place()

    def paste_here(self, x: int, y: int) -> None:
        if self.clipboard and self.usable:
            self.set_tool(Tool.SELECT)
            self._paste_at(x, y)
            self.placing = False
            self._refresh()

    def _tiles_fit(self) -> bool:
        """Whether the copied tiles look the same on this map, or the user does not mind."""
        keys = self._scene.stamp_keys
        if keys in self._agreed or set(keys) & set(self._clipboard_keys):
            return True
        if not self.ask_about_tiles():
            return False
        self._agreed.add(keys)
        return True

    def _paste_at(self, x: int, y: int) -> None:
        self.cancel()
        if not self._tiles_fit() or not self._may_change(self.clipboard)[0]:
            return
        area = kept_on(self._grid, self.clipboard, x, y)
        before = self._layers()
        cells = painting.block(*area, self._grid)
        after = painting.paint(before, self.clipboard, self.active, cells, area[:2], self._grid)
        self._pasted = area
        self.select(area)
        self._change(before, after, "Paste tiles")

    def _change(self, before: Layers, after: Layers, name: str, merge: object = None) -> bool:
        """Store the layers that are different. False if that failed."""
        changed = {layer: tiles for layer, tiles in after.items() if tiles != before[layer]}
        if not changed:
            return True
        try:
            self.editor.set_layers(self._scene.map.number, changed, name, merge)
        except WorkshopError as error:
            self.failed.emit(str(error))
            return False
        self.edited.emit()
        return True
