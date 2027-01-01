"""Reading and writing graphics and colours at their places in the original ROM."""

from bisect import bisect_right
from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.model.entries import Entries, read_pointers
from ff4workshop.model.own_pictures import COUNT as OWN_COUNT
from ff4workshop.model.own_pictures import TABLE as OWN_TABLE
from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import (
    BACKDROP_COLOURS,
    BACKDROP_PIECES,
    FIRST_BACKDROP,
    FIRST_BACKDROP_COLOURS,
    FIRST_EFFECT_COLOURS,
    FIRST_PALETTE,
    FIRST_SPRITE,
    FIRST_TILESET,
    MAGIC_SIZE,
    MOVING,
    OWN_BACKDROPS,
    OWN_EFFECT_COLOURS,
    OWN_MAGIC,
    OWN_PALETTE,
    OWN_PALETTES,
    OWN_SPRITES,
    OWN_TILESETS,
    OWN_WEAPONS,
    PALETTE_SIZE,
    PIECES,
    SPRITE_SIZE,
    WEAPON_SIZE,
)
from ff4workshop.rom.space import ORIGINAL_SIZE, OWN_PICTURE
from ff4workshop.schema.tables import Table

GRAPHICS = (
    *(f"mapGraphics{i}" for i in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 13, 14)),
    *(f"monsterGraphics{i}" for i in range(1, 6)),
    "mapAnimationGraphics", "mapSpriteGraphics", "vehicleGraphics", "worldSpriteGraphics",
    "worldGraphics", "windowGraphics", "portraitGraphics", "characterGraphics",
    "battleBackgroundGraphics", "weaponGraphics", "attackGraphics", "miscBattleGfx",
    "monsterShadowGfx", "splashGraphics", "prologueGraphics", "prologueMoonGraphics",
    "solarSystemGraphics", "solarSystemBigMoon", "telescopeGraphics", "creditsStarsGraphics",
    "theEndGraphics",
)  # fmt: skip
PALETTES = (
    "mapPalettes", "worldPalettes", "npcPalettes", "windowPalette", "portraitPalette",
    "characterPalette", "monsterPalette", "battleBackgroundPalette", "attackPalette",
    "splashPalette", "prologuePalette", "prologueMoonPalette", "solarSystemPalette",
    "creditsPalette", "telescopePalette", "towerBlueLight", "towerRedLight", "towerYellowLight",
    "towerBlueShift", "undergroundLights", "sylvanLights", "lavaColours",
)  # fmt: skip
TABLES = GRAPHICS + PALETTES
OWN_START = ORIGINAL_SIZE
"""Where the store shows monsters' own pictures, one after the other, and then own tilesets,
colours, sprites and battle backgrounds. In the finished ROM they have other places."""
_GROUP = 16 * 24
_BACKDROP_COLOURS, _EFFECT_COLOURS = 32, 16
TILESET_PIECES, TILESET_MOVING = "tilesetPieces", "tilesetMoving"
MAP_TABLES = (
    *(key for key in GRAPHICS if key.startswith("map") or key.startswith("world")),
    "portraitGraphics", "mapPalettes", "worldPalettes", "npcPalettes", "windowPalette",
    *PALETTES[-7:], TILESET_PIECES, TILESET_MOVING,
)  # fmt: skip
"""What a map is drawn with. The moon's tiles go on into the portraits."""


@dataclass(frozen=True)
class _Own:
    """Entries that the original ROM does not have."""

    table: str
    first: int
    count: int
    size: int
    start: int

    @property
    def end(self) -> int:
        return self.start + self.count * self.size

    def place(self, index: int) -> int:
        return self.start + (index - self.first) * self.size


