"""Where the monsters of a battle stand, and what follows from that.

The game does not work out by itself how the cursor goes from one monster to the next, or how
the pictures share the memory. Both are stored for each battle, and here they are found.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.services.data.forms import SharedSets
from ff4workshop.services.monster_numbers import is_new
from ff4workshop.services.monster_pictures import BossPlace, Looks, MonsterPictures

TABLE = "battleProperties"
NOBODY = 0xFF
KINDS, MOST = 3, 8
FIRST_COLUMN = 2
"""Column 0 of a place is this many tiles from the edge of the screen."""
LAST_COLUMN, LAST_ROW = 24, 18
"""Where the characters' side begins, and the window with their names."""
MOST_PLACE = 15
_FLAGS, _MONSTERS, _COUNTS, _PLACES, _MORE, _CURSOR = 0, 1, 4, 5, 6, 7
_LAYOUT, _CHARACTER_FLAG, _RUNS_FLAG = 0x07, 0x10, 0x20
"""The last one belongs to the page of a battle that runs by itself."""
_BIG, _SMALL = 256, 128
_LAYOUTS = (
    ((_BIG, 0),),
    ((_BIG, 0), (_BIG, 1)),
    ((_SMALL, 0), (_SMALL, 0), (_SMALL, 1)),
    ((_BIG, 0), (_SMALL, 1), (_SMALL, 1)),
    ((_SMALL, 0), (_SMALL, 0), (_BIG, 1)),
    ((_SMALL, 0), (_BIG, 0), (_SMALL, 1)),
)
"""How the memory is shared: the tiles for each kind of monster, and in which half they are.
(BossTileCountTbl and MonsterVRAMPtrs in btlgfx_data.asm)"""
_ORDER = (2, 3, 4, 5, 1, 0)
_NONE = 0x0F
_UP, _DOWN, _LEFT, _RIGHT = (0, -1), (0, 1), (-1, 0), (1, 0)
_SIDEWAYS = 2
"""How much more a step to the side counts than one in the wanted direction."""
_TOP = 4
"""New monsters are not put higher than this, because the ground does not reach there."""
TOO_BIG = "The pictures of these monsters do not fit into the memory together"


@dataclass(frozen=True)
class Placed:
    slot: int
    kind: int
    """The first, second or third monster of the battle."""
    monster: int
    column: int
    row: int
    fixed: bool
    """A boss is at the same place in every battle."""


def counts_of(record: bytes) -> list[int]:
    return [
        record[_COUNTS] >> (6 - 2 * kind) & 3 if record[_MONSTERS + kind] != NOBODY else 0
        for kind in range(KINDS)
    ]


def cursor_paths(centres: Sequence[tuple[float, float]]) -> bytes:
    """For each monster, the ones that the cursor goes to in every direction.

    To the right of the last one are the characters, which the game does by itself.
    """
    result = bytearray()
    for here in centres:
        down, up, left, right = (
            _next(centres, here, way) for way in (_DOWN, _UP, _LEFT, _RIGHT)
        )  # fmt: skip
        result += bytes((up << 4 | down, left << 4 | right))
    return bytes(result) + bytes((0xFF,)) * (2 * (MOST - len(centres)))


def _next(centres: Sequence[tuple[float, float]], here: tuple[float, float], way) -> int:
    best, found = None, _NONE
    for number, there in enumerate(centres):
        x, y = there[0] - here[0], there[1] - here[1]
        ahead = x * way[0] + y * way[1]
        aside = abs(x * way[1] + y * way[0])
        if ahead <= 0 or aside > ahead * _SIDEWAYS:
            continue
        distance = ahead + aside * _SIDEWAYS
        if best is None or distance < best:
            best, found = distance, number
    return found


