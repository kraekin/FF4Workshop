"""Which part of a map is the room, and which tile belongs around a part of it."""

from collections import Counter
from collections.abc import Collection

from ff4workshop.model.maps import GameMap, Grid

Area = tuple[int, int, int, int]
"""x, y, width, height, in tiles."""


def room_area(game_map: GameMap) -> Area:
    """The part of a field map that is not full of the tile outside. The whole map if all is."""
    grid, tiles, outside = game_map.grid, game_map.layer1, game_map.fill_tile
    places = [grid.place(cell) for cell, tile in enumerate(tiles or b"") if tile != outside]
    if not places or game_map.world is not None:
        return 0, 0, *grid
    columns, rows = {x for x, _ in places}, {y for _, y in places}
    left, top = min(columns), min(rows)
    return left, top, max(columns) - left + 1, max(rows) - top + 1


def tile_around(
    tiles: bytes, area: Area, grid: Grid, otherwise: int, never: Collection[int] = ()
) -> int:
    """The most common tile next to an area, so that a hole there can be closed.

    Some tiles are never right, such as those that run a door.
    """
    left, top, width, height = area
    right, bottom = left + width, top + height
    ring = [(x, y) for y in (top - 1, bottom) for x in range(left, right)]
    ring += [(x, y) for x in (left - 1, right) for y in range(top, bottom)]
    found = Counter(tiles[grid.cell(*place)] for place in ring if grid.contains(*place))
    for tile in never:
        found.pop(tile, None)
    return found.most_common(1)[0][0] if found else otherwise
