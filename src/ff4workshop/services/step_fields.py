"""What can be set about a step: names to pick from, amounts, marks and places.

A field reads a value from the bytes of a command and writes it back.
"""

from collections.abc import Callable
from dataclasses import dataclass
from operator import itemgetter
from typing import Any

from ff4workshop.model.maps import is_high, world_of
from ff4workshop.model.scripts import HALF, LAST_SWITCH, SILENCE
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.names import CUTSCENES, new_numbers
from ff4workshop.services.cutscenes.names import title as cutscene_title
from ff4workshop.services.events import Events
from ff4workshop.services.sound import names as sound_names
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.step_text import (
    ACTIONS,
    FIRST_WORLD,
    PARTY,
    PARTY_ACTIONS,
    has_high_npcs,
    inn_prices,
    status_names,
)

Names = tuple[list[str], list[int]]
MAP_LINE, OWN_LINE, EVENT_TEXT, MORE_TEXT = 0xEF, 0xEE, 0xF0, 0xF6
SHOPS = 33
_MEMBERS = 21
SPELL_LISTS = 13
_LAST_FACE = 7
FREE_SWITCH = 88
"""The first of many switches that the original game does not use."""


@dataclass(frozen=True)
class Context:
    """Where a step is, which decides what can be chosen."""

    events: Events
    map: int | None
    """The map where it happens, if that can be told."""
    lines: tuple[int, ...] = ()
    """The lines of the character that runs the event."""

    @property
    def room(self) -> int | None:
        return None if self.map is None or world_of(self.map) is not None else self.map

    @property
    def maps(self):
        return self.events.maps


def byte_get(at: int, mask: int = 0xFF) -> Callable[[bytes], int]:
    return lambda data: data[at] & mask


def byte_put(at: int, mask: int = 0xFF) -> Callable[[bytes, int], bytes]:
    def put(data: bytes, value: int) -> bytes:
        return data[:at] + bytes((data[at] & ~mask & 0xFF | value,)) + data[at + 1 :]

    return put


@dataclass(frozen=True)
class Field:
    label: str
    get: Callable[[bytes], Any]
    put: Callable[[bytes, Any], bytes]
    tip: str = ""


@dataclass(frozen=True)
class Pick(Field):
    """One of several names."""

    names: Callable[[Context, bytes], Names] = lambda context, data: ([], [])
    listen: Callable[[Session, int], Piece] | None = None
    """Gives something to play for a value."""


@dataclass(frozen=True)
class Amount(Field):
    least: int = 0
    most: int = 254
    scale: float = 1
    suffix: str = ""


@dataclass(frozen=True)
class Marks(Field):
    """Several things that can each be on or off. The highest bit comes first."""

    names: Callable[[Context], list[tuple[str, int]]] = lambda context: []


@dataclass(frozen=True)
class Place(Field):
    """A map and a tile, chosen on the map itself."""


@dataclass(frozen=True)
class Tile(Field):
    """A tile of the map where the step happens."""


def pick(
    label: str, at: int, names: Callable[[Context, bytes], Names], tip: str = "",
    listen: Callable[[Session, int], Piece] | None = None,
) -> Pick:  # fmt: skip
    return Pick(label, byte_get(at), byte_put(at), tip, names, listen)


def fixed(*pairs: tuple[str, int]) -> Callable[[Context, bytes], Names]:
    return lambda context, data: ([name for name, _ in pairs], [value for _, value in pairs])


def counted(name: Callable[[Context, int], str], count: int, first: int = 0):
    def names(context: Context, data: bytes) -> Names:
        values = list(range(first, count))
        return [name(context, value) for value in values], values

    return names


def labelled(table: str, count: int, first: int = 0):
    return counted(lambda context, value: context.events.labels.of(table, value), count, first)


def sound_name(context: Context, number: int) -> str:
    if number == SILENCE:
        return "0, stops a sound"
    return sound_names.sound_name(context.events.labels, number)


# Movement


def _who(context: Context, data: bytes) -> Names:
    npcs = [] if context.room is None else context.maps.characters(context.room)
    names, values = ["The party"], [PARTY]
    for place, npc in enumerate(npcs[:PARTY]):
        names.append(f"{context.maps.npc_name(npc.number)} at {npc.x}, {npc.y}")
        values.append(place)
    return names, values


