"""The commands for objects, their shadows, and lights: where they are, and how they move."""

from collections.abc import Iterator
from dataclasses import astuple, dataclass

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import Actor, Cutscene, Effect, Kind, Start
from ff4workshop.services.cutscenes.commands import Do, Pictures, word
from ff4workshop.services.cutscenes.fitting import Piece, fit_both
from ff4workshop.services.cutscenes.kinds import FLASHING, SHADOW_COLOURS, WHITE, object_kinds
from ff4workshop.services.cutscenes.legs import legs
from ff4workshop.services.cutscenes.lights import ahead, circles, lights, lights_of
from ff4workshop.services.cutscenes.motion import (
    is_shown,
    of_kind,
    picture_at,
    place_at,
    shadow_at,
)
from ff4workshop.services.cutscenes.rows import colour_rows
from ff4workshop.services.cutscenes.zoom import Zoom

MOST_OBJECTS = 32
"""Shadows and lights count as well."""
FROM_START = 0x80
"""Added to the number of an object: its place depends on where the party was."""
MOST_CIRCLES = 4
"""The game can move so many groups of lights at once."""
_ABOVE_ALL = 0x10
"""Added to colours, so that an object is in front of every part of a map with rooms."""
_Command = tuple[int, bytes]
_Speeds = dict[int, tuple[bool, int, int]]
"""When an object gets another speed, counted from its start, and whether it jumps there."""


@dataclass(frozen=True, slots=True)
class _Part:
    """An object on one screen."""

    time: int
    x: int
    y: int
    picture: int


def objects_needed(scene: Cutscene) -> int:
    shadows = sum(bool(actor.shadow) for actor in scene.actors)
    return len(scene.actors) + shadows + sum(1 for _ in lights(scene))


def object_commands(zoom: Zoom, scene: Cutscene, pictures: Pictures) -> Iterator[_Command]:
    rows = colour_rows(scene)
    if objects_needed(scene) > MOST_OBJECTS:
        raise DataError(f"There are more than {MOST_OBJECTS} objects and shadows")
    slots = iter(range(MOST_OBJECTS))

    def row_of(colours: int) -> int:
        return rows.index(colours) * 2 | _ABOVE_ALL * scene.is_room

    for number, effect in enumerate(of_kind(scene, Kind.LIGHTS)):
        if effect.start >= scene.length:
            continue
        own = [next(slots) for _ in lights_of(effect)]
        for slot, light in zip(own, lights_of(effect), strict=True):
            x, y = light.place(effect.start) or (0, 0)
            look = object_kinds()[light.actor.kind].pictures[0]
            yield (
                effect.start,
                bytes((Do.PUT, slot)) + word(x) + word(y) + word(0) * 2
                + word(pictures.place(look)) + bytes((row_of(light.actor.colours),)),
            )  # fmt: skip
        yield effect.start, _circling(effect, number % MOST_CIRCLES, own[0])
        if effect.end < scene.length:
            yield effect.end, bytes((Do.LIGHTS_OFF, number % MOST_CIRCLES))
            for slot in own:
                yield effect.end, bytes((Do.HIDE, slot))
    shadows = []
    for actor in scene.actors:
        kind = object_kinds().get(actor.kind)
        if kind is None:
            raise DataError(f"There is no object number {actor.kind}")
        parts, below = [], []
        for time in range(actor.start, scene.length):
            if (place := place_at(zoom, scene, actor, time)) is None:
                break
            look = pictures.place(picture_at(actor, place))
            parts.append(_Part(time, place.x, place.y, look))
            if actor.shadow:
                x, y, picture = shadow_at(zoom, scene, actor, place, time)
                below.append(_Part(time, x, y, pictures.place(picture)))
        slot = next(slots)
        if actor.shadow:
            shadows.append((actor, below))
        if not parts:
            continue
        if kind.turns and actor.colours < WHITE:
            yield parts[0].time, bytes((Do.TURN, rows.index(actor.colours) + 1, actor.colours))
        if actor.colours == FLASHING:
            yield parts[0].time, bytes((Do.SHINE, rows.index(FLASHING) + 1))
        yield from _shown(scene, slot, row_of(actor.colours), parts, actor)
    for actor, parts in shadows:
        yield from _shown(
            scene, next(slots), row_of(SHADOW_COLOURS), parts, actor, own_way=actor.shadow_stays
        )


def _circling(effect: Effect, group: int, slot: int) -> bytes:
    """The game works out the places of lights itself."""
    start, speed = circles(effect)
    pairs = zip(astuple(start), astuple(speed), strict=True)
    result = bytes((Do.LIGHTS, group, effect.values[5], 0)) + word(slot * 16)
    result += b"".join(word(value) for pair in pairs for value in pair)
    result += word(effect.values[1]) + word(effect.values[2])
    for number in range(effect.values[5]):
        result += bytes(ahead(effect, number))
    return result


def _runs(parts: list[_Part], actor: Actor | None) -> Iterator[list[_Part]]:
    """The times at which an object can be seen."""
    run: list[_Part] = []
    for part in parts:
        if actor is None or is_shown(actor, part.time):
            run.append(part)
        elif run:
            yield run
            run = []
    if run:
        yield run


def _shown(
    scene: Cutscene, slot: int, row: int, parts: list[_Part], actor: Actor | None,
    *, own_way: bool = False,
) -> Iterator[_Command]:  # fmt: skip
    """The commands for one object."""
    where = slot
    if actor and actor.on_ground and scene.start is Start.HERE:
        where |= FROM_START
    # Something on the ground moves on the screen whenever the camera does, in its own way.
    own_way = own_way or actor is None or actor.on_ground or actor.blinks
    for run in _runs(parts, actor):
        first = run[0].time
        if own_way:
            speeds = _fitted([(part.x, part.y) for part in run])
        else:
            speeds = _path(actor, run[-1].time)
        for at, part in enumerate(run):
            change = speeds.get(at)
            moves = word(change[1]) + word(change[2]) if change else b""
            if change and change[0]:
                yield (
                    first + at,
                    bytes((Do.PUT, where)) + word(part.x) + word(part.y) + moves
                    + word(part.picture) + bytes((row,)),
                )  # fmt: skip
                continue
            if change:
                yield first + at, bytes((Do.GO, slot)) + moves
            if part.picture != run[at - 1].picture:
                yield first + at, bytes((Do.LOOK, slot)) + word(part.picture) + bytes((row,))
        if run[-1].time + 1 < scene.length:
            yield run[-1].time + 1, bytes((Do.HIDE, slot))


def _path(actor: Actor, last: int) -> _Speeds:
    result: _Speeds = {}
    now = None
    for leg in legs(actor.keys):
        if leg.at <= last and (leg.jump or (leg.speed_x, leg.speed_y) != now):
            now = leg.speed_x, leg.speed_y
            result[leg.at - actor.start] = leg.jump, *now
    return result


def _fitted(places: list[tuple[int, int]]) -> _Speeds:
    return {
        at: (across.jump and across.at == at, across.speed, down.speed)
        for at, across, down in _together(*fit_both(places))
    }


def _together(x: list[Piece], y: list[Piece]) -> Iterator[tuple[int, Piece, Piece]]:
    """Both directions, whenever one of them changes."""
    across, down = {piece.at: piece for piece in x}, {piece.at: piece for piece in y}
    now_x, now_y = x[0], y[0]
    for time in sorted({*across, *down}):
        now_x, now_y = across.get(time, now_x), down.get(time, now_y)
        yield time, now_x, now_y
