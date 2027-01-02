"""Rooms of any size, drawn from a small sample with one tile of floor.

The corners of the sample stay as they are. The tiles between them, and the floor, repeat.
"""

from collections import Counter
from collections.abc import Callable, Sequence

from ff4workshop.errors import DataError
from ff4workshop.model.maps import FIELD, Grid
from ff4workshop.services.map_areas import Area
from ff4workshop.services.painting import LAYER1, Layers, Pattern

Border = tuple[int, int, int, int]
"""How many tiles the walls take on the left, top, right and bottom."""


def check(pattern: Pattern, border: Border) -> None:
    left, top, right, bottom = border
    if min(border) < 0 or (pattern.width, pattern.height) != (left + 1 + right, top + 1 + bottom):
        raise DataError("The walls of this room do not fit its tiles")


def sized(sample: Pattern, border: Border, width: int, height: int) -> Pattern:
    """A room of this size, which must not be smaller than the sample."""
    left, top, right, bottom = border
    columns = _stretched(left, right, width)
    rows = _stretched(top, bottom, height)
    return Pattern(width, height, tuple(
        (layer, bytes(tiles[row * sample.width + column] for row in rows for column in columns))
        for layer, tiles in sample.layers
    ))  # fmt: skip


def _stretched(before: int, after: int, length: int) -> list[int]:
    middle = length - before - after
    return [*range(before), *[before] * middle, *range(before + 1, before + 1 + after)]


def dragged(start: tuple[int, int], end: tuple[int, int], sample: Pattern, grid: Grid) -> Area:
    """The area from one tile to another, made large enough for the sample."""
    left, width = _spread(start[0], end[0], sample.width, grid.width)
    top, height = _spread(start[1], end[1], sample.height, grid.height)
    return left, top, width, height


def _spread(start: int, end: int, least: int, size: int) -> tuple[int, int]:
    length = max(abs(end - start) + 1, least)
    first = start if end >= start else start - length + 1
    return min(max(first, 0), max(size - length, 0)), length


def learn(
    layers: Layers, area: Area, active: int, both: bool,
    may_stand: Callable[[int], bool], never: Sequence[int], grid: Grid = FIELD,
) -> tuple[Pattern, Border]:  # fmt: skip
    """Take the walls and floor from a room on a map. Furniture in it does not matter.

    The floor is the most common tile the party can stand on. Everything around it is wall.
    Some tiles are never repeated, such as those that run a door.
    """
    left, top, width, height = area
    judged = LAYER1 if both or active not in layers else active

    def rows_of(layer: int) -> list[bytes]:
        starts = (grid.cell(left, y) for y in range(top, top + height))
        return [layers[layer][start : start + width] for start in starts]

    rows = rows_of(judged)
    found = Counter(tile for row in rows for tile in row if tile not in never and may_stand(tile))
    if not found:
        raise DataError("There is no floor in the selected tiles, so they are not a room")
    floor = found.most_common(1)[0][0]
    down = [y for y, row in enumerate(rows) if floor in row]
    across = [x for x in range(width) if any(row[x] == floor for row in rows)]
    x1, x2, y1, y2 = across[0], across[-1], down[0], down[-1]
    border = x1, y1, width - 1 - x2, height - 1 - y2
    columns = [*range(x1), None, *range(x2 + 1, width)]
    lines = [*range(y1), None, *range(y2 + 1, height)]

    def tile(rows: list[bytes], x: int | None, y: int | None) -> int:
        """One tile of the sample. None means the part that repeats."""
        inside = [
            row[column]
            for row in (rows[y1 : y2 + 1] if y is None else [rows[y]])
            for column in (range(x1, x2 + 1) if x is None else [x])
        ]
        usual = Counter(one for one in inside if one not in never) or Counter(inside)
        return usual.most_common(1)[0][0]

    kept = []
    for layer in sorted(layers) if both and len(layers) > 1 else [judged]:
        source = rows_of(layer)
        tiles = bytearray(tile(source, x, y) for y in lines for x in columns)
        if layer == judged:
            tiles[y1 * len(columns) + x1] = floor
        kept.append((layer if both and len(layers) > 1 else None, bytes(tiles)))
    return Pattern(len(columns), len(lines), tuple(kept)), border
