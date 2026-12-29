"""Drawing any moment of a cutscene as the game shows it.

A picture has 256 by 224 colour numbers. The first 64 are the colours of the map, and from 128 on
are the eight sets of colours for objects.
"""

from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from operator import is_, itemgetter

from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.model.cutscene import Actor, Cutscene
from ff4workshop.model.maps import FIRST_WORLD_MAP
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.explosions import blasts
from ff4workshop.services.cutscenes.kinds import (
    BIG,
    EFFECTS,
    FLIP,
    SHADOW_COLOURS,
    UPSIDE_DOWN,
    Picture,
    object_kinds,
    shadow_of,
)
from ff4workshop.services.cutscenes.motion import (
    BRIGHT,
    CameraView,
    brightness_at,
    camera_at,
    explosions_at,
    flashes_at,
    place_at,
    shakes_at,
)
from ff4workshop.services.cutscenes.rows import EXPLOSION_LOOKS, colour_rows
from ff4workshop.services.cutscenes.zoom import CAMERA, LINES, MAP_MIDDLE, MIDDLE_X, STEPS, zoom_of
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.store import Store
from ff4workshop.services.world_tiles import WorldTileSet

WIDTH, HEIGHT = 256, LINES
FIRST_OBJECT_COLOUR = 128
_TILE = 16
_PIECES = ((0x20, 0xDC680, 16), (0x30, 0xE0000, 0x170), (0x1A0, 0xE1E00, 0x60))
"""Which pieces the game has in memory on a world map, where the ROM has them, and how many."""
_PIECE_BYTES = 24
_LOADED = 64
"""The game has so many tiles of the map in memory, in each direction."""
_BEFORE = 31
"""And so many of them are to the left of the camera, or above it."""
_ROWS_KEPT = 1500
_SOURCES = (
    "worldTilesets", "worldPaletteAssignments", "worldPalettes", "lavaColours", "npcPalettes",
)  # fmt: skip

_ZOOM_COLOURS = 0xAC5A9
"""Colours of the map that change when the camera moves away. (ZoomPalTbl)"""
_ZOOM_STEPS = 9
_ZOOM_PLACES = (
    ((37,), (39,)),
    ((12,), (13,), (33,), (34,), (35,), (2,), (5,), (1,)),
    ((1,), (5,), (12, 28), (2,), (24,), (25,), (27,)),
)
"""Which colours of each world they are."""
_ZOOM_FIRST = (15, 7, 0)
_WHALE_COLOURS = 0xAC3E0
_WHALE_ROW, _WHALE_COLOUR = 7, 6


@dataclass(frozen=True, slots=True)
class Shown:
    """A part of an object on the screen."""

    x: int
    y: int
    tile: int
    look: int
    row: int


@dataclass(frozen=True, slots=True)
class Frame:
    pixels: bytes
    colours: tuple[tuple[int, int, int], ...]


