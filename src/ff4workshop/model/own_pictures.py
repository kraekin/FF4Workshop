"""Where the pictures that belong to one monster are stored, in the 2 MB ROM.

Each has a fixed place with room for the largest usual monster. A monster's record finds it by
the number of a bank and a place in it, as it does with the original pictures.
"""

from dataclasses import dataclass

from ff4workshop.rom.address import BANK_SIZE
from ff4workshop.rom.space import OWN_PICTURE, PICTURE_BANKS

TABLE = "monsterOwnGraphics"
_UNIT = 8


@dataclass(frozen=True)
class PicturePlace:
    offset: int
    """In the finished ROM."""
    low: int
    high: int
    """The last two bytes of a monster's record, without the flag for 7 colours."""


def _places() -> list[PicturePlace]:
    found = []
    for bank in PICTURE_BANKS:
        for slot in range(bank.count):
            at = bank.first - 0x8000 + slot * OWN_PICTURE
            unit = at // _UNIT
            found.append(
                PicturePlace(bank.bank * BANK_SIZE + at, unit & 0xFF, bank.number << 4 | unit >> 8)
            )
    return found


_PLACES = _places()
_BY_RECORD = {(place.low, place.high): number for number, place in enumerate(_PLACES)}
COUNT = len(_PLACES)


def picture_place(number: int) -> PicturePlace:
    return _PLACES[number]


def own_picture(record: bytes) -> int | None:
    """The number of the own picture that a monster's record points at, if it has one."""
    return _BY_RECORD.get((record[2], record[3] & 0x7F))
