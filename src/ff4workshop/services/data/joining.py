"""What someone joins the party with, and what is kept of those who leave.

The game has five places for characters who have left. A list says for everyone who joins
whether they start with a record of their own or with what is in a place, and another one where
they go when they leave. If one of them is changed, a routine of the editor takes over, so that
the class and everything else stays right. See patches/members.asm.
"""

from ff4workshop.patches import load_patch
from ff4workshop.project.session import Session
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.forms import Choices, Entry, Forms, Section
from ff4workshop.services.data.levels import Levels
from ff4workshop.services.data.member_lists import (
    ADULT_CLASS,
    ADULT_RYDIA,
    GROWTH,
    MEMBERS,
    NO_NEW_GEAR,
    record_of,
)

JOINS, LEAVES = "joinSources", "leavePlaces"
PLACES = 5
KEPT = 0x80
"""In the list for joining: the rest is the number of a place."""
FORGOTTEN = 0x80
_FUSOYA, _GOLBEZ = 18, 20
_LISTS = 0x07E00
_NAME = "What characters join with"


def class_of(session: Session, who: int) -> int:
    """The class that someone has, whoever they get their stats from."""
    if who == ADULT_RYDIA:
        return ADULT_CLASS
    return session.entries("CharProp")[record_of(who)][1] & 0x0F


def number_of(session: Session, who: int) -> int:
    """The first byte of someone in the party: the number, and which hands they use."""
    return session.entries("CharProp")[record_of(who)][0] & 0xE0 | who + 1


def lowest_level(session: Session, who: int) -> int:
    """Below it the game has no record of what the next level brings."""
    return 1 if GROWTH[who] is None else Levels(session, GROWTH[who]).first


def place_before(session: Session, who: int) -> int | None:
    """The place that someone joins from, or None for the starting stats."""
    source = session.entries(JOINS)[who][0]
    return source & ~KEPT if source & KEPT else None


def place_after(session: Session, who: int) -> int | None:
    """The place where someone is kept after leaving."""
    entries = session.entries(LEAVES)
    place = entries[who][0] if who < len(entries) else FORGOTTEN
    return None if place & FORGOTTEN else place


def is_changed(session: Session) -> bool:
    return any(key in session.changed_tables() for key in (JOINS, LEAVES))


def member_changes(session: Session) -> list[tuple[int, bytes, bytes, str]]:
    """The routine and its lists, if the original one is not enough."""
    if not is_changed(session):
        return []
    lists = (
        [record_of(who) for who in range(MEMBERS)],
        [lowest_level(session, who) for who in range(MEMBERS)],
        [number_of(session, who) for who in range(MEMBERS)],
        [class_of(session, who) for who in range(MEMBERS)],
    )
    data = b"".join(map(bytes, lists))
    code = [(c.offset, c.before, c.after, _NAME) for c in load_patch("members")]
    return [*code, (_LISTS, b"\xff" * len(data), data, _NAME)]


class Joining:
    """The part of a character's page about joining and leaving."""

    def __init__(self, catalog: Catalog) -> None:
        self._session = catalog.session
        self._catalog = catalog

    def sections(self, forms: Forms, who: int) -> list[Section]:
        if who == _GOLBEZ:
            # Only there for one battle, which puts Golbez into the party in another way.
            return []
        entries = [
            forms.choice("Level and stats", JOINS, who, "source", self._sources(who),
                         tip="Class, commands and gear are always their own"),
        ]  # fmt: skip
        if who != _FUSOYA:
            entries.append(self._leaving(forms, who))
        return [Section("Joining and leaving", tuple(entries), self._note(who))]

    def _leaving(self, forms: Forms, who: int) -> Entry:
        return forms.choice(
            "After leaving", LEAVES, who, "place", self._places(),
            tip="The battle of Golbez and FuSoYa near the end overwrites places 4 and 5",
        )  # fmt: skip

    def _sources(self, who: int) -> Choices:
        """Only the places where somebody is kept, and the one that is chosen now."""
        now, result = place_before(self._session, who), [(record_of(who), "Starting stats")]
        for place in range(PLACES):
            kept = self._names(place_after, place)
            if kept or place == now:
                result.append(
                    (KEPT | place, f"Place {place + 1}: {kept or 'nobody is kept there'}")
                )
        return tuple(result)

    def _places(self) -> Choices:
        result = [(FORGOTTEN, "Forgotten")]
        for place in range(PLACES):
            used = self._names(place_before, place)
            result.append((place, f"Kept in place {place + 1}" + (f", for {used}" if used else "")))
        return tuple(result)

    def _names(self, place_of, place: int) -> str:
        """Everyone who is put into a place, or everyone who joins from it."""
        found = [who for who in range(MEMBERS) if place_of(self._session, who) == place]
        return ", ".join(map(self._catalog.member, found))

    def _note(self, who: int) -> str:
        note = (
            "The game has 5 places for the level and stats of those who have left. Each one keeps "
            "the last who was put there, until somebody joins with it."
        )
        if is_changed(self._session) and place_before(self._session, who) is not None:
            lowest = lowest_level(self._session, who)
            low = f", or the level there is below {lowest}" if lowest > 1 else ""
            note += f" If nobody is there{low}, the starting stats count."
        if who == _FUSOYA:
            note += " FuSoYa always goes to place 2, because a battle near the end needs that."
        elif who == NO_NEW_GEAR:
            note += " The gear comes from there too."
        return note