def _own_places() -> tuple[_Own, ...]:
    """They are shown one kind after the other."""
    found, start = [], OWN_START
    for table, first, count, size in (
        (OWN_TABLE, 0, OWN_COUNT, OWN_PICTURE),
        (TILESET_PIECES, 0, OWN_TILESETS, PIECES),
        (TILESET_MOVING, 0, OWN_TILESETS, MOVING),
        ("mapPalettes", FIRST_PALETTE, OWN_PALETTES, OWN_PALETTE),
        ("mapSpriteGraphics", FIRST_SPRITE, OWN_SPRITES, SPRITE_SIZE),
        ("battleBackgroundGraphics", FIRST_BACKDROP, OWN_BACKDROPS, BACKDROP_PIECES),
        (
            "battleBackgroundPalette",
            FIRST_BACKDROP_COLOURS,
            BACKDROP_COLOURS - FIRST_BACKDROP_COLOURS,
            _BACKDROP_COLOURS,
        ),
        ("weaponPictures", 0, OWN_WEAPONS, WEAPON_SIZE),
        ("magicPictures", 0, OWN_MAGIC, MAGIC_SIZE),
        ("attackPalette", FIRST_EFFECT_COLOURS, OWN_EFFECT_COLOURS, _EFFECT_COLOURS),
    ):
        found.append(_Own(table, first, count, size, start))
        start = found[-1].end
    return tuple(found)


_OWN = _own_places()
_OWN_END = _OWN[-1].end


@dataclass(frozen=True)
class Place:
    """Where the pieces of something begin, and how many bytes the game loads."""

    table: str
    index: int
    start: int
    length: int


def start_of(session: Session, key: str, index: int = 0) -> int:
    """Where the store shows an entry."""
    found = session.table(key)
    for own in _OWN:
        if own.table == found.key and index >= own.first:
            return own.place(index)
    if found.items:
        return found.items[index][0]
    if found.pointers:
        return read_pointers(session.rom.data, found.pointers)[index]
    return found.offset + index * (found.item_length or 0)


def size_of(session: Session, key: str, index: int = 0) -> int:
    """How many bytes an entry has."""
    found = session.table(key)
    for own in _OWN:
        if own.table == found.key and index >= own.first:
            return own.size
    return len(session.original(key)[index])


def pieces_of(session: Session, tileset: int) -> Place:
    """The pieces of a tileset, also of an own one."""
    own = tileset - FIRST_TILESET
    table, index = (TILESET_PIECES, own) if own >= 0 else (f"mapGraphics{tileset}", 0)
    return Place(table, index, start_of(session, table, index), PIECES)


def second_half(session: Session, palette: int) -> int | None:
    """Where the second half of the colours of maps begins, with 8 for each row.

    An original one uses the colours of the next number, which the last does not have.
    """
    table = "mapPalettes"
    if palette >= FIRST_PALETTE:
        return start_of(session, table, palette) + PALETTE_SIZE
    return start_of(session, table, palette + 1) if palette + 1 < FIRST_PALETTE else None


def moving_of(session: Session, tileset: int) -> Place:
    """The pieces of a tileset that move: four groups of four, with four pictures of each."""
    own = tileset - FIRST_TILESET
    if own >= 0:
        return Place(TILESET_MOVING, own, start_of(session, TILESET_MOVING, own), MOVING)
    first = session.entries("mapAnimationSets")[tileset][0] * _GROUP
    table = "mapAnimationGraphics"
    return Place(table, 0, start_of(session, table) + first, MOVING)


@dataclass(frozen=True)
class _Span:
    """The bytes of one entry."""

    start: int
    end: int
    table: str
    index: int


def _spans(session: Session) -> list[_Span]:
    result = []
    for key in TABLES:
        table = session.table(key)
        entries = session.original(key)
        starts = _starts(session, table)
        for index, start in enumerate(starts):
            result.append(_Span(start, start + len(entries[index]), table.key, index))
    for own in _OWN:
        for index in range(own.first, own.first + own.count):
            start = own.place(index)
            result.append(_Span(start, start + own.size, own.table, index))
    return sorted(result, key=lambda span: span.start)


def _original_blocks(session: Session, key: str, entries: Entries) -> tuple[bytes, ...]:
    """Without the entries that have another place."""
    more = session.table(key).more
    return entries.blocks[: len(entries.blocks) - more.count] if more else entries.blocks


