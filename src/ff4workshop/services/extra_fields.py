"""What can be set about the steps that only the expanded ROM has."""

from ff4workshop.codecs.extras import EXTRA, IF, RUN
from ff4workshop.services import step_fields as fields
from ff4workshop.services.extra_text import (
    ADD,
    AT_LEAST,
    CHANCE,
    EXACTLY,
    GP,
    ITEM,
    MEMBER,
    NOT,
    PEOPLE,
    SET,
    SUBTRACT,
    SWITCH,
    THE_PARTY,
    gp_of,
    person,
)
from ff4workshop.services.extras import CHANGES, COUNTERS, MOST
from ff4workshop.services.sprites import NAMED_CHARACTERS
from ff4workshop.services.step_fields import Amount, Context, Field, Names, Pick, Tile
from ff4workshop.services.step_flow import event_of
from ff4workshop.services.weather import MARKS, WEATHER

_FIRST_PEOPLE_COLOUR = 4
_OWN_COLOURS = "playerPaletteNumbers"
_MOST_GP = 0x3FFF
_CHANCE = 50


def _numbered(names: tuple[str, ...]):
    return fields.fixed(*((name, value) for value, name in enumerate(names)))


# If

_STARTS = {
    SWITCH: (fields.FREE_SWITCH, 0), ITEM: (0xCE, 0), GP: (10, 0), MEMBER: (1, 0),
    CHANCE: (_CHANCE, 0), AT_LEAST: (0, 1),
}  # fmt: skip


def test_with(kind: int, first: int, second: int = 0) -> bytes:
    """An "if" in bytes. How much it skips is worked out later."""
    return bytes((EXTRA, IF, kind, first, second, 0, 0))


def _get_check(data: bytes) -> int:
    kind = data[2] & ~NOT
    return AT_LEAST if kind == EXACTLY else kind


def _put_check(data: bytes, kind: int) -> bytes:
    return test_with(kind, *_STARTS[kind])


_CHECK = Pick("Check", _get_check, _put_check, "What decides which way the event goes",
              fields.fixed(("A switch", SWITCH), ("A counter", AT_LEAST), ("An item", ITEM),
                           ("The party's GP", GP), ("Who is in the party", MEMBER),
                           ("Chance", CHANCE)))  # fmt: skip


def _is(label: str, yes: str, no: str, kind: int) -> Pick:
    return Pick(label, fields.byte_get(2), fields.byte_put(2), "",
                fields.fixed((yes, kind), (no, kind | NOT)))  # fmt: skip


def _counter_name(context: Context, number: int) -> str:
    return context.events.labels.counter(number)


counter_names = fields.counted(_counter_name, COUNTERS)
_COUNTER_TIP = "Name your counters under Switches and events"


def _put_gp(data: bytes, value: int) -> bytes:
    return data[:3] + bytes((value & 0x7F, value >> 7)) + data[5:]


def _get_chance(data: bytes) -> int:
    return 100 - data[3] if data[2] & NOT else data[3]


def _put_chance(data: bytes, value: int) -> bytes:
    return test_with(CHANCE, value)


def _people(context: Context, data: bytes) -> Names:
    return list(PEOPLE.values()), list(PEOPLE)


_FIELDS: dict[int, tuple[Field, ...]] = {
    SWITCH: (fields.pick("Switch", 3, fields.switch_names), _is("Is", "On", "Off", SWITCH)),
    ITEM: (fields.pick("Item", 3, fields.item_names),
           _is("Party", "Has it", "Does not have it", ITEM)),
    GP: (_is("Party has", "At least", "Less than", GP),
         Amount("Amount", gp_of, _put_gp, "", 0, _MOST_GP, 100, " GP")),
    MEMBER: (Pick("Who", lambda data: person(data[3]), fields.byte_put(3),
                  "At any time in the story", _people),
             _is("Is", "In the party", "Not in the party", MEMBER)),
    CHANCE: (Amount("Chance", _get_chance, _put_chance, "", 1, 99, 1, " %"),),
    AT_LEAST: (fields.pick("Counter", 3, counter_names, _COUNTER_TIP),
               Pick("Is", fields.byte_get(2), fields.byte_put(2), "", fields.fixed(
                   ("At least", AT_LEAST), ("Less than", AT_LEAST | NOT),
                   ("Exactly", EXACTLY), ("Not", EXACTLY | NOT))),
               Amount("Value", fields.byte_get(4), fields.byte_put(4), "", 0, MOST)),
}  # fmt: skip


