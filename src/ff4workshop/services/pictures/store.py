"""Reading and writing graphics and colours at their places in the original ROM."""

from bisect import bisect_right
from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.model.entries import read_pointers
from ff4workshop.model.own_pictures import COUNT as OWN_COUNT
from ff4workshop.model.own_pictures import TABLE as OWN_TABLE
from ff4workshop.project.session import Session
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
"""Where the store shows monsters' own pictures, one after the other. In the finished ROM they
have other places."""
_OWN_END = OWN_START + OWN_COUNT * OWN_PICTURE
MAP_TABLES = (
    *(key for key in GRAPHICS if key.startswith("map") or key.startswith("world")),
    "portraitGraphics", "mapPalettes", "worldPalettes", "npcPalettes", "windowPalette",
    *PALETTES[-7:],
)  # fmt: skip
"""What a map is drawn with. The moon's tiles go on into the portraits."""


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
    for index in range(OWN_COUNT):
        start = OWN_START + index * OWN_PICTURE
        result.append(_Span(start, start + OWN_PICTURE, OWN_TABLE, index))
    return sorted(result, key=lambda span: span.start)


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
        return tuple(map(self.session.entries, (*TABLES, OWN_TABLE)))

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
            for index, data in enumerate(state[-1]):
                start = OWN_START + index * OWN_PICTURE
                image[start : start + len(data)] = data
            for key, entries in zip(TABLES, state, strict=False):
                if entries is not self.session.original(key):
                    data = entries.lead + b"".join(entries.blocks)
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
                    raise DataError("This part of the picture does not belong to it")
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
            for new, old in zip(now.blocks, before.blocks, strict=True):
                if new != old:
                    result.update(at + i for i, (a, b) in enumerate(zip(new, old, strict=True))
                                  if a != b)  # fmt: skip
                at += len(new)
        return result

    def original(self, start: int, length: int) -> bytes:
        if start >= OWN_START:
            return self.read(start, length)  # The original game has no such picture.
        return self.session.rom.data[start : start + length].ljust(length, b"\0")
