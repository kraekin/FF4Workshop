"""Numbering chests. A chest's number is what a saved game remembers as opened.

Every map stores the number of its first chest. The game takes the next map's number away
from it to know how many chests a map has.
"""

from ff4workshop.errors import DataError
from ff4workshop.model.maps import Chest
from ff4workshop.project.session import Session
from ff4workshop.services.records import CHEST, HALF

_PROPERTIES = "mapProperties"
_AT = 12
"""Where the first chest number is in a map's properties."""


class ChestNumbers:
    def __init__(self, session: Session) -> None:
        self._session = session

    def first(self, number: int) -> int:
        """The number of a map's first chest. Maps 256 and up have numbers of their own."""
        return self._session.entries(_PROPERTIES)[number][_AT] + (HALF if number >= HALF else 0)

    def of(self, number: int, chest: Chest) -> int:
        return self.first(number) + chest.index

    def renumber(self, high: bool) -> None:
        """Set the first number of every map on one side, to match the chests there are.

        Some original maps keep numbers they do not use. Those stay as they are, so that
        old saves keep working when other maps change.
        """
        numbers, was = self._maps(high), self._session.original(_PROPERTIES)
        following = 0
        for place, number in enumerate(numbers):
            entries = self._session.entries(_PROPERTIES)
            if entries[number][_AT] != following % HALF:
                data = bytearray(entries[number])
                data[_AT] = following % HALF
                self._session.set_entry(_PROPERTIES, number, bytes(data))
            count = self._count(number, original=False)
            if place == len(numbers) - 1:
                if count:
                    raise DataError("The last map number of each side cannot have chests")
                break
            reserved = (was[numbers[place + 1]][_AT] - was[number][_AT]) % HALF
            if self._count(number, original=True) <= count <= reserved:
                count = reserved
            following += count
            if following > HALF:
                raise DataError("The game can only remember 256 chests on this side")

    def changed(self) -> list[int]:
        """The maps whose chests have other numbers than in the original game."""
        now, was = self._session.entries(_PROPERTIES), self._session.original(_PROPERTIES)
        return [
            number
            for number in range(len(now))
            if now[number][_AT] != was[number][_AT] and self._count(number, original=True)
        ]

    def _maps(self, high: bool) -> range:
        return range(HALF, len(self._session.entries(_PROPERTIES))) if high else range(HALF)

    def _count(self, number: int, *, original: bool) -> int:
        read = self._session.original if original else self._session.entries
        data = read("mapTriggers2" if number >= HALF else "mapTriggers1")[number % HALF]
        return sum(data[at] == CHEST for at in range(2, len(data), 5))
