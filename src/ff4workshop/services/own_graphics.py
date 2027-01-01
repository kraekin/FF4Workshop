"""The project's own graphics: tilesets, colours and sprites for maps, and battle backgrounds.

They need the 3 MB ROM. Those of weapons and magic are in services/own_effects.py.

Each begins as a copy. The numbers follow the original ones, so what maps have in common with
the original tables works the same: tiles, properties and colours are more entries of those.
services/own_data.py puts them into the ROM.
"""

import os
from dataclasses import dataclass

from ff4workshop.codecs.record import fields
from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import (
    FIRST_BACKDROP,
    FIRST_PALETTE,
    FIRST_SPRITE,
    FIRST_TILESET,
    MOVING,
    ORIGINAL_TILESETS,
    OWN_BACKDROPS,
    OWN_PALETTE,
    OWN_PALETTES,
    OWN_SPRITES,
    OWN_TILESETS,
    PALETTE_SIZE,
    PIECES,
    PROPERTY_SIZE,
    SPRITE_SIZE,
    TILES,
)
from ff4workshop.services import own_backdrops as backdrops
from ff4workshop.services import own_effects as effects
from ff4workshop.services.own_backdrops import BACKDROP
from ff4workshop.services.own_sprites import show_instead
from ff4workshop.services.pictures.store import (
    TILESET_MOVING,
    TILESET_PIECES,
    Store,
    moving_of,
    pieces_of,
    second_half,
    size_of,
    start_of,
)

TILESET_KINDS, TILESET_NAMES = "tilesetKinds", "tilesetNames"
COLOUR_KINDS, COLOUR_NAMES = "paletteKinds", "paletteNames"
SPRITE_KINDS, SPRITE_NAMES, SPRITE_PIECES = "spriteKinds", "spriteNames", "mapSpriteGraphics"
SOURCES = (
    TILESET_KINDS, TILESET_NAMES, COLOUR_KINDS, COLOUR_NAMES, SPRITE_KINDS, SPRITE_NAMES,
    backdrops.KINDS, backdrops.NAMES, *effects.SOURCES,
)  # fmt: skip
"""What says which own ones there are."""
FOUR_BIT_SETS = (0, 15)
"""The original tilesets with 15 colours for each piece. The others have 7."""
_MARK = 4
"""A tileset of the project is kept as the number of the original one it is like, and a mark by
which stamps know it. The colours that were made for it and whether it began empty can follow."""
_COLOURS_AT, _EMPTY_AT = 1 + _MARK, 2 + _MARK
_PLAIN = 5
"""The inside of a house, as tileset and as colours. It has 7 colours for each piece, four
groups that move, and no lights."""
_MAN = 17
"""Whom an empty sprite is like: he walks, and has the colours that the map gives him."""
ORIGINAL_SPRITES = 107


def is_own_tileset(number: int) -> bool:
    return number >= FIRST_TILESET


def tileset_like(session: Session, number: int) -> int:
    """The original tileset whose water, lights and number of colours a tileset has."""
    if number < FIRST_TILESET:
        return number
    kind = session.entries(TILESET_KINDS)[number - FIRST_TILESET]
    if not kind:
        raise DataError(f"There is no tileset {number}")
    return kind[0]


def colours_like(session: Session, number: int) -> int:
    """The original colours that some come from. One of them gets lights of its own."""
    if number < FIRST_PALETTE:
        return number
    kind = session.entries(COLOUR_KINDS)[number - FIRST_PALETTE]
    return kind[0] if kind else 0


def sprite_like(session: Session, number: int) -> int:
    """The original sprite that moves the same way and has the same colours."""
    if number < FIRST_SPRITE:
        return number
    kind = session.entries(SPRITE_KINDS)[number - FIRST_SPRITE]
    return kind[0] if kind else 0


def _more(session: Session, number: int, at: int) -> int:
    if number < FIRST_TILESET:
        return 0
    kind = session.entries(TILESET_KINDS)[number - FIRST_TILESET]
    return kind[at] if at < len(kind) else 0


def is_empty_kind(session: Session, number: int) -> bool:
    """Whether a tileset began with nothing, and not as a copy."""
    return bool(_more(session, number, _EMPTY_AT))