class CutscenePictures:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._zoom = zoom_of(session.rom)
        self._maps = Maps(session)
        self._worlds: dict[int, _World] = {}
        self._pieces: list[bytes] = []
        self._sources: tuple = ()
        self._refresh()

    def _refresh(self) -> None:
        """Forget what was loaded if the pictures or maps of the project have changed."""
        entries, store = self._session.entries, Store(self._session)
        sources = (*store.state, *map(entries, _SOURCES))
        if len(sources) == len(self._sources) and all(map(is_, sources, self._sources)):
            return
        self._sources = sources
        self._worlds.clear()
        _turned.cache_clear()
        self._pieces = [bytes(64)] * 512
        for first, start, count in _PIECES:
            pixels = unpack_tiles(store.read(start, count * _PIECE_BYTES), 3)
            for i in range(count):
                self._pieces[first + i] = pixels[i * 64 : i * 64 + 64]

    def world(self, number: int) -> "_World":
        game_map = self._maps.get(FIRST_WORLD_MAP + number)
        found = self._worlds.get(number)
        if found is None or found.tiles != game_map.layer1:
            tileset = WorldTileSet(self._session, number)
            found = self._worlds[number] = _World(tileset, game_map.layer1, game_map.grid.width)
        return found

    def draw(self, scene: Cutscene, time: int, actors: bool = True) -> Frame:
        self._refresh()
        camera = camera_at(scene, time)
        world = self.world(scene.world)
        # The game shakes by one pixel to either side.
        shake = (time * 7 >> 1 & 1) * 2 - 1 if shakes_at(scene, time) else 0
        pixels = world.ground(self._zoom.view(scene.far, camera.fine), camera, time, shake)
        if actors:
            shown = list(self.parts(scene, time))
            for part in reversed(shown):
                self._draw_part(pixels, part)
        return Frame(bytes(pixels), self._colours(scene, camera, world, time))

    # Objects

    def parts(self, scene: Cutscene, time: int) -> Iterator[Shown]:
        """All parts of objects that are on the screen, the first one in front."""
        rows = colour_rows(scene)
        if effect := explosions_at(scene, time):
            row = rows.index(EXPLOSION_LOOKS[effect.values[5]])
            for x, y, picture in blasts(effect, time):
                for part in picture:
                    yield Shown(x + part.x & 0xFF, y + part.y & 0xFF, part.tile, part.look, row)
        for actor in scene.actors:
            place = place_at(self._zoom, scene, actor, time)
            if place and (kind := object_kinds().get(actor.kind)):
                row = rows.index(actor.colours)
                yield from _on_screen(kind.picture(place.turn), place.x, place.y, row, time)
        for actor in scene.actors:
            if actor.shadow and (place := place_at(self._zoom, scene, actor, time)):
                picture, row = shadow_of(actor.shadow), rows.index(SHADOW_COLOURS)
                yield from _on_screen(picture, place.x, place.y + actor.shadow, row, time)

    def _draw_part(self, pixels: bytearray, part: Shown) -> None:
        number = part.tile | (part.look & EFFECTS) << 8
        size = 16 if part.look & BIG else 8
        if size == 8:
            piece = self._pieces[number]
        else:
            piece = _joined(*(self._pieces[number + i & 0x1FF] for i in (0, 1, 16, 17)))
        rows = _turned(piece, size, part.look & (FLIP | UPSIDE_DOWN), part.row)
        left, right = max(part.x, 0), min(part.x + size, WIDTH)
        if left >= right:
            return
        for i, (row, solid) in enumerate(rows):
            y = part.y + i
            if not 0 <= y < HEIGHT or solid is None:
                continue
            at = y * WIDTH
            if solid and right - left == size:
                pixels[at + left : at + right] = row
                continue
            for x in range(left, right):
                if value := row[x - part.x]:
                    pixels[at + x] = value

    # Colours

    def _colours(
        self, scene: Cutscene, camera: CameraView, world: "_World", time: int
    ) -> tuple[tuple[int, int, int], ...]:
        level = camera.fine // STEPS
        data = self._session.rom.data
        # The game changes these colours after it has sent them to the screen.
        before = max(time - 1, 0)
        ground = world.colours(before)
        step = min(level >> 1, _ZOOM_STEPS - 1)
        for i, places in enumerate(_ZOOM_PLACES[scene.world], _ZOOM_FIRST[scene.world]):
            at = _ZOOM_COLOURS + (i * _ZOOM_STEPS + step) * 2
            for place in places:
                ground[place] = int.from_bytes(data[at : at + 2], "little")
        if flashes_at(scene, time):
            ground = [(colour ^ 0x7FFF) & 0x7BDE for colour in ground]
            ground = [colour >> 1 for colour in ground]
        objects: list[int] = []
        sets, turning = self._session.entries("npcPalettes"), _turning(scene, time)
        for row, number in enumerate(colour_rows(scene)):
            colours = [0] * 8 if number is None else unpack_palette(sets[number])
            if turning and number == turning.colours:
                colours[1:8] = _turn(colours[1:8], turning.start, time)
            if scene.far and row == _WHALE_ROW:
                at = _WHALE_COLOURS + (before >> 2 & 0x0E)
                colours[_WHALE_COLOUR] = int.from_bytes(data[at : at + 2], "little")
            objects += [*colours, *[0] * 8]
        light = brightness_at(scene, time)
        blank = [0] * (FIRST_OBJECT_COLOUR - len(ground))
        return _lit(tuple(ground + blank + objects), light)

    # For lists and for the mouse

    def object_picture(self, actor: Actor, picture: Picture) -> Frame:
        """An object by itself. Colour 0 is transparent."""
        left, top, right, bottom = picture.box
        width, height = right - left, bottom - top
        canvas = bytearray(WIDTH * HEIGHT)
        for part in reversed(picture.frames[0]):
            self._draw_part(canvas, Shown(part.x - left, part.y - top, part.tile, part.look, 0))
        rows = (canvas[y * WIDTH : y * WIDTH + width] for y in range(height))
        colours = unpack_palette(self._session.entries("npcPalettes")[actor.colours])
        return Frame(
            b"".join(rows), _lit((*[0] * FIRST_OBJECT_COLOUR, *colours, *[0] * 120), BRIGHT)
        )


