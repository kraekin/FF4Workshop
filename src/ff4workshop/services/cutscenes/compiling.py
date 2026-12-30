"""Turning cutscenes into the data that patches/cutscenes.asm plays.

The data begins with 256 addresses, one for each cutscene, and their 256 banks. $FFFF stands for a
cutscene that is as in the original game. Tables for the zoom and the pictures of all objects
follow. The cutscenes are wherever there is room. Each is a list of commands, and one of these
waits.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from functools import lru_cache

from ff4workshop.codecs.cutscene import unpack_cutscene
from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import (
    ON_MAP,
    RING,
    Angle,
    Cutscene,
    Effect,
    End,
    Kind,
    Start,
)
from ff4workshop.rom.address import to_cpu
from ff4workshop.services.cutscenes.commands import Do, Pictures, word
from ff4workshop.services.cutscenes.explosions import SPREADS, last_new
from ff4workshop.services.cutscenes.extras import set_values
from ff4workshop.services.cutscenes.kinds import (
    FLASHING,
    GROUND_EXPLOSION,
)
from ff4workshop.services.cutscenes.legs import FINE, legs
from ff4workshop.services.cutscenes.limits import check_playable
from ff4workshop.services.cutscenes.motion import (
    brightness_at,
    camera_at,
    explosion_box,
    explosions_at,
    flashes_at,
    layer_at,
    quake_at,
    shakes_at,
    tint_at,
    zoom_keys,
)
from ff4workshop.services.cutscenes.object_commands import (
    FROM_START,
    object_commands,
)
from ff4workshop.services.cutscenes.rows import EXPLOSION_LOOKS, colour_rows, loaded_rows
from ff4workshop.services.cutscenes.tile_changes import tile_changes
from ff4workshop.services.cutscenes.zoom import Zoom

_NONE = 0xFFFF
_POINTERS = 256
_LIST = _POINTERS * 3
"""The size of the list: an address and a bank for each."""
_LEAVE = 0xFF
_VEHICLES, _DARK, _SONG, _HERE, _CUT, _STAY, _BLACK, _SONG_FIRST = (
    1, 2, 4, 8, 16, 32, 64, 128
)  # fmt: skip
_VOLUMES = 0x87, 0x89
"""What the sound program is told, to be half as loud and to be as loud as before."""
_ALL_LAYERS, _WITHOUT_LAYER_1 = 0x17, 0x16
_FAR = 0x4000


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
    head = b"".join(map(word, pointers)) + bytes(banks) + head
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
    check_playable(scene)
    commands: dict[int, list[bytes]] = defaultdict(list)
    for time, command in _all_commands(zoom, scene, pictures):
        commands[time].append(command)
    camera, rows = camera_at(scene, 0), loaded_rows(scene)
    result = bytearray((scene.world, scene.angle, _flags(scene)))
    result += word(camera.x) + word(camera.y) + word(camera.fine)
    result.append(brightness_at(scene, 0))
    result += bytes(_LEAVE if one in (None, FLASHING) else one for one in rows)
    result += word(_NONE if scene.battle is None else scene.battle)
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


def can_show_vehicles(scene: Cutscene) -> bool:
    """The game only knows where they are on the screen if an airship or the Whale looks."""
    return not scene.is_room and scene.angle is not Angle.ABOVE


def _flags(scene: Cutscene) -> int:
    has_song = any(
        one.kind in (Kind.SONG, Kind.FADE_SONG) and one.start == 0 for one in scene.effects
    )
    return (
        _VEHICLES * can_show_vehicles(scene) * scene.vehicles
        | _DARK * (scene.end is End.DARK)
        | _SONG * scene.map_song
        | _HERE * (scene.start is Start.HERE or scene.is_room)
        | _CUT * (scene.start is Start.CUT)
        | _STAY * (scene.end is End.STAY)
        | _BLACK * (scene.end is End.BLACK)
        | _SONG_FIRST * (scene.battle is not None and not has_song)
    )


def _all_commands(zoom: Zoom, scene: Cutscene, pictures: Pictures) -> Iterator[tuple[int, bytes]]:
    yield from _camera(scene)
    yield from object_commands(zoom, scene, pictures)
    yield from _changes(scene)
    yield from _explosions(zoom, scene)
    for time, data in tile_changes(scene):
        yield time, bytes((Do.TILES, len(data))) + data
    for effect in scene.effects:
        if effect.kind is Kind.SOUND:
            yield effect.start, bytes((Do.SOUND, *effect.values))
        elif effect.kind is Kind.SONG:
            yield effect.start, bytes((Do.SONG, *effect.values))
        elif effect.kind is Kind.FADE_SONG:
            yield effect.start, bytes((Do.FADE_SONG,))
        elif effect.kind is Kind.VOLUME:
            yield effect.start, bytes((Do.VOLUME, _VOLUMES[effect.values[0]]))
        elif effect.kind is Kind.BUTTON:
            yield effect.start, bytes((Do.BUTTON,))
        elif effect.kind in (Kind.PARK, Kind.SWITCH):
            for address, keep, value in set_values(effect):
                yield (
                    effect.start,
                    bytes((Do.SET,)) + address.to_bytes(3, "little") + bytes((keep, value)),
                )


def _camera(scene: Cutscene) -> Iterator[tuple[int, bytes]]:
    if scene.is_room:
        return
    now = 0, 0
    for time, speeds in sorted(_camera_speeds(scene).items()):
        if time < scene.length and speeds != now:
            now = speeds
            yield time, bytes((Do.CAMERA,)) + word(speeds[0]) + word(speeds[1])
    now = 0
    for leg in legs(zoom_keys(scene.camera, scene.angle)):
        if leg.at >= scene.length:
            break
        if leg.jump and leg.at > scene.camera[0].time:
            yield leg.at, bytes((Do.ZOOM,)) + word(leg.x // FINE) + word(leg.speed_x)
        elif leg.speed_x != now:
            yield leg.at, bytes((Do.GLIDE,)) + word(leg.speed_x)
        now = leg.speed_x


def _camera_speeds(scene: Cutscene) -> dict[int, tuple[int, int]]:
    """The speed of the camera from each of these times on."""
    result, path = {}, legs(scene.camera)
    for i, leg in enumerate(path):
        if i and leg.jump:
            # It goes there within one screen, since the map has to come along.
            result[leg.at - 1] = leg.x - path[i - 1].x, leg.y - path[i - 1].y
        result[leg.at] = leg.speed_x, leg.speed_y
    return result


def _changes(scene: Cutscene) -> Iterator[tuple[int, bytes]]:
    light, shakes, quake, tint = brightness_at(scene, 0), False, None, (0, 0)
    layer = None
    for time in range(scene.length):
        if (now := brightness_at(scene, time)) != light:
            light = now
            yield time, bytes((Do.LIGHT, now))
        if (now := shakes_at(scene, time)) != shakes:
            shakes = now
            yield time, bytes((Do.SHAKE, now))
        if (now := quake_at(scene, time)) != quake:
            quake = now
            weaker = 0x80 | min(now.end - time, 0x7F) if now and now.values[0] else 0
            yield time, bytes((Do.QUAKE, weaker or now is not None))
        if (now := tint_at(scene, time)) != tint:
            tint = now
            yield time, bytes((Do.TINT, now[0] | now[1]))
        if scene.is_room and (now := layer_at(scene, time)) != layer:
            layer = now
            seen = _WITHOUT_LAYER_1 if now.alone else _ALL_LAYERS
            yield time, bytes((Do.LAYER,)) + word(now.right) + word(now.down) + bytes((seen,))
        if flashes_at(scene, time):
            yield time, bytes((Do.FLASH,))
    if tint[1] and scene.end is not End.STAY:
        # The map after it has its own colours.
        yield scene.length - 1, bytes((Do.TINT, 0))


def _explosions(zoom: Zoom, scene: Cutscene) -> Iterator[tuple[int, bytes]]:
    now: Effect | None = None
    place = None
    for time in range(scene.length):
        effect = explosions_at(scene, time)
        if effect is not now:
            now, place = effect, None
            if now is None:
                yield time, bytes((Do.CLEAR,))
        if now is None:
            continue
        if (box := explosion_box(zoom, scene, now, time)) != place:
            yield time, _aim(scene, now, box)
            if place is None:
                yield time, _explode(scene, now)
            place = box
        if time == last_new(now):
            yield time, bytes((Do.CALM,))


def _aim(scene: Cutscene, effect: Effect, box: tuple[int, int, int, int]) -> bytes:
    x, y, across, down = box
    ring = effect.values[6] & RING
    # The game counts from the left and the top, and ours from the middle.
    left = x if ring else x - SPREADS[across] // 2
    top = y if ring else y - SPREADS[down] // 2
    if effect.values[6] & ON_MAP and scene.start is Start.HERE:
        across |= FROM_START
    return bytes((Do.AIM,)) + word(_within(left)) + word(_within(top)) + bytes((across, down))


def _within(place: int) -> int:
    """Far beside the screen is all the same."""
    return max(-_FAR, min(place, _FAR))


def _explode(scene: Cutscene, effect: Effect) -> bytes:
    _, _, count, _, _, look, flags, *_ = effect.values
    row = colour_rows(scene).index(EXPLOSION_LOOKS[look])
    other = EXPLOSION_LOOKS[look] == GROUND_EXPLOSION
    return bytes((Do.EXPLODE, count * 4, row - other, 2 * other, flags & RING))
