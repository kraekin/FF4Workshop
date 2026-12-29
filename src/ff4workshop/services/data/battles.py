"""Battles: who is in them, where the monsters stand, and what is special about them."""

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import BATTLE, DataRef
from ff4workshop.services.data.behaviours import Behaviours
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.formation import (
    KINDS,
    MOST,
    NOBODY,
    TABLE,
    Formations,
    Placed,
    counts_of,
)  # fmt: skip
from ff4workshop.services.data.forms import CHECK, CHOICE, NUMBER, Entry, Forms, Section
from ff4workshop.services.monster_pictures import Picture
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.tune import song_piece

BATTLES = 512
_FIRST, _COUNTS, _MORE = 0, 4, 6
_NAMES = ("First monster", "Second monster", "Third monster")
_EGGS = (0x80, 0x40, 0x20)
_HIDDEN, _SONG = 0x03, 0x0C
_COMES_LATER = (
    (0, "Nobody"), (1, "The second one"), (3, "The third one"), (2, "The second and third one"),
)  # fmt: skip
_SONGS = (
    (0x00, "Normal battle"), (0x04, "Boss battle"), (0x08, "The four fiends"),
    (0x0C, "Keep the music that is playing"),
)  # fmt: skip
_CHECKS = (
    ("The party cannot run away", _MORE, 0x01, ""),
    ("The party can lose", _MORE, 0x02, "The story goes on instead of ending the game"),
    ("Always an attack from behind", _FIRST, 0x08, ""),
    ("The monsters fly", _MORE, 0x40, "They move up and down, with a shadow below"),
    ("The monsters are transparent", _MORE, 0x80, ""),
    ("Dies like a boss", _FIRST, 0x10, "They disappear slowly, like bosses do"),
)
_LISTS = (
    ("battleNoFanfare", "No music after winning", ""),
    ("battleNoPose", "Nobody cheers after winning", ""),
    ("battleNoUpdate", "The party gains nothing", "No experience, GP or items"),
)
_ENDS_LIST = 0xFF


@dataclass(frozen=True)
class Formation:
    """What the picture of a battle needs to show it and to change it."""

    battle: int
    formations: Formations
    forms: Forms
    names: Callable[[int], str]

    @property
    def placed(self) -> list[Placed]:
        return self.formations.placed(self.battle)

    @property
    def hidden(self) -> set[int]:
        """The kinds of monsters that are not there from the start."""
        later = self.forms.session.entries(TABLE)[self.battle][_COUNTS] & _HIDDEN
        return {0: set(), 1: {1}, 2: {1, 2}, 3: {2}}[later]

    def picture(self, monster: int) -> Picture:
        return self.formations.pictures.get(monster)

    def name(self, monster: int) -> str:
        return self.names(monster)

    def limits(self, monster: int) -> tuple[int, int]:
        return self.formations.limits(monster)

    def move(self, slot: int, column: int, row: int) -> None:
        with self.forms.session.step("Move monster", self.forms.place):
            self.formations.move(self.battle, slot, column, row)


