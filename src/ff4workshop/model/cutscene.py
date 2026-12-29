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
    """X, Y, how many at once (1 to 8), spread across and down (0 to 3), look (0 or 1), and 1 if
    they are in a ring."""
    SOUND = 5
    """The number of the sound."""
    SONG = 6
    """The number of the song."""
    FADE_SONG = 7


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
    far: bool = False
    """The view of the Lunar Whale, from higher up."""
    actors: tuple[Actor, ...] = ()
    """The first is in front of the others."""
    effects: tuple[Effect, ...] = ()
    vehicles: bool = False
    """Also show the vehicles that the party has left on the map."""
    stays_dark: bool = False
    """The screen stays dark, and the event has to go to a map. Otherwise the cutscene goes back
    to where it began."""
    map_song: bool = True
    """Going back also plays the music of the map again."""


def put_key[K: (Key, CameraKey)](keys: tuple[K, ...], key: K) -> tuple[K, ...]:
    others = [other for other in keys if other.time != key.time]
    return tuple(sorted([*others, key], key=lambda one: one.time))


VALUES = {Kind.EXPLOSIONS: 7, Kind.SOUND: 1, Kind.SONG: 1}
"""How many values an effect has, if any."""
