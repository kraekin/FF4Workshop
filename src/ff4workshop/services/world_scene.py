"""A world map, kept up to date as it animates. Used in place of scene.Scene.

A whole world is too big to keep as one picture, so only its tiles are drawn. The window
puts together the part that can be seen.
"""

from dataclasses import replace

from ff4workshop.model.maps import GameMap, TileFlags
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.store import MAP_TABLES
from ff4workshop.services.sprites import SpriteImage
from ff4workshop.services.world_tiles import WorldTileSet

_TABLES = (
    "worldTilesets",
    "worldPaletteAssignments",
    "worldTileProperties",
)


class WorldScene:
    scrolls = False
    sprites: tuple[SpriteImage, ...] = ()

    def __init__(self, maps: Maps, game_map: GameMap) -> None:
        self.map = game_map
        self._maps = maps
        self._sources = self._read_sources()
        self.tiles = WorldTileSet(maps.session, game_map.world)
        self.flags = maps.tile_flags(game_map.graphics)
        self.stamp_keys = (game_map.graphics,)
        self.time = 0
        self.revision = 0
        """Goes up when animation changes the tiles or colours."""
        self.colours = self.tiles.colours(0)

    def advance(self, time: int) -> bool:
        """Move to a time. Return whether anything looks different."""
        self.time = time
        changed = bool(self.tiles.advance(time))
        colours = self.tiles.colours(time)
        changed = changed or colours != self.colours
        self.colours = colours
        self.revision += changed
        return changed

    def _read_sources(self) -> tuple:
        entries = self._maps.session.entries
        return *(entries(key)[self.map.world] for key in _TABLES), *map(entries, MAP_TABLES)

    def is_current(self) -> bool:
        """False once the tileset or its graphics have been edited."""
        return self._sources == self._read_sources()

    def layer(self, layer: int) -> bytes | None:
        return None if layer else self.map.layer1

    def paint(self, layer: int, cells: dict[int, int]) -> bool:
        """Put tiles on the map. There are no characters that could look different."""
        tiles = bytearray(self.map.layer1)
        for cell, tile in cells.items():
            tiles[cell] = tile
        self.map = replace(self.map, layer1=bytes(tiles))
        return False

    def show_objects(self, game_map: GameMap) -> None:
        """Show other things on the same map."""
        self.map = replace(self.map, objects=game_map.objects)

    def floor(self, x: int, y: int) -> TileFlags | None:
        """The flags of the tile at a position."""
        if not self.map.grid.contains(x, y):
            return None
        return self.flags[self.map.layer1[self.map.grid.cell(x, y)]]