class Battles:
    def __init__(self, catalog: Catalog, formations: Formations, behaviours: Behaviours) -> None:
        self._session = catalog.session
        self._catalog = catalog
        self._formations = formations
        self._behaviours = behaviours

    def name(self, battle: int) -> str:
        """A battle by its monsters. Several can have the same ones."""
        return f"{battle}  {self._catalog.labels.battle(battle)}"

    def monsters(self, battle: int) -> set[int]:
        return set(self._record(battle)[1:_COUNTS]) - {NOBODY}

    def _record(self, battle: int) -> bytes:
        return self._session.entries(TABLE)[battle]

    # Pages

    def sections(self, battle: int) -> list[Section]:
        forms = Forms(self._session, DataRef(BATTLE, battle), "battle")
        counts = counts_of(self._record(battle))
        entries: list[Entry] = []
        for kind in range(KINDS):
            entries += self._kind(forms, battle, kind, counts[kind])
        entries.append(self._bits(forms, battle, "Appears later", _COUNTS, _HIDDEN, _COMES_LATER,
                                  "Hidden until a monster's script calls them"))  # fmt: skip
        music = self._bits(forms, battle, "Music", _MORE, _SONG, _SONGS)
        more = [replace(music, listen=self._music)]
        more += [self._check(forms, battle, *check) for check in _CHECKS]
        more += [self._listed(forms, battle, *entry) for entry in _LISTS]
        return [
            Section("Monsters", tuple(entries)),
            Section("Places", note="Drag the monsters to where they should be. A boss is always "
                    "at the same place.", shape="formation",
                    data=Formation(battle, self._formations, forms, self._catalog.monster)),
            Section("The battle", tuple(more)),
        ]  # fmt: skip

    def _kind(self, forms: Forms, battle: int, kind: int, count: int) -> list[Entry]:
        monsters = list(self._record(battle)[1:_COUNTS])
        counts = counts_of(self._record(battle))
        blank = None if kind == 0 else "Nobody"

        def change(monster: int) -> None:
            new, amount = list(monsters), list(counts)
            new[kind] = monster
            room = MOST - sum(counts) + counts[kind]
            amount[kind] = 0 if monster == NOBODY else max(1, min(counts[kind], room))
            self._set(forms, battle, f"monster {kind}", new, amount)

        def change_count(value: int) -> None:
            amount = list(counts)
            amount[kind] = value
            self._set(forms, battle, f"count {kind}", monsters, amount)

        choices = self._catalog.monsters(blank)
        found = [Entry(_NAMES[kind], CHOICE, lambda: monsters[kind], change, choices)]
        if monsters[kind] != NOBODY:
            most = min(3, MOST - sum(counts) + count)
            found.append(
                Entry(
                    "How many",
                    NUMBER,
                    lambda: counts[kind],
                    change_count,
                    least=min(1, count),
                    most=most,
                    tip="" if count else "The original game has none of them here",
                )
            )
            found.append(
                self._check(forms, battle, "In eggs", _FIRST, _EGGS[kind],
                            "They hatch when they are hurt, if their script says so",
                            key=f"egg {kind}")
            )  # fmt: skip
        return found

    def _set(self, forms, battle, name, monsters: list[int], counts: list[int]) -> None:
        with forms.step(name):
            self.set_monsters(battle, monsters, counts)

    def set_monsters(self, battle: int, monsters: Sequence[int], counts: Sequence[int]) -> None:
        """Three monsters or empty places, and how many there are of each."""
        now = self._record(battle)
        if list(now[1:_COUNTS]) == list(monsters) and counts_of(now) == list(counts):
            return
        if sum(counts) > MOST:
            raise DataError(f"A battle can have {MOST} monsters")
        if (found := self._formations.without_tiles(monsters)) is not None:
            boss, other = map(self._catalog.monster, found)
            raise DataError(
                f"{boss} is drawn with the picture of {other}, so {other} has to come after it in "
                "the same battle"
            )
        with self.following((self.monsters(battle) | set(monsters)) - {NOBODY}):
            self._formations.set_monsters(battle, monsters, counts)

    def following(self, monsters: set[int]) -> AbstractContextManager[None]:
        """Around anything that can bring monsters to other maps than before."""
        return self._behaviours.following(sorted(monsters))

    def _music(self, value: int) -> Piece | None:
        """What is heard for a choice. The last one is not known, as it plays already."""
        songs = self._session.entries("battleSongs")
        number = value >> 2
        return song_piece(self._session, songs[number][0]) if number < len(songs) else None

    def _bits(self, forms, battle, name, place, mask, choices, tip="", *, shape=CHOICE, key=None):
        def change(value: int) -> None:
            record = bytearray(self._record(battle))
            record[place] = record[place] & ~mask | value
            with forms.step(key or name):
                self._session.set_entry(TABLE, battle, bytes(record))

        return Entry(name, shape, lambda: self._record(battle)[place] & mask, change, choices,
                     tip=tip)  # fmt: skip

    def _check(self, forms, battle, name, place, bit, tip, *, key=None) -> Entry:
        bits = self._bits(forms, battle, name, place, bit, (), key=key)
        return Entry(name, CHECK, lambda: int(bool(bits.get())),
                     lambda on: bits.set(bit if on else 0), tip=tip)  # fmt: skip

    # Lists of battles in the game's code

    def _list(self, table: str, *, original: bool = False) -> list[int]:
        """The battles in a list. The rest of it is empty."""
        entries = (self._session.original if original else self._session.entries)(table)
        found = []
        for i in range(len(entries)):
            if entries[i][0] == _ENDS_LIST:
                break
            found.append(int.from_bytes(entries[i], "little"))
        return found

    def _put_in_list(self, table: str, battle: int, on: bool) -> None:
        room = len(self._session.entries(table))
        found = [other for other in self._list(table) if other != battle]
        if on:
            if battle & 0xFF == _ENDS_LIST:
                raise DataError(
                    f"Battle {battle} cannot have this, because the game would misread its number"
                )
            if len(found) >= room:
                names = ", ".join(self.name(other).replace("  ", " ") for other in found)
                raise DataError(
                    f"The game has room for {room} battles like this. Take it from one of these "
                    f"first: {names}"
                )
            before = self._list(table, original=True)
            found.append(battle)
            # In the original order, if it is the original list again.
            found.sort(key=lambda i: before.index(i) if i in before else room)
        for place in range(room):
            data = found[place].to_bytes(2, "little") if place < len(found) else b"\xff\xff"
            if data != self._session.entries(table)[place]:
                self._session.set_entry(table, place, data)

    def _listed(self, forms, battle, table, name, tip) -> Entry:
        def change(on: int) -> None:
            with forms.step(name):
                self._put_in_list(table, battle, bool(on))

        return Entry(name, CHECK, lambda: int(battle in self._list(table)), change, tip=tip)

    # The original game

    def is_changed(self, battle: int) -> bool:
        if not self._formations.is_original(battle):
            return True
        return any(
            self._session.entries(table) is not self._session.original(table)
            and (battle in self._list(table)) != (battle in self._list(table, original=True))
            for table, _, _ in _LISTS
        )

    def restore(self, battle: int) -> None:
        before = set(self._session.original(TABLE)[battle][1:_COUNTS]) - {NOBODY}
        with self.following(before | self.monsters(battle)):
            self._formations.restore(battle)
        for table, _, _ in _LISTS:
            wanted = battle in self._list(table, original=True)
            if wanted != (battle in self._list(table)):
                self._put_in_list(table, battle, wanted)
