"""Drawing the characters on a map, as the game does."""

from dataclasses import dataclass

from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.model.maps import Npc, TileFlags
from ff4workshop.project.session import Session

WIDTH = 16
HEIGHT = 18
_NAMED_CHARACTERS = 14
_SHARED_PALETTES = 13


@dataclass(frozen=True)
class SpriteImage:
    npc: Npc
    x: int
    """Position on the map, in pixels."""
    y: int
    pixels: bytes
    """16 by 18 colour numbers: palette * 16 + colour. Zero is transparent."""


class Sprites:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._tiles: dict[int, list[bytes]] = {}

    def colours(self, npc_palettes: tuple[int, int]) -> list[tuple[int, int, int]]:
        """Palettes 0-3 are the main characters. The map chooses 4-5 and 6-7."""
        sets = self._session.entries("npcPalettes")
        numbers = [0, 1, 2, 3]
        for choice in npc_palettes:
            first = _SHARED_PALETTES + choice * 2
            numbers += [first, first + 1]
        result = []
        for number in numbers:
            half = unpack_palette(sets[number]) if number < len(sets) else [0] * 8
            result += [to_rgb(colour) for colour in half] + [(0, 0, 0)] * 8
        return result

    def draw(self, npc: Npc, time: int, floor: TileFlags | None = None) -> SpriteImage:
        """Draw an NPC. Some floor tiles hide its lower half."""
        frame = self._session.entries("npcFrames")[self.frame(npc, time)]
        palette = self._palette(npc)
        tiles = self._load(npc.sprite)
        canvas = bytearray(WIDTH * HEIGHT)
        for part in range(4):
            x, y, tile, flags = frame[part * 4 : part * 4 + 4]
            if part & 1 and floor and floor.hides_feet:
                continue
            pixels = tiles[tile] if tile < len(tiles) else bytes(64)
            for row in range(8):
                line = pixels[row * 8 : row * 8 + 8]
                if flags & 0x40:
                    line = line[::-1]
                at = (y + row) * WIDTH + x
                canvas[at : at + 8] = bytes(c and palette << 4 | c for c in line)
        return SpriteImage(npc, npc.x * 16, npc.y * 16 - 4, bytes(canvas))

    @staticmethod
    def frame(npc: Npc, time: int) -> int:
        """Choose one of the 21 ways to arrange a sprite's tiles."""
        kind = _kind(npc.sprite)
        if kind == 0:
            step = time >> 4 & 1 if npc.animated and not npc.wanders else 0
            return npc.facing.value * 2 + step
        if not npc.animated:
            return 16
        if kind == 1:
            return 20 if time & 0x10 else 16
        step = time >> (4 - npc.speed) >> 2 & 3
        return 16 + (step & (1 if kind == 2 else 3))

    def _palette(self, npc: Npc) -> int:
        if npc.sprite < _NAMED_CHARACTERS:
            return self._session.entries("playerPaletteNumbers")[npc.sprite][0]
        return npc.palette + 4

    def _load(self, sprite: int) -> list[bytes]:
        if sprite not in self._tiles:
            sprites = self._session.entries("mapSpriteGraphics")
            data = sprites[sprite] if sprite < len(sprites) else b""
            pixels = unpack_tiles(data, 3)
            self._tiles[sprite] = [pixels[at : at + 64] for at in range(0, len(pixels), 64)]
        return self._tiles[sprite]


def _kind(sprite: int) -> int:
    """0 walks in four directions. The others have one direction, and 1, 2 or 4 frames."""
    if sprite < 0x2E:
        return 0
    if sprite < 0x30:
        return 3
    return 2 if sprite < 0x46 else 1
