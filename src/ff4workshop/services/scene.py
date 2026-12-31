"""A whole field map as pictures, kept up to date as it animates.

The game draws, from back to front: the back parts of layer 2 and layer 1, characters,
then the front parts of layer 2 and layer 1. Each part is one picture here.
"""

from dataclasses import replace

from ff4workshop.model.maps import FIELD, GameMap, Npc
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import stamp_keys
from ff4workshop.services.pictures.store import MAP_TABLES
from ff4workshop.services.sprites import SpriteImage, Sprites
from ff4workshop.services.tiles import TileSet
from ff4workshop.services.world_scene import WorldScene

CELLS = FIELD.width
SIZE = CELLS * 16

BACK2, BACK1, FRONT2, FRONT1 = range(4)
PARTS = ((BACK1, FRONT1), (BACK2, FRONT2))
"""The two pictures of layer 1, then of layer 2."""


class Scene:
    def __init__(self, maps: Maps, game_map: GameMap) -> None:
        self.map = game_map
        self._maps = maps
        self._sources = self._read_sources()
        self.tiles = TileSet(maps.session, game_map.graphics, game_map.palette)
        self.flags = maps.tile_flags(game_map.graphics)
        self._sprites = Sprites(maps.session)
        self.sprite_colours = self._sprites.colours(game_map.npc_palettes)
        self.time = 0
        self.revision = 0
        """Goes up when animation changes the pictures or colours."""
        layers = (game_map.layer2, game_map.layer1)
        self.pictures = [
            _compose(layer, sheet)
            for sheet in (self.tiles.behind, self.tiles.front)
            for layer in layers
        ]
        self._moving = [_places(layer, self.tiles.animated) for layer in layers]
        self.colours = self.tiles.colours(0)
        self.sprites = self._draw_sprites()

    def advance(self, time: int) -> bool:
        """Move to a time. Return whether anything looks different."""
        self.time = time
        changed = False
        tiles = self.tiles.advance(time)
        if tiles:
            for layer, places in enumerate(self._moving):
                for at, tile in places:
                    _paste(self.pictures[layer], at, self.tiles.behind[tile])
                    _paste(self.pictures[layer + 2], at, self.tiles.front[tile])
                changed = changed or bool(places)
            self.revision += changed
        colours = self.tiles.colours(time)
        if colours != self.colours:
            self.colours, changed = colours, True
            self.revision += 1
        sprites = self._draw_sprites()
        if sprites != self.sprites:
            self.sprites, changed = sprites, True
        return changed or self.scrolls

    def _read_sources(self) -> tuple:
        tables, entries = ("mapTilesets", "mapTileProperties"), self._maps.session.entries
        tiles = (entries(key)[self.map.graphics] for key in tables)
        return *tiles, *map(entries, MAP_TABLES), entries("playerPaletteNumbers")

    @property
    def stamp_keys(self) -> tuple[int, ...]:
        return stamp_keys(self._maps.session, self.map.graphics)

    def is_current(self) -> bool:
        """False once the tileset, its graphics or the colours of the party have been edited."""
        return self._sources == self._read_sources()

    def layer(self, layer: int) -> bytes | None:
        """The tiles of layer 1 (0) or layer 2 (1)."""
        return self.map.layer2 if layer else self.map.layer1

    def paint(self, layer: int, cells: dict[int, int]) -> bool:
        """Put tiles on a layer. Return whether a character now looks different."""
        tiles = bytearray(self.layer(layer))
        for cell, tile in cells.items():
            tiles[cell] = tile
            at = cell // CELLS * 16 * SIZE + cell % CELLS * 16
            back, front = PARTS[layer]
            _paste(self.pictures[back], at, self.tiles.behind[tile])
            _paste(self.pictures[front], at, self.tiles.front[tile])
        self.map = replace(self.map, **{"layer2" if layer else "layer1": bytes(tiles)})
        self._moving[1 - layer] = _places(bytes(tiles), self.tiles.animated)
        before, self.sprites = self.sprites, self._draw_sprites()
        return before != self.sprites

    def show_objects(self, game_map: GameMap) -> None:
        """Show other things on the same map."""
        self.map = replace(self.map, objects=game_map.objects, properties=game_map.properties)
        self.sprites = self._draw_sprites()

    @property
    def scrolls(self) -> bool:
        """True if layer 2 moves by itself, such as clouds."""
        motion = self.map.layer2_motion
        return bool(motion & 0xC0) and not motion & 0x06

    def layer2_offset(self) -> tuple[int, int]:
        """How far layer 2 has moved by itself, in pixels."""
        if not self.scrolls:
            return 0, 0
        motion = self.map.layer2_motion
        distance = self.time // (1, 8, 2, 1)[motion >> 6]
        # The picture moves up, right, down or left. (HorzMoveRateTbl and VertMoveRateTbl)
        x, y = ((0, -1), (1, 0), (0, 1), (-1, 0))[motion >> 4 & 3]
        return x * distance % SIZE, y * distance % SIZE

    def _draw_sprites(self) -> list[SpriteImage]:
        return [
            self._sprites.draw(npc, self.time, self.floor(npc.x, npc.y))
            for npc in self.map.objects
            if isinstance(npc, Npc)
        ]

    def floor(self, x: int, y: int):
        """The flags of the layer 1 tile at a position."""
        if self.map.layer1 is None or not (0 <= x < CELLS and 0 <= y < CELLS):
            return None
        return self.flags[self.map.layer1[y * CELLS + x]]


def open_scene(maps: Maps, game_map: GameMap) -> Scene | WorldScene:
    return Scene(maps, game_map) if game_map.world is None else WorldScene(maps, game_map)


def _compose(layer: bytes | None, sheet: list[tuple[bytes, ...]]) -> bytearray:
    if layer is None:
        return bytearray(SIZE * SIZE)
    result = bytearray()
    for start in range(0, len(layer), CELLS):
        row = [sheet[tile] for tile in layer[start : start + CELLS]]
        for line in range(16):
            result += b"".join([tile[line] for tile in row])
    return result


def _places(layer: bytes | None, tiles: set[int]) -> list[tuple[int, int]]:
    """Find where the animated tiles are, as picture positions."""
    return [
        (index // CELLS * 16 * SIZE + index % CELLS * 16, tile)
        for index, tile in enumerate(layer or b"")
        if tile in tiles
    ]


def _paste(picture: bytearray, at: int, rows: tuple[bytes, ...]) -> None:
    for row in rows:
        picture[at : at + 16] = row
        at += SIZE
