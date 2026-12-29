"""Drawing monsters as they look in a battle."""

from dataclasses import dataclass
from functools import cached_property

from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.model.own_pictures import TABLE as OWN_TABLE
from ff4workshop.model.own_pictures import own_picture
from ff4workshop.project.session import Session
from ff4workshop.services.picture_memory import drawn_from

TILE = 8
_GRAPHICS = tuple(f"monsterGraphics{i}" for i in range(1, 6))
_PROPERTIES = "monsterGraphicsProperties"
_BATTLES = "battleProperties"
_LAYOUT, _NOBODY = 0x07, 0xFF
_SOURCES = (
    *_GRAPHICS, _PROPERTIES, "monsterSize", "monsterPalette", "monsterBossProperties",
    "monsterBossMap", "characterGraphics", "characterPalette", OWN_TABLE,
)  # fmt: skip
_BOSS, _CHARACTER, _NUMBER = 0x80, 0x40, 0x3F
_FEW_COLOURS = 0x80
_BANK_SIZE = 0x8000
_BLANK, _BLANKS = 0xFF, 0xFE
_COLOURS = 16
CHARACTER_TILES = 64


@dataclass(frozen=True)
class Looks:
    """What kind of picture a monster has, and how much memory it needs."""

    columns: int
    rows: int
    tiles: int
    """The room it needs in the memory for pictures, in tiles."""
    boss: int | None = None
    character: int | None = None


@dataclass(frozen=True)
class BossPlace:
    """A boss is always at the same place, and draws from a fixed part of the memory."""

    x: int
    y: int
    second_half: bool
    palette: int
    alone: bool
    """It clears everything that was drawn before it."""


@dataclass(frozen=True)
class Picture:
    width: int
    height: int
    pixels: bytes
    """Colour numbers, row by row. 0 is transparent."""
    colours: tuple[tuple[int, int, int], ...]


