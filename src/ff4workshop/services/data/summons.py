"""Which monster each of the four summon items teaches.

The program subtracts a fixed number from the item to get the spell. If something is changed,
that place calls a short routine instead, which looks the spell up in a list.
"""

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session

TABLE = "summonItems"
ITEMS = range(0xE7, 0xEB)
CALLS = range(0x31, 0x40)
"""The spells that go into the list of call magic."""
_LESS = 0xB6
_PLACE = 0x0A88D
_BEFORE = bytes.fromhex("ad3b1b38e9b68545e210")
"""lda $1B3B / sec / sbc #$B6 / sta $45 / sep #$10"""
_FREE = 0x0FF35
"""Filler at the end of the same bank, up to its last byte."""
_NAME = "What summon items teach"


def original(item: int) -> int:
    return item - _LESS


def taught(session: Session, item: int) -> int:
    """The spell that an item teaches now."""
    data = session.entries(TABLE)[item - ITEMS.start]
    return data[0] if data else original(item)


def teach(session: Session, item: int, spell: int) -> None:
    if item not in ITEMS or spell not in CALLS:
        raise DataError("These items can only teach call magic")
    data = b"" if spell == original(item) else bytes((spell,))
    session.set_entry(TABLE, item - ITEMS.start, data)


def summon_changes(session: Session) -> list[tuple[int, bytes, bytes, str]]:
    """The changes, each with its place, what is there before, what to write, and a name."""
    if not any(session.entries(TABLE)):
        return []
    address = _address(_FREE)
    # sep #$10 / lda $1B3B / tax / lda.l list-$E7,x / sta $45 / rtl
    head, tail = bytes.fromhex("e210ad3b1baabf"), bytes.fromhex("85456b")
    size = len(head) + 3 + len(tail)
    spells = _long(address + size - ITEMS.start)
    routine = head + spells + tail + bytes(taught(session, item) for item in ITEMS)
    call = (b"\x22" + _long(address)).ljust(len(_BEFORE), b"\xea")
    return [
        (_PLACE, _BEFORE, call, _NAME),
        (_FREE, b"\xff" * len(routine), routine, _NAME),
    ]


def _address(offset: int) -> int:
    return offset // 0x8000 << 16 | 0x8000 | offset % 0x8000


def _long(address: int) -> bytes:
    return address.to_bytes(3, "little")
