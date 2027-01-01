"""The project's own pictures of weapons and magic, and their colours. They need the 3 MB ROM.

Each begins as a copy or empty, and its number follows the original ones. Weapons and attacks
choose theirs by these numbers, as they do in the original. Both share the sets of colours.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import LOOK, SWING, DataRef
from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import (
    FIRST_EFFECT,
    FIRST_EFFECT_COLOURS,
    MAGIC_SIZE,
    OWN_EFFECT_COLOURS,
    OWN_MAGIC,
    OWN_WEAPONS,
    WEAPON_SIZE,
    WEAPON_STARTS,
)
from ff4workshop.services.pictures.store import Store, start_of

WEAPON, MAGIC, EFFECT_COLOURS = "weapon", "magic", "effect colours"
SWINGS, LOOKS = "weaponAnimationProperties", "attackGraphicsProperties"
PALETTE = "attackPalette"
_COLOURS_AT, _PICTURE_AT, _MOVEMENT_AT = 0, 1, 3
"""What the bytes of a weapon and of an attack are."""
_TWO_PICTURES = frozenset((4, 5, 6, 7, 8, 10))
"""The movements that show both halves of a weapon's picture. The others show the first one."""
_PIECE, _HALF = 24, WEAPON_SIZE // 2
_ROW = 64
"""Bytes for each picture of magic in the list of pieces. A picture has four times as many."""
_WORDS = 128
_LOADED = {0x15: 0x60, 0x16: 0x40, 0x17: 0x20}
"""The last original pictures are smaller. (_02fe0e)"""
_MIRRORED, _UPSIDE_DOWN, _NUMBER = 0x4000, 0x8000, 0x3FFF


@dataclass(frozen=True)
class _Kind:
    users: tuple[tuple[str, str, int], ...]
    """The tables of what has one, the kind of page for that, and its first number."""
    at: int
    first: int
    most: int
    kinds: str
    names: str
    data: str
    called: str
    word: str


_WEAPONS, _ATTACKS = (SWINGS, SWING, 0), (LOOKS, LOOK, 1)
_KINDS = {
    WEAPON: _Kind((_WEAPONS,), _PICTURE_AT, FIRST_EFFECT, OWN_WEAPONS, "weaponPictureKinds",
                  "weaponPictureNames", "weaponPictures", "weapon picture", "Weapon"),
    MAGIC: _Kind((_ATTACKS,), _PICTURE_AT, FIRST_EFFECT, OWN_MAGIC, "magicPictureKinds",
                 "magicPictureNames", "magicPictures", "magic picture", "Magic"),
    EFFECT_COLOURS: _Kind((_WEAPONS, _ATTACKS), _COLOURS_AT, FIRST_EFFECT_COLOURS,
                          OWN_EFFECT_COLOURS, "effectColourKinds", "effectColourNames", PALETTE,
                          "set of colours", "Colours"),
}  # fmt: skip
KINDS = tuple(kind.kinds for kind in _KINDS.values())
SOURCES = tuple(key for kind in _KINDS.values() for key in (kind.kinds, kind.names))
"""What says which own ones there are."""


def own_effects(session: Session, what: str) -> list[int]:
    """The numbers of the own ones that there are."""
    kind = _KINDS[what]
    return [kind.first + i for i, data in enumerate(session.entries(kind.kinds)) if data]


def effect_like(session: Session, what: str, number: int) -> int:
    """The original one that one began as."""
    kind = _KINDS[what]
    if number < kind.first:
        return number
    record = session.entries(kind.kinds)[number - kind.first]
    return record[0] if record else 0


def effect_name(session: Session, what: str, number: int) -> str:
    """The name of an own one. The original ones only have numbers."""
    kind = _KINDS[what]
    if number < kind.first:
        return f"{kind.word} {number}"
    name = session.entries(kind.names)[number - kind.first].decode("utf-8", "replace")
    return name or f"Own {number - kind.first + 1}"


def weapon_start(session: Session, number: int) -> int:
    """Where the store shows the picture of a weapon."""
    if number >= FIRST_EFFECT:
        return start_of(session, "weaponPictures", number - FIRST_EFFECT)
    first = session.rom.data[WEAPON_STARTS + number]
    return start_of(session, "weaponGraphics") + first * _PIECE


def shows_both(session: Session, number: int) -> bool:
    """Whether an original weapon shows both halves of a picture."""
    records = session.original(SWINGS)
    return any(r[_PICTURE_AT] == number and r[_MOVEMENT_AT] in _TWO_PICTURES for r in records)


