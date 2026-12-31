"""What the mouse does on a picture: the drawing tools, and the part that is selected."""

from collections.abc import Callable, Iterable, Sequence
from enum import Enum

from PySide6.QtCore import Qt, Signal

from ff4workshop.model.pictures import SIDE
from ff4workshop.services.pictures import shapes
from ff4workshop.services.pictures.drawing import Drawing, Place
from ff4workshop.services.pictures.shapes import Box
from ff4workshop.ui.pixel_canvas import Ghost, PixelCanvas
from ff4workshop.ui.pixel_selection import SelectionTools, keys, shift


class Tool(Enum):
    SELECT = "Select"
    PENCIL = "Pencil"
    ERASER = "Eraser"
    LINE = "Line"
    RECTANGLE = "Rectangle"
    ELLIPSE = "Ellipse"
    FILL = "Fill"
    REPLACE = "Replace a colour"
    PICK = "Pick"
    ROW = "Colour row"


BRUSHES = (Tool.PENCIL, Tool.ERASER, Tool.LINE, Tool.RECTANGLE, Tool.ELLIPSE)
"""The tools that have a size."""
_SHAPED = (Tool.LINE, Tool.RECTANGLE, Tool.ELLIPSE)


class PixelTools(SelectionTools):
    picked = Signal(int, int)
    """The row and number of a colour that was chosen in the picture."""
    row_used = Signal(int)
    """The row of colours that a stroke began in."""
    row_wanted = Signal(int, int)
    """The piece at a pixel should get the row of the chosen colour."""
    open_wanted = Signal(int, int)
    """A click on a picture that is only for looking."""
    blocked = Signal(str)
    """Why nothing can be drawn there."""

    def __init__(self, canvas: PixelCanvas) -> None:
        super().__init__(canvas)
        self.tool = Tool.PENCIL
        self._before_pick = Tool.PENCIL
        self.colour, self.row, self.size = 1, 0, 1
        """The chosen colour, as its number in a row and the row."""
        self.takes_row = False
        """Whether empty pieces get the row of the chosen colour when they are drawn on."""
        self.filled = self.sideways = self.down = False
        """Filled shapes, and drawing mirrored to the other side."""
        self._regions: Callable[[Place], Box | None] = lambda _: None
        self._last: Place = (0, 0)
        self._path: set[Place] = set()
        canvas.pressed.connect(lambda x, y: self.press((x, y)))
        canvas.dragged.connect(lambda x, y: self.drag((x, y)))
        canvas.released.connect(self.release)
        canvas.pick_wanted.connect(lambda x, y: self.pick((x, y)))
        canvas.hovered.connect(self._show_ghost)
        canvas.keyed.connect(self.nudge)

    # State

    def load(
        self, drawing: Drawing | None, values: Sequence[int],
        regions: Callable[[Place], Box | None], split: bool, same: bool, locked: bool = False,
    ) -> None:  # fmt: skip
        """Work on a picture. Split says that it has several poses or tiles, and regions finds
        the one at a pixel. Same keeps the selection, because only the last stroke changed it."""
        self._base = self._grab = None
        self._selecting = False
        self._drawing, self._values, self._regions = drawing, values, regions
        self._split, self.locked = split, locked
        if not same:
            self._select(None)

    def use_colours(self, values: Sequence[int]) -> None:
        self._values = values
        self._lift = None

    def take_select_tool(self) -> None:
        self.set_tool(Tool.SELECT)

    def set_tool(self, tool: Tool) -> None:
        self.cancel()
        if tool is Tool.PICK and self.tool is not Tool.PICK:
            self._before_pick = self.tool
        if tool is not Tool.SELECT:
            self._select(None)
        self.tool = tool
        self._canvas.show_ghost(Ghost())
        self.changed.emit()

    @property
    def may_open(self) -> bool:
        """Whether a double click opens a pose. With the pencil, it is only two quick dots."""
        return self.tool is Tool.SELECT and not self.locked

    # Mouse

    def press(self, at: Place) -> None:
        if self.tool is Tool.PICK or keys() & Qt.KeyboardModifier.AltModifier:
            self.pick(at)
            return
        if self.locked:
            self.open_wanted.emit(*at)
            return
        if self.tool is Tool.SELECT:
            self._press_select(at)
            return
        if self.tool is Tool.ROW:
            self.row_wanted.emit(*at)
            return
        found = self._drawing
        if why := self._why_not(at):
            self.blocked.emit(why)
            return
        self._take_row(at)
        self._base = found.keep()
        self._start = self._last = at
        self._path = set()
        self._canvas.show_ghost(Ghost())
        row = found.row_at(*at)
        if row is not None and self.tool not in (Tool.ERASER, Tool.REPLACE):
            self.row_used.emit(row)
        if self.tool is Tool.FILL:
            self._paint(self._filled_area(at))
        elif self.tool is Tool.REPLACE:
            self._paint(self._same_colour(at))
        else:
            self._stroke(at)

    def row_for(self, at: Place) -> int | None:
        """The row of colours that a stroke has at a pixel."""
        found = self._drawing
        index = found.cell_at(*at)
        if index is None:
            return None
        free = self.takes_row and self.tool not in (Tool.ERASER, Tool.REPLACE)
        return self.row if free and found.is_empty(index) else found.row_at(*at)

    def _take_row(self, at: Place) -> None:
        """All empty pieces get the row that a stroke begins in, so that it can go on there."""
        found, row = self._drawing, self.row_for(at)
        if self.takes_row and self._number and row is not None:
            found.give_row([i for i in range(len(found.picture.cells)) if found.is_empty(i)], row)

    def _why_not(self, at: Place) -> str:
        """Empty if the piece at a pixel can have the colour."""
        found = self._drawing
        index = found.cell_at(*at)
        if index is None:
            return ""
        if not found.can_change(*at):
            return "This piece cannot be changed, because it is not part of the graphics."
        most = found.picture.size_of(found.picture.cells[index])
        if self._number >= most:
            return f"This piece can only have the first {most} colours of its row."
        return ""

    @property
    def _number(self) -> int:
        return 0 if self.tool is Tool.ERASER else self.colour

    def drag(self, at: Place) -> None:
        if self._grab is not None:
            self._move(at)
        elif self._selecting:
            self._select_to(at)
        elif self._base is not None and self.tool in BRUSHES:
            self._stroke(at)

    def release(self) -> None:
        self._selecting = False
        if self._grab is not None:
            self._grab = None
            if self._base is not None:
                self._finish("Move a part")
            else:
                self._click_selected()
        elif self._base is not None:
            self._finish(self.tool.value if self.tool is not Tool.PENCIL else "Draw")

    def cancel(self) -> None:
        """Take back a stroke that is not finished."""
        self._selecting = False
        self._canvas.forget_press()
        if self._grab is not None:
            _, corner = self._grab
            self._grab = None
            if self._base is not None and self.selection:
                self._move_back(corner)
        if self._base is not None:
            base, self._base = self._base, None
            if self._drawing.go_back(base):
                self._canvas.redraw()

    # Drawing

    def _stroke(self, at: Place) -> None:
        if self.tool in _SHAPED:
            self._drawing.go_back(self._base)
            self._path = set()
            self._paint(self._shape(self._start, at))
            self._canvas.redraw()
        else:
            self._paint(shapes.line(self._last, at))
        self._last = at

    def _shape(self, start: Place, end: Place) -> Iterable[Place]:
        if self.tool is Tool.LINE:
            return shapes.line(start, shapes.straight(start, end) if shift() else end)
        box = shapes.between(start, shapes.square(start, end) if shift() else end)
        make = shapes.rectangle if self.tool is Tool.RECTANGLE else shapes.ellipse
        return make(box, self.filled, self._reach())

    def _reach(self) -> Box:
        """How far from the picture a shape can still leave something in it."""
        _, _, width, height = self.whole
        across = self.size + (width if self.sideways else 0)
        down = self.size + (height if self.down else 0)
        return -across, -down, width + 2 * across, height + 2 * down

    def _covered(self, places: Iterable[Place]) -> set[Place]:
        """With the size of the brush, and the other side of what is drawn mirrored."""
        if self.tool not in BRUSHES:
            return set(places)
        return self._mirrored(shapes.brush(places, self.size))

    def _mirrored(self, places: Iterable[Place]) -> set[Place]:
        box = self._regions(self._start) or self.whole
        return shapes.mirrored(places, box, self.sideways, self.down)

    def _paint(self, places: Iterable[Place]) -> None:
        new = self._covered(places) - self._path
        self._path |= new
        colour = self._number
        if self._drawing.paint((x, y, colour) for x, y in new):
            self._canvas.redraw()

    def _filled_area(self, at: Place) -> list[Place]:
        """Everything connected of the same colour, inside the pose or tile."""
        cells = self._cells_of(self._regions(at))
        return [
            place for start in self._mirrored([at]) for place in self._drawing.area(*start, cells)
        ]

    def _cells_of(self, box: Box | None) -> set[int] | None:
        if box is None:
            return None
        columns, (x, y, width, height) = self._drawing.picture.columns, box
        return {
            row * columns + column
            for row in range(y // SIDE, (y + height) // SIDE)
            for column in range(x // SIDE, (x + width) // SIDE)
        }

    def _same_colour(self, at: Place) -> list[Place]:
        found = self._drawing
        if found.cell_at(*at) is None:
            return []
        wanted = found.row_at(*at), found.colour_at(*at)
        return [
            place for place in shapes.inside(self.whole)
            if (found.row_at(*place), found.colour_at(*place)) == wanted
        ]  # fmt: skip

    def pick(self, at: Place) -> None:
        colour = self._drawing.colour_at(*at) if self._drawing else None
        if colour is None:
            return
        self.picked.emit(self._drawing.row_at(*at), colour)
        if self.tool is Tool.PICK:
            back = self._before_pick
            self.set_tool(Tool.PENCIL if back is Tool.SELECT else back)

    def _show_ghost(self, at: Place | None) -> None:
        """Show what a click would draw, in the colours that the piece there has."""
        idle = at is None or self._base is not None or not self.can_draw
        if idle or self.tool not in BRUSHES:
            self._canvas.show_ghost(Ghost())
            return
        self._start = at
        pixels, found = frozenset(self._covered([at])), self._drawing
        size, colours = found.picture.row_size, {}
        for place in pixels:
            row = self.row_for(place)
            if row is None or self._why_not(place):
                colours[place] = None
            elif self.tool is Tool.ERASER or not self.colour:
                colours[place] = 0 if found.picture.is_clear(row, 0) else row * size
            else:
                colours[place] = row * size + self.colour
        near = shapes.brush([at], self.size)
        self._canvas.show_ghost(Ghost(near, {p: c for p, c in colours.items() if p in near}))
