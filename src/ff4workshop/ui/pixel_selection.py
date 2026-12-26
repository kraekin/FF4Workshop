"""The selected part of a picture: moving, copying, flipping and turning it."""

from collections.abc import Callable, Sequence
from dataclasses import replace

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

from ff4workshop.model.pictures import SIDE
from ff4workshop.services.pictures import shapes
from ff4workshop.services.pictures.drawing import Drawing, Place, State
from ff4workshop.services.pictures.patches import Lift, Patch, copy, erase, lift
from ff4workshop.services.pictures.shapes import Box, around, tile_at, tiles_in
from ff4workshop.ui.pixel_canvas import PixelCanvas


def keys() -> Qt.KeyboardModifier:
    return QApplication.keyboardModifiers()


def shift() -> bool:
    return bool(keys() & Qt.KeyboardModifier.ShiftModifier)


def ctrl() -> bool:
    return bool(keys() & Qt.KeyboardModifier.ControlModifier)


class SelectionTools(QObject):
    changed = Signal()
    """The tool or the selection is different."""
    drawn = Signal(str, object)
    """A stroke is finished: its name, and what makes it one step with the last one or None."""
    copied = Signal(object)

    def __init__(self, canvas: PixelCanvas) -> None:
        super().__init__(canvas)
        self._canvas = canvas
        self.selection: Box | None = None
        self.by_tiles = False
        """Select only whole tiles of 8 by 8 pixels, and move them in such steps."""
        self.tiles: frozenset[Place] | None = None
        """The corners of the selected tiles, or None if everything in the box is selected."""
        self._kept: frozenset[Place] = frozenset()
        """Tiles that stay selected while more are added."""
        self._drawing: Drawing | None = None
        self._values: Sequence[int] = ()
        self._split = self.locked = False
        """Locked: the picture is only for looking."""
        self._base: State | None = None
        """The pieces as they were when the stroke began."""
        self._start: Place = (0, 0)
        self._selecting = self._placing = False
        """After copying, a click moves a box of that size instead of selecting."""
        self._clip: Patch | None = None
        self._lift: Lift | None = None
        self._grab: tuple[Place, Place] | None = None
        """While moving: where the mouse took hold, and where the selection was."""
        self._held: Lift | None = None
        """The part as it was before the mouse took hold of it."""
        self._nudges = 0
        self.see_through = True
        """See-through pixels of a moved part show what is behind it, instead of making holes."""

    def take_select_tool(self) -> None:
        raise NotImplementedError

    def cancel(self) -> None:
        raise NotImplementedError

    @property
    def has_picture(self) -> bool:
        return self._drawing is not None

    @property
    def can_draw(self) -> bool:
        return self.has_picture and not self.locked

    @property
    def whole(self) -> Box:
        picture = self._drawing.picture
        return 0, 0, picture.width, picture.height

    @property
    def is_busy(self) -> bool:
        return self._base is not None

    def _finish(self, name: str, merge: object = None) -> None:
        self._base = None
        self.drawn.emit(name, merge)

    def _select(
        self, box: Box | None, keep: bool = False, tiles: frozenset[Place] | None = None
    ) -> None:
        """Keep the lifted part only if it is the one that is selected."""
        if not keep:
            self._lift = None
            self._nudges += 1
        self.selection = box
        self.tiles = (tiles or tiles_in(box)) if box and self.by_tiles else None
        self._canvas.show_selection(box, self.tiles)
        self.changed.emit()

    def _select_tiles(self, tiles: frozenset[Place]) -> None:
        self._select(around(tiles) if tiles else None, tiles=tiles)

    def select_all(self) -> None:
        self.take_select_tool()
        self._placing = False
        self._select(self.whole)

    def deselect(self) -> None:
        self._placing = False
        self._select(None)

    def escape(self) -> bool:
        """Take back what is going on, or else let the selection go. False if there is nothing."""
        if self._base is not None or self._grab is not None:
            self.cancel()
            return True
        if self.selection is None and not self._placing:
            return False
        self.deselect()
        return True

    # Moving

    def _dragged_box(self, at: Place) -> Box | None:
        """Ctrl takes whole pieces of 8 by 8 pixels."""
        width, height = self.whole[2:]
        inside = [(min(max(x, 0), width - 1), min(max(y, 0), height - 1))
                  for x, y in (self._start, at)]  # fmt: skip
        box = shapes.between(*inside)
        if ctrl() and not self.by_tiles:
            left, top = box[0] // SIDE * SIDE, box[1] // SIDE * SIDE
            right, bottom = -(-(box[0] + box[2]) // SIDE), -(-(box[1] + box[3]) // SIDE)
            box = left, top, right * SIDE - left, bottom * SIDE - top
        return box

    def _press_select(self, at: Place) -> None:
        self._start = at
        if self.by_tiles:
            self._press_tile(at)
            return
        box = self.selection
        if box and box[0] <= at[0] < box[0] + box[2] and box[1] <= at[1] < box[1] + box[3]:
            self._grab = at, box[:2]
            return
        self._selecting = True
        self._select(self._place_for(at) if self._placing and self._clip else None)

    def _press_tile(self, at: Place) -> None:
        """A click takes one tile, and Ctrl adds it to the others or takes it away."""
        now, tile = self.tiles or frozenset(), tile_at(at)
        inside, adding = self._drawing.picture.has(*at), ctrl()
        if tile in now and not adding:
            self._grab = at, self.selection[:2]
            return
        self._selecting, self._kept = True, now if adding else frozenset()
        if adding:
            self._placing = False
            self._select_tiles(now ^ {tile} if inside else now)
        elif self._placing and self._clip:
            box = self._place_for(at)
            self._select(box, tiles=self._clip.tiles(*box[:2]))
        else:
            self._select_tiles(frozenset({tile}) if inside else frozenset())

    def _select_to(self, at: Place) -> None:
        """The mouse is dragged to a pixel."""
        self._placing, box = False, self._dragged_box(at)
        if self.by_tiles:
            self._select_tiles(self._kept | tiles_in(box))
        else:
            self._select(box)

    def _click_selected(self) -> None:
        """The mouse went down and up on a selected part. Of several tiles, one stays."""
        if self.by_tiles and len(self.tiles) > 1:
            self._select_tiles(frozenset({tile_at(self._start)}))

    def _move_back(self, corner: Place) -> None:
        """The selection goes back to where it was before the mouse took hold of it."""
        x, y, width, height = self.selection
        across, down = corner[0] - x, corner[1] - y
        tiles = frozenset((a + across, b + down) for a, b in self.tiles or ())
        self._lift = self._held
        self._select((*corner, width, height), keep=True, tiles=tiles)

    def _snapped(self, at: Place) -> Place:
        return tile_at(at) if self.by_tiles else at

    def _place_for(self, at: Place) -> Box:
        """A box for the copied part. It stays inside the picture if it fits."""
        _, _, width, height = self.whole
        size = min(self._clip.width, width), min(self._clip.height, height)
        x, y = min(max(at[0], 0), width - size[0]), min(max(at[1], 0), height - size[1])
        return *self._snapped((x, y)), *size

    def _lifted(self) -> Lift:
        """The selected part, and what is below it."""
        if self._lift is None:
            part = lift(self._drawing, self._values, self.selection, self.tiles)
            self._lift = replace(part, see_through=self.see_through)
        return self._lift

    def _move(self, at: Place) -> None:
        start, corner = self._grab
        if self._base is None:
            self._held = self._lift
            self._base, part = self._drawing.keep(), self._lifted()
            if ctrl():
                # The part stays where it is, and a copy of it moves.
                self._lift = replace(part, below=self._base)
        start, at = self._snapped(start), self._snapped(at)
        self._put_lift(corner[0] + at[0] - start[0], corner[1] + at[1] - start[1])

    def _put_lift(self, x: int, y: int) -> None:
        x, y = self._snapped((x, y))
        self._lift = self._lift.moved(x, y)
        self._lift.put(self._drawing, self._values, x, y)
        self._select(self._lift.box, keep=True, tiles=self._lift.patch.tiles(x, y))
        self._canvas.redraw()

    def nudge(self, across: int, down: int) -> None:
        """Move the selected part with the arrow keys."""
        if self.selection is None or self.is_busy:
            return
        x, y = self._lifted().box[:2]
        step = SIDE if self.by_tiles else 1
        self._put_lift(x + across * step, y + down * step)
        self._finish("Move a part", ("nudge", self._nudges))

    def set_see_through(self, on: bool) -> None:
        """A part that is still loose changes at once."""
        self.see_through = on
        if self._lift is not None and self.selection is not None and not self.is_busy:
            self._lift = replace(self._lift, see_through=on)
            self._put_lift(*self._lift.box[:2])
            self._finish("Move a part")

    # Copying

    def selected(self) -> Patch | None:
        if self.selection is None:
            return None
        if self._lift:
            return self._lift.patch
        return copy(self._drawing, self._values, self.selection, self.tiles)

    def copy(self) -> None:
        patch = self.selected()
        if patch:
            self._clip, self._placing = patch, True
            self.copied.emit(patch)

    def cut(self) -> None:
        self.copy()
        self.delete("Cut a part")

    def delete(self, name: str = "Erase a part") -> None:
        if self.selection is None or self.is_busy:
            return
        if self._lift:
            self._drawing.go_back(self._lift.below)
        else:
            erase(self._drawing, self.selection, self.tiles)
        self._lift = None
        self._canvas.redraw()
        self._finish(name)

    def paste(self, patch: Patch, corner: Place, by_number: bool = False) -> None:
        """Put a part where the selection is, or else at the corner. It can then be moved."""
        self.cancel()
        if self.selection:
            corner = self.selection[:2]
        self.take_select_tool()
        self._clip, self._placing = patch, True
        x, y, *_ = self._place_for(corner)
        box = x, y, patch.width, patch.height
        self._lift = Lift(patch, self._drawing.keep(), box, by_number, self.see_through)
        self._put_lift(x, y)
        self._finish("Paste a part")

    # Turning

    def why_not_turn(self, quarter: bool) -> str:
        """Empty if there is something to flip or turn."""
        if self._drawing is None:
            return "There is no picture"
        if self.locked:
            return "This view is only for looking"
        if self.selection is None:
            if self._split:
                return "Select a part first, or work on one at a time"
            if quarter and self.whole[2] != self.whole[3]:
                return "Select a part first. The whole picture would not fit"
        return ""

    def flip(self, sideways: bool) -> None:
        name = "Flip left to right" if sideways else "Flip upside down"
        self._change(lambda patch: patch.flipped(sideways), name)

    def turn(self) -> None:
        self._change(Patch.turned, "Turn a part")

    def _change(self, how: Callable[[Patch], Patch], name: str) -> None:
        self.cancel()
        whole = self.selection is None
        if whole:
            self.selection = self.whole
        old = self._lifted()
        x, y, width, height = old.box
        self._lift = replace(old, patch=how(old.patch))
        new = self._lift.patch
        # It turns around its middle.
        self._put_lift(x + (width - new.width) // 2, y + (height - new.height) // 2)
        if whole:
            self._select(None)
        self._finish(name)