class Formations:
    def __init__(self, session: Session, pictures: MonsterPictures) -> None:
        self._session = session
        self.pictures = pictures
        self._places = SharedSets(session, "monsterPosition", lambda: self._numbers(_PLACES))
        self._cursors = SharedSets(session, "monsterCursor", lambda: self._numbers(_CURSOR))
        self._first = {
            tuple(record[_MONSTERS:_COUNTS]): record[_FLAGS] & _LAYOUT
            for record in reversed(self._all(session.original(TABLE)))
        }
        """The layouts of the original battles by their monsters."""

    @staticmethod
    def _all(entries) -> list[bytes]:
        return [entries[i] for i in range(len(entries))]

    def _numbers(self, place: int) -> list[int]:
        return [record[place] for record in self._all(self._session.entries(TABLE))]

    def _record(self, battle: int) -> bytes:
        return self._session.entries(TABLE)[battle]

    # Places

    def placed(self, battle: int) -> list[Placed]:
        return self._of(self._record(battle), self._places.value(self._record(battle)[_PLACES]))

    def _of(self, record: bytes, places: bytes) -> list[Placed]:
        """The game puts equal monsters together, even if they are not next to each other."""
        result, counts = [], counts_of(record)
        kinds = [(record[_MONSTERS + kind], kind) for kind in range(KINDS)]
        order = sorted(range(KINDS), key=lambda i: next(
            place for monster, place in kinds if monster == kinds[i][0]))  # fmt: skip
        for kind in order:
            for _ in range(counts[kind]):
                slot, monster = len(result), record[_MONSTERS + kind]
                if slot >= MOST:
                    return result
                x, y, boss = places[slot] >> 4, places[slot] & 15, self._boss(monster)
                if boss is not None:
                    x, y = boss.x, boss.y
                result.append(Placed(slot, kind, monster, x + FIRST_COLUMN, y, boss is not None))
        return result

    def _boss(self, monster: int):
        number = self.pictures.looks(monster).boss
        return None if number is None else self.pictures.boss_place(number)

    def limits(self, monster: int) -> tuple[int, int]:
        """The last column and row where a monster can be without leaving its side."""
        looks = self.pictures.looks(monster)
        return (
            min(MOST_PLACE, max(0, LAST_COLUMN - looks.columns - FIRST_COLUMN)) + FIRST_COLUMN,
            min(MOST_PLACE, max(0, LAST_ROW - looks.rows)),
        )

    def move(self, battle: int, slot: int, column: int, row: int) -> None:
        places = bytearray(self._places.value(self._record(battle)[_PLACES]))
        monster = self.placed(battle)[slot].monster
        column, row = (
            max(least, min(most, at))
            for at, least, most in zip(
                (column, row), (FIRST_COLUMN, 0), self.limits(monster), strict=True
            )
        )
        places[slot] = (column - FIRST_COLUMN) << 4 | row
        self._put(battle, self._record(battle), bytes(places))

    def _put(self, battle: int, record: bytes, places: bytes) -> None:
        """Store a battle with its places, and lead the cursor from one monster to the next."""
        now = self._record(battle)
        number = self._places.choose(now[_PLACES], places)
        record = record[:_PLACES] + bytes((number,)) + record[_PLACES + 1 :]
        self._store(battle, record[:_CURSOR] + now[_CURSOR:])
        if self._as_original(battle, record, places):
            # The original paths of the cursor are better than those that are found here.
            home = self._session.original(TABLE)[battle][_CURSOR]
            cursor = self._cursors.choose(now[_CURSOR], self._cursors.original(home), home)
        else:
            cursor = self._cursors.choose(now[_CURSOR], self._paths(self._of(record, places)))
        self._store(battle, record[:_CURSOR] + bytes((cursor,)))

    def _as_original(self, battle: int, record: bytes, places: bytes) -> bool:
        """Whether the same monsters are at the same places, and as large, as at first."""
        first = self._session.original(TABLE)[battle]
        return (
            record[_MONSTERS:_PLACES] == first[_MONSTERS:_PLACES]
            and places == self._places.original(first[_PLACES])
            and all(self._looks_as_before(m) for m in record[_MONSTERS:_COUNTS] if m != NOBODY)
        )

    def _store(self, battle: int, record: bytes) -> None:
        if record != self._record(battle):
            self._session.set_entry(TABLE, battle, record)

    def _paths(self, placed: Sequence[Placed]) -> bytes:
        centres = []
        for one in placed:
            looks = self.pictures.looks(one.monster)
            centres.append((one.column + looks.columns / 2, one.row + looks.rows / 2))
        return cursor_paths(centres)

    # Monsters

    def layout(self, monsters: Sequence[int], now: int) -> int | None:
        """A way to share the memory for three monsters. None if they need too much."""
        known = self._first.get(tuple(monsters))
        same = all(self._looks_as_before(m) for m in monsters if m != NOBODY)
        if known is not None and same:
            return known
        for first, layout in self._first.items() if same else ():
            # A battle of the original game with some of its monsters taken away.
            if all(a in (b, NOBODY) for a, b in zip(monsters, first, strict=True)):
                return layout
        order = (now, *(i for i in _ORDER if i != now))
        return next((i for i in order if i < len(_LAYOUTS) and self._fits(monsters, i)), None)

    def _looks_as_before(self, monster: int) -> bool:
        """Whether a monster has the size and the kind of picture of the original game."""
        if is_new(monster):
            return False
        return self.size_of(monster) == self.size_of(monster, original=True)

    def size_of(self, monster: int, *, original: bool = False) -> tuple[Looks, BossPlace | None]:
        """Everything about a picture that matters for the places in a battle."""
        looks = self.pictures.looks(monster, original=original)
        if looks.boss is None:
            return looks, None
        place = self.pictures.boss_place(looks.boss, original=original)
        # Other bosses can look the same, only in other colours.
        return replace(looks, boss=0), place

    def _inside(self, record: bytes, places: bytes) -> bytes:
        """The places, but nobody outside of their side."""
        result = bytearray(places)
        for one in self._of(record, places):
            if not one.fixed:
                column, row = self.limits(one.monster)
                result[one.slot] = (min(one.column, column) - FIRST_COLUMN) << 4 | min(one.row, row)
        return bytes(result)

    def untouched(self, battles: Iterable[int]) -> dict[int, bool]:
        """Whether the user left the places in each battle alone. Ask before a picture changes."""
        result = {}
        for battle in battles:
            record, first = self._record(battle), self._session.original(TABLE)[battle]
            home = self._places.original(first[_PLACES])
            result[battle] = record[_MONSTERS:_PLACES] == first[_MONSTERS:_PLACES] and (
                self._places.value(record[_PLACES]) in (home, self._inside(record, home))
            )
        return result

    def refit(self, battles: dict[int, bool]) -> None:
        """Arrange battles again after one of their monsters got another picture."""
        for battle, untouched in battles.items():
            record = self._record(battle)
            monsters = record[_MONSTERS:_COUNTS]
            layout = self.layout(monsters, record[_FLAGS] & _LAYOUT)
            if layout is None:
                raise DataError(
                    f"This picture does not fit into the memory with the others of battle {battle}"
                )
            record = self._with_kind(record, monsters, layout)
            places = self._places.value(record[_PLACES])
            if untouched:
                places = self._places.original(self._session.original(TABLE)[battle][_PLACES])
            if not self._as_original(battle, record, places):
                places = self._inside(record, places)
            self._put(battle, record, places)

    def _with_kind(self, record: bytes, monsters: Sequence[int], layout: int) -> bytes:
        """A record with how the memory is shared, and whether characters are needed."""
        new = bytearray(record)
        new[_FLAGS] = record[_FLAGS] & ~_LAYOUT | layout
        people = any(self.pictures.looks(m).character is not None for m in monsters if m != NOBODY)
        new[_MORE] = record[_MORE] & ~_CHARACTER_FLAG | (_CHARACTER_FLAG if people else 0)
        return bytes(new)

    def _fits(self, monsters: Sequence[int], layout: int) -> bool:
        places = _LAYOUTS[layout]
        for kind, monster in enumerate(monsters):
            if monster == NOBODY:
                continue
            looks = self.pictures.looks(monster)
            if kind >= len(places) or looks.tiles > places[kind][0]:
                return False
            if (boss := self._boss(monster)) is None:
                continue
            others = [i for i, other in enumerate(monsters) if other != NOBODY and i != kind]
            if boss.second_half != places[kind][1] or boss.palette in others:
                return False
            if boss.alone and any(i < kind for i in others):
                return False
        return True

    def set_monsters(self, battle: int, monsters: Sequence[int], counts: Sequence[int]) -> None:
        """Change who is in a battle. Those that stay keep their places."""
        record, places = self._record(battle), self._places.value(self._record(battle)[_PLACES])
        old = self._of(record, places)
        layout = self.layout(monsters, record[_FLAGS] & _LAYOUT)
        if layout is None:
            raise DataError(TOO_BIG)
        new = bytearray(self._with_kind(record, monsters, layout))
        new[_MONSTERS:_COUNTS] = bytes(monsters)
        packed = sum(count << (6 - 2 * kind) for kind, count in enumerate(counts))
        new[_COUNTS] = packed | record[_COUNTS] & 3
        before = {kind: [one.slot for one in old if one.kind == kind] for kind in range(KINDS)}
        order = [
            before[one.kind].pop(0) if before[one.kind] else None
            for one in self._of(bytes(new), places)
        ]
        self._put(battle, bytes(new), self._arranged(bytes(new), places, order))

    def _arranged(self, record: bytes, places: bytes, order: list[int | None]) -> bytes:
        """The places in their new order, with free ones for those that are new."""
        result = bytearray(places)
        for slot, before in enumerate(order[:MOST]):
            if before is not None:
                result[slot] = places[before]
        taken = [slot for slot, before in enumerate(order) if before is not None]
        for slot, before in enumerate(order[:MOST]):
            if before is None:
                result[slot] = self._free_place(record, bytes(result), slot, taken)
                taken.append(slot)
        return bytes(result)

    def _free_place(self, record: bytes, places: bytes, slot: int, taken: list[int]) -> int:
        """The place where a new monster covers the least of the others."""
        placed = self._of(record, places)
        me = placed[slot]
        looks, (last_column, last_row) = self.pictures.looks(me.monster), self.limits(me.monster)
        others = [self._area(one) for one in placed if one.slot in taken]
        best, found = None, 0x55
        for x in range(last_column - FIRST_COLUMN + 1):
            for y in range(min(_TOP, last_row), last_row + 1):
                mine = (x + FIRST_COLUMN, y, x + FIRST_COLUMN + looks.columns, y + looks.rows)
                covered = sum(_common(mine, area) for area in others)
                # Near the middle if several are free.
                cost = covered * 100 + abs(x + looks.columns / 2 - 8) + abs(y + looks.rows / 2 - 11)
                if best is None or cost < best:
                    best, found = cost, x << 4 | y
        return found

    def _area(self, one: Placed) -> tuple[int, int, int, int]:
        looks = self.pictures.looks(one.monster)
        return one.column, one.row, one.column + looks.columns, one.row + looks.rows

    # The original game

    def is_original(self, battle: int) -> bool:
        now, before = self._record(battle), self._session.original(TABLE)[battle]
        return (
            now[:_PLACES] == before[:_PLACES]
            and (now[_MORE] ^ before[_MORE]) & ~_RUNS_FLAG == 0
            and self._places.value(now[_PLACES]) == self._places.original(before[_PLACES])
            and self._cursors.value(now[_CURSOR]) == self._cursors.original(before[_CURSOR])
        )

    def restore(self, battle: int) -> None:
        self._restore(battle)
        # Others may have a copy of their places, because the original number was taken.
        first = self._session.original(TABLE)
        for other, record in enumerate(self._all(self._session.entries(TABLE))):
            if record != first[other] and self.is_original(other):
                self._restore(other)

    def _restore(self, battle: int) -> None:
        before, now = self._session.original(TABLE)[battle], self._record(battle)
        for sets, place in ((self._places, _PLACES), (self._cursors, _CURSOR)):
            home = before[place]
            number = sets.choose(now[place], sets.original(home), home)
            now = now[:place] + bytes((number,)) + now[place + 1 :]
            self._store(battle, now)
            before = before[:place] + bytes((number,)) + before[place + 1 :]
        more = before[_MORE] & ~_RUNS_FLAG | now[_MORE] & _RUNS_FLAG
        self._store(battle, before[:_MORE] + bytes((more,)) + before[_CURSOR:])


def _common(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> int:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    return max(0, width) * max(0, height)
