"""Where the effects of a cutscene are, so that the mouse can pull them."""

from dataclasses import dataclass, replace

from ff4workshop.model.cutscene import ON_MAP, RING, Cutscene, Effect, Kind
from ff4workshop.services.cutscenes import editing
from ff4workshop.services.cutscenes.explosions import SPREADS, places
from ff4workshop.services.cutscenes.motion import camera_at, to_map, to_screen
from ff4workshop.services.cutscenes.zoom import SPRITE_SIZE, Zoom

MOST_PLACES = 4
_FIRST, _MORE = 7, 4
"""Explosions have seven values, and four more for each other place."""
_RING_SIZE = 68
_HALF = SPRITE_SIZE // 2
_WIDTH, _HEIGHT = editing.FULL_SCREEN
_LARGEST = 4095
_APART = 24


@dataclass(frozen=True, slots=True)
class Spot:
    """An area on the screen, around its middle."""

    at: int
    """Which of the values are its place."""
    x: int
    y: int
    right: int
    below: int
    is_round: bool = False


def is_ring(effect: Effect) -> bool:
    return bool(effect.values[6] & RING)


def on_map(effect: Effect) -> bool:
    return effect.kind is Kind.EXPLOSIONS and bool(effect.values[6] & ON_MAP)


def _with_bit(effect: Effect, bit: int, on: bool) -> Effect:
    bits = effect.values[6] & ~bit | bit * on
    return replace(effect, values=(*effect.values[:6], bits, *effect.values[7:]))


def set_ring(effect: Effect, on: bool) -> Effect:
    return _with_bit(effect, RING, on)


def count(effect: Effect) -> int:
    return len(places(effect))


def set_count(effect: Effect, wanted: int) -> Effect:
    """More places are next to the last one."""
    values = effect.values[: _FIRST + (wanted - 1) * _MORE]
    while len(values) < _FIRST + (wanted - 1) * _MORE:
        x, y, across, down = places(replace(effect, values=values))[-1]
        values = (*values, x + _APART, y, across, down)
    return replace(effect, values=values)


def _places_at(effect: Effect) -> list[int]:
    """Where the places are in the values."""
    if effect.kind is Kind.LIGHTS:
        return [1]
    if effect.kind is not Kind.EXPLOSIONS:
        return []
    return [0, *range(_FIRST, len(effect.values), _MORE)]


def set_on_map(zoom: Zoom, scene: Cutscene, index: int, time: int, on: bool) -> Cutscene:
    """Move with the map or with the screen. At this moment, they are where they were."""
    effect = scene.effects[index]
    if on_map(effect) == on:
        return scene
    camera, change = camera_at(scene, time), to_map if on else to_screen
    values = list(effect.values)
    for at in _places_at(effect):
        x, y = change(zoom, scene, camera, values[at] - _HALF, values[at + 1] - _HALF)
        values[at : at + 2] = _within(x + _HALF, y + _HALF, on)
    new = _with_bit(replace(effect, values=tuple(values)), ON_MAP, on)
    return editing.with_effect(scene, index, new)


def _within(x: int, y: int, on_map: bool) -> tuple[int, int]:
    right, below = (_LARGEST, _LARGEST) if on_map else (_WIDTH - 1, _HEIGHT - 1)
    return max(0, min(x, right)), max(0, min(y, below))


def spots(zoom: Zoom, scene: Cutscene, index: int, time: int) -> list[Spot]:
    effect = scene.effects[index]
    if effect.kind is Kind.LIGHTS:
        _, x, y, *_, first, last, _ = effect.values
        size = max(first, last)
        return [Spot(1, x + _HALF, y + _HALF, size, size, True)]
    if effect.kind is not Kind.EXPLOSIONS:
        return []
    result = []
    for at, (x, y, across, down) in zip(_places_at(effect), places(effect), strict=True):
        if on_map(effect):
            x, y = to_screen(zoom, scene, camera_at(scene, time), x - _HALF, y - _HALF)
            x, y = x + _HALF, y + _HALF
        ring = is_ring(effect)
        right, below = (_RING_SIZE,) * 2 if ring else (SPREADS[across] // 2, SPREADS[down] // 2)
        result.append(Spot(at, x, y, right, below, ring))
    return result


def drag(
    zoom: Zoom, scene: Cutscene, index: int, at: int, time: int, right: int, down: int
) -> Cutscene:
    """Move one of the places by so many pixels of the screen."""
    effect = scene.effects[index]
    x, y = effect.values[at : at + 2]
    if on_map(effect):
        camera = camera_at(scene, time)
        across, line = to_screen(zoom, scene, camera, x - _HALF, y - _HALF)
        a = to_map(zoom, scene, camera, across, line)
        b = to_map(zoom, scene, camera, across + right, line + down)
        right, down = b[0] - a[0], b[1] - a[1]
    x, y = _within(x + right, y + down, on_map(effect))
    return editing.set_value(editing.set_value(scene, index, at, x), index, at + 1, y)