def colours_made_for(session: Session, number: int) -> int | None:
    """The project's own colours that belong to a tileset, if it has any."""
    palette = _more(session, number, _COLOURS_AT)
    return palette if palette in colour_numbers(session)[FIRST_PALETTE:] else None


def tileset_numbers(session: Session) -> list[int]:
    own = enumerate(session.entries(TILESET_KINDS))
    return [*range(ORIGINAL_TILESETS), *(FIRST_TILESET + i for i, kind in own if kind)]


def colour_numbers(session: Session) -> list[int]:
    own = enumerate(session.entries(COLOUR_KINDS))
    return [*range(FIRST_PALETTE), *(FIRST_PALETTE + i for i, kind in own if kind)]


def sprite_numbers(session: Session) -> list[int]:
    own = enumerate(session.entries(SPRITE_KINDS))
    return [*range(ORIGINAL_SPRITES), *(FIRST_SPRITE + i for i, kind in own if kind)]


def own_name(session: Session, table: str, own: int) -> str:
    return session.entries(table)[own].decode("utf-8", "replace") or f"Own {own + 1}"


def stamp_keys(session: Session, graphics: int) -> tuple[int, ...]:
    """What stamps for a tileset are kept under. New ones go to the first.

    Other projects have other tilesets with the same number. The stamps of the original tileset
    that one began as fit too.
    """
    if not is_own_tileset(graphics):
        return (graphics,)
    mark = session.entries(TILESET_KINDS)[graphics - FIRST_TILESET][1 : 1 + _MARK]
    own = 1 << 8 * _MARK | int.from_bytes(mark, "little")
    return (own,) if is_empty_kind(session, graphics) else (own, tileset_like(session, graphics))


def has_own_graphics(session: Session) -> bool:
    kinds = TILESET_KINDS, COLOUR_KINDS, SPRITE_KINDS, backdrops.KINDS, *effects.KINDS
    return any(any(session.entries(key)) for key in kinds)


@dataclass(frozen=True)
class _Kind:
    """What tilesets, colours, sprites and battle backgrounds have in common."""

    users: str
    """The table of what can have one: maps, or characters."""
    property: str
    """The property of a map that chooses one. A character has nothing else in its table."""
    first: int
    most: int
    kinds: str
    names: str
    called: str
    parts: tuple[str, ...]
    """The tables with the rest, which count own ones from 0."""
    more: tuple[str, ...]
    """The tables that count them after the original ones."""


TILESET, COLOURS, SPRITE = "graphics", "palette", "sprite"
_MAPS = "mapProperties"
_KINDS = {
    TILESET: _Kind(
        _MAPS, TILESET, FIRST_TILESET, OWN_TILESETS, TILESET_KINDS, TILESET_NAMES, "tileset",
        (TILESET_PIECES, TILESET_MOVING), ("mapTilesets", "mapTileProperties"),
    ),
    COLOURS: _Kind(
        _MAPS, COLOURS, FIRST_PALETTE, OWN_PALETTES, COLOUR_KINDS, COLOUR_NAMES, "set of colours",
        (), ("mapPalettes",),
    ),
    SPRITE: _Kind(
        "npcGraphicsProperties", "", FIRST_SPRITE, OWN_SPRITES, SPRITE_KINDS, SPRITE_NAMES,
        "sprite", (), (SPRITE_PIECES,),
    ),
    BACKDROP: _Kind(
        _MAPS, BACKDROP, FIRST_BACKDROP, OWN_BACKDROPS, backdrops.KINDS, backdrops.NAMES,
        "battle background", (), (),
    ),
}  # fmt: skip


