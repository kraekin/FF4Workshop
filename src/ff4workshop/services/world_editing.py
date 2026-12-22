"""Changing the world maps: tiles, tile properties and how tiles look."""

from ff4workshop.codecs.tilemap import pack_world_row, unpack_world_row
from ff4workshop.errors import DataError
from ff4workshop.model.maps import FIRST_WORLD_MAP, WORLD_GRIDS
from ff4workshop.services.maps import WORLD_LAYOUTS, Maps
from ff4workshop.services.tiles import TILE_COUNT
from ff4workshop.services.world_rules import BACKGROUNDS
from ff4workshop.services.world_tiles import COLOUR_SETS, GRAPHIC_COUNT

_BACKGROUND = 0x07


class WorldEditor:
    def __init__(self, maps: Maps) -> None:
        self._maps = maps
        self._session = maps.session

    def tiles(self, world: int) -> bytes:
        return self._maps.world_tiles(world)

    def set_tiles(self, world: int, tiles: bytes, name: str = "Paint tiles") -> None:
        """Change a world map. Only the rows that differ are packed again."""
        grid, table = WORLD_GRIDS[world], WORLD_LAYOUTS[world]
        if len(tiles) != grid.width * grid.height:
            raise DataError(f"This map must have {grid.width} by {grid.height} tiles")
        before = self.tiles(world)
        original, grouped = self._session.original(table), world == 0
        with self._session.step(name, FIRST_WORLD_MAP + world):
            for row in range(grid.height):
                at = slice(row * grid.width, (row + 1) * grid.width)
                new = tiles[at]
                if new == before[at]:
                    continue
                # A row that is back to how it was gets its original bytes.
                old = unpack_world_row(original[row], grouped)
                data = original[row] if new == old else pack_world_row(new, grouped)
                self._session.separate(table, row)
                self._session.set_entry(table, row, data)

    # Properties

    def set_tile_flag(self, world: int, tile: int, bit: int, on: bool) -> None:
        """Bits 0 to 7 are in the first byte of a tile's properties, 8 to 15 in the second."""
        at, mask = tile * 2 + bit // 8, 1 << bit % 8
        self._change_properties(world, tile, at, mask, mask if on else 0)

    def background(self, world: int, tile: int) -> int:
        """Where battles on a tile take place, as a place in BACKGROUNDS."""
        return self._session.entries("worldTileProperties")[world][tile * 2 + 1] & _BACKGROUND

    def set_background(self, world: int, tile: int, background: int) -> None:
        if not 0 <= background < len(BACKGROUNDS):
            raise DataError("There is no such battle background")
        self._change_properties(world, tile, tile * 2 + 1, _BACKGROUND, background)

    def _change_properties(self, world: int, tile: int, at: int, mask: int, value: int) -> None:
        data = bytearray(self._session.entries("worldTileProperties")[world])
        data[at] = data[at] & ~mask | value
        with self._session.step(f"Change tile {tile}", FIRST_WORLD_MAP + world):
            self._session.set_entry("worldTileProperties", world, bytes(data))

    # Looks

    def corners(self, world: int, tile: int) -> tuple[int, ...]:
        """The graphics in the four corners of a tile."""
        data = self._session.entries("worldTilesets")[world]
        return tuple(data[tile + corner * TILE_COUNT] for corner in range(4))

    def set_corner(self, world: int, tile: int, corner: int, graphic: int) -> None:
        if not (0 <= tile < TILE_COUNT and 0 <= corner < 4 and 0 <= graphic < GRAPHIC_COUNT):
            raise DataError("There is no such part of a tileset")
        data = bytearray(self._session.entries("worldTilesets")[world])
        data[tile + corner * TILE_COUNT] = graphic
        with self._session.step(f"Change how tile {tile} looks", FIRST_WORLD_MAP + world):
            self._session.set_entry("worldTilesets", world, bytes(data))

    def colours(self, world: int, graphic: int) -> int:
        """The set of 16 colours that a graphic has, wherever it is used."""
        return self._session.entries("worldPaletteAssignments")[world][graphic] >> 4

    def set_colours(self, world: int, graphic: int, colours: int) -> None:
        if not (0 <= graphic < GRAPHIC_COUNT and 0 <= colours < COLOUR_SETS):
            raise DataError("There is no such set of colours")
        data = bytearray(self._session.entries("worldPaletteAssignments")[world])
        data[graphic] = data[graphic] & 0x0F | colours << 4
        with self._session.step("Change the colours of a graphic", FIRST_WORLD_MAP + world):
            self._session.set_entry("worldPaletteAssignments", world, bytes(data))

    def tiles_with(self, world: int, graphic: int) -> list[int]:
        """The tiles that show a graphic in any corner."""
        return [tile for tile in range(TILE_COUNT) if graphic in self.corners(world, tile)]
