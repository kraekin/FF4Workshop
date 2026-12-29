"""What is on the screen at any moment of a cutscene.

The preview draws this, and services/cutscenes/compiling.py turns it into commands for the game, so
both always agree.
"""

from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache

from ff4workshop.model.cutscene import (
    WHOLE,
    Actor,
    CameraKey,
    Cutscene,
    Effect,
    Key,
    Kind,
    Turn,
    Way,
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
    steps = _fine_zooms(scene.camera, scene.far)
    shown = steps[min(max(time, 0), len(steps) - 1)]
    return CameraView(x, y, _between(first.zoom, second.zoom, share), shown)


def zoom_keys(keys: tuple[CameraKey, ...], far: bool) -> tuple[Key, ...]:
    """The zoom as a path, across, so the game can count it like any other."""
    return tuple(Key(key.time, fine(far, key.zoom), 0, key.way) for key in keys)


@lru_cache(64)
def _fine_zooms(keys: tuple[CameraKey, ...], far: bool) -> tuple[int, ...]:
    """The zoom on each screen until it stays the same."""
    path = zoom_keys(keys, far)
    # At the end, the game can need two more screens.
    times = range(keys[-1].time + 3)
    return tuple(as_the_game_can(place_on(path, time)[0] for time in times))


def is_there(actor: Actor, time: int) -> bool:
    return actor.start <= time and (actor.until == WHOLE or time < actor.until)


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
    view = zoom.view(scene.far, camera.fine)
    left, top = camera.x - CAMERA + MIDDLE_X, camera.y + MAP_MIDDLE
    across, line = view.to_screen(x + _HALF - left, y + _HALF - top)
    return across - _HALF, line - _HALF


def to_map(zoom: Zoom, scene: Cutscene, camera: CameraView, x: int, y: int) -> tuple[int, int]:
    """The other way around."""
    view = zoom.view(scene.far, camera.fine)
    left, top = camera.x - CAMERA + MIDDLE_X, camera.y + MAP_MIDDLE
    across, down = view.to_map(x + _HALF, y + _HALF)
    return across + left - _HALF, down + top - _HALF


def place_at(zoom: Zoom, scene: Cutscene, actor: Actor, time: int) -> Place | None:
    if not is_there(actor, time):
        return None
    x, y = own_place(actor, time)
    if actor.on_ground:
        x, y = to_screen(zoom, scene, camera_at(scene, time), x, y)
    return Place(x, y, turn_at(actor, time))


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
