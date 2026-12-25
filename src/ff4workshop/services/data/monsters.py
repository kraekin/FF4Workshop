"""What a monster is: its values, what it is weak to and what it leaves behind."""

from collections.abc import Callable

from ff4workshop.codecs.monster import UNPACKED_SIZE, pack_monster, unpack_monster
from ff4workshop.model.data_refs import MONSTER, DataRef
from ff4workshop.model.texts import TextRef
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.effects import Effects
from ff4workshop.services.data.forms import (
    CHECK,
    CHOICE,
    FLAGS,
    NUMBER,
    Entry,
    Forms,
    Section,
    SharedSets,
    bits,
    names_in,
)  # fmt: skip
from ff4workshop.services.data.items import Items
from ff4workshop.services.monster_numbers import is_new, monster_numbers, own_part

TABLE = "monsterProperties"
MONSTERS = 224
_LEVEL, _HP, _ATTACK, _DEFENSE, _MAGIC_DEFENSE, _SPEED, _ITEMS, _SCRIPT, _FLAGS = (
    0, 1, 3, 4, 5, 6, 7, 8, 9,
)  # fmt: skip
_HITS_WITH, _CAUSES, _STRONG, _IMMUNE, _WEAK, _MAGIC, _TYPE, _COUNTER = (
    10, 11, 13, 14, 16, 17, 18, 19,
)  # fmt: skip
_HAS_COUNTER = 0x04
TURN, COUNTERS = "turn", "counters"
"""The two scripts: what a monster does in its turn, and when it is attacked."""
_GROUPS = ((0x80, 10, 13), (0x40, 13, 16), (0x20, 16, 17), (0x10, 17, 18), (0x08, 18, 19))
"""The flags for values that a record can leave out, and where those are."""
_BOSS, _SIX_BITS, _MORE, _HEALS = 0x80, 0x3F, 0x80, 0x40
_SCRIPTS = "monsterScript"
_STATS, _AGILITY, _DROPS = "monsterAttackDefense", "monsterAgility", "monsterItems"
_STAT_STEPS = range(0xE9, 0xEC)
_CHANCES = ((0, "Never"), (1, "5%"), (2, "25%"), (3, "Always"))
_DROP_NAMES = ("Often", "Sometimes", "Seldom", "Rarely")
_DROP_TIPS = ("half of the time", "3 times of 10", "17 times of 100", "once in 64 times")
_LOST = "Because of a mistake in the game, this only counts after {}"


