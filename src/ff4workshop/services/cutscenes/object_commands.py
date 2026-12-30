"""The commands for objects, their shadows, and lights: where they are, and how they move."""

from collections.abc import Iterator
from dataclasses import astuple, dataclass, replace
from functools import lru_cache

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import Actor, CameraKey, Cutscene, Effect, Start
from ff4workshop.services.cutscenes.commands import Do, Pictures, word
from ff4workshop.services.cutscenes.fitting import Piece, fit_both
from ff4workshop.services.cutscenes.kinds import FLASHING, SHADOW_COLOURS, WHITE, object_kinds
from ff4workshop.services.cutscenes.legs import legs
from ff4workshop.services.cutscenes.lights import ahead, circles, lights_of
from ff4workshop.services.cutscenes.limits import MOST_OBJECTS, circle_groups
from ff4workshop.services.cutscenes.motion import (
    is_shown,
    picture_at,
    place_at,
    shadow_at,
)
from ff4workshop.services.cutscenes.rows import colour_rows
from ff4workshop.services.cutscenes.zoom import Zoom

FROM_START = 0x80
"""Added to the number of an object: its place depends on where the party was."""
_ABOVE_ALL = 0x10
"""Added to colours, so that an object is in front of every part of a map with rooms."""
_NOWHERE = CameraKey(0, 0, 0)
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


def object_commands(zoom: Zoom, scene: Cutscene, pictures: Pictures) -> Iterator[_Command]:
    rows = colour_rows(scene)
    slots = iter(range(MOST_OBJECTS))

    def row_of(colours: int) -> int:
        return rows.index(colours) * 2 | _ABOVE_ALL * scene.is_room

    for effect, group in circle_groups(scene):
        if group is None or effect.start >= scene.length:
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
        yield effect.start, _circling(effect, group, own[0])
        if effect.end < scene.length:
            yield effect.end, bytes((Do.LIGHTS_OFF, group))
            for slot in own:
                yield effect.end, bytes((Do.HIDE, slot))
    own = [next(slots) for _ in scene.actors]
    below = [next(slots) if actor.shadow else None for actor in scene.actors]
    found = [
        _object(
            zoom, _stage(scene, actor), pictures, actor, own[i], below[i], row_of(actor.colours),
            row_of(SHADOW_COLOURS) if actor.shadow else 0,
        )
        for i, actor in enumerate(scene.actors)
    ]  # fmt: skip
    for commands, _ in found:
        yield from commands
    for _, commands in found:
        yield from commands


def _stage(scene: Cutscene, actor: Actor) -> Cutscene:
    """What the commands of an object depend on besides itself."""
    return replace(
        scene, actors=(), effects=(), camera=scene.camera if actor.on_ground else (_NOWHERE,)
    )


@lru_cache(512)
def _object(
    zoom: Zoom, scene: Cutscene, pictures: Pictures, actor: Actor, slot: int, below: int | None,
    row: int, shadow_row: int,
) -> tuple[tuple[_Command, ...], tuple[_Command, ...]]:  # fmt: skip
    """The commands for an object, and those for its shadow. They are kept, because only a few
    objects are different after each change."""
    kind = object_kinds().get(actor.kind)
    if kind is None:
        raise DataError(f"There is no object number {actor.kind}")
    parts, shadow = [], []
    for time in range(actor.start, scene.length):
        if (place := place_at(zoom, scene, actor, time)) is None:
            break
        look = pictures.place(picture_at(actor, place))
        parts.append(_Part(time, place.x, place.y, look))
        if actor.shadow:
            x, y, picture = shadow_at(zoom, scene, actor, place, time)
            shadow.append(_Part(time, x, y, pictures.place(picture)))
    if not parts:
        return (), ()
    first, colours = [], (row & ~_ABOVE_ALL) // 2 + 1
    if kind.turns and actor.colours < WHITE:
        first.append((parts[0].time, bytes((Do.TURN, colours, actor.colours))))
    if actor.colours == FLASHING:
        first.append((parts[0].time, bytes((Do.SHINE, colours))))
    own = (*first, *_shown(scene, slot, row, parts, actor))
    if below is None:
        return own, ()
    stays = actor.shadow_stays
    return own, tuple(_shown(scene, below, shadow_row, shadow, actor, own_way=stays))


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
