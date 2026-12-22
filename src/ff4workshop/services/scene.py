"""A whole map as pictures, kept up to date as it animates.

The game draws, from back to front: the back parts of layer 2 and layer 1, characters,
then the front parts of layer 2 and layer 1. Each part is one picture here.
"""

from ff4workshop.model.maps import GameMap, Npc
from ff4workshop.services.maps import Maps
from ff4workshop.services.sprites import SpriteImage, Sprites
from ff4workshop.services.tiles import TileSet

CELLS = 32
SIZE = CELLS * 16

BACK2, BACK1, FRONT2, FRONT1 = range(4)


class Scene:
    def __init__(self, maps: Maps, game_map: GameMap) -> None:
        self.map = game_map
        self.tiles = TileSet(maps.session, game_map.graphics, game_map.palette)
        self.flags = maps.tile_flags(game_map.graphics)
        self._sprites = Sprites(maps.session)
        self.sprite_colours = self._sprites.colours(game_map.npc_palettes)
        self.time = 0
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
        colours = self.tiles.colours(time)
        if colours != self.colours:
            self.colours, changed = colours, True
        sprites = self._draw_sprites()
        if sprites != self.sprites:
            self.sprites, changed = sprites, True
        return changed or self.scrolls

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
        # The view moves up, right, down or left, so the picture moves the other way.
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
