"""The project's own battle backgrounds: what they are made of, and where battles have them.

A map has room for the numbers of the original ones only, so the choice of an own one is kept in
a list. The six kinds of ground on the world maps can have any number.
"""

from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import BACKDROP_PIECES, FIRST_BACKDROP, FIRST_BACKDROP_COLOURS
from ff4workshop.services.pictures.store import Store, start_of

BACKDROP = "battleBackground"
KINDS, NAMES, ROOMS = "backdropKinds", "backdropNames", "mapBackdrops"
LAYOUTS, PIECES = "battleBackgroundProperties", "battleBackgroundGraphics"
COLOURS, OTHERS = "battleBackgroundPalette", "battleBackgroundOtherPalettes"
GROUND = "worldBattleBackgrounds"
FINAL = 16
"""The one of the final battle. Maps cannot have it, only a copy of it."""
_CORE = 13
"""What rooms get back if they lose a copy of that. It is where the final battle takes place."""
_SECOND = 16
"""The other colours of an own one come this many numbers after its usual ones."""
_ROWS_BELOW = 5
_SHOWN = 256
_PIECE = 24
ORIGINAL_COLOURS = 23


def backdrop_like(session: Session, number: int) -> int:
    """The original one that battles get back without it."""
    if number < FIRST_BACKDROP:
        return number
    kind = session.entries(KINDS)[number - FIRST_BACKDROP]
    return kind[0] if kind else 0


def new_kind(session: Session, number: int) -> bytes:
    """What is remembered of a copy: the original one, and the one it was if maps cannot have
    that."""
    if number >= FIRST_BACKDROP:
        return session.entries(KINDS)[number - FIRST_BACKDROP]
    return bytes([_CORE, FINAL]) if number == FINAL else bytes([number])


def drawn_like(session: Session, number: int) -> int:
    """The original one that it was a copy of."""
    if number < FIRST_BACKDROP:
        return number
    kind = session.entries(KINDS)[number - FIRST_BACKDROP]
    return kind[-1] if kind else 0


def own_backdrops(session: Session) -> list[int]:
    return [FIRST_BACKDROP + i for i, kind in enumerate(session.entries(KINDS)) if kind]


def backdrop_numbers(session: Session) -> list[int]:
    """Those that a map can have."""
    return [*range(FINAL), *own_backdrops(session)]


def own_colours_of(number: int) -> tuple[int, int]:
    """The numbers for the usual and the other colours of an own one."""
    first = FIRST_BACKDROP_COLOURS + number - FIRST_BACKDROP
    return first, first + _SECOND


def layout_of(session: Session, number: int) -> list[tuple[int, int]]:
    """The pieces of a background from the top left, 32 in each row. The second value has the
    row of colours (bit 6) and whether the piece is upside down (bit 7)."""
    entries = session.entries
    top, middle, bottom, first = entries(LAYOUTS)[number]
    uppers, lower = (
        entries("battleBackgroundLayoutUpper"), entries("battleBackgroundLayoutLower")[bottom],
    )  # fmt: skip
    # The bottom's two rows are repeated wherever nothing else is.
    data = uppers[top] + (uppers[middle] if middle else b"")
    found = [(value & 0x3F, value) for value in data]
    below = lower * _ROWS_BELOW
    return found + [((value & 0x3F) + first, value) for value in below[len(data) - _SHOWN :]]


def copy_of(session: Session, number: int, new: int) -> dict[tuple[str, int], bytes]:
    """Everything that a copy with another number has. Pieces that are not shown stay empty."""
    store, entries = Store(session), session.entries
    pieces = bytearray(store.read(start_of(session, PIECES, number), BACKDROP_PIECES))
    shown = {piece for piece, _ in layout_of(session, number)}
    for piece in range(BACKDROP_PIECES // _PIECE):
        if piece not in shown:
            pieces[piece * _PIECE : (piece + 1) * _PIECE] = bytes(_PIECE)
    usual, other = own_colours_of(new)
    others = entries(OTHERS)[number][0]
    now = own_colours_of(number)[0] if number >= FIRST_BACKDROP else number
    found = {
        (LAYOUTS, new): entries(LAYOUTS)[number],
        (PIECES, new): bytes(pieces),
        (OTHERS, new): bytes([other if others else 0]),
        (COLOURS, usual): entries(COLOURS)[now],
    }
    if others:
        found[COLOURS, other] = entries(COLOURS)[others]
    return found


def places_of(number: int) -> list[tuple[str, int]]:
    """Where an own one is stored."""
    return [*((table, number) for table in (LAYOUTS, PIECES, OTHERS)),
            *((COLOURS, colours) for colours in own_colours_of(number))]  # fmt: skip


# Where battles have them


def own_one_of(session: Session, room: int) -> int | None:
    """The own background of a map, if it has one."""
    return session.entries(ROOMS)[room][0] or None


def set_own_one(session: Session, room: int, number: int | None) -> None:
    session.set_entry(ROOMS, room, bytes([number or 0]))


def grounds_with(session: Session, number: int) -> list[int]:
    """The kinds of ground on the world maps where battles have it."""
    return [i for i, data in enumerate(session.entries(GROUND)) if data[0] == number]
