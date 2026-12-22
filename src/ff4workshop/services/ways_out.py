"""Where the party comes out when it leaves a room for a world map.

Rooms do this in two ways. Exit tiles and the edges of a map lead back to wherever the party
came in. Doors to a world map lead to one fixed place, whichever entrance was used. So when an
entrance moves, those doors must move along. And when a room has a second entrance somewhere
else, the expanded ROM remembers which one was used. (CheckTriggerSub, PushMapStack)
"""

from collections.abc import Iterator
from typing import NamedTuple

from ff4workshop.model.maps import HALF, WORLD_COUNT
from ff4workshop.project.session import Session
from ff4workshop.services.records import CHEST, FIRST_WORLD

NEAR = 2
"""How far the originals put the party from the entrance, at most."""
_FIELD_TABLES = ("mapTriggers1", "mapTriggers2")
_RECORD = 5

Place = tuple[int, int, int]
"""A world, X and Y."""


class Entrance(NamedTuple):
    """A door on a world map."""

    place: Place
    to_map: int


class WayOut(NamedTuple):
    """A door on a field map that leads to a world map."""

    map: int
    index: int
    """Position in the map's trigger list."""
    to: Place


def is_near(first: Place, second: Place) -> bool:
    return first[0] == second[0] and max(
        abs(first[1] - second[1]), abs(first[2] - second[2])
    ) <= NEAR  # fmt: skip


def _records(data: bytes) -> list[bytes]:
    return [data[at : at + _RECORD] for at in range(0, len(data) - _RECORD + 1, _RECORD)]


def entrances(session: Session, original: bool = False) -> list[Entrance]:
    """Every door on the world maps, now or in the original game."""
    lists = session.original("worldTriggers") if original else session.entries("worldTriggers")
    return [
        Entrance((world, record[0], record[1]), record[2] + (HALF if world else 0))
        for world in range(WORLD_COUNT)
        for record in _records(lists[world])
        if record[2] < FIRST_WORLD
    ]


def ways_out(session: Session, number: int) -> list[WayOut]:
    """The doors of a field map that lead to a fixed place on a world map."""
    lists = session.entries(_FIELD_TABLES[number // HALF])
    if number % HALF >= len(lists):
        return []
    return [
        WayOut(number, index, (record[2] - FIRST_WORLD, record[3], record[4]))
        for index, record in enumerate(_records(lists[number % HALF]))
        if FIRST_WORLD <= record[2] < CHEST
    ]


def _all_ways_out(session: Session) -> Iterator[WayOut]:
    for half, table in enumerate(_FIELD_TABLES):
        for number in range(len(session.entries(table))):
            yield from ways_out(session, half * HALF + number)


def following(session: Session, moved: Entrance) -> list[WayOut]:
    """The ways out that belong to an entrance, and to no other one.

    An entrance can be several tiles, like that of Baron. The ways out stay until the last of
    them moves away. Some belong to a room deeper inside than the one the entrance leads to.
    """
    known = entrances(session)
    found = []
    for way in _all_ways_out(session):
        if is_near(way.to, moved.place):
            near = [entrance for entrance in known if is_near(way.to, entrance.place)]
            own = [entrance for entrance in near if entrance.to_map == way.map] or near
            if own == [moved]:
                found.append(way)
    return found


def leads_elsewhere(session: Session, entrance: Entrance) -> Place | None:
    """Where the doors of a room lead, if that is another entrance than this one.

    None if they lead back here, or if there is no saying: rooms with several ways out are
    made to be walked through, and a way out with no entrance of its own is one-way.
    """
    places = [way.to for way in ways_out(session, entrance.to_map)]
    if not places or any(is_near(place, entrance.place) for place in places):
        return None
    if not all(is_near(places[0], place) for place in places):
        return None
    known = {*entrances(session), *entrances(session, original=True)}
    for other in known:
        if other.to_map == entrance.to_map and any(is_near(p, other.place) for p in places):
            return places[0]
    return None


def remembered(session: Session) -> list[Entrance]:
    """The entrances that the party must come out of again, whatever the room's doors say."""
    return [
        entrance
        for entrance in dict.fromkeys(entrances(session))
        if leads_elsewhere(session, entrance)
    ]


def remembered_table(session: Session) -> bytes:
    """The list that the code in patches/expansion.asm reads: world, X, Y, map."""
    return b"".join(
        bytes((FIRST_WORLD + world, x, y, to_map % HALF))
        for (world, x, y), to_map in remembered(session)
    )
