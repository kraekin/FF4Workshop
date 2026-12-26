"""Which pixels a line, a box or a brush covers."""

from collections.abc import Collection, Iterable

from ff4workshop.model.pictures import SIDE
from ff4workshop.services.pictures.drawing import Place

Box = tuple[int, int, int, int]
"""x, y, width, height, in pixels."""


def line(start: Place, end: Place) -> list[Place]:
    """Every pixel between two, so that a fast stroke has no gaps."""
    (x, y), (x2, y2) = start, end
    steps = max(abs(x2 - x), abs(y2 - y), 1)
    return [
        (x + round((x2 - x) * i / steps), y + round((y2 - y) * i / steps)) for i in range(steps + 1)
    ]


def tile_at(at: Place) -> Place:
    """The corner of the 8 by 8 tile that a pixel is in."""
    return at[0] // SIDE * SIDE, at[1] // SIDE * SIDE


def tiles_in(box: Box) -> frozenset[Place]:
    """The corners of all tiles that a box touches."""
    left, top = tile_at(box[:2])
    columns, rows = range(left, box[0] + box[2], SIDE), range(top, box[1] + box[3], SIDE)
    return frozenset((x, y) for y in rows for x in columns)


def around(tiles: Collection[Place]) -> Box:
    """The smallest box with all of these tiles."""
    across, down = zip(*tiles, strict=True)
    left, top = min(across), min(down)
    return left, top, max(across) - left + SIDE, max(down) - top + SIDE


def between(start: Place, end: Place) -> Box:
    """The box with these two in opposite corners."""
    (x, y), (x2, y2) = start, end
    return min(x, x2), min(y, y2), abs(x2 - x) + 1, abs(y2 - y) + 1


def inside(box: Box) -> list[Place]:
    left, top, width, height = box
    return [(x, y) for y in range(top, top + height) for x in range(left, left + width)]


def _part(first: int, size: int, within: Box | None, down: bool) -> range:
    """The columns or rows of a box that are inside another one."""
    if within is None:
        return range(first, first + size)
    start, most = within[down], within[2 + down]
    return range(max(first, start), min(first + size, start + most))


def rectangle(box: Box, filled: bool, within: Box | None = None) -> list[Place]:
    """What is not within the other box is left out, because a mouse can go very far away."""
    left, top, width, height = box
    right, bottom = left + width - 1, top + height - 1
    columns, rows = _part(left, width, within, False), _part(top, height, within, True)
    sides = [x for x in dict.fromkeys((left, right)) if x in columns]
    return [(x, y) for y in rows for x in (columns if filled or y in (top, bottom) else sides)]


def ellipse(box: Box, filled: bool, within: Box | None = None) -> list[Place]:
    """As round as the box allows. The outline is closed and one pixel wide."""
    left, top, width, height = box
    before = _before_ellipse(width, height)
    columns, found = _part(left, width, within, False), []
    for y in _part(top, height, within, True):
        row = y - top
        first = before[row]
        last = width - 1 - first
        # From the inner one on, there is something above, below and on both sides.
        inner = width
        if 0 < row < height - 1:
            inner = max(first + 1, before[row - 1], before[row + 1])
        parts = [(first, last)]
        if not filled and inner <= width - 1 - inner:
            parts = [(first, inner - 1), (width - inner, last)]
        for start, end in parts:
            found += [
                (x, y) for x in range(max(left + start, columns.start),
                                      min(left + end + 1, columns.stop))
            ]  # fmt: skip
    return found


def _before_ellipse(width: int, height: int) -> list[int]:
    """How many pixels of each row are left of the ellipse."""

    def covers(x: int, y: int) -> bool:
        across, down = abs(2 * x + 1 - width), abs(2 * y + 1 - height)
        # The middle always reaches the edges, however flat the box is.
        return min(across, down) <= 1 or (across / width) ** 2 + (down / height) ** 2 <= 1

    before, x = [], width // 2
    for y in range((height + 1) // 2):
        while x > 0 and covers(x - 1, y):
            x -= 1
        before.append(x)
    return before + before[: height // 2][::-1]


def straight(start: Place, end: Place) -> Place:
    """The end of a line that only goes level, upright or at 45 degrees."""
    across, down = end[0] - start[0], end[1] - start[1]
    if abs(across) > 2 * abs(down):
        return end[0], start[1]
    if abs(down) > 2 * abs(across):
        return start[0], end[1]
    return square(start, end)


def square(start: Place, end: Place) -> Place:
    """The corner that makes a box as wide as it is high."""
    across, down = end[0] - start[0], end[1] - start[1]
    side = max(abs(across), abs(down))
    return start[0] + (side if across >= 0 else -side), start[1] + (side if down >= 0 else -side)


def brush(places: Iterable[Place], size: int) -> set[Place]:
    """Draw with a square. An even one has the pixel right below its middle."""
    if size <= 1:
        return set(places)
    steps = range(-(size // 2), size - size // 2)
    wide = {(x + across, y) for x, y in places for across in steps}
    return {(x, y + down) for x, y in wide for down in steps}


def mirrored(places: Iterable[Place], box: Box, sideways: bool, down: bool) -> set[Place]:
    """Add the same pixels on the other sides of the middle of a box."""
    left, top, width, height = box
    found = set(places)
    if sideways:
        found |= {(2 * left + width - 1 - x, y) for x, y in found}
    if down:
        found |= {(x, 2 * top + height - 1 - y) for x, y in found}
    return found
