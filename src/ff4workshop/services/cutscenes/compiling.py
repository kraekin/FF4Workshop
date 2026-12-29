"""Turning cutscenes into the data that patches/cutscenes.asm plays.

The data begins with 256 addresses, one for each cutscene, and their 256 banks. $FFFF stands for a
cutscene that is as in the original game. Tables for the zoom and the pictures of all objects
follow. The cutscenes are wherever there is room. Each is a list of commands, and one of these
waits.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from enum import IntEnum
from functools import lru_cache

from ff4workshop.codecs.cutscene import unpack_cutscene
from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import SCREENS, Actor, Cutscene, Effect, Kind
from ff4workshop.rom.address import to_cpu
from ff4workshop.services.cutscenes.explosions import SPREADS, last_new
from ff4workshop.services.cutscenes.fitting import Piece, fit_both
from ff4workshop.services.cutscenes.kinds import (
    BIG,
    GROUND_EXPLOSION,
    SHADOW_COLOURS,
    Picture,
    object_kinds,
    shadow,
    shadow_of,
)
from ff4workshop.services.cutscenes.legs import FINE, legs
from ff4workshop.services.cutscenes.motion import (
    CameraView,
    brightness_at,
    camera_at,
    explosions_at,
    flashes_at,
    place_at,
    shakes_at,
    zoom_keys,
)
from ff4workshop.services.cutscenes.rows import EXPLOSION_LOOKS, colour_rows
from ff4workshop.services.cutscenes.zoom import Zoom

MOST_OBJECTS = 32
"""Shadows count as well."""
_NONE = 0xFFFF
_POINTERS = 256
_LIST = _POINTERS * 3
"""The size of the list: an address and a bank for each."""
_LEAVE = 0xFF
_VEHICLES, _DARK, _SONG = 1, 2, 4
FASTEST_CAMERA = 8
"""The game can load one line of the map for each screen, and needs two for a corner."""


class Do(IntEnum):
    """The commands, in the order of the list in patches/cutscenes.asm."""

    END = 0
    WAIT = 1
    PUT = 2
    HIDE = 3
    GO = 4
    LOOK = 5
    CAMERA = 6
    ZOOM = 7
    LIGHT = 8
    SHAKE = 9
    FLASH = 10
    SOUND = 11
    SONG = 12
    FADE_SONG = 13
    EXPLODE = 14
    CALM = 15
    CLEAR = 16
    TURN = 17
    COLOURS = 18
    GLIDE = 19


def _word(value: int) -> bytes:
    return (value & 0xFFFF).to_bytes(2, "little")


class Pictures:
    """The pictures of all objects, and where each one is."""

    def __init__(self, start: int) -> None:
        self._start = start
        self.data = bytearray()
        self._places: dict[Picture, int] = {}
        for kind in object_kinds().values():
            for picture in kind.pictures:
                self._add(picture)
        for size in range(4):
            self._add(shadow(size))

    def _add(self, picture: Picture) -> None:
        if picture in self._places:
            return
        frames = []
        for frame in picture.frames:
            frames.append(self._start + len(self.data))
            big = frame[0].look & BIG
            assert all(part.look & BIG == big for part in frame)
            self.data.append(len(frame) | (0x80 if big else 0))
            for part in frame:
                look = part.look & ~BIG
                self.data += bytes((part.x & 0xFF, part.y & 0xFF, part.tile, look))
        self._places[picture] = self._start + len(self.data)
        self.data += bytes((len(frames) - 1, picture.speed)) + b"".join(map(_word, frames))

    def place(self, picture: Picture) -> int:
        return self._places[picture]


@lru_cache(2)
def _pictures(start: int) -> Pictures:
    return Pictures(start)


def build_cutscenes(
    zoom: Zoom, scenes: Mapping[int, bytes], places: Sequence[range]
) -> list[tuple[int, bytes]]:
    """All cutscenes by number, as data for each offset. The list of them is at the first one."""
    pictures = _pictures_in(zoom, places)
    free = [place.start for place in places]
    head = b"".join((zoom.tables, bytes(pictures.data)))
    free[0] += _LIST + len(head)
    pointers, banks = [_NONE] * _POINTERS, bytearray(_POINTERS)
    written = []
    ready = {number: compile_cutscene(zoom, data, pictures) for number, data in scenes.items()}
    for number, data in sorted(ready.items(), key=lambda one: -len(one[1])):
        for i, place in enumerate(places):
            if free[i] + len(data) <= place.stop:
                break
        else:
            raise DataError(f"There are {_too_many(ready, places, len(head)):,} bytes too many")
        cpu = to_cpu(free[i])
        pointers[number], banks[number] = cpu & 0xFFFF, cpu >> 16
        written.append((free[i], data))
        free[i] += len(data)
    head = b"".join(map(_word, pointers)) + bytes(banks) + head
    return [(places[0].start, head), *written]


def _too_many(ready: Mapping[int, bytes], places: Sequence[range], head: int) -> int:
    needed = _LIST + head + sum(map(len, ready.values()))
    # Even if there is room for all of it, a large one may fit nowhere.
    return max(needed - sum(map(len, places)), 1)


def _pictures_in(zoom: Zoom, places: Sequence[range]) -> Pictures:
    return _pictures((to_cpu(places[0].start) & 0xFFFF) + _LIST + len(zoom.tables))


def check_cutscene(zoom: Zoom, data: bytes, places: Sequence[range]) -> None:
    """Raise a DataError if the game cannot play it."""
    size = len(compile_cutscene(zoom, data, _pictures_in(zoom, places)))
    if size > max(map(len, places)):
        raise DataError("It is too long, and has too much in it")


def room_needed(zoom: Zoom, scenes: Iterable[bytes], places: Sequence[range]) -> int:
    """How many bytes that is. Those that cannot be played yet do not count."""
    pictures = _pictures_in(zoom, places)
    total = 0
    for data in scenes:
        total = total or _LIST + len(zoom.tables) + len(pictures.data)
        with suppress(DataError):
            total += len(compile_cutscene(zoom, data, pictures))
    return total


@lru_cache(512)
def compile_cutscene(zoom: Zoom, data: bytes, pictures: Pictures) -> bytes:
    scene = unpack_cutscene(data)
    commands: dict[int, list[bytes]] = defaultdict(list)
    for time, command in _all_commands(zoom, scene, pictures):
        commands[time].append(command)
    camera, rows = camera_at(scene, 0), colour_rows(scene)
    flags = _VEHICLES * scene.vehicles | _DARK * scene.stays_dark | _SONG * scene.map_song
    result = bytearray((scene.world, scene.far, flags))
    result += _word(camera.x) + _word(camera.y) + _word(camera.fine)
    result.append(brightness_at(scene, 0))
    result += bytes(_LEAVE if one is None else one for one in rows)
    now = 0
    for time in sorted({*commands, scene.length}):
        while now < time:
            step = min(time - now, 0xFF)
            result += bytes((Do.WAIT, step))
            now += step
        if time < scene.length:
            result += b"".join(commands[time])
    result.append(Do.END)
    return bytes(result)


def _all_commands(zoom: Zoom, scene: Cutscene, pictures: Pictures) -> Iterator[tuple[int, bytes]]:
    yield from _camera(scene)
    yield from _objects(zoom, scene, pictures)
    yield from _changes(scene)
    yield from _explosions(scene)
    for effect in scene.effects:
        if effect.kind is Kind.SOUND:
            yield effect.start, bytes((Do.SOUND, *effect.values))
        elif effect.kind is Kind.SONG:
            yield effect.start, bytes((Do.SONG, *effect.values))
        elif effect.kind is Kind.FADE_SONG:
            yield effect.start, bytes((Do.FADE_SONG,))


def _camera(scene: Cutscene) -> Iterator[tuple[int, bytes]]:
    views = [camera_at(scene, time) for time in range(scene.length)]
    for time in range(1, scene.length):
        if camera_step(views[time - 1], views[time]) > FASTEST_CAMERA:
            raise DataError(f"The camera moves too fast after {time / SCREENS:.1f} seconds")
    now = 0, 0
    for leg in legs(scene.camera):
        if leg.at < scene.length and (speeds := (leg.speed_x, leg.speed_y)) != now:
            now = speeds
            yield leg.at, bytes((Do.CAMERA,)) + _word(leg.speed_x) + _word(leg.speed_y)
    now = 0
    for leg in legs(zoom_keys(scene.camera, scene.far)):
        if leg.at >= scene.length:
            break
        if leg.jump and leg.at > scene.camera[0].time:
            yield leg.at, bytes((Do.ZOOM,)) + _word(leg.x // FINE) + _word(leg.speed_x)
        elif leg.speed_x != now:
            yield leg.at, bytes((Do.GLIDE,)) + _word(leg.speed_x)
        now = leg.speed_x


def camera_step(before: CameraView, now: CameraView) -> int:
    """How far the camera moves in one screen, in pixels."""
    return max(abs(now.x - before.x), abs(now.y - before.y))


def _path(actor: Actor, last: int) -> Iterator[tuple[int, bool, int, int]]:
    """When an object gets another speed, counted from its start, and whether it jumps there."""
    now = None
    for leg in legs(actor.keys):
        if leg.at <= last and (leg.jump or (leg.speed_x, leg.speed_y) != now):
            now = leg.speed_x, leg.speed_y
            yield leg.at - actor.start, leg.jump, *now


def _fitted(places: list[tuple[int, int]]) -> Iterator[tuple[int, bool, int, int]]:
    for at, across, down in _together(*fit_both(places)):
        yield at, across.jump and across.at == at, across.speed, down.speed


def _together(x: list[Piece], y: list[Piece]) -> Iterator[tuple[int, Piece, Piece]]:
    """Both directions, whenever one of them changes."""
    across, down = {piece.at: piece for piece in x}, {piece.at: piece for piece in y}
    now_x, now_y = x[0], y[0]
    for time in sorted({*across, *down}):
        now_x, now_y = across.get(time, now_x), down.get(time, now_y)
        yield time, now_x, now_y


def _objects(zoom: Zoom, scene: Cutscene, pictures: Pictures) -> Iterator[tuple[int, bytes]]:
    rows = colour_rows(scene)
    shadows = [actor for actor in scene.actors if actor.shadow]
    if len(scene.actors) + len(shadows) > MOST_OBJECTS:
        raise DataError(f"There are more than {MOST_OBJECTS} objects and shadows")
    for slot, actor in enumerate((*scene.actors, *shadows)):
        is_shadow = slot >= len(scene.actors)
        kind = object_kinds().get(actor.kind)
        if kind is None:
            raise DataError(f"There is no object number {actor.kind}")
        row = rows.index(SHADOW_COLOURS if is_shadow else actor.colours) * 2
        times, places, looks = [], [], []
        for time in range(actor.start, scene.length):
            place = place_at(zoom, scene, actor, time)
            if place is None:
                break
            times.append(time)
            places.append((place.x, place.y + actor.shadow * is_shadow))
            picture = shadow_of(actor.shadow) if is_shadow else kind.picture(place.turn)
            looks.append(pictures.place(picture))
        if not times:
            continue
        first = times[0]
        if kind.turns and not is_shadow:
            yield first, bytes((Do.TURN, row // 2 + 1, actor.colours))
        put = set()
        # Something on the ground moves on the screen whenever the camera does, in its own way.
        path = _fitted(places) if actor.on_ground else _path(actor, times[-1])
        for at, jump, across, down in path:
            speeds = _word(across) + _word(down)
            if jump:
                put.add(at)
                yield (
                    first + at,
                    bytes((Do.PUT, slot)) + _word(places[at][0]) + _word(places[at][1])
                    + speeds + _word(looks[at]) + bytes((row,)),
                )  # fmt: skip
            else:
                yield first + at, bytes((Do.GO, slot)) + speeds
        for i in range(1, len(looks)):
            if looks[i] != looks[i - 1] and i not in put:
                yield first + i, bytes((Do.LOOK, slot)) + _word(looks[i]) + bytes((row,))
        if times[-1] + 1 < scene.length:
            yield times[-1] + 1, bytes((Do.HIDE, slot))


def _changes(scene: Cutscene) -> Iterator[tuple[int, bytes]]:
    light, shakes = brightness_at(scene, 0), False
    for time in range(scene.length):
        if (now := brightness_at(scene, time)) != light:
            light = now
            yield time, bytes((Do.LIGHT, now))
        if (now := shakes_at(scene, time)) != shakes:
            shakes = now
            yield time, bytes((Do.SHAKE, now))
        if flashes_at(scene, time):
            yield time, bytes((Do.FLASH,))


def _explosions(scene: Cutscene) -> Iterator[tuple[int, bytes]]:
    now: Effect | None = None
    for time in range(scene.length):
        effect = explosions_at(scene, time)
        if effect is not now:
            now = effect
            yield time, bytes((Do.CLEAR,)) if effect is None else _explode(scene, effect)
        if now and time == last_new(now):
            yield time, bytes((Do.CALM,))


def _explode(scene: Cutscene, effect: Effect) -> bytes:
    x, y, count, across, down, look, ring = effect.values
    row = colour_rows(scene).index(EXPLOSION_LOOKS[look])
    # The game counts from the left and the top, and ours from the middle.
    left = x if ring else x - SPREADS[across] // 2
    top = y if ring else y - SPREADS[down] // 2
    other = EXPLOSION_LOOKS[look] == GROUND_EXPLOSION
    return bytes((
        Do.EXPLODE, left & 0xFF, top & 0xFF, count * 4, across, down, row - other, 2 * other, ring
    ))  # fmt: skip