def if_fields(data: bytes) -> tuple[Field, ...]:
    return (_CHECK, *_FIELDS.get(_get_check(data), ()))


# Other events and counters


def _event_names(context: Context, data: bytes) -> Names:
    """No step can have a value of 255, because that is the end of an event."""
    values = [event for event in context.events.numbers if event % 256 != 255]
    return ["Nothing", *map(context.events.name, values)], [0, *values]


def running(event: int) -> bytes:
    """A step that runs an event."""
    return bytes((EXTRA, RUN, event & 255, event >> 8))


EVENT = (Pick("Event", event_of,
              lambda data, value: data[:2] + bytes((value & 255, value >> 8)),
              "Type a word to find an event", _event_names),)  # fmt: skip
COUNTER = (
    fields.pick("Counter", 3, counter_names, _COUNTER_TIP),
    fields.pick("Do", 2, fields.fixed(("Set to", SET), ("Add", ADD), ("Take away", SUBTRACT))),
    Amount("Amount", fields.byte_get(4), fields.byte_put(4), "", 0, MOST),
)
SHOW_COUNTER = (fields.pick("Counter", 2, counter_names, _COUNTER_TIP),)

# Staging

_SPEEDS = fields.fixed(("Walking speed", 0), ("Twice as fast", 1), ("4 times as fast", 2),
                       ("8 times as fast", 3))  # fmt: skip
CAMERA = (
    Tile("Moves to", lambda data: (data[2], data[3]),
         lambda data, value: data[:2] + bytes(value) + data[4:]),
    fields.pick("Speed", 4, _SPEEDS),
)  # fmt: skip
CAMERA_BACK = (fields.pick("Speed", 2, _SPEEDS),)


def _characters(context: Context, data: bytes) -> Names:
    names, values = fields.WHO.names(context, data)
    return names[1:], values[1:]


def _anybody(context: Context, data: bytes) -> Names:
    names, values = _characters(context, data)
    return ["The party", *names], [THE_PARTY, *values]


def _own_colour(context: Context, sprite: int) -> int:
    return context.maps.session.entries(_OWN_COLOURS)[sprite][0]


def _sprite_names(context: Context, data: bytes) -> Names:
    count = len(context.maps.session.entries("mapSpriteGraphics"))
    labels = context.events.labels
    return [labels.of("mapSpriteGraphics", value) for value in range(count)], list(range(count))


def _colour_names(context: Context, data: bytes) -> Names:
    """Those of the party, and the four that the map has for everyone else."""
    names = [f"Colours {number + 1} of the map" for number in range(4)]
    values = [_FIRST_PEOPLE_COLOUR + number for number in range(4)]
    if data[3] < NAMED_CHARACTERS:
        return ["Their own", *names], [_own_colour(context, data[3]), *values]
    return names, values


LOOK = (
    Pick("Who", fields.byte_get(2), fields.byte_put(2), "Everyone who is on this map",
         _characters),
    Pick("Looks like", fields.byte_get(3), fields.byte_put(3), "Type a word to find a picture",
         _sprite_names),
    Pick("Colours", fields.byte_get(4), fields.byte_put(4), "", _colour_names),
)  # fmt: skip
MARK = (
    Pick("Above", fields.byte_get(2), fields.byte_put(2), "", _anybody),
    fields.pick("Bubble", 3, _numbered(MARKS)),
    Amount("Time", fields.byte_get(4), fields.byte_put(4), "", 1, MOST, 8 / 60, " s"),
)
WEATHER_FIELDS = (fields.pick("Weather", 2, _numbered(WEATHER)),)
CHANGE = (fields.pick("Changes with", 2, _numbered(("The usual wipe", *CHANGES[1:]))),)


def with_fitting_colours(context: Context, data: bytes) -> bytes:
    """After another picture is chosen. Party members have colours of their own."""
    named, own = data[3] < NAMED_CHARACTERS, data[4] < _FIRST_PEOPLE_COLOUR
    if named:
        return data[:4] + bytes((_own_colour(context, data[3]),))
    return data[:4] + bytes((_FIRST_PEOPLE_COLOUR,)) if own else data
