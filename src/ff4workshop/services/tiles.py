"""Drawing the 16 by 16 map tiles, including their animation, as colour numbers.

Colour numbers are palette row * 16 + colour. Zero means transparent. Time is counted in
screen refreshes, 60 a second, like the game's own counter.
"""

from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import PALETTE_SIZE
from ff4workshop.services.own_graphics import FOUR_BIT_SETS, colours_like, tileset_like
from ff4workshop.services.pictures.store import Store, moving_of, pieces_of, second_half

TILE_COUNT = 128
_WORDS = 0x100
LOADED_TILES = 384
FOUR_BIT_TILES = 288

_ANIMATED_FIRST = 288
_ANIMATED_COUNT = 16
ANIMATED = range(_ANIMATED_FIRST, _ANIMATED_FIRST + _ANIMATED_COUNT)
"""The graphics that the game replaces all the time, in every tileset but the first."""
WATER_SET = 14
_WATER_FIRST = 67
_WATER_COUNT = 4
WATER = range(_WATER_FIRST, _WATER_FIRST + _WATER_COUNT)
"""The graphics that flow, in one tileset."""
WATER_REWRITES = range(_WATER_FIRST, _WATER_FIRST + 2 * _WATER_COUNT)
"""What the game writes again for that, so nothing else can be there."""
_TOWER_SETS = (8, 10, 11)
_UNDERGROUND_SET = 9
_SYLVAN_PALETTE = 15

Rows = tuple[bytes, ...]
_BLANK: Rows = (bytes(8),) * 8