def _on_screen(picture: Picture, x: int, y: int, row: int, time: int) -> Iterator[Shown]:
    for part in picture.frame(time):
        at_x, at_y = x + part.x, y + part.y
        if -16 < at_x < 256 and -16 < at_y < 224:
            yield Shown(at_x, at_y, part.tile, part.look, row)


def _turning(scene: Cutscene, time: int) -> Actor | None:
    """The object whose colours turn. If there are more, the last one that appeared."""
    kinds = object_kinds()
    found = [
        actor for actor in scene.actors
        if actor.kind in kinds and kinds[actor.kind].turns and actor.start <= time
    ]  # fmt: skip
    return max(found, key=lambda actor: actor.start, default=None)


def _turn(colours: list[int], start: int, time: int) -> list[int]:
    """The game moves the colours on every 4 screens, in 6 steps."""
    first = (time // 4 - (start - 1) // 4) % 6
    return [*colours[first:], *colours[:first]]


@lru_cache(64)
def _lit(colours: tuple[int, ...], light: int) -> tuple[tuple[int, int, int], ...]:
    return tuple(tuple(part * light // BRIGHT for part in to_rgb(colour)) for colour in colours)


@lru_cache(256)
def _joined(a: bytes, b: bytes, c: bytes, d: bytes) -> bytes:
    return b"".join(
        left[at : at + 8] + right[at : at + 8] for left, right in ((a, b), (c, d))
        for at in range(0, 64, 8)
    )  # fmt: skip


@lru_cache(1024)
def _turned(piece: bytes, size: int, look: int, row: int) -> list[tuple[bytes, bool | None]]:
    """The rows of a piece in its colours, and for each if it is solid, or None if empty."""
    first = FIRST_OBJECT_COLOUR + row * 16
    colours = bytes([0, *range(first + 1, first + 16)]) + bytes(240)
    rows = [piece[at : at + size].translate(colours) for at in range(0, size * size, size)]
    if look & FLIP:
        rows = [one[::-1] for one in rows]
    if look & UPSIDE_DOWN:
        rows.reverse()
    return [(one, all(one) if any(one) else None) for one in rows]


class _World:
    """A world map as rows of pixels, made when they are needed."""

    def __init__(self, tileset: WorldTileSet, tiles: bytes, width: int) -> None:
        self.tileset, self.tiles, self.width = tileset, tiles, width
        self._rows: OrderedDict[int, bytes] = OrderedDict()
        self._time = 0

    def colours(self, time: int) -> list[int]:
        return self.tileset.game_colours(time)

    def ground(self, view, camera: CameraView, time: int, shake: int) -> bytearray:
        if self.tileset.advance(time + 1):
            self._rows.clear()
        left = camera.x - CAMERA
        middle_x = left + MIDDLE_X
        middle_y = camera.y + MAP_MIDDLE
        first_x, first_y = (camera.x >> 4) - _BEFORE, (camera.y >> 4) - _BEFORE
        result = bytearray()
        for line, down in enumerate(view.rows):
            y = _loaded(middle_y + down, first_y)
            row = self._row(y % (self.width * _TILE), first_x)
            result.extend(
                _offsets(view.sizes[line], (middle_x + shake - first_x * _TILE) % 1024)(row)
            )
        return result

    def _row(self, y: int, first: int) -> bytes:
        """The 1024 pixels that the game has in memory of a row, from a tile on."""
        key = y << 16 | first & 0xFFFF
        found = self._rows.get(key)
        if found is None:
            start, width = (y >> 4) * self.width, self.width
            first %= width
            tiles = self.tiles[start : start + width] * 2
            behind, line = self.tileset.behind, y & 15
            tiles = tiles[first : first + _LOADED]
            found = self._rows[key] = b"".join([behind[tile][line] for tile in tiles])
            if len(self._rows) > _ROWS_KEPT:
                self._rows.popitem(last=False)
        return found


def _loaded(place: int, first: int) -> int:
    """The game has only a part of the map in memory, and shows it over and over."""
    start = first * _TILE
    return (place - start) % (_LOADED * _TILE) + start


@lru_cache(20_000)
def _offsets(size: int, middle: int) -> itemgetter:
    return itemgetter(*((middle + (size * (x - MIDDLE_X) >> 8)) % 1024 for x in range(WIDTH)))
