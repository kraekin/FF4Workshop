"""Drawing the tiles of the world maps, including moving water and lava.

World maps have one layer. Each 8 by 8 graphic has its own set of 16 colours, instead of
each corner of a tile choosing one. The rest works like tiles.TileSet, which this can
replace. Time is counted in screen refreshes, as there.
"""

from ff4workshop.codecs.graphics import to_rgb, unpack_linear4, unpack_palette
from ff4workshop.project.session import Session
from ff4workshop.services.pictures.store import Store
from ff4workshop.services.tiles import TILE_COUNT, Rows

GRAPHIC_COUNT = 256
COLOUR_SETS = 4
"""How many sets of 16 colours a world map has."""
_LOADED = 0x2000
_BLANK: Rows = (bytes(16),) * 16
_ROWS_FIRST = (128, 224)
"""The first of four graphics whose rows move, on the overworld and underground."""
_COLUMNS_FIRST = 122
"""The first of four graphics whose columns move, on the overworld."""
MOVING_GRAPHICS = (
    (*range(128, 132), *range(_COLUMNS_FIRST, _COLUMNS_FIRST + 4)), tuple(range(224, 228)), (),
)  # fmt: skip
"""All graphics that move, for each world."""
_CYCLE = 512
"""After this many refreshes, all water is back where it began."""
_LAVA_AT = 18
_LAVA_ORDER = (0, 1, 2, 3, 3, 2, 1, 0)
"""Which lava colours are shown, 16 refreshes each. (LavaPalTbl)"""
_TOWER_LIGHT = (15, 63)
"""The Tower of Bab-il's light, on the overworld and underground. It is black at first."""


class WorldTileSet:
    def __init__(self, session: Session, world: int) -> None:
        self._session = session
        self.world = world
        data = session.entries("worldTilesets")[world]
        # The four corners of every tile are stored as four separate blocks.
        self._corners = [
            tuple(data[tile + corner * TILE_COUNT] for corner in range(4))
            for tile in range(TILE_COUNT)
        ]
        assigned = session.entries("worldPaletteAssignments")[world]
        self.colour_sets = [value >> 4 for value in assigned]
        self._pixels = self._load_pixels()
        self._motion = _Motion(session, world, self._pixels) if world < 2 else None
        self._colours = self._load_colours()
        self.behind = [self._draw(tile) for tile in range(TILE_COUNT)]
        """For each tile, 16 rows of colour numbers."""
        self.front: list[Rows] = [_BLANK] * TILE_COUNT
        """Nothing on a world map is drawn in front of people."""
        moving = self._motion.graphics if self._motion else ()
        self.animated = {
            tile for tile, corners in enumerate(self._corners) if set(corners) & set(moving)
        }

    # Loading

    def _load_pixels(self) -> list[bytes]:
        """256 graphics. The game always loads as many, even where the moon has fewer."""
        table = self._session.table("worldGraphics")
        start, _ = table.items[self.world]
        pixels = unpack_linear4(Store(self._session).read(start, _LOADED))
        return [pixels[at : at + 64] for at in range(0, len(pixels), 64)]

    def _load_colours(self) -> list[int]:
        colours = unpack_palette(self._session.entries("worldPalettes")[self.world])
        if self.world < 2:
            colours[_TOWER_LIGHT[self.world]] = 0
        return colours

    # Parts, for editing a tileset

    def corners(self, tile: int) -> tuple[int, ...]:
        """The four graphics of a tile."""
        return self._corners[tile]

    @property
    def graphic_count(self) -> int:
        return GRAPHIC_COUNT

    def graphic(self, number: int, row: int | None = None) -> bytes:
        """An 8 by 8 graphic in its own set of colours, or in another one."""
        return self._pixels[number].translate(
            _COLOUR_SETS[self.colour_sets[number] if row is None else row]
        )

    # Drawing

    def _draw(self, tile: int) -> Rows:
        a, b, c, d = (self.graphic(number) for number in self._corners[tile])
        rows = [left[at : at + 8] + right[at : at + 8]
                for left, right in ((a, b), (c, d)) for at in range(0, 64, 8)]  # fmt: skip
        return tuple(rows)

    def advance(self, time: int) -> set[int]:
        """Move to a time. Return the map tiles that now look different."""
        if not self._motion or not self._motion.advance(time):
            return set()
        for number, pixels in self._motion.pictures():
            self._pixels[number] = pixels
        for tile in self.animated:
            self.behind[tile] = self._draw(tile)
        return self.animated

    def colours(self, time: int) -> list[tuple[int, int, int]]:
        return [to_rgb(colour) for colour in self.game_colours(time)]

    def game_colours(self, time: int) -> list[int]:
        """The colours as the game stores them."""
        colours = list(self._colours)
        if self.world == 1:
            lava = unpack_palette(self._session.entries("lavaColours")[_LAVA_ORDER[time >> 4 & 7]])
            colours[_LAVA_AT : _LAVA_AT + len(lava)] = lava
        return colours


class _Motion:
    """Water and lava. The game slides one row or column at a time, in a scattered order.

    Follows UpdateWaterAnim and UpdateLavaAnim. The rows and columns are 16 pixels long, over
    two graphics.
    """

    def __init__(self, session: Session, world: int, pixels: list[bytes]) -> None:
        first = _ROWS_FIRST[world]
        self._first = first
        self._still = (b"".join(pixels[first : first + 4]),)
        self.graphics = MOVING_GRAPHICS[world]
        if world == 0:
            self._still += (b"".join(pixels[_COLUMNS_FIRST : _COLUMNS_FIRST + 4]),)
        self._row_order = [entry[0] for entry in _all(session, "worldWaterRows")]
        self._column_order = [entry[0] for entry in _all(session, "worldWaterColumns")]
        self._now = [bytearray(part) for part in self._still]
        self._time = 0

    def advance(self, time: int) -> bool:
        time %= _CYCLE
        if time == self._time:
            return False
        if time < self._time:
            self._now = [bytearray(part) for part in self._still]
            self._time = 0
        for step in range(self._time, time):
            self._step(step)
        self._time = time
        return True

    def _step(self, step: int) -> None:
        if not step & 1:
            self._slide(self._now[0], self._row_order[step >> 1 & 15], 1, 64)
        if len(self._now) > 1:
            for _ in range(2):
                self._slide(self._now[1], self._column_order[step & 15], 8, 128)

    @staticmethod
    def _slide(pixels: bytearray, first: int, stride: int, second: int) -> None:
        """Move a line of 16 pixels on by one. Its second half is in another graphic."""
        places = [first + half + i * stride for half in (0, second) for i in range(8)]
        line = [pixels[at] for at in places]
        for at, value in zip(places, [line[-1], *line[:-1]], strict=True):
            pixels[at] = value

    def pictures(self) -> list[tuple[int, bytes]]:
        found = b"".join(self._now)
        return [(number, found[i * 64 : i * 64 + 64]) for i, number in enumerate(self.graphics)]


def _all(session: Session, key: str) -> list[bytes]:
    entries = session.entries(key)
    return [entries[index] for index in range(len(entries))]


_COLOUR_SETS = [bytes(row << 4 | c for c in range(16)) + bytes(240) for row in range(16)]
