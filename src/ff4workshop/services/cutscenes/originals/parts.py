"""What the original cutscenes are made of."""

from ff4workshop.model.cutscene import (
    ON_MAP,
    ROOM,
    Actor,
    CameraKey,
    Cutscene,
    Effect,
    End,
    Key,
    Kind,
    Start,
    Turn,
    Way,
)
from ff4workshop.services.cutscenes.explosions import SPREADS
from ff4workshop.services.cutscenes.kinds import object_kinds

ENTERPRISE, RED_WING, FALCON, WHALE, SHIP, TANK = 1, 2, 3, 5, 8, 9
LEVIATHAN, TAIL, WATER, BOMB, SPARKLE, MIST = 14, 15, 17, 20, 21, 22
HOOK, WHIRL_BACK, WHIRL_FRONT, GIANT, LONG_EXPLOSION, WATER_2 = 25, 26, 27, 28, 29, 30
PARTY = 31
OVERWORLD, UNDERGROUND = 0, 1
CENTRE = 112
"""Where the vehicle of the party is, across and down."""
HIGH = 16
"""How far away the camera is when an airship flies."""
BOOM = 0x23
"""The sound of an explosion."""
RED_BLAST, GROUND_BLAST = 0, 1
STILL = Way.WAIT


def tile(x: float, y: float) -> tuple[int, int]:
    return round(x * 16), round(y * 16)


def actor(kind: int, *keys: Key, **more) -> Actor:
    more.setdefault("colours", object_kinds()[kind].colours)
    return Actor(kind, keys=keys, **more)


def still(kind: int, x: int, y: int, turn: Turn = Turn.LEFT, start: int = 0, **more) -> Actor:
    """Something that stays at its place."""
    return actor(kind, Key(start, x, y, STILL, turn), **more)


def enterprise(turn: Turn = Turn.LEFT, **more) -> tuple[Actor, Actor]:
    """The Enterprise of the party, high up and with its hook."""
    until = {"until": more.pop("hook_until")} if "hook_until" in more else {}
    return (
        still(ENTERPRISE, CENTRE, 96, turn, shadow=22, **more),
        still(HOOK, CENTRE, 96, turn, **until),
    )


def here(
    length: int, place: tuple[float, float], actors: tuple[Actor, ...],
    effects: tuple[Effect, ...] = (), *, zoom: int = HIGH, end: End = End.STAY, **more,
) -> Cutscene:  # fmt: skip
    """A cutscene where the party is. The camera does not move unless there is one."""
    more.setdefault("camera", (CameraKey(0, *tile(*place), zoom),))
    return Cutscene(
        length, actors=actors, effects=effects, start=Start.HERE, end=end, map_song=False, **more
    )


def room(length: int, number: int, place: tuple[int, int], *effects: Effect) -> Cutscene:
    """A cutscene on a map with rooms, where the party is."""
    return Cutscene(
        length, (CameraKey(0, *tile(*place)),), ROOM, effects=effects, start=Start.HERE,
        end=End.STAY, map_song=False, room=number,
    )  # fmt: skip


def blast_place(left: int, top: int, across: int, down: int) -> tuple[int, int, int, int]:
    """The game counts from the left and the top, and the editor from the middle."""
    return left + SPREADS[across] // 2, top + SPREADS[down] // 2, across, down


def blasts(
    start: int, length: int, count: int, *places: tuple[int, int, int, int],
    look: int = RED_BLAST, on_map: bool = False,
) -> Effect:  # fmt: skip
    """Explosions around one place or around several in turn, each from blast_place."""
    (x, y, across, down), *more = places
    rest = [value for one in more for value in one]
    values = (x, y, count, across, down, look, ON_MAP * on_map, *rest)
    return Effect(Kind.EXPLOSIONS, start, length, values)


def sounds(number: int, *times: int) -> tuple[Effect, ...]:
    return tuple(Effect(Kind.SOUND, time, 0, (number,)) for time in times)


def fade_in(start: int, length: int) -> Effect:
    return Effect(Kind.FADE_IN, start, length)


def fade_out(start: int, length: int) -> Effect:
    return Effect(Kind.FADE_OUT, start, length)