class MonsterPictures:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._read_from: tuple = ()
        self._pictures: dict[int, Picture] = {}

    # What the game knows about a picture

    def looks(self, monster: int, *, original: bool = False) -> Looks:
        entries = self._session.original if original else self._session.entries
        first = entries(_PROPERTIES)[monster][0]
        number = first & _NUMBER
        if first & _BOSS:
            columns, rows = entries("monsterSize")[entries("monsterBossProperties")[number][1] & 63]
            order = self.boss_tiles(number, columns * rows, original=original)
            used = [tile for tile in order if tile is not None]
            return Looks(columns, rows, max(used, default=0) + 1, boss=number)
        if first & _CHARACTER:
            return Looks(2, 3, CHARACTER_TILES, character=number)
        columns, rows = entries("monsterSize")[number]
        return Looks(columns, rows, columns * rows)

    def boss_place(self, number: int, *, original: bool = False) -> BossPlace:
        entries = self._session.original if original else self._session.entries
        place, size, _, more, _ = entries("monsterBossProperties")[number]
        return BossPlace(
            place >> 4, place & 15, bool(size & 0x40), more >> 4 & 3, bool(size & 0x80)
        )

    def boss_tiles(self, number: int, count: int, *, original: bool = False) -> list[int | None]:
        """The tiles of a boss, row by row. None is an empty one."""
        entries = self._session.original if original else self._session.entries
        data = entries("monsterBossMap")[entries("monsterBossProperties")[number][4]]
        result: list[int | None] = []
        at = 0
        while len(result) < count and at < len(data):
            if data[at] == _BLANKS:
                result += [None] * data[at + 1]
                at += 1
            else:
                result.append(None if data[at] == _BLANK else data[at])
            at += 1
        return (result + [None] * count)[:count]

    # Pictures of others

    @cached_property
    def _lenders(self) -> dict[bytes, int]:
        """The bosses that are drawn with the tiles of another monster, by their shape.

        Only the first form of MomBomb is. It has the tiles of the Bomb of its battle.
        """
        original, found = self._session.original, {}
        records, battles = original(_PROPERTIES), original(_BATTLES)
        for battle in (battles[i] for i in range(len(battles))):
            monsters = battle[1:4]
            for kind, monster in enumerate(monsters):
                if monster == _NOBODY or not records[monster][0] & _BOSS:
                    continue
                boss = original("monsterBossProperties")[records[monster][0] & _NUMBER]
                other = drawn_from(battle[0] & _LAYOUT, kind, bool(boss[1] & 0x40))
                if other is None or monsters[other] == _NOBODY:
                    continue
                if records[monsters[other]][2:] != records[monster][2:]:
                    found[_shape(boss)] = monsters[other]
        return found

    def lender(self, monster: int) -> int | None:
        """The other monster whose tiles a boss is drawn with. It has to be in the battle."""
        kind = self._session.entries(_PROPERTIES)[monster][0]
        if not kind & _BOSS:
            return None
        return self._lenders.get(
            _shape(self._session.entries("monsterBossProperties")[kind & _NUMBER])
        )

    def source(self, monster: int) -> int:
        """The monster whose tiles a monster is drawn with: nearly always itself."""
        lender = self.lender(monster)
        return monster if lender is None else lender

    def same_tiles(self, monster: int, other: int) -> bool:
        records = self._session.entries(_PROPERTIES)
        return records[monster][2:] == records[other][2:]

    # Drawing

    def get(self, monster: int) -> Picture:
        source = tuple(map(self._session.entries, _SOURCES))
        if any(a is not b for a, b in zip(source, self._read_from, strict=False)) or not source:
            self._pictures.clear()
        self._read_from = source
        if monster not in self._pictures:
            self._pictures[monster] = self._draw(monster)
        return self._pictures[monster]

    def _draw(self, monster: int) -> Picture:
        entries, looks = self._session.entries, self.looks(monster)
        palette, high = (
            entries(_PROPERTIES)[monster][1],
            entries(_PROPERTIES)[self.source(monster)][3],
        )
        count = looks.columns * looks.rows
        if looks.character is not None:
            tiles = unpack_tiles(entries("characterGraphics")[looks.character], 4)
            colours = entries("characterPalette")[palette]
            order: list[int | None] = list(range(count))
        else:
            depth = 3 if high & _FEW_COLOURS else 4
            tiles = unpack_tiles(self.tiles(monster), depth)
            order = list(range(count))
            if looks.boss is not None:
                order = self.boss_tiles(looks.boss, count)
                palette = entries("monsterBossProperties")[looks.boss][2]
            colours = entries("monsterPalette")[palette]
            if depth == 4 and palette + 1 < len(entries("monsterPalette")):
                colours += entries("monsterPalette")[palette + 1]
        rgb = [to_rgb(colour) for colour in unpack_palette(colours)][:_COLOURS]
        rgb += [(0, 0, 0)] * (_COLOURS - len(rgb))
        width, height = looks.columns * TILE, looks.rows * TILE
        pixels = bytearray(width * height)
        for place, tile in enumerate(order):
            if tile is None or (tile + 1) * 64 > len(tiles):
                continue
            left, top = place % looks.columns * TILE, place // looks.columns * TILE
            for row in range(TILE):
                line = tiles[tile * 64 + row * TILE : tile * 64 + (row + 1) * TILE]
                at = (top + row) * width + left
                pixels[at : at + TILE] = line
        return Picture(width, height, bytes(pixels), tuple(rgb))

    def tiles(self, monster: int) -> bytes:
        """The pieces of a monster's picture, as they are stored."""
        record = self._session.entries(_PROPERTIES)[self.source(monster)]
        looks = self.looks(monster)
        size = looks.tiles * (3 if record[3] & _FEW_COLOURS else 4) * 8
        if (own := own_picture(record)) is not None:
            return self._session.entries(OWN_TABLE)[own][:size]
        start = (record[2] | (record[3] & 0x0F) << 8) * 8
        return self._bank(record[3] >> 4 & 7)[start : start + size]

    def _bank(self, number: int) -> bytes:
        """The graphics in one bank, with filler where they do not begin at its start."""
        if number >= len(_GRAPHICS):
            return b""
        table = self._session.table(_GRAPHICS[number])
        data = b"".join(self._session.entries(table.key).blocks)
        return bytes(table.offset % _BANK_SIZE) + data


def _shape(boss: bytes) -> bytes:
    """What stays the same when a boss gets other colours."""
    return bytes((boss[1], boss[4]))
