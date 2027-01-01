"""Describing the values of a thing, so that a window can show and change them.

An entry knows how to read and write its value. It never says where that is in the ROM.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from ff4workshop.codecs.record import Field, fields
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.project.session import Session

NUMBER, PRICE, CHOICE, FLAGS, CHECK, TEXT, TIME = (
    "number", "price", "choice", "flags", "check", "text", "time",
)  # fmt: skip
"""A time is counted in screens, of which there are 60 in a second, and shown in seconds."""
Choices = tuple[tuple[int, str], ...]


@dataclass(frozen=True)
class Entry:
    name: str
    shape: str
    get: Callable[[], Any]
    set: Callable[[Any], None] = lambda value: None
    choices: Choices = ()
    """The values and their names. For flags, each value is one bit."""
    least: int = 0
    most: int = 255
    suffix: str = ""
    tip: str = ""
    listen: Callable[[Any], Any] | None = None
    """Gives something to play for a value, such as a song that is chosen."""
    step: int = 1
    """How far an arrow of a number field goes."""
    original: Any = None
    """The value of the original game, if the form offers to go back to it."""
    own: "OwnChoice | None" = None
    """For a value that can be a copy of the project's own."""


@dataclass(frozen=True)
class OwnChoice:
    what: str
    """What is chosen: see services/own_effects.py."""
    maps: Any
    user: DataRef
    """What has the value, and gets the copy."""


@dataclass(frozen=True)
class Section:
    title: str
    entries: tuple[Entry, ...] = ()
    note: str = ""
    shape: str = "form"
    """Something other than a form, such as the table of levels."""
    data: Any = field(default=None, compare=False)
    """What a section with another shape works with."""


class Forms:
    """Makes entries for the records of one thing, and gives their changes a name for undo."""

    def __init__(self, session: Session, place: DataRef, what: str) -> None:
        self.session = session
        self.place = place
        self._what = what

    def step(self, name: str):
        """Changes to the same value, such as holding an arrow of a field, are one step."""
        return self.session.step(f"Change {self._what}", self.place, merge=(self.place, name))

    def field(self, table: str, key: str) -> Field:
        found = _FIELDS.get(table)
        if found is None:
            found = _FIELDS[table] = fields(self.session.table(table).layout)
        return found[key]

    def read(self, table: str, index: int, key: str) -> int:
        return self.field(table, key).read(self.session.entries(table)[index])

    def write(self, table: str, index: int, key: str, value: int) -> None:
        data = self.session.entries(table)[index]
        with self.step(f"{table}.{key}"):
            self.session.set_entry(table, index, self.field(table, key).write(data, value))

    def _entry(self, name: str, shape: str, table: str, index: int, key: str, **more) -> Entry:
        return Entry(
            name,
            shape,
            lambda: self.read(table, index, key),
            lambda value: self.write(table, index, key, value),
            **more,
        )

    def number(
        self, name: str, table: str, index: int, key: str, *,
        most: int | None = None, least: int = 0, suffix: str = "", tip: str = "",
    ) -> Entry:  # fmt: skip
        highest = self.field(table, key).highest
        most = highest if most is None else most
        return self._entry(
            name, NUMBER, table, index, key, least=least, most=most, suffix=suffix, tip=tip
        )

    def check(self, name: str, table: str, index: int, key: str, *, tip: str = "") -> Entry:
        return self._entry(name, CHECK, table, index, key, tip=tip)

    def choice(
        self, name: str, table: str, index: int, key: str, choices: Choices, *, tip: str = ""
    ) -> Entry:
        return self._entry(name, CHOICE, table, index, key, choices=choices, tip=tip)

    def flags(
        self, name: str, table: str, index: int, key: str, choices: Choices, *, tip: str = ""
    ) -> Entry:
        return self._entry(name, FLAGS, table, index, key, choices=choices, tip=tip)


_FIELDS: dict[str, dict[str, Field]] = {}


def bits(names: Sequence[str]) -> Choices:
    """Flags that start at the lowest bit."""
    return tuple((1 << place, name) for place, name in enumerate(names))


