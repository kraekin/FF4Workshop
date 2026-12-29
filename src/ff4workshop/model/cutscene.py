"""A cutscene of the editor: a camera over a world map, objects that move, and effects.

Times are in screens, of which there are 60 in a second. Places are in pixels.
"""

from dataclasses import dataclass, replace
from enum import IntEnum

SCREENS = 60
"""How many screens the console shows in a second."""
ORIGINAL_CUTSCENES = 65
"""Numbers below this belong to the original cutscenes."""
CUTSCENE_COUNT = 255
"""255 ends an event, so it cannot be a number."""
WHOLE = 0xFFFF
"""An object that stays until the cutscene is over."""
LONGEST = 0xFFFE
ROOM = 3
"""The number after the three worlds: a cutscene on a map with rooms, where the party is."""


class Start(IntEnum):
    """How a cutscene gets to its place."""

    FADE = 0
    """The screen gets dark, and then the world is there."""
    CUT = 1
    """The world is there at once."""
    HERE = 2
    """The map that is on the screen stays, and the camera begins where the party is."""


class End(IntEnum):
    """What is there after a cutscene."""

    BACK = 0
    """The map where it began."""
    DARK = 1
    """Nothing. The next map gets bright by itself."""
    STAY = 2
    """The map of the cutscene, and the party is where the camera is."""
    BLACK = 3
    """Nothing, and the next map is dark as well until a step of the event makes it bright. Most
    of the original cutscenes end like this."""


class Angle(IntEnum):
    """From where the camera looks at a world map."""

    AIRSHIP = 0
    WHALE = 1
    """The Lunar Whale flies higher."""
    ABOVE = 2
    """Straight down, so that nothing is smaller than the rest."""


class Way(IntEnum):
    """How something gets from one place to the next."""

    STEADY = 0
    SOFT = 1
    """Start slowly, and slow down at the end."""
    WAIT = 2
    """Stay, and be at the next place all at once."""


class Turn(IntEnum):
    """Where an object faces. The first four are as in the game."""

    UP = 0
    RIGHT = 1
    DOWN = 2
    LEFT = 3
    AS_IT_MOVES = 4


@dataclass(frozen=True, slots=True)
class Key:
    """Where an object is at a time."""

    time: int
    x: int
    y: int
    way: Way = Way.STEADY
    turn: Turn = Turn.AS_IT_MOVES


@dataclass(frozen=True, slots=True)
class CameraKey:
    """What is in the middle of the screen at a time, and how far away it is."""

    time: int
    x: int
    y: int
    zoom: int = 0
    way: Way = Way.STEADY


@dataclass(frozen=True, slots=True)
class Actor:
    """An object. It appears at its first key, which it always has."""

    kind: int
    colours: int
    keys: tuple[Key, ...]
    until: int = WHOLE
    on_ground: bool = False
    """Its places are on the map, so it moves away when the camera moves."""
    shadow: int = 0
    """How far below it its shadow is. 0 is none."""
    name: str = ""
    shadow_stays: bool = False
    """The shadow stays on its line of the screen when the object rises or lands."""
    shadow_faint: bool = False
    """The shadow is small, and one can see through it, as when the camera is near."""
    blinks: bool = False
    """It blinks when it appears, more and more often, until it is there all the time."""

    @property
    def start(self) -> int:
        return self.keys[0].time

    def with_key(self, key: Key) -> "Actor":
        """Add a key, or replace the one at the same time."""
        return replace(self, keys=put_key(self.keys, key))


class Kind(IntEnum):
    """Kinds of effects, and what their values are."""

    FADE_IN = 0
    FADE_OUT = 1
    SHAKE = 2
    FLASH = 3
    EXPLOSIONS = 4
    """X, Y, how many at once (1 to 8), spread across and down (0 to 3), look (0 or 1), and RING and
    ON_MAP. Up to three more places can follow, each with X, Y and the two spreads."""
    SOUND = 5
    """The number of the sound."""
    SONG = 6
    """The number of the song."""
    FADE_SONG = 7
    TINT = 8
    """The map gets a colour: which one (TINTS), how strong at the start and at the end (0 to 31),
    and how many screens until it is back at the start, or 0."""
    LIGHTS = 9
    """Things that fly in a circle: how (SPIRAL or KNOT), X, Y, the number and the colours of the
    object, how many, how far from the middle at the start and at the end, and how they turn."""
    TILES = 10
    """Other tiles on the map: X and Y in tiles, how many across and down, and all pieces of 8 by 8
    pixels, row by row."""
    PARK = 11
    """Put a vehicle on a world map: which one, whether it can be seen, X and Y in tiles, the world,
    and whether the party gets out of it."""
    SWITCH = 12
    """Turn a story switch on or off."""
    QUAKE = 13
    """The map jumps up and down: 0 for wildly, or 1 if it gets weaker, as after a heavy step."""
    VOLUME = 14
    """The music gets quiet (0), or as loud as before (1)."""
    LAYER = 15
    """Layer 2 of a map with rooms moves away from layer 1: how far right and down at the start and
    at the end, and whether layer 1 disappears."""
    BUTTON = 16
    """Everything stands still until somebody presses a button."""


RING, ON_MAP = 1, 2
SPIRAL, KNOT = 0, 1
PARKED = ("Hovercraft", "Enterprise", "Falcon", "Big Whale", "Ship")
"""What can be parked, in the order of the game's variables."""
BLUE, GREEN, RED = 0x80, 0x40, 0x20
STRONGEST = 31


@dataclass(frozen=True, slots=True)
class Effect:
    kind: Kind
    start: int
    length: int = 0
    values: tuple[int, ...] = ()

    @property
    def end(self) -> int:
        return self.start + self.length


@dataclass(frozen=True, slots=True)
class Cutscene:
    length: int
    camera: tuple[CameraKey, ...]
    world: int = 0
    angle: Angle = Angle.AIRSHIP
    actors: tuple[Actor, ...] = ()
    """The first is in front of the others."""
    effects: tuple[Effect, ...] = ()
    vehicles: bool = False
    """Also show the vehicles that the party has left on the map."""
    end: End = End.BACK
    map_song: bool = True
    """At the end, the music of the map plays again."""
    start: Start = Start.FADE
    room: int = 0
    """The number of the map, if this is not on a world map."""
    battle: int | None = None
    """A battle that comes first."""

    @property
    def is_room(self) -> bool:
        return self.world == ROOM

    @property
    def stays_dark(self) -> bool:
        return self.end in (End.DARK, End.BLACK)


def put_key[K: (Key, CameraKey)](keys: tuple[K, ...], key: K) -> tuple[K, ...]:
    others = [other for other in keys if other.time != key.time]
    return tuple(sorted([*others, key], key=lambda one: one.time))


_VALUES = {
    Kind.EXPLOSIONS: (7, 11, 15, 19), Kind.SOUND: (1,), Kind.SONG: (1,), Kind.TINT: (4,),
    Kind.LIGHTS: (9,), Kind.PARK: (6,), Kind.SWITCH: (2,),
    Kind.QUAKE: (1,), Kind.VOLUME: (1,), Kind.LAYER: (5,),
}  # fmt: skip


def has_right_values(effect: Effect) -> bool:
    """Whether an effect has as many values as it needs."""
    if effect.kind is Kind.TILES:
        size = effect.values[2:4]
        return len(size) == 2 and len(effect.values) == 4 + 4 * size[0] * size[1]
    return len(effect.values) in _VALUES.get(effect.kind, (0,))
