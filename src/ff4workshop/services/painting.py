"""Working out which tiles a drawing tool changes. Nothing here touches the project."""

from collections.abc import Iterator
from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.model.maps import FIELD, Grid

LAYER1, LAYER2 = 0, 1
Layers = dict[int, bytes]
"""Tile numbers, row by row, for each layer."""
_MOST = 256
"""The longest side of a block of tiles. A whole world map has this size."""


@dataclass(frozen=True)
class Pattern:
    """A block of tiles to paint with. It can hold one or both layers."""

    width: int
    height: int
    layers: tuple[tuple[int | None, bytes], ...]
    """Layer and tiles. The layer None means whichever is being painted on."""

    def __post_init__(self) -> None:
        if not (1 <= self.width <= _MOST and 1 <= self.height <= _MOST) or not self.layers:
            raise DataError("A block of tiles must be from 1 by 1 to 256 by 256")
        for _, tiles in self.layers:
            if len(tiles) != self.width * self.height or max(tiles) > 0x7F:
                raise DataError("This block of tiles is damaged")

    @classmethod
    def single(cls, tile: int) -> "Pattern":
        return cls(1, 1, ((None, bytes([tile])),))

    @property
    def tile(self) -> int | None:
        """The tile, if this is just one tile for any layer."""
        layer, tiles = self.layers[0]
        return tiles[0] if len(tiles) == 1 and layer is None else None

    def at(self, tiles: bytes, x: int, y: int) -> int:
        """The tile at a position, repeating the pattern in every direction."""
        return tiles[y % self.height * self.width + x % self.width]

    def targets(self, active: int) -> set[int]:
        return {active if layer is None else layer for layer, _ in self.layers}


def copy(
    layers: Layers, area: tuple[int, int, int, int], active: int, both: bool, grid: Grid = FIELD
) -> Pattern:
    """Copy an area (x, y, width, height). One layer can later be pasted on either."""
    x, y, width, height = area

    def cut(tiles: bytes) -> bytes:
        starts = (grid.cell(x, row) for row in range(y, y + height))
        return b"".join(tiles[start : start + width] for start in starts)

    if both and len(layers) > 1:
        return Pattern(width, height, tuple((n, cut(layers[n])) for n in sorted(layers)))
    return Pattern(width, height, ((None, cut(layers[active])),))


def paint(
    layers: Layers,
    pattern: Pattern,
    active: int,
    cells: set[int],
    start: tuple[int, int],
    grid: Grid = FIELD,
) -> Layers:
    """Paint cells with a pattern, lined up with the starting tile."""
    result = dict(layers)
    for layer, tiles in pattern.layers:
        target = active if layer is None else layer
        if target not in layers:
            continue
        changed = bytearray(layers[target])
        if len(tiles) == 1:
            for cell in cells:
                changed[cell] = tiles[0]
        else:
            for cell in cells:
                x, y = grid.place(cell)
                changed[cell] = pattern.at(tiles, x - start[0], y - start[1])
        result[target] = bytes(changed)
    return result


def differences(before: bytes, after: bytes) -> dict[int, int]:
    """The cells that changed, with their new tiles."""
    found = {}
    for start in range(0, len(after), 256):
        new, old = after[start : start + 256], before[start : start + 256]
        if new != old:
            found |= {start + i: tile for i, tile in enumerate(new) if tile != old[i]}
    return found


def block(x: int, y: int, width: int, height: int, grid: Grid = FIELD) -> set[int]:
    """The cells of a rectangle that are on the map."""
    return {
        grid.cell(column, row)
        for row in range(max(0, y), min(grid.height, y + height))
        for column in range(max(0, x), min(grid.width, x + width))
    }


def between(
    a: tuple[int, int], b: tuple[int, int], grid: Grid = FIELD
) -> tuple[int, int, int, int]:
    """The rectangle with these two corners, kept on the map: x, y, width, height."""
    (ax, ay), (bx, by) = grid.nearest(*a), grid.nearest(*b)
    return min(ax, bx), min(ay, by), abs(ax - bx) + 1, abs(ay - by) + 1


def line(a: tuple[int, int], b: tuple[int, int]) -> Iterator[tuple[int, int]]:
    """Every tile between two points, so that fast strokes have no gaps."""
    steps = max(abs(b[0] - a[0]), abs(b[1] - a[1]))
    for step in range(steps + 1):
        part = step / steps if steps else 0
        yield round(a[0] + (b[0] - a[0]) * part), round(a[1] + (b[1] - a[1]) * part)


def snap(point: tuple[int, int], start: tuple[int, int], pattern: Pattern) -> tuple[int, int]:
    """Move to the pattern's grid, so that dragging lays blocks side by side."""
    return tuple(
        first + (at - first) // size * size
        for at, first, size in zip(point, start, (pattern.width, pattern.height), strict=True)
    )


def same_area(
    tiles: bytes, x: int, y: int, everywhere: bool = False, grid: Grid = FIELD
) -> set[int]:
    """The connected cells with the same tile, or all of them on the map."""
    width, last = grid.width, grid.width * (grid.height - 1)
    start = grid.cell(x, y)
    wanted = tiles[start]
    if everywhere:
        return {cell for cell, tile in enumerate(tiles) if tile == wanted}
    found, waiting = {start}, [start]
    while waiting:
        cell = waiting.pop()
        column = cell % width
        for near, inside in (
            (cell - 1, column > 0),
            (cell + 1, column < width - 1),
            (cell - width, cell >= width),
            (cell + width, cell < last),
        ):
            if inside and near not in found and tiles[near] == wanted:
                found.add(near)
                waiting.append(near)
    return found
