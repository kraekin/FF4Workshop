"""Drawing any moment of a cutscene as the game shows it.

A picture has 256 by 224 colour numbers. The first 128 are the colours of the map, and from 128 on
are the eight sets of colours for objects.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from functools import lru_cache
from operator import is_

from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.model.cutscene import BLUE, GREEN, RED, Actor, Angle, Cutscene
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.backdrop import LEADER, Backdrops, Room, World
from ff4workshop.services.cutscenes.explosions import Box, blasts
from ff4workshop.services.cutscenes.kinds import (
    BIG,
    EFFECTS,
    FLASHING,
    FLIP,
    PARTY,
    SHADOW_COLOURS,
    UPSIDE_DOWN,
    WHITE,
    Part,
    Picture,
    object_kinds,
)
from ff4workshop.services.cutscenes.lights import lights
from ff4workshop.services.cutscenes.map_tiles import MapTiles
from ff4workshop.services.cutscenes.motion import (
    BRIGHT,
    CameraView,
    brightness_at,
    camera_at,
    explosion_box,
    explosions_at,
    flashes_at,
    is_shown,
    jump_at,
    picture_at,
    place_at,
    shadow_at,
    shakes_at,
    tiles_at,
    tint_at,
)
from ff4workshop.services.cutscenes.rows import EXPLOSION_LOOKS, MAP_COLOURS, colour_rows
from ff4workshop.services.cutscenes.zoom import LINES, STEPS, zoom_of
from ff4workshop.services.pictures.store import Store

WIDTH, HEIGHT = 256, LINES
FIRST_OBJECT_COLOUR = 128
_PIECES = ((0x20, 0xDC680, 16), (0x30, 0xE0000, 0x170), (0x1A0, 0xE1E00, 0x60))
"""Which pieces the game has in memory on a world map, where the ROM has them, and how many."""
_PIECE_BYTES = 24
_SOURCES = (
    "worldTilesets", "worldPaletteAssignments", "worldPalettes", "lavaColours", "npcPalettes",
    "mapSpriteGraphics", "playerPaletteNumbers",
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
_ALL_COLOURS, _ALL_COUNT = 0x4C8B, 16
"""The colours that the Lunar Whale has one after another."""
_PEOPLE_COLOURS = 13
"""The first of the sets that a map can choose for its characters."""
_WHITE_COLOUR = 0x7FFF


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
        self._backdrops = Backdrops(session)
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
        self._backdrops.forget()
        _turned.cache_clear()
        self._pieces = [bytes(64)] * 512
        leader = unpack_tiles(entries("mapSpriteGraphics")[LEADER], 3)
        for i in range(len(leader) // 64):
            self._pieces[i] = leader[i * 64 : i * 64 + 64]
        for first, start, count in _PIECES:
            pixels = unpack_tiles(store.read(start, count * _PIECE_BYTES), 3)
            for i in range(count):
                self._pieces[first + i] = pixels[i * 64 : i * 64 + 64]

    def world(self, number: int) -> World:
        self._refresh()
        return self._backdrops.world(number)

    def room(self, number: int) -> Room:
        return self._backdrops.room(number)

    def map_tiles(self, scene: Cutscene) -> MapTiles:
        return self._backdrops.tiles(scene)

    def draw(self, scene: Cutscene, time: int, actors: bool = True) -> Frame:
        self._refresh()
        camera = camera_at(scene, time)
        ground = self._backdrops.of(scene)
        # The game shakes by one pixel to either side.
        shake = (time * 7 >> 1 & 1) * 2 - 1 if shakes_at(scene, time) else 0
        seen = camera
        if jump := jump_at(scene, time):
            seen = replace(camera, y=camera.y + jump)
        pixels = ground.ground(self._zoom, scene, seen, time, shake, tiles_at(scene, time))
        if actors:
            shown = list(self.parts(scene, time))
            for part in reversed(shown):
                self._draw_part(pixels, part)
        return Frame(bytes(pixels), self._colours(scene, camera, ground, time))

    # Objects

    def parts(self, scene: Cutscene, time: int) -> Iterator[Shown]:
        """All parts of objects that are on the screen, the first one in front."""
        rows = colour_rows(scene)
        if effect := explosions_at(scene, time):
            row = rows.index(EXPLOSION_LOOKS[effect.values[5]])

            def box(born: int) -> Box:
                return explosion_box(self._zoom, scene, effect, born)

            for x, y, parts in blasts(effect, time, box):
                yield from _seen(parts, x, y, row)
        for light in lights(scene):
            if place := light.place(time):
                kind, row = object_kinds()[light.actor.kind], rows.index(light.actor.colours)
                yield from _on_screen(kind.pictures[0], *place, row, time)
        there = [
            (actor, place) for actor in scene.actors
            if actor.kind in object_kinds() and is_shown(actor, time)
            and (place := place_at(self._zoom, scene, actor, time))
        ]  # fmt: skip
        for actor, place in there:
            row = rows.index(actor.colours)
            yield from _on_screen(picture_at(actor, place), place.x, place.y, row, time)
        for actor, place in there:
            # Maps with rooms have no colours for shadows.
            if actor.shadow and SHADOW_COLOURS in rows:
                x, y, picture = shadow_at(self._zoom, scene, actor, place, time)
                yield from _on_screen(picture, x, y, rows.index(SHADOW_COLOURS), time)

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
        self, scene: Cutscene, camera: CameraView, world: World | Room, time: int
    ) -> tuple[tuple[int, int, int], ...]:
        level = camera.fine // STEPS
        data = self._session.rom.data
        # The game changes these colours after it has sent them to the screen.
        before = max(time - 1, 0)
        ground = world.colours(before)
        step = min(level >> 1, _ZOOM_STEPS - 1)
        if not scene.is_room:
            for i, places in enumerate(_ZOOM_PLACES[scene.world], _ZOOM_FIRST[scene.world]):
                at = _ZOOM_COLOURS + (i * _ZOOM_STEPS + step) * 2
                for place in places:
                    ground[place] = int.from_bytes(data[at : at + 2], "little")
        if flashes_at(scene, time):
            ground = [(colour ^ 0x7FFF) & 0x7BDE for colour in ground]
            ground = [colour >> 1 for colour in ground]
        ground = _tinted(ground, *tint_at(scene, time))
        objects: list[int] = []
        turning = _turning(scene, time)
        for row, number in enumerate(colour_rows(scene)):
            colours = [0] * 8 if number is None else self._set(scene, number, time)
            if turning and number == turning.colours:
                colours[1:8] = _turn(colours[1:8], turning.start, time)
            if scene.angle is Angle.WHALE and row == _WHALE_ROW:
                at = _WHALE_COLOURS + (before >> 2 & 0x0E)
                colours[_WHALE_COLOUR] = int.from_bytes(data[at : at + 2], "little")
            objects += [*colours, *[0] * 8]
        light = brightness_at(scene, time)
        blank = [0] * (FIRST_OBJECT_COLOUR - len(ground))
        return _lit(tuple(ground + blank + objects), light)

    def _set(self, scene: Cutscene | None, number: int, time: int = 0) -> list[int]:
        """Eight colours of a set, or of one of the numbers that stand for something else."""
        if number == WHITE:
            return [_WHITE_COLOUR] * 8
        if number == FLASHING:
            data, first = self._session.rom.data, time + 1 >> 1
            places = (_ALL_COLOURS + (first + i) % _ALL_COUNT * 2 for i in range(8))
            return [int.from_bytes(data[at : at + 2], "little") for at in places]
        if number == PARTY:
            number = self._session.entries("playerPaletteNumbers")[LEADER][0]
        if number in MAP_COLOURS:
            i = MAP_COLOURS.index(number)
            choice = self._backdrops.of(scene).npc_palettes[i // 2] if scene else 0
            number = _PEOPLE_COLOURS + choice * 2 + i % 2
        return unpack_palette(self._session.entries("npcPalettes")[number])

    # For lists and for the mouse

    def object_picture(
        self, actor: Actor, picture: Picture, scene: Cutscene | None = None
    ) -> Frame:
        """An object by itself. Colour 0 is transparent."""
        left, top, right, bottom = picture.box
        width, height = right - left, bottom - top
        canvas = bytearray(WIDTH * HEIGHT)
        for part in reversed(picture.frames[0]):
            self._draw_part(canvas, Shown(part.x - left, part.y - top, part.tile, part.look, 0))
        rows = (canvas[y * WIDTH : y * WIDTH + width] for y in range(height))
        colours = self._set(scene, actor.colours)
        return Frame(
            b"".join(rows), _lit((*[0] * FIRST_OBJECT_COLOUR, *colours, *[0] * 120), BRIGHT)
        )


def _tinted(colours: list[int], without: int, strength: int) -> list[int]:
    """What is left of colours if the game takes some red, green or blue away."""
    if not strength:
        return colours
    shifts = [shift for bit, shift in ((RED, 0), (GREEN, 5), (BLUE, 10)) if without & bit]
    result = []
    for colour in colours:
        for shift in shifts:
            colour -= min(colour >> shift & 31, strength) << shift
        result.append(colour)
    return result


def _on_screen(picture: Picture, x: int, y: int, row: int, time: int) -> Iterator[Shown]:
    yield from _seen(picture.frame(time), x, y, row)


def _seen(parts: Iterable[Part], x: int, y: int, row: int) -> Iterator[Shown]:
    for part in parts:
        at_x, at_y = x + part.x, y + part.y
        if -16 < at_x < 256 and -16 < at_y < 224:
            yield Shown(at_x, at_y, part.tile, part.look, row)


def _turning(scene: Cutscene, time: int) -> Actor | None:
    """The object whose colours turn. If there are more, the last one that appeared."""
    kinds = object_kinds()
    found = [
        actor for actor in scene.actors
        if actor.kind in kinds and kinds[actor.kind].turns and actor.start <= time
        and actor.colours < WHITE
    ]  # fmt: skip
    return max(found, key=lambda actor: actor.start, default=None)


def _turn(colours: list[int], start: int, time: int) -> list[int]:
    """The game moves the colours on every 4 screens, in 6 steps."""
    first = ((time + 1) // 4 - start // 4) % 6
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