class OwnGraphics:
    """Making, naming and deleting tilesets (TILESET), colours (COLOURS), sprites (SPRITE) and
    battle backgrounds (BACKDROP). Every call is one step."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._fields = fields(session.schema.tables[_MAPS].layout)

    def is_own(self, what: str, number: int) -> bool:
        return number >= _KINDS[what].first

    def why_full(self, what: str) -> str:
        """Why there cannot be another one, or nothing."""
        kind = _KINDS[what]
        if self._free(kind) is not None:
            return ""
        return f"All {kind.most} places are taken. Delete one that you do not need"

    def name(self, what: str, number: int) -> str:
        kind = _KINDS[what]
        return own_name(self._session, kind.names, number - kind.first)

    def like(self, what: str, number: int) -> int:
        """The original one that it began as."""
        find = {
            TILESET: tileset_like, COLOURS: colours_like, SPRITE: sprite_like,
            BACKDROP: backdrops.backdrop_like,
        }[what]  # fmt: skip
        return find(self._session, number)

    def began_empty(self, what: str, number: int) -> bool:
        """Whether one was never another one, or not one that a map can have."""
        if what == BACKDROP:
            return backdrops.drawn_like(self._session, number) != self.like(what, number)
        if what == SPRITE and number >= FIRST_SPRITE:
            return len(self._session.entries(SPRITE_KINDS)[number - FIRST_SPRITE]) > 1
        return what == TILESET and is_empty_kind(self._session, number)

    def copy(
        self, what: str, number: int, name: str, users: list[int], place: object = None,
        empty: bool = False,
    ) -> int:  # fmt: skip
        """Copy one, and give the copy to some maps, or a sprite to characters. Return its number.

        Place is what undo shows. That is the first of the maps if nothing else is given. Empty
        makes a sprite without a picture.
        """
        session, kind, own = self._session, _KINDS[what], self._free(_KINDS[what])
        if own is None:
            raise DataError(self.why_full(what))
        record, new = bytes([self.like(what, number)]), kind.first + own
        if what == TILESET:
            store = Store(session)
            moving = moving_of(session, number)
            parts = [_only_pieces(session, number), store.read(moving.start, moving.length)]
            more = [session.entries(table)[number] for table in kind.more]
            record += os.urandom(_MARK)
            if self.is_own(what, number):
                record += session.entries(kind.kinds)[number - kind.first][1 + _MARK :]
        elif what == SPRITE:
            parts, more = [], [b"" if empty else session.entries(SPRITE_PIECES)[number]]
            more = [more[0].ljust(SPRITE_SIZE, b"\0")]
            if empty:
                record = bytes([_MAN, True])
            elif self.is_own(what, number):
                record = session.entries(kind.kinds)[number - kind.first]
        elif what == BACKDROP:
            parts, more = [], []
            record = backdrops.new_kind(session, number)
        else:
            parts, more = [], [both_halves(session, number)]
        if place is None and users and kind.users == _MAPS:
            place = users[0]
        with session.step(f"Copy a {kind.called}", place):
            session.set_expanded(True)
            session.set_entry(kind.kinds, own, record)
            session.set_entry(kind.names, own, name.strip().encode())
            for table, data in zip(kind.parts, parts, strict=True):
                session.set_entry(table, own, data)
            for table, data in zip(kind.more, more, strict=True):
                session.set_entry(table, new, data)
            if what == BACKDROP:
                for (table, index), data in backdrops.copy_of(session, number, new).items():
                    session.set_entry(table, index, data)
            self._give(kind, users, new)
        return new

    def make_empty(self, name: str, place: object = None) -> int:
        """Make a tileset without any tiles, and colours for it. Return its number.

        Place is what undo shows.
        """
        session, kind = self._session, _KINDS[TILESET]
        own = self._free(kind)
        if own is None or self._free(_KINDS[COLOURS]) is None:
            raise DataError(self.why_full(TILESET) or self.why_full(COLOURS))
        new = kind.first + own
        with session.step("Make an empty tileset", place):
            session.set_expanded(True)
            # Text windows have the first row, which no set of colours has itself.
            palette = self.copy(COLOURS, _PLAIN, name, [], place)
            session.set_entry("mapPalettes", palette, bytes(OWN_PALETTE))
            record = bytes([_PLAIN, *os.urandom(_MARK), palette, True])
            session.set_entry(kind.kinds, own, record)
            session.set_entry(kind.names, own, name.strip().encode())
            for table, size in zip(kind.parts, (PIECES, MOVING), strict=True):
                session.set_entry(table, own, bytes(size))
            for table, size in zip(kind.more, (TILES, PROPERTY_SIZE), strict=True):
                session.set_entry(table, new, bytes(size))
        return new

    def set_colours_for(self, number: int, palette: int, place: object = None) -> None:
        """Remember which own colours belong to an own tileset."""
        at = number - FIRST_TILESET
        record = self._session.entries(TILESET_KINDS)[at].ljust(_EMPTY_AT + 1, b"\0")
        record = record[:_COLOURS_AT] + bytes([palette]) + record[_EMPTY_AT:]
        with self._session.step("Choose colours for a tileset", place):
            self._session.set_entry(TILESET_KINDS, at, record)

    def rename(self, what: str, number: int, name: str, place: object = None) -> int:
        kind = _KINDS[what]
        with self._session.step(f"Rename a {kind.called}", place):
            self._session.set_entry(kind.names, number - kind.first, name.strip().encode())
        return number

    def delete(self, what: str, number: int, place: object = None) -> int:
        """Delete one. What has it gets the original one back that it began as. Return that."""
        session, kind = self._session, _KINDS[what]
        if not self.is_own(what, number):
            raise DataError(f"The original game's {kind.called} cannot be deleted")
        like = self.like(what, number)
        with session.step(f"Delete a {kind.called}", place):
            self._give(kind, self.users_of(what, number), like)
            if what == COLOURS:
                for one in tileset_numbers(session)[ORIGINAL_TILESETS:]:
                    if _more(session, one, _COLOURS_AT) == number:
                        self.set_colours_for(one, 0, place)
            elif what == SPRITE:
                show_instead(session, number, like)
            elif what == BACKDROP:
                for ground in backdrops.grounds_with(session, number):
                    session.set_entry(backdrops.GROUND, ground, bytes([like]))
                for table, index in backdrops.places_of(number):
                    session.set_entry(table, index, b"")
            for table in (kind.kinds, kind.names, *kind.parts):
                session.set_entry(table, number - kind.first, b"")
            for table in kind.more:
                session.set_entry(table, number, b"")
        return like

    def users_of(self, what: str, number: int) -> list[int]:
        """Every map that has one, also the empty maps, or every character."""
        kind = _KINDS[what]
        found = enumerate(self._session.entries(kind.users))
        if what == BACKDROP:
            return [i for i, data in found if self._backdrop_of(i, data) == number]
        if kind.property:
            field = self._fields[kind.property]
            return [i for i, data in found if field.read(data) == number]
        return [i for i, data in found if data[0] == number]

    def _backdrop_of(self, room: int, data: bytes) -> int:
        own = backdrops.own_one_of(self._session, room)
        return own or self._fields[BACKDROP].read(data)

    def _free(self, kind: _Kind) -> int | None:
        found = enumerate(self._session.entries(kind.kinds))
        return next((i for i, data in found if not data), None)

    def _give(self, kind: _Kind, users: list[int], number: int) -> None:
        for one in users:
            data = bytes([number])
            if kind.property == BACKDROP:
                own = self.is_own(BACKDROP, number)
                backdrops.set_own_one(self._session, one, number if own else None)
                if own:
                    continue
            if kind.property:
                old = self._session.entries(kind.users)[one]
                data = self._fields[kind.property].write(old, number)
            self._session.set_entry(kind.users, one, data)


def _only_pieces(session: Session, number: int) -> bytes:
    """The pieces of a tileset. What only follows them in the original ROM is left empty."""
    place, tiles = pieces_of(session, number), session.entries("mapTilesets")[number]
    shown = {(tiles[i] | tiles[i + 1] << 8) & 0x3FF for i in range(0, len(tiles), 2)}
    size = 32 if tileset_like(session, number) in FOUR_BIT_SETS else 24
    data = bytearray(Store(session).read(place.start, place.length))
    for piece in range(size_of(session, place.table, place.index) // size, PIECES // size):
        if piece not in shown:
            data[piece * size : (piece + 1) * size] = bytes(size)
    return bytes(data)


def both_halves(session: Session, palette: int) -> bytes:
    store, half = Store(session), second_half(session, palette)
    first = start_of(session, "mapPalettes", palette)
    # The game reads on after the last original one.
    half = first + PALETTE_SIZE if half is None else half
    return store.read(first, PALETTE_SIZE) + store.read(half, PALETTE_SIZE)
