"""The choices for each map property and tile property, in plain words."""

from ff4workshop.services.maps import Maps
from ff4workshop.services.own_backdrops import BACKDROP, backdrop_numbers
from ff4workshop.services.own_graphics import colour_numbers, tileset_numbers

WALKING = (
    (0, "Upper level", "People on the upper level can walk here. Most floors use this."),
    (1, "Lower level", "People under bridges and walkways can walk here."),
    (2, "Bridge", "Joins the two levels. You can walk over it and under it."),
)
EFFECTS = (
    (15, "Runs a door, chest or event", "The game looks for one on this tile when stepped on"),
    (12, "Goes back to the last map", "An exit. It needs no door."),
    (4, "Door that opens", "Plays the door opening when stepped on"),
    (3, "Save point", "Saving and tents work here"),
    (14, "Random battles", "Battles can start here, if the map has any"),
    (8, "Hurts the party", "Each step takes some HP"),
    (13, "Reach across", "You can talk to someone on the other side, like over a counter"),
    (10, "Hides people on the lower level", "People walk behind this tile"),
    (11, "Hides feet", "The lower half of people is hidden, like in tall grass"),
)
"""Bit, name and explanation. Bits 0 to 7 are the first byte, 8 to 15 the second."""

_FOLLOWS = 0x06
MOTIONS = (
    ("Stays still", 0x00),
    ("Moves with layer 1", 0x86),
    ("Moves at half speed", 0x46),
    ("Moves at double speed", 0xC6),
    *(
        (f"Drifts {way}{speed}", bits << 6 | direction << 4)
        for direction, way in enumerate(("up", "right", "down", "left"))
        for speed, bits in ((" slowly", 1), ("", 2), (" fast", 3))
    ),
)


def motion_choice(bits: int) -> int:
    """The place in MOTIONS that acts the same as a map's bits."""
    speed = bits & 0xC0
    if not speed:
        wanted = 0
    elif bits & _FOLLOWS:
        wanted = speed | _FOLLOWS
    else:
        wanted = bits & 0xF0
    return next(i for i, (_, value) in enumerate(MOTIONS) if value == wanted)


def options(maps: Maps, key: str) -> dict[int, str]:
    """The values that a map property can have, with their names."""
    if key == "graphics":
        return {number: maps.tileset_name(number) for number in tileset_numbers(maps.session)}
    if key == "palette":
        return {number: maps.colours_name(number) for number in colour_numbers(maps.session)}
    if key == BACKDROP:
        numbers = backdrop_numbers(maps.session)
        return {number: maps.labels.backdrop(number) for number in numbers}
    return dict(enumerate(_names(maps, key)))


def _names(maps: Maps, key: str) -> list[str]:
    session, labels = maps.session, maps.labels
    if key == "title":
        return [labels.of("mapTitle", i) or "None" for i in range(len(session.entries("mapTitle")))]
    if key == "song":
        return [labels.song(i) for i in range(labels.song_count)]
    raise KeyError(key)
