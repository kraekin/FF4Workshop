"""What is on the screen at any moment of a cutscene.

The preview draws this, and services/cutscenes/compiling.py turns it into commands for the game, so
both always agree.
"""

from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache

from ff4workshop.model.cutscene import (
    ON_MAP,
    WHOLE,
    Actor,
    Angle,
    CameraKey,
    Cutscene,
    Effect,
    Key,
    Kind,
    Turn,
    Way,
)
from ff4workshop.services.cutscenes.explosions import Box, place_number, places
from ff4workshop.services.cutscenes.kinds import (
    Picture,
    faint_shadow,
    object_kinds,
    shadow_below,
    shadow_of,
)
from ff4workshop.services.cutscenes.legs import place_on
from ff4workshop.services.cutscenes.zoom import (
    CAMERA,
    MAP_MIDDLE,
    MIDDLE_X,
    SPRITE_SIZE,
    Zoom,
    as_the_game_can,
    fine,
)

BRIGHT = 15
FLASH_TIME = 8
"""Screens between two flashes."""
BLINK_TIME = 255
"""Screens until something that blinks is there all the time."""
_JUMP = 8
"""How far the map jumps in a wild quake."""
_HALF = SPRITE_SIZE // 2
_FINE = 1024


@dataclass(frozen=True, slots=True)
class CameraView:
    x: int
    y: int
    zoom: int
    fine: int
    """The zoom that is shown, in the steps of Zoom.view."""


@dataclass(frozen=True, slots=True)
class Place:
    """An object on the screen. It is as large as 16 by 16 pixels, whatever its picture."""

    x: int
    y: int
    turn: Turn
    moves: bool = True


def _share(way: Way, passed: int, whole: int) -> int:
    """How much of the way is done, from 0 to _FINE."""
    if way is Way.WAIT or not whole:
        return 0
    part = passed * _FINE // whole
    return part if way is Way.STEADY else (3 * _FINE - 2 * part) * part * part // _FINE**2