def _starts(session: Session, table: Table) -> list[int]:
    if table.pointers:
        return read_pointers(session.rom.data, table.pointers)
    if table.items:
        return [start for start, _ in table.items]
    step = table.item_length or table.length
    return [table.offset + i * step for i in range(table.count)]


class Store:
    def __init__(self, session: Session) -> None:
        self.session = session
        self._made_from: tuple = ()
        self._image = b""
        self._found: list[_Span] = []

    @property
    def state(self) -> tuple:
        """Differs once any graphics or colours have changed."""
        own = (one.table for one in _OWN if one.table not in TABLES)
        return tuple(map(self.session.entries, (*TABLES, *own)))

    @property
    def image(self) -> bytes:
        """The original ROM with the graphics and colours as they are now.

        The game often loads more than belongs to a picture, so reading goes on past the end.
        """
        state = self.state
        if len(state) != len(self._made_from) or any(
            a is not b for a, b in zip(state, self._made_from, strict=True)
        ):
            image = bytearray(self.session.rom.data).ljust(_OWN_END, b"\0")
            for own in _OWN:
                entries = self.session.entries(own.table)
                for index in range(own.first, own.first + own.count):
                    data, start = entries[index], own.place(index)
                    image[start : start + len(data)] = data
            for key, entries in zip(TABLES, state, strict=False):
                if entries is not self.session.original(key):
                    data = entries.lead + b"".join(_original_blocks(self.session, key, entries))
                    start = self.session.table(key).offset
                    image[start : start + len(data)] = data
            self._image, self._made_from = bytes(image), state
        return self._image

    def read(self, start: int, length: int) -> bytes:
        """Zeros follow after the end of the ROM."""
        return self.image[start : start + length].ljust(length, b"\0")

    def colour(self, at: int) -> int:
        image = self.image
        return image[at] | image[at + 1] << 8

    # Writing

    def _span(self, at: int) -> _Span | None:
        if not self._found:
            self._found = _spans(self.session)
        place = bisect_right(self._found, at, key=lambda span: span.start) - 1
        span = self._found[place] if place >= 0 else None
        return span if span and at < span.end else None

    def is_stored(self, at: int, size: int) -> bool:
        """Whether a piece belongs to the graphics, and not to what comes after them."""
        while size > 0:
            span = self._span(at)
            if span is None:
                return False
            size -= span.end - at
            at = span.end
        return True

    def write(self, changes: dict[int, bytes]) -> None:
        """Put bytes at their places. Call it inside a step."""
        entries: dict[tuple[str, int], bytearray] = {}
        for start, data in changes.items():
            at = start
            while data:
                span = self._span(at)
                if span is None:
                    raise DataError("This part of the picture cannot be changed")
                key = span.table, span.index
                if key not in entries:
                    entries[key] = bytearray(self.session.entries(span.table)[span.index])
                now, data = data[: span.end - at], data[span.end - at :]
                entries[key][at - span.start : at - span.start + len(now)] = now
                at += len(now)
        with self.session.step("Change graphics"):
            for (table, index), new in entries.items():
                if bytes(new) != self.session.entries(table)[index]:
                    self.session.set_entry(table, index, bytes(new))

    def changed_places(self) -> set[int]:
        """Every byte that differs from the original."""
        session, result = self.session, set()
        for key in TABLES:
            now, before = session.entries(key), session.original(key)
            if now is before or now == before:
                continue
            at = session.table(key).offset + len(now.lead)
            blocks = (_original_blocks(session, key, entries) for entries in (now, before))
            for new, old in zip(*blocks, strict=True):
                if new != old:
                    result.update(at + i for i, (a, b) in enumerate(zip(new, old, strict=True))
                                  if a != b)  # fmt: skip
                at += len(new)
        return result

    def original(self, start: int, length: int) -> bytes:
        if start >= OWN_START:
            return self.read(start, length)  # The original game has no such picture.
        return self.session.rom.data[start : start + length].ljust(length, b"\0")
