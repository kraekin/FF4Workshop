"""Choosing the floor tile under a chest, door or event.

The game only looks for one on tiles that say so. Most tilesets have two tiles that look the
same for this, one that runs things and one that does not.
"""

from collections import Counter

from ff4workshop.model.maps import Chest, Door, GameMap, MapObject, Npc, TileFlags
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.store import MAP_TABLES
from ff4workshop.services.tiles import TILE_COUNT, TileSet
from ff4workshop.services.world_tiles import WorldTileSet

CLOSED_CHEST, OPEN_CHEST = 0x78, 0x77
"""The game turns the first into the second, in every tileset. (OpenTreasure)"""
_ENTRANCES = (0x40, 0x3A, 0x7D)
"""For each world, the picture a new entrance gets: a town, and two caves."""
_CLOSE = 5.0
"""How different two tiles may look on average, from 0 to 255, to be swapped unasked."""
_SOLID = (CLOSED_CHEST, OPEN_CHEST)
_SOURCES = (
    "mapTilesets", "worldTilesets", "worldPaletteAssignments", *MAP_TABLES,
)  # fmt: skip

Cells = dict[int, int]


class ObjectTiles:
    def __init__(self, maps: Maps) -> None:
        self._maps = maps
        self._pictures: list[bytes] = []
        self._pictures_of: tuple = ()

    def runs(self, game_map: GameMap, x: int, y: int) -> bool:
        """Whether the game looks for something on a tile."""
        return self._flags(game_map)[_tile(game_map, x, y)].trigger

    def shows_chest(self, game_map: GameMap, chest: Chest) -> tuple[bool, bool]:
        """Whether there is a chest tile under a chest, and whether the tileset has one."""
        drawn = _on_map(game_map, chest) and _tile(game_map, chest.x, chest.y) == CLOSED_CHEST
        return drawn, self._flags(game_map)[CLOSED_CHEST].trigger

    def placing(self, game_map: GameMap, kind: type[MapObject], x: int, y: int) -> Cells:
        """The tile to change when something is put on the map, if any."""
        if kind is Npc or game_map.layer1 is None:
            return {}
        flags, tile = self._flags(game_map), _tile(game_map, x, y)
        cell = game_map.grid.cell(x, y)
        if kind is Chest and flags[CLOSED_CHEST].trigger:
            return {} if tile == CLOSED_CHEST else {cell: CLOSED_CHEST}
        if flags[tile].trigger:
            return {}
        if kind is Door and game_map.world is not None:
            entrance = _ENTRANCES[game_map.world]
            if flags[entrance].trigger:
                return {cell: entrance}
        return _as_cell(cell, self._alike(game_map, tile, True, _CLOSE))

    def removing(self, game_map: GameMap, item: MapObject) -> Cells:
        """The tile to change when something is taken away, if any."""
        if isinstance(item, Npc) or game_map.layer1 is None or not _on_map(game_map, item):
            return {}
        others = [o for o in game_map.objects if not isinstance(o, Npc) and o != item]
        if any((o.x, o.y) == (item.x, item.y) for o in others):
            return {}
        tile = _tile(game_map, item.x, item.y)
        if not self._flags(game_map)[tile].trigger:
            return {}
        cell = game_map.grid.cell(item.x, item.y)
        world = game_map.world is not None
        if tile in _SOLID and not world:
            return _as_cell(cell, self._floor_near(game_map, item.x, item.y))
        plain = self._alike(game_map, tile, False, _CLOSE)
        if plain is None and world:
            # A town or cave leaves with its entrance.
            plain = self._floor_near(game_map, item.x, item.y)
        return _as_cell(cell, plain)

    def emptying(self, game_map: GameMap) -> Cells:
        """The tiles to change so that nothing on a field map runs anything."""
        flags, cells = self._flags(game_map), {}
        plain: dict[int, int | None] = {}
        for cell, tile in enumerate(game_map.layer1):
            if not flags[tile].trigger:
                continue
            if tile in _SOLID:
                cells |= _as_cell(cell, self._floor_near(game_map, *game_map.grid.place(cell)))
                continue
            if tile not in plain:
                plain[tile] = self._alike(game_map, tile, False, 255.0)
            cells |= _as_cell(cell, plain[tile])
        return cells

    def moving(self, game_map: GameMap, item: MapObject, x: int, y: int) -> Cells:
        """A chest trades places with the floor, and a town moves with its entrance.

        Other things change both tiles as needed.
        """
        if (item.x, item.y) == (x, y):
            return {}
        placed = self.placing(game_map, type(item), x, y)
        if placed and isinstance(item, Door) and game_map.world is not None:
            tile = _tile(game_map, item.x, item.y) if _on_map(game_map, item) else None
            if tile is not None and self._flags(game_map)[tile].trigger:
                placed = {game_map.grid.cell(x, y): tile}
        return self.removing(game_map, item) | placed

    def fixing(self, game_map: GameMap, x: int, y: int) -> Cells:
        """The most alike tile that runs things, however different it looks."""
        tile = self._alike(game_map, _tile(game_map, x, y), True, 255.0)
        return _as_cell(game_map.grid.cell(x, y), tile)

    # Looking for tiles

    def _flags(self, game_map: GameMap) -> tuple[TileFlags, ...]:
        return self._maps.tile_flags(game_map.graphics)

    def _alike(self, game_map: GameMap, tile: int, runs: bool, limit: float) -> int | None:
        flags, pictures = self._flags(game_map), self._look(game_map)
        solid = _SOLID if game_map.world is None else ()
        found = [
            (
                _difference(pictures[tile], pictures[other]),
                _unlike(flags[tile], flags[other]),
                other,
            )
            for other in range(TILE_COUNT)
            if flags[other].trigger == runs and flags[other].walkable and other not in solid
        ]
        best = min(found, default=None)
        return best[2] if best and best[0] <= limit else None

    def _floor_near(self, game_map: GameMap, x: int, y: int) -> int | None:
        """The most common plain floor around a place, or on the whole map."""
        flags, grid = self._flags(game_map), game_map.grid
        near = [
            _tile(game_map, nx, ny)
            for ny in range(max(y - 1, 0), min(y + 2, grid.height))
            for nx in range(max(x - 1, 0), min(x + 2, grid.width))
        ]
        world = game_map.world is not None
        for tiles in (near, game_map.layer1):
            floors = Counter(
                tile
                for tile in tiles
                if (flags[tile].walkable if world else flags[tile].upper)
                and not flags[tile].trigger
            )
            if floors:
                return floors.most_common(1)[0][0]
        return None

    def _look(self, game_map: GameMap) -> list[bytes]:
        """Every tile as colours, one byte after another."""
        session = self._maps.session
        source = (game_map.graphics, game_map.palette)
        source += tuple(session.entries(key) for key in _SOURCES)
        if source != self._pictures_of:
            tiles = (
                TileSet(session, game_map.graphics, game_map.palette)
                if game_map.world is None
                else WorldTileSet(session, game_map.world)
            )
            colours = [bytes(colour) for colour in tiles.colours(0)]
            self._pictures = [
                b"".join(
                    colours[front or behind]
                    for rows in zip(tiles.behind[tile], tiles.front[tile], strict=True)
                    for behind, front in zip(*rows, strict=True)
                )
                for tile in range(TILE_COUNT)
            ]
            self._pictures_of = source
        return self._pictures


def _tile(game_map: GameMap, x: int, y: int) -> int:
    return game_map.layer1[game_map.grid.cell(x, y)]


def _as_cell(cell: int, tile: int | None) -> Cells:
    return {} if tile is None else {cell: tile}


def _on_map(game_map: GameMap, item: MapObject) -> bool:
    return game_map.grid.contains(item.x, item.y)


def _difference(one: bytes, two: bytes) -> float:
    if one == two:
        return 0.0
    return sum(abs(a - b) for a, b in zip(one, two, strict=True)) / len(one)


def _unlike(one: TileFlags, two: TileFlags) -> int:
    """How many properties differ, not counting the one that runs things."""
    bits = int.from_bytes(one.raw, "little") ^ int.from_bytes(two.raw, "little")
    return (bits & 0x7FFF).bit_count()