class TileSet:
    """A tileset, drawn with one of the map palettes."""

    def __init__(self, session: Session, graphics: int, palette: int) -> None:
        self._session = session
        self._store = Store(session)
        self.graphics = graphics
        self.palette = palette
        self._like = tileset_like(session, graphics)
        """The original tileset that says what moves and what lights up."""
        data = session.entries("mapTilesets")[graphics]
        words = [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]
        # The four corners of every tile are stored as four separate blocks.
        self._words = [
            tuple(words[tile + corner * TILE_COUNT] for corner in range(4))
            for tile in range(TILE_COUNT)
        ]
        self._tiles = self._load_tiles()
        self._still_water = self._tiles[_WATER_FIRST : _WATER_FIRST + _WATER_COUNT]
        self._frames = self._load_frames()
        self._water_order = session.entries("caveWaterRows")
        self._base_colours = self._load_colours()
        self._state = self._tile_state(0)
        self._place_animated(0)
        self.behind: list[Rows] = []
        """For each tile, 16 rows of the parts drawn behind characters."""
        self.front: list[Rows] = []
        for tile in range(TILE_COUNT):
            self.behind.append(self._draw(tile, 0))
            self.front.append(self._draw(tile, 1))
        self.animated = self._find_animated()

    # Loading

    def _load_tiles(self) -> list[Rows]:
        depth = 4 if self._like in FOUR_BIT_SETS else 3
        # The game loads as much for either depth, also past the end of a table.
        place = pieces_of(self._session, self.graphics)
        tiles = _split(unpack_tiles(self._store.read(place.start, place.length), depth))
        # Tile numbers past the loaded ones show leftovers in the game, so leave them blank.
        return tiles + [_BLANK] * (1024 - len(tiles))

    def _load_frames(self) -> list[Rows]:
        """Four groups of four tiles, with four frames for each group."""
        place = moving_of(self._session, self.graphics)
        return _split(unpack_tiles(self._store.read(place.start, place.length), 3))

    def _load_colours(self) -> list[int]:
        """Row 0 is the text window's. The others have two halves."""
        sets = self._session.entries("mapPalettes")
        half = second_half(self._session, self.palette)
        # The last original one has no second half. Those of the project that are gone are black.
        first = unpack_palette((sets[self.palette] or bytes(PALETTE_SIZE))[:PALETTE_SIZE])
        second = unpack_palette(
            self._store.read(half, PALETTE_SIZE) if half else bytes(PALETTE_SIZE)
        )
        colours = unpack_palette(self._session.entries("windowPalette")[0][:32])
        for row in range(1, 8):
            colours += first[row * 8 : row * 8 + 8] + second[row * 8 : row * 8 + 8]
        return colours

    # Parts, for editing a tileset

    @property
    def like(self) -> int:
        """The original tileset that says what moves and what lights up."""
        return self._like

    @property
    def base_colours(self) -> list[int]:
        """The 128 colours without lights, as the console has them."""
        return self._base_colours

    def pixels(self, piece: int) -> bytes:
        """The 64 colour numbers of a piece, without its row."""
        return b"".join(self._tiles[piece])

    def moving(self, group: int) -> bytes:
        """The 16 pictures of four pieces that move together: four for each moment."""
        return b"".join(b"".join(rows) for rows in self._frames[group * 16 : group * 16 + 16])

    def corners(self, tile: int) -> tuple[int, ...]:
        """The four pieces of a tile, with their colours and directions, as the game has them."""
        return self._words[tile]

    @property
    def graphic_count(self) -> int:
        """How many 8 by 8 graphics the game loads for this tileset."""
        loaded = FOUR_BIT_TILES if self._like in FOUR_BIT_SETS else LOADED_TILES
        return max(loaded, _ANIMATED_FIRST + _ANIMATED_COUNT) if self._like else loaded

    def graphic(self, number: int, row: int) -> bytes:
        """An 8 by 8 graphic in one of the 8 rows of colours."""
        return b"".join(self._tiles[number]).translate(_PALETTE_ROWS[row])

    # Drawing

    def _draw(self, tile: int, priority: int) -> Rows:
        corners = [self.piece(word, priority) for word in self._words[tile]]
        top = tuple(a + b for a, b in zip(corners[0], corners[1], strict=True))
        return top + tuple(a + b for a, b in zip(corners[2], corners[3], strict=True))

    def piece(self, word: int, priority: int) -> Rows:
        """A quarter of a tile, or nothing if it belongs to the other part of the layer."""
        if word >> 13 & 1 != priority:
            return _BLANK
        rows = self._tiles[word & 0x3FF]
        if word & 0x8000:
            rows = rows[::-1]
        if word & 0x4000:
            rows = tuple(row[::-1] for row in rows)
        table = _PALETTE_ROWS[word >> 10 & 7]
        return tuple(row.translate(table) for row in rows)

    # Animation

    def advance(self, time: int) -> set[int]:
        """Move to a time. Return the map tiles that now look different."""
        state = self._tile_state(time)
        if state == self._state:
            return set()
        self._state = state
        self._place_animated(time)
        for tile in self.animated:
            self.behind[tile] = self._draw(tile, 0)
            self.front[tile] = self._draw(tile, 1)
        return self.animated

    def _tile_state(self, time: int) -> tuple[int, int]:
        water = time // 2 if self._like == WATER_SET else 0
        return time >> 3 & 3, water

    def _place_animated(self, time: int) -> None:
        frame, water = self._tile_state(time)
        if self._like != 0:
            for group in range(4):
                at = _ANIMATED_FIRST + group * 4
                source = group * 16 + frame * 4
                self._tiles[at : at + 4] = self._frames[source : source + 4]
        if self._like == WATER_SET:
            self._place_water(water)

    def _place_water(self, steps: int) -> None:
        """Each step slides one 16-pixel row right by one pixel, in a scattered order."""
        tiles = [list(rows) for rows in self._still_water]
        for position in range(16):
            order = self._water_order[position][0]
            pair, row = order >> 5 << 1, order & 7
            shift = (steps + 15 - position) // 16 % 16
            line = self._still_water[pair][row] + self._still_water[pair + 1][row]
            line = line[16 - shift :] + line[: 16 - shift]
            tiles[pair][row], tiles[pair + 1][row] = line[:8], line[8:]
        end = _WATER_FIRST + _WATER_COUNT
        self._tiles[_WATER_FIRST:end] = [tuple(rows) for rows in tiles]

    def _find_animated(self) -> set[int]:
        moving = set()
        if self._like != 0:
            moving |= set(ANIMATED)
        if self._like == WATER_SET:
            moving |= set(WATER)
        return {
            tile
            for tile, words in enumerate(self._words)
            if any(word & 0x3FF in moving for word in words)
        }

    def colours(self, time: int) -> list[tuple[int, int, int]]:
        """The 128 colours at a time, with any flashing lights applied."""
        colours = list(self._base_colours)
        step = time >> 3 & 7
        if self._like in _TOWER_SETS:
            for key, at in (
                ("towerBlueLight", 17),
                ("towerRedLight", 33),
                ("towerYellowLight", 65),
            ):
                colours[at] = self._light(key)[step]
            shift = self._light("towerBlueShift")
            colours[113:121] = [shift[(time >> 2 & 15) + i & 15] for i in range(8)]
        elif self._like == _UNDERGROUND_SET:
            sylvan = colours_like(self._session, self.palette) == _SYLVAN_PALETTE
            key = "sylvanLights" if sylvan else "undergroundLights"
            light = self._light(key)
            colours[17] = light[step]
            colours[18] = colours[82] = light[8 + step]
            colours[19] = light[16 + step]
            colours[81] = light[24 + step]
        return [to_rgb(colour) for colour in colours]

    def _light(self, key: str) -> list[int]:
        return unpack_palette(self._session.entries(key)[0])


_PALETTE_ROWS = [bytes([0, *(row << 4 | c for c in range(1, 16))]) + bytes(240) for row in range(8)]


def _split(pixels: bytes) -> list[Rows]:
    return [
        tuple(pixels[at + row : at + row + 8] for row in range(0, 64, 8))
        for at in range(0, len(pixels), 64)
    ]