def condition_bits(names: Sequence[str]) -> Choices:
    """Conditions such as poison. The game counts them from the highest bit of each byte."""
    return tuple((1 << (place // 8 * 8 + 7 - place % 8), name) for place, name in enumerate(names))


def names_in(source: dict, count: int) -> list[str]:
    """The names of a list in the schema."""
    return [source["string"].get(str(i), str(i)) for i in range(count)]


class SharedSets:
    """Records that several things point at, such as who can equip an item.

    A change must not reach the others. So a thing gets a record that already has the wanted
    value, or one that nothing uses.
    """

    def __init__(
        self, session: Session, table: str, users: Callable[[], Sequence[int]], fixed: int = 0
    ) -> None:
        self._session = session
        self._table = table
        self._users = users
        """The record number that each user has now."""
        self._fixed = fixed
        """How many records at the start always keep their value."""

    def value(self, number: int) -> bytes:
        return self._session.entries(self._table)[number]

    def choose(
        self, now: int | None, wanted: bytes, home: int | None = None, within: range | None = None
    ) -> int:
        """The number of a record with this value, made if it has to be.

        Now is the one the thing has, if it has one. Home is the record that the original game
        uses. It is taken if that is possible. Within says which records may be taken.
        """
        entries = self._session.entries(self._table)
        within = range(len(entries)) if within is None else within
        used = [number for number in self._users() if number in within]
        numbers = within[self._fixed :]
        if home is not None:
            others = used.count(home) - (home == now)
            if entries[home] == wanted or (not others and home >= self._fixed):
                return self._take(home, wanted, None if home == now else now, used)
        if now is not None and entries[now] == wanted:
            return now
        for number in sorted(set(used)):
            if entries[number] == wanted:
                return self._take(number, wanted, now, used)
        ready = (i for i in numbers if i not in used)
        number = next((i for i in ready if entries[i] == wanted), None)
        if number is not None:
            return self._take(number, wanted, now, used)
        alone = now is not None and used.count(now) <= 1 and now >= self._fixed
        free = (i for i in numbers if i not in used)
        number = now if alone else next(free, None)
        if number is None:
            raise DataError(
                f"The game has room for {len(within)} combinations, and all are in use. "
                "Choose one that is already used by something else"
            )
        self._session.set_entry(self._table, number, wanted)
        return number

    def _take(self, number: int, wanted: bytes, now: int | None, used: list[int]) -> int:
        """Use another record. One that nothing uses any more gets its old value back."""
        if self.value(number) != wanted:
            self._session.set_entry(self._table, number, wanted)
        if now is not None and used.count(now) <= 1 and now >= self._fixed:
            self._put_back(now)
        return number

    def _put_back(self, number: int) -> None:
        if self.value(number) != self.original(number):
            self._session.set_entry(self._table, number, self.original(number))

    def tidy(self) -> None:
        """Give every record that nothing uses its old value."""
        for number in set(range(self._fixed, self.count)) - set(self._users()):
            self._put_back(number)

    @property
    def count(self) -> int:
        return len(self._session.entries(self._table))

    def original(self, number: int) -> bytes:
        return self._session.original(self._table)[number]


@dataclass(frozen=True)
class Share:
    """A field of a record that holds the number of a shared one."""

    sets: SharedSets
    table: str
    key: str


class Records:
    """All records of one thing, to compare it with the original game and to put it back."""

    def __init__(
        self, forms: Forms, places: Sequence[tuple[str, int]], shares: Sequence[Share] = ()
    ) -> None:
        self._forms = forms
        self._places = places
        self._shares = shares

    @property
    def changed(self) -> bool:
        session = self._forms.session
        for table, index in self._places:
            now, before = session.entries(table), session.original(table)
            if now is not before and now[index] != before[index]:
                return True
            for share in self._shares_of(table):
                number = share.sets.value(self._forms.read(table, index, share.key))
                if number != share.sets.original(self._home(share, index)):
                    return True
        return False

    def described(self) -> list[tuple[str, str]]:
        """The bytes of each record, for those who want to see them."""
        session = self._forms.session
        return [
            (session.table(table).name, session.entries(table)[index].hex(" ").upper() or "None")
            for table, index in self._places
        ]

    def restore(self) -> None:
        session = self._forms.session
        with session.step("Restore the original", self._forms.place):
            for table, index in self._places:
                data = session.original(table)[index]
                for share in self._shares_of(table):
                    home = self._home(share, index)
                    now = self._forms.read(table, index, share.key)
                    number = share.sets.choose(now, share.sets.original(home), home)
                    data = self._forms.field(table, share.key).write(data, number)
                if session.entries(table)[index] != data:
                    session.set_entry(table, index, data)

    def _shares_of(self, table: str) -> list[Share]:
        return [share for share in self._shares if share.table == table]

    def _home(self, share: Share, index: int) -> int:
        """The number that the original game has."""
        data = self._forms.session.original(share.table)[index]
        return self._forms.field(share.table, share.key).read(data)