class Monsters:
    def __init__(
        self, catalog: Catalog, items: Items, effects: Effects, steps: Callable[[], list[bytes]]
    ) -> None:
        self._session = catalog.session
        self._catalog = catalog
        self._items = items
        self._conditions = effects.conditions
        self._steps = steps
        """Everything monsters do in a turn. Some of it changes values that are shared."""
        self._read_from: object = None
        self._users: dict[int, list[int]] = {}
        tables = self._session.schema.tables
        self._elements = bits(names_in(tables["element"].labels, 7))
        self._types = bits(names_in(tables["creatureType"].labels, 8))
        self._sets = {
            _STATS: SharedSets(self._session, _STATS, self._stat_numbers),
            _AGILITY: SharedSets(self._session, _AGILITY, lambda: self._numbers(_AGILITY, _SPEED)),
            _DROPS: SharedSets(self._session, _DROPS, lambda: self._numbers(_DROPS, _ITEMS)),
        }

    # Records

    def record(self, monster: int) -> bytes:
        """The values at fixed places, also those that the game leaves out."""
        return unpack_monster(self._session.entries(TABLE)[monster])

    def write(self, monster: int, record: bytes) -> None:
        """Store a record. What is not needed is left out, unless the original has it."""
        before = self._session.original(TABLE)[monster]
        first = 0 if is_new(monster) else before[_FLAGS]
        flags = record[_FLAGS]
        for flag, start, end in _GROUPS:
            wanted = any(record[start:end]) or first & flag
            flags = flags | flag if wanted else flags & ~flag
        record = bytearray(record)
        record[_FLAGS] = flags
        if not flags & _HAS_COUNTER:
            record[_COUNTER] = 0
        data = pack_monster(bytes(record))
        if data != self._session.entries(TABLE)[monster]:
            # The original has one record for the Imp and an unused monster.
            self._session.separate(TABLE, monster)
            self._session.set_entry(TABLE, monster, data)

    # The numbers of its scripts

    def script(self, monster: int, what: str, *, original: bool = False) -> int | None:
        """The number of a script. Not every monster has one for when it is attacked."""
        entries = self._session.original(TABLE) if original else self._session.entries(TABLE)
        record, first = unpack_monster(entries[monster]), self._first(_SCRIPTS, monster)
        if what == TURN:
            return first + record[_SCRIPT]
        return first + record[_COUNTER] if record[_FLAGS] & _HAS_COUNTER else None

    def _first(self, table: str, monster: int) -> int:
        """Where the numbers in a monster's record begin to count."""
        return own_part(self._session, table, monster).start

    def with_script(self) -> dict[int, list[int]]:
        """The monsters with each script. A monster is there twice if it has one two times."""
        entries = self._session.entries(TABLE)
        if entries is not self._read_from:
            self._read_from, self._users = entries, {}
            for monster in monster_numbers(self._session):
                for what in (TURN, COUNTERS):
                    if (number := self.script(monster, what)) is not None:
                        self._users.setdefault(number, []).append(monster)
        return self._users

    def set_script(self, monster: int, what: str, number: int | None) -> None:
        record = bytearray(self.record(monster))
        stored = 0 if number is None else number - self._first(_SCRIPTS, monster)
        if what == TURN:
            record[_SCRIPT] = stored
        else:
            record[_COUNTER] = stored
            record[_FLAGS] = record[_FLAGS] & ~_HAS_COUNTER | (_HAS_COUNTER if stored else 0)
        self.write(monster, bytes(record))

    def _numbers(self, table: str, place: int) -> list[int]:
        """The records of a table that monsters use."""
        entries = self._session.entries(TABLE)
        return [
            self._first(table, monster) + (entries[monster][place] & _SIX_BITS)
            for monster in monster_numbers(self._session)
        ]

    def _records(self) -> list[bytes]:
        entries = self._session.entries(TABLE)
        return [entries[i] for i in monster_numbers(self._session)]

    def _stat_numbers(self) -> list[int]:
        used = [number for data in self._records() for number in data[_ATTACK:_SPEED]]
        return used + [step[1] for step in self._steps() if step[0] in _STAT_STEPS and step[1:]]

    def name(self, monster: int) -> str:
        return self._catalog.monster(monster)

    # Pages

    def sections(self, monster: int) -> list[Section]:
        forms = Forms(self._session, DataRef(MONSTER, monster), "monster")
        name = TextRef("monsterName", monster)
        general = Section("General", (
            self._items.name(name, forms),
            self._number(forms, monster, "Level", _LEVEL, most=99, mask=0x7F),
            self._number(forms, monster, "HP", _HP, size=2),
            forms.number("Experience", "monsterExperience", monster, "value", most=0xFFFF),
            forms.number("GP", "monsterGP", monster, "value", most=0xFFFF),
            self._flags(forms, monster, "Kind", _TYPE, self._types),
            self._check(forms, monster, "Is a boss", _LEVEL, _BOSS,
                        "Some spells never hit a boss, and nobody attacks from behind"),
        ))  # fmt: skip
        attack = Section("Attack", (
            *self._stat(forms, monster, _ATTACK, "Attack", "Hit chance"),
            self._number(forms, monster, "Magic power", _MAGIC,
                         tip="How strong and how often its spells hit"),
            self._flags(forms, monster, "Element", _HITS_WITH, self._elements),
            self._flags(forms, monster, "Can cause", _CAUSES, self._conditions, size=2),
        ))  # fmt: skip
        defense = Section("Defense", (
            *self._stat(forms, monster, _DEFENSE, "Defense", "Evades",
                        _LOST.format("the monster's script changes the defense")),
            *self._stat(forms, monster, _MAGIC_DEFENSE, "Magic defense", "Evades magic",
                        "Because of a mistake in the game, this never counts"),
            *self._speed(forms, monster),
        ))  # fmt: skip
        weak = Section("Weak and strong", (
            self._flags(forms, monster, "Weak to", _WEAK, self._elements),
            self._check(forms, monster, "Very weak to them", _WEAK, _MORE,
                        "Four times the damage instead of twice"),
            self._flags(forms, monster, "Strong against", _STRONG, self._elements[:-1]),
            self._check(forms, monster, "Not hurt by them", _STRONG, _MORE,
                        "Otherwise the damage is only halved"),
            self._check(forms, monster, "Healed by them", _STRONG, _HEALS,
                        "Spells of these elements give it HP instead"),
            self._flags(forms, monster, "Safe from", _IMMUNE, self._conditions, size=2),
        ), "A monster that is weak to Flying also floats.")  # fmt: skip
        return [general, attack, defense, weak, self._drops(forms, monster)]

    def _entry(self, name, shape, forms, monster, place, mask, size, **more) -> Entry:
        """A value of the record. Everything else in it stays."""

        def read() -> int:
            data = self.record(monster)[place : place + size]
            return int.from_bytes(data, "little") & mask

        def change(value: int) -> None:
            record = bytearray(self.record(monster))
            old = int.from_bytes(record[place : place + size], "little")
            record[place : place + size] = (old & ~mask | value).to_bytes(size, "little")
            with forms.step(name):
                self.write(monster, bytes(record))

        return Entry(name, shape, read, change, **more)

    def _number(
        self, forms, monster, name, place, *, size=1, mask=None, most=None, tip=""
    ) -> Entry:  # fmt: skip
        mask = mask or (1 << 8 * size) - 1
        return self._entry(name, NUMBER, forms, monster, place, mask, size,
                           most=most or mask, tip=tip)  # fmt: skip

    def _flags(self, forms, monster, name, place, choices, *, size=1) -> Entry:
        mask = sum(bit for bit, _ in choices)
        return self._entry(name, FLAGS, forms, monster, place, mask, size, choices=choices)

    def _check(self, forms, monster, name, place, bit, tip) -> Entry:
        entry = self._entry(name, CHECK, forms, monster, place, bit, 1, tip=tip)
        return Entry(name, CHECK, lambda: int(bool(entry.get())),
                     lambda on: entry.set(bit if on else 0), tip=tip)  # fmt: skip

    def stats(self) -> SharedSets:
        """The numbers for attack and defense."""
        return self._sets[_STATS]

    # Values that several monsters share

    def _shared(
        self, name, forms, monster, table, place, byte, *, most=255, suffix="", tip="", check=None
    ) -> Entry:  # fmt: skip
        """One byte of a record that other monsters may have too. They keep theirs."""

        def value() -> bytes:
            return self.shared(monster, table, place)

        def change(new: int) -> None:
            wanted = bytearray(value())
            wanted[byte] = new
            if check:
                check(wanted)
            with forms.step(name):
                self.set_shared(monster, table, place, bytes(wanted))

        return Entry(name, NUMBER, lambda: value()[byte], change, most=most, suffix=suffix, tip=tip)

    def shared(self, monster: int, table: str, place: int) -> bytes:
        """What is in the record of another table that a monster has the number of."""
        mask = 0xFF if table == _STATS else _SIX_BITS
        return self._sets[table].value(
            self._first(table, monster) + (self.record(monster)[place] & mask)
        )

    def set_shared(self, monster: int, table: str, place: int, wanted: bytes) -> None:
        mask = 0xFF if table == _STATS else _SIX_BITS
        record, within = bytearray(self.record(monster)), own_part(self._session, table, monster)
        now = within.start + (record[place] & mask)
        number = self._sets[table].choose(now, wanted, within=within) - within.start
        record[place] = record[place] & ~mask | number
        self.write(monster, bytes(record))

    def copy(self, monster: int, to: int) -> None:
        """Give a new monster the values of another one. Its scripts are not copied."""
        record = bytearray(self.record(monster))
        for place in (_SPEED, _ITEMS):
            record[place] &= ~_SIX_BITS
        record[_SCRIPT] = 0
        record[_FLAGS] &= ~_HAS_COUNTER
        self._session.set_entry(TABLE, to, pack_monster(bytes(record[:UNPACKED_SIZE])))
        for table, place in ((_AGILITY, _SPEED), (_DROPS, _ITEMS)):
            self.set_shared(to, table, place, self.shared(monster, table, place))

    def clear(self, monster: int) -> None:
        """Remove a new monster, and what only it had."""
        self._session.set_entry(TABLE, monster, b"")
        for sets in self._sets.values():
            sets.tidy()

    def _stat(self, forms, monster, place, name, chance, tip="") -> list[Entry]:
        times = "Hits" if place == _ATTACK else f"{name} tries"
        times_tip = "How often it can hit in one turn" if place == _ATTACK else \
            "How often it tries to evade a hit"  # fmt: skip
        return [
            self._shared(name, forms, monster, _STATS, place, 2),
            self._shared(times, forms, monster, _STATS, place, 0, tip=times_tip),
            self._shared(chance, forms, monster, _STATS, place, 1, most=255, suffix="%", tip=tip),
        ]

    def _speed(self, forms, monster) -> list[Entry]:
        def low(pair: bytearray) -> None:
            pair[1] = max(pair)

        def high(pair: bytearray) -> None:
            pair[0] = min(pair)

        tip = "The game picks a number between the two when the battle begins"
        return [
            self._shared("Least speed", forms, monster, _AGILITY, _SPEED, 0, tip=tip, check=low),
            self._shared("Most speed", forms, monster, _AGILITY, _SPEED, 1, tip=tip, check=high),
        ]

    # Items

    def _drops(self, forms: Forms, monster: int) -> Section:
        chance = self._entry("Leaves an item", CHOICE, forms, monster, _ITEMS, 0xC0, 1)
        entries = [
            Entry(chance.name, CHOICE, lambda: chance.get() >> 6, lambda v: chance.set(v << 6),
                  _CHANCES)
        ]  # fmt: skip
        for place, (name, when) in enumerate(zip(_DROP_NAMES, _DROP_TIPS, strict=True)):
            title = f"{name}, item {place + 1}"
            shared = self._shared(title, forms, monster, _DROPS, _ITEMS, place)
            entries.append(
                Entry(name, CHOICE, shared.get, shared.set, self._catalog.items("Nothing"),
                      tip=f"If it leaves something, it is this {when}")
            )  # fmt: skip
        note = (
            "If the monster leaves an item, it is one of these four. Sneak gets the first, but "
            "nothing from a monster that always leaves an item."
        )
        return Section("Items", tuple(entries), note)

    # The original game

    def parts(self, monster: int, *, original: bool = False) -> tuple:
        """Everything about a monster but its scripts, also what it shares."""
        source = self._session.original if original else self._session.entries
        record = bytearray(unpack_monster(source(TABLE)[monster]))
        shared = [
            source(table)[self._first(table, monster) + (record[place] & mask)]
            for table, place, mask in (
                (_STATS, _ATTACK, 0xFF), (_STATS, _DEFENSE, 0xFF), (_STATS, _MAGIC_DEFENSE, 0xFF),
                (_AGILITY, _SPEED, _SIX_BITS), (_DROPS, _ITEMS, _SIX_BITS),
            )
        ]  # fmt: skip
        for place in (_ATTACK, _DEFENSE, _MAGIC_DEFENSE, _SCRIPT, _COUNTER):
            record[place] = 0
        for place in (_SPEED, _ITEMS):
            record[place] &= ~_SIX_BITS
        record[_FLAGS] &= ~_HAS_COUNTER
        single = [source(t)[monster] for t in ("monsterName", "monsterGP", "monsterExperience")]
        return bytes(record), shared, single

    def is_changed(self, monster: int) -> bool:
        if is_new(monster):
            return True
        session = self._session
        tables = (TABLE, _STATS, _AGILITY, _DROPS, "monsterName", "monsterGP", "monsterExperience")
        if all(session.entries(table) is session.original(table) for table in tables):
            return False
        return self.parts(monster) != self.parts(monster, original=True)

    def restore(self, monster: int) -> None:
        """Put back everything but the scripts."""
        before = bytearray(unpack_monster(self._session.original(TABLE)[monster]))
        now = self.record(monster)
        for table, place, mask in (
            (_STATS, _ATTACK, 0xFF), (_STATS, _DEFENSE, 0xFF), (_STATS, _MAGIC_DEFENSE, 0xFF),
            (_AGILITY, _SPEED, _SIX_BITS), (_DROPS, _ITEMS, _SIX_BITS),
        ):  # fmt: skip
            home, sets = before[place] & mask, self._sets[table]
            within = own_part(self._session, table, monster)
            number = sets.choose(now[place] & mask, sets.original(home), home, within)
            before[place] = before[place] & ~mask | number
            now = bytearray(now)
            now[place] = now[place] & ~mask | number
            # At once, so that the next choice knows about it.
            self.write(monster, bytes(now))
        before[_SCRIPT], before[_COUNTER] = now[_SCRIPT], now[_COUNTER]
        before[_FLAGS] = before[_FLAGS] & ~_HAS_COUNTER | now[_FLAGS] & _HAS_COUNTER
        self.write(monster, bytes(before))
        for table in ("monsterName", "monsterGP", "monsterExperience"):
            if (data := self._session.original(table)[monster]) != \
                    self._session.entries(table)[monster]:  # fmt: skip
                self._session.set_entry(table, monster, data)


assert UNPACKED_SIZE == _COUNTER + 1