def _between(a: int, b: int, share: int) -> int:
    return a + ((b - a) * share + _FINE // 2) // _FINE


def _around(keys: tuple, time: int) -> tuple:
    """The key before a time, and the one after it."""
    after = bisect_right(keys, time, key=lambda key: key.time)
    first = keys[max(after - 1, 0)]
    return first, keys[after] if after < len(keys) else first


def camera_at(scene: Cutscene, time: int) -> CameraView:
    first, second = _around(scene.camera, time)
    first: CameraKey
    share = _share(first.way, max(time - first.time, 0), second.time - first.time)
    x, y = place_on(scene.camera, time)
    steps = _fine_zooms(scene.camera, scene.angle)
    shown = steps[min(max(time, 0), len(steps) - 1)]
    return CameraView(x, y, _between(first.zoom, second.zoom, share), shown)


def zoom_keys(keys: tuple[CameraKey, ...], angle: Angle) -> tuple[Key, ...]:
    """The zoom as a path, across, so the game can count it like any other."""
    return tuple(Key(key.time, fine(angle, key.zoom), 0, key.way) for key in keys)


@lru_cache(64)
def _fine_zooms(keys: tuple[CameraKey, ...], angle: Angle) -> tuple[int, ...]:
    """The zoom on each screen until it stays the same."""
    path = zoom_keys(keys, angle)
    # At the end, the game can need two more screens.
    times = range(keys[-1].time + 3)
    return tuple(as_the_game_can(place_on(path, time)[0] for time in times))


def is_there(actor: Actor, time: int) -> bool:
    return actor.start <= time and (actor.until == WHOLE or time < actor.until)


def is_shown(actor: Actor, time: int) -> bool:
    """Whether it can be seen. What blinks is there on more and more screens. (Special_21)"""
    if not is_there(actor, time):
        return False
    passed = time - actor.start + 1
    if not actor.blinks or passed >= BLINK_TIME:
        return True
    return passed * (passed + 1) // 2 // 256 > passed * (passed - 1) // 2 // 256


def turn_at(actor: Actor, time: int) -> Turn:
    """Where an object faces. If it stops, it stays as it was."""
    at = bisect_right(actor.keys, time, key=lambda key: key.time) - 1
    if actor.keys[max(at, 0)].turn is not Turn.AS_IT_MOVES:
        return actor.keys[max(at, 0)].turn
    # Look back for the last movement, and if there is none, for the next one.
    for i in (*range(max(at, 0), -1, -1), *range(max(at, 0) + 1, len(actor.keys))):
        if i < at and actor.keys[i].turn is not Turn.AS_IT_MOVES:
            return actor.keys[i].turn
        if i + 1 < len(actor.keys):
            found = _direction(actor.keys[i], actor.keys[i + 1])
            if found is not None:
                return found
    return Turn.RIGHT


def _direction(a: Key, b: Key) -> Turn | None:
    right, down = b.x - a.x, b.y - a.y
    if (right, down) == (0, 0) or a.way is Way.WAIT:
        return None
    if abs(right) >= abs(down):
        return Turn.RIGHT if right > 0 else Turn.LEFT
    return Turn.DOWN if down > 0 else Turn.UP


def own_place(actor: Actor, time: int) -> tuple[int, int]:
    """Where an object is, on the map or on the screen."""
    return place_on(actor.keys, time)


def to_screen(zoom: Zoom, scene: Cutscene, camera: CameraView, x: int, y: int) -> tuple[int, int]:
    """Where something of 16 by 16 pixels on the map is on the screen."""
    view = zoom.view(scene.angle, camera.fine)
    left, top = camera.x - CAMERA + MIDDLE_X, camera.y + MAP_MIDDLE
    across, line = view.to_screen(x + _HALF - left, y + _HALF - top)
    return across - _HALF, line - _HALF


def to_map(zoom: Zoom, scene: Cutscene, camera: CameraView, x: int, y: int) -> tuple[int, int]:
    """The other way around."""
    view = zoom.view(scene.angle, camera.fine)
    left, top = camera.x - CAMERA + MIDDLE_X, camera.y + MAP_MIDDLE
    across, down = view.to_map(x + _HALF, y + _HALF)
    return across + left - _HALF, down + top - _HALF


def place_at(zoom: Zoom, scene: Cutscene, actor: Actor, time: int) -> Place | None:
    if not is_there(actor, time):
        return None
    x, y = own_place(actor, time)
    if actor.on_ground:
        x, y = to_screen(zoom, scene, camera_at(scene, time), x, y)
    return Place(x, y, turn_at(actor, time), moves_at(actor, time))


def moves_at(actor: Actor, time: int) -> bool:
    """Whether an object is on its way to another place."""
    first, second = _around(actor.keys, time)
    return first.way is not Way.WAIT and (first.x, first.y) != (second.x, second.y)


def picture_at(actor: Actor, place: Place) -> Picture:
    return object_kinds()[actor.kind].picture(place.turn, actor.start, place.moves)


def shadow_at(
    zoom: Zoom, scene: Cutscene, actor: Actor, place: Place, time: int
) -> tuple[int, int, Picture]:
    """Where the shadow of an object is, and its picture."""
    small = faint_shadow(0) if actor.shadow_faint else None
    if not actor.shadow_stays:
        return place.x, place.y + actor.shadow, small or shadow_of(actor.shadow)
    x, _ = own_place(actor, time)
    line = actor.keys[0].y + actor.shadow
    if actor.on_ground:
        x, line = to_screen(zoom, scene, camera_at(scene, time), x, line)
    return x, line, small or shadow_below(line - place.y, actor.shadow)


# Effects


def of_kind(scene: Cutscene, *kinds: Kind) -> list[Effect]:
    return sorted((one for one in scene.effects if one.kind in kinds), key=lambda one: one.start)


def brightness_at(scene: Cutscene, time: int) -> int:
    fades = of_kind(scene, Kind.FADE_IN, Kind.FADE_OUT)
    now = 0 if fades and fades[0].kind is Kind.FADE_IN else BRIGHT
    for i, fade in enumerate(fades):
        if time < fade.start:
            break
        # The next one goes on from where this one is.
        until = fades[i + 1].start if i + 1 < len(fades) else time
        passed = min(time, until) - fade.start
        goal = BRIGHT if fade.kind is Kind.FADE_IN else 0
        share = min(passed * _FINE // fade.length, _FINE) if fade.length else _FINE
        now += round((goal - now) * share / _FINE)
    return now


def shakes_at(scene: Cutscene, time: int) -> bool:
    return any(one.start <= time < one.end for one in of_kind(scene, Kind.SHAKE))


def flashes_at(scene: Cutscene, time: int) -> bool:
    return any(
        one.start <= time < max(one.end, one.start + 1) and (time - one.start) % FLASH_TIME == 0
        for one in of_kind(scene, Kind.FLASH)
    )


def explosions_at(scene: Cutscene, time: int) -> Effect | None:
    """Only one group of explosions can be there at a time. A new one ends the one before."""
    found = [one for one in of_kind(scene, Kind.EXPLOSIONS) if one.start <= time < one.end]
    return found[-1] if found else None


def explosion_box(zoom: Zoom, scene: Cutscene, effect: Effect, time: int) -> Box:
    """Where new explosions are at a time, on the screen."""
    x, y, across, down = places(effect)[place_number(effect, time)]
    if effect.values[6] & ON_MAP:
        x, y = to_screen(zoom, scene, camera_at(scene, time), x - _HALF, y - _HALF)
        x, y = x + _HALF, y + _HALF
    return x, y, across, down


def quake_at(scene: Cutscene, time: int) -> Effect | None:
    """What makes the map jump at a time."""
    found = [one for one in of_kind(scene, Kind.QUAKE) if one.start <= time < one.end]
    return found[-1] if found else None


def jump_at(scene: Cutscene, time: int) -> int:
    """How many pixels the map has jumped. The game picks them at random if it is wild."""
    quake = quake_at(scene, time)
    if quake is None:
        return 0
    if not quake.values[0]:
        return _JUMP * (time * 5 >> 1 & 1)
    left = quake.end - time - 1
    return left // 2 * (left & 1)


def tint_at(scene: Cutscene, time: int) -> tuple[int, int]:
    """Which colours the map loses, and how much of them, from 0 to 31."""
    found = [one for one in of_kind(scene, Kind.TINT) if one.start <= time]
    if not found:
        return 0, 0
    colours, first, last, pulse = found[-1].values
    passed, whole = min(time - found[-1].start, found[-1].length), found[-1].length
    if pulse:
        passed, whole = passed % pulse * 2, pulse
        passed = min(passed, 2 * whole - passed)
    return colours, first + (last - first) * passed // whole if whole else last


@dataclass(frozen=True, slots=True)
class LayerView:
    """How far layer 2 is from its place on the map, and whether layer 1 is gone."""

    right: int
    down: int
    alone: bool


def layer_at(scene: Cutscene, time: int) -> LayerView | None:
    found = [one for one in of_kind(scene, Kind.LAYER) if one.start <= time]
    if not found:
        return None
    first_x, first_y, last_x, last_y, alone = found[-1].values
    whole = found[-1].length
    share = _share(Way.STEADY, min(time - found[-1].start, whole), whole) if whole else _FINE
    return LayerView(
        _between(first_x, last_x, share), _between(first_y, last_y, share), bool(alone)
    )


def tiles_at(scene: Cutscene, time: int) -> tuple[Effect, ...]:
    """The changes to the map until a time."""
    return tuple(one for one in of_kind(scene, Kind.TILES) if one.start <= time)