def _set_who(data: bytes, who: int) -> bytes:
    what = data[0] & 15
    if (who == PARTY) != (data[0] >> 4 == PARTY) and what > _LAST_FACE:
        what = 6  # Their special actions have other numbers.
    return bytes((who << 4 | what,))


def _does(context: Context, data: bytes) -> Names:
    actions = PARTY_ACTIONS if data[0] >> 4 == PARTY else ACTIONS
    return [text[0].upper() + text[1:] for text in actions], list(range(16))


WHO = Pick("Who", lambda data: data[0] >> 4, _set_who, "Everyone who is on this map", _who)
DOES = Pick("Does", byte_get(0, 15), byte_put(0, 15), "", _does)


# Talking


def source_names(context: Context, data: bytes) -> Names:
    names, values = ["Story text"], [EVENT_TEXT]
    if context.room is not None and context.events.map_lines(context.room):
        names, values = ["A line of this map", *names], [MAP_LINE, *values]
    if context.lines or data[0] == OWN_LINE:
        names, values = [*names, "The character's own line"], [*values, OWN_LINE]
    if data[0] == MORE_TEXT:
        names, values = [*names, "Unused story text"], [*values, MORE_TEXT]
    return names, values


def text_source(data: bytes) -> int:
    return EVENT_TEXT if data[0] == EVENT_TEXT + 1 else data[0]


def put_source(data: bytes, value: int) -> bytes:
    return data if value == text_source(data) else bytes((value, 0))


def text_names(context: Context, data: bytes) -> Names:
    events, source = context.events, text_source(data)
    if source == MAP_LINE:
        lines = events.map_lines(context.room) if context.room is not None else []
        return list(lines), list(range(len(lines)))
    if source == OWN_LINE:
        count = max(len(context.lines), data[1] + 1)
        names = []
        for place in range(count):
            known = context.room is not None and place < len(context.lines)
            text = events.map_text(context.room, context.lines[place]) if known else "Not set"
            names.append(f"{place + 1}: {text}")
        return names, list(range(count))
    table, count = ("eventDialog2", HALF) if source == MORE_TEXT else ("eventDialog1", 2 * HALF)
    names = [events.shown_text(table, i) or f"Empty text {i}" for i in range(count)]
    return names, list(range(count))


def get_text(data: bytes) -> int:
    return data[1] + (HALF if data[0] == EVENT_TEXT + 1 else 0)


def put_text(data: bytes, value: int) -> bytes:
    if text_source(data) != EVENT_TEXT:
        return bytes((data[0], value))
    return bytes((EVENT_TEXT + (value >= HALF), value % HALF))


def question_names(context: Context, data: bytes) -> Names:
    names, values = text_names(context, bytes((EVENT_TEXT, 0)))
    return names[HALF:], [value - HALF for value in values[HALF:]]


def new_say(context: Context) -> bytes:
    lines = context.events.map_lines(context.room) if context.room is not None else []
    return bytes((MAP_LINE, 0)) if lines else bytes((EVENT_TEXT, 1))


# Party and things


def _member(context: Context, number: int) -> str:
    return context.events.labels.of("CharInitEquip", number - 1)


member_names = counted(_member, _MEMBERS + 1, 1)


def item_names(context: Context, data: bytes) -> Names:
    items = [(context.events.labels.item(value), value) for value in range(1, 255)]
    items = [item for item in items if item[0] not in ("", "Nothing", "Dummy", "-Sort-")]
    return [name for name, _ in items], [value for _, value in items]


def amount_names(context: Context, data: bytes) -> Names:
    return ["All", *(f"{value * 10:,}" for value in range(1, 254))], [254, *range(1, 254)]


def put_effect(data: bytes, value: int) -> bytes:
    """Curing keeps the bits that are set. The other two change them."""
    turned = (data[0] == 0xE3) != (value == 0xE3)
    return bytes((value, data[1] ^ (0xFF if turned else 0)))


def get_status(data: bytes) -> int:
    return data[1] ^ (0xFF if data[0] == 0xE3 else 0)