class OwnEffects:
    """Making, naming and deleting pictures of weapons (WEAPON) and of magic (MAGIC), and their
    colours (EFFECT_COLOURS). Every call is one step."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def is_own(self, what: str, number: int) -> bool:
        return number >= _KINDS[what].first

    def why_full(self, what: str) -> str:
        """Why there cannot be another one, or nothing."""
        if self._free(what) is not None:
            return ""
        return f"All {_KINDS[what].most} places are taken. Delete one that you do not need"

    def _free(self, what: str) -> int | None:
        found = enumerate(self._session.entries(_KINDS[what].kinds))
        return next((i for i, data in found if not data), None)

    def like(self, what: str, number: int) -> int:
        return effect_like(self._session, what, number)

    def began_empty(self, what: str, number: int) -> bool:
        kind = _KINDS[what]
        own = number - kind.first
        return own >= 0 and len(self._session.entries(kind.kinds)[own]) > 1

    def copy(
        self, what: str, number: int, name: str, users: Sequence[DataRef], place: object = None,
        empty: bool = False,
    ) -> int:  # fmt: skip
        """Copy one, and give the copy to some weapons or attacks. Return its number.

        Place is what undo shows. Empty makes a picture without anything on it.
        """
        session, kind, own = self._session, _KINDS[what], self._free(what)
        if own is None:
            raise DataError(self.why_full(what))
        data = self._data(what, number)
        record = bytes([self.like(what, number)])
        if empty or self.began_empty(what, number):
            record += b"\1"
        place = users[0] if place is None and users else place
        with session.step(f"Copy a {kind.called}", place):
            session.set_expanded(True)
            session.set_entry(kind.kinds, own, record)
            session.set_entry(kind.names, own, name.strip().encode())
            self._store(what, own, bytes(len(data)) if empty else data)
            self._give(what, users, kind.first + own)
        return kind.first + own

    def _store(self, what: str, own: int, data: bytes) -> None:
        # The colours are more entries of the original table.
        index = own + FIRST_EFFECT_COLOURS if what == EFFECT_COLOURS else own
        self._session.set_entry(_KINDS[what].data, index, data)

    def _data(self, what: str, number: int) -> bytes:
        session, kind = self._session, _KINDS[what]
        if what == EFFECT_COLOURS:
            return session.entries(PALETTE)[number]
        if self.is_own(what, number):
            return session.entries(kind.data)[number - kind.first]
        if what == MAGIC:
            return _put_together(session, number)
        data = Store(session).read(weapon_start(session, number), WEAPON_SIZE)
        # The second half often is the next weapon.
        return data if shows_both(session, number) else data[:_HALF] + bytes(_HALF)

    def rename(self, what: str, number: int, name: str, place: object = None) -> int:
        kind = _KINDS[what]
        with self._session.step(f"Rename a {kind.called}", place):
            self._session.set_entry(kind.names, number - kind.first, name.strip().encode())
        return number

    def delete(self, what: str, number: int, place: object = None) -> int:
        """Delete one. What has it gets the original one that it began as. Return that."""
        session, kind = self._session, _KINDS[what]
        if not self.is_own(what, number):
            raise DataError(f"The original game's {kind.called} cannot be deleted")
        own, like = number - kind.first, self.like(what, number)
        with session.step(f"Delete a {kind.called}", place):
            self._give(what, self.users_of(what, number), like)
            session.set_entry(kind.kinds, own, b"")
            session.set_entry(kind.names, own, b"")
            self._store(what, own, b"")
        return like

    def users_of(self, what: str, number: int) -> list[DataRef]:
        """Every weapon and attack that has one, also those that the game never shows."""
        kind = _KINDS[what]
        return [
            DataRef(page, first + i)
            for table, page, first in kind.users
            for i, data in enumerate(self._session.entries(table))
            if data[kind.at] == number
        ]

    def _give(self, what: str, users: Sequence[DataRef], number: int) -> None:
        kind = _KINDS[what]
        for ref in users:
            table, _, first = next(one for one in kind.users if one[1] == ref.kind)
            data = bytearray(self._session.entries(table)[ref.index - first])
            data[kind.at] = number
            self._session.set_entry(table, ref.index - first, bytes(data))


def _put_together(session: Session, number: int) -> bytes:
    """The pieces of an original picture of magic, turned as the game turns them."""
    words, at = session.entries("attackTilemap")[0], number * _ROW
    graphics = Store(session).read(
        start_of(session, "attackGraphics"), len(session.entries("attackGraphics")[0])
    )
    result = bytearray()
    for i in range(_LOADED.get(number, _WORDS)):
        word = int.from_bytes(words[at + i * 2 : at + i * 2 + 2], "little")
        start = (word & _NUMBER) * _PIECE
        piece = graphics[start : start + _PIECE].ljust(_PIECE, b"\0")
        result += turned(piece, bool(word & _MIRRORED), bool(word & _UPSIDE_DOWN))
    return bytes(result.ljust(MAGIC_SIZE, b"\0"))


def turned(piece: bytes, mirrored: bool, upside_down: bool) -> bytes:
    """A piece with 3 bits for each pixel: 8 rows of two bytes, and then 8 rows of one."""
    low, high = [piece[i : i + 2] for i in range(0, 16, 2)], list(piece[16:24])
    if upside_down:
        low, high = low[::-1], high[::-1]
    data = b"".join(low) + bytes(high)
    return bytes(int(f"{byte:08b}"[::-1], 2) for byte in data) if mirrored else data