def put_status(data: bytes, value: int) -> bytes:
    return bytes((data[0], value ^ (0xFF if data[0] == 0xE3 else 0)))


def status_marks(context: Context) -> list[tuple[str, int]]:
    return [(name, 0x80 >> i) for i, name in enumerate(status_names(context.maps))]


# The story


def switch_names(context: Context, data: bytes) -> Names:
    names = [context.events.labels.switch(value) for value in range(LAST_SWITCH + 1)]
    return names, list(range(LAST_SWITCH + 1))


def character_names(context: Context, data: bytes) -> Names:
    """Those on this map come first."""
    maps, here = context.maps, []
    high = HALF if context.map is not None and has_high_npcs(maps, context.map) else 0
    if context.room is not None:
        here = list(dict.fromkeys(npc.number % HALF for npc in maps.characters(context.room)))
    values = [*here, *(value for value in range(1, HALF) if value not in here)]
    return [maps.npc_name(value + high) for value in values], values


def battle_names(context: Context, data: bytes) -> Names:
    high = HALF if context.map is not None and is_high(context.map) else 0
    names = [
        f"{context.events.labels.battle(value + high)} ({value + high})" for value in range(HALF)
    ]
    return names, list(range(HALF))


def cutscene_names(context: Context, data: bytes) -> Names:
    """Those that were made in the editor come first."""
    session = context.maps.session
    values = [*new_numbers(session), *range(CUTSCENES)]
    return [cutscene_title(session, value) for value in values], values


def price_names(context: Context, data: bytes) -> Names:
    prices = inn_prices(context.maps)
    return list(prices.values()), list(prices)


# Places

_FACINGS = fixed(("Up", 0x00), ("Right", 0x40), ("Down", 0x80), ("Left", 0xC0))
_VEHICLES = fixed(
    ("On foot", 0), ("On a chocobo", 1), ("On a black chocobo", 2), ("In the hovercraft", 3),
    ("In the Enterprise", 4), ("In the Falcon", 5), ("In the Big Whale", 6),
    ("On the ship, facing up", 7), ("On the ship, facing right", 15),
    ("On the ship, facing down", 23), ("On the ship, facing left", 31),
)  # fmt: skip
_PLACE = Place("Goes to", itemgetter(slice(1, 5)), lambda data, value: data[:1] + value)
_FADE = ("Fades instead of closing in", 0x20)
ROOM_FIELDS = (
    _PLACE,
    Pick("Facing", byte_get(2, 0xC0), byte_put(2, 0xC0), "", _FACINGS),
    Marks("Change", byte_get(4, 0x20), byte_put(4, 0x20), "", lambda context: [_FADE]),
)
WORLD_FIELDS = (
    _PLACE,
    Pick("Travels", byte_get(4, 0x1F), byte_put(4, 0x1F),
         "On a chocobo, the party appears where it last left the world map", _VEHICLES),
    Marks("Change", byte_get(4, 0x60), byte_put(4, 0x60), "",
          lambda context: [_FADE, ("The party cannot be seen", 0x40)]),
)  # fmt: skip


def place_of(data: bytes) -> tuple[int, int, int] | None:
    """The map and tile that a map change leads to."""
    if data[1] >= FIRST_WORLD:
        world = data[1] - FIRST_WORLD
        return (2 * HALF + world, data[2], data[3]) if world < 3 else None
    return data[1] + (HALF if data[4] & 0x80 else 0), data[2] & 0x3F, data[3]


def fades_in(data: bytes) -> bool:
    """Whether a map change brings the picture back by fading. Otherwise it opens as a window."""
    return bool(data[4] & _FADE[1])


def with_place(data: bytes, number: int, x: int, y: int, facing: int) -> bytes:
    """Lead to another place. What only makes sense for the old kind of map goes away."""
    world = world_of(number)
    keep = data[4] & 0x20
    if world is None:
        flags = keep | (0x80 if number >= HALF else 0)
        return bytes((data[0], number % HALF, facing << 6 | x, y, flags))
    if data[1] >= FIRST_WORLD:
        keep = data[4]
    return bytes((data[0], FIRST_WORLD + world, x, y, keep))
