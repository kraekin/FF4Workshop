"""The lists that random battles are chosen from, and battles that the program treats apart."""

from collections.abc import Callable

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import (
    ATTACK,
    AUTO,
    COMMAND,
    GROUP,
    ITEM,
    SOLO,
    SPELL,
    DataRef,
)  # fmt: skip
from ff4workshop.services.battle_places import BattlePlaces
from ff4workshop.services.data.acts import choice
from ff4workshop.services.data.battles import Battles
from ff4workshop.services.data.catalog import SPELLS, Catalog
from ff4workshop.services.data.formation import TABLE
from ff4workshop.services.data.forms import Choices, Entry, Forms, Section
from ff4workshop.services.export import room_for
from ff4workshop.services.random_battles import CHANCES

HALF = 256
_TABLES = {GROUP: "battleGroup"}
_WORLD_TABLE = "battleGroupWorld"
_AUTO, _SCRIPTS, _SOLO, _WHO = "autoBattle", "autoBattleScript", "soloBattle", "soloBattleMember"
_RUNS, _AUTO_FLAG = 6, 0x20
_SPELL, _ITEM, _COMMAND, _END, _NOTHING = 0x00, 0x01, 0xC0, 0xFF, -1
_NEED_MORE = ("White", "Black", "Call", "Item", "Dummy", "Change", "Row")
_MOST_STEPS = 6
"""The game has memory for this many. (InitAutoBattle)"""
_TWO_SCRIPTS = 6
"""From this battle on, Golbez has a script of his own."""
_ALL_BUT, _BOTH, _CHARACTERS = 3, 11, 21


class Encounters:
    def __init__(self, catalog: Catalog, battles: Battles, places: BattlePlaces) -> None:
        self._session = catalog.session
        self._catalog = catalog
        self._battles = battles
        self._places = places

    # Random battles

    @staticmethod
    def table(kind: str) -> str:
        return _TABLES.get(kind, _WORLD_TABLE)

    def is_high(self, ref: DataRef) -> bool:
        """Whether a list is for the underground and the moon, which have their own battles."""
        return self._places.halves(ref) == {True}

    def group(self, ref: DataRef) -> list[int]:
        """The eight battles of a list."""
        half = HALF if self.is_high(ref) else 0
        return [i + half for i in self._session.entries(self.table(ref.kind))[ref.index]]

    def group_name(self, ref: DataRef) -> str:
        names = dict.fromkeys(
            monster
            for battle in self.group(ref)
            for monster in self._catalog.labels.battle(battle).split(" and ")
        )
        return f"List {ref.index}: {', '.join(names)}"

    def group_sections(self, ref: DataRef) -> list[Section]:
        forms = Forms(self._session, ref, "random battles")
        table, half = self.table(ref.kind), HALF if self.is_high(ref) else 0
        choices = tuple((i, self._battles.name(i + half)) for i in range(HALF))
        entries = []
        for place, chance in enumerate(CHANCES):
            now = self._session.entries(table)[ref.index][place]

            def change(battle: int, at: int = place) -> None:
                data = bytearray(self._session.entries(table)[ref.index])
                data[at] = battle
                with forms.step(f"battle {at}"):
                    self._session.set_entry(table, ref.index, bytes(data))

            percent = f"{chance / 2.56:.0f}" if chance / 2.56 >= 2 else f"{chance / 2.56:.1f}"
            entries.append(choice(f"Battle {place + 1} ({percent}%)", now, change, choices))
        halves = self._places.halves(ref)
        where = "the underground and the moon" if half else "the overworld and its places"
        note = f"The battles are those of {where}."
        if len(halves) > 1:
            note += " Maps of the underground or the moon use this list too, with other battles."
        elif not halves:
            note = "No map uses this list."
        return [Section("Random battles", tuple(entries), note)]

    # Battles that run by themselves

    def special(self, ref: DataRef) -> int:
        """The battle of a special rule."""
        table = _AUTO if ref.kind == AUTO else _SOLO
        return int.from_bytes(self._session.entries(table)[ref.index], "little")

    def _battle_entry(self, forms: Forms, ref: DataRef, change: Callable[[int], None]) -> Entry:
        count = len(self._session.entries(TABLE))
        choices = tuple((i, self._battles.name(i)) for i in range(count))

        def put(battle: int) -> None:
            self._check_free(ref, battle)
            with forms.step("battle"):
                change(battle)

        return choice("Battle", self.special(ref), put, choices)

    def _check_free(self, ref: DataRef, battle: int) -> None:
        """The game finds only the first page of a battle."""
        for other in range(len(self._session.entries(_AUTO if ref.kind == AUTO else _SOLO))):
            if other != ref.index and self.special(DataRef(ref.kind, other)) == battle:
                raise DataError(
                    f"There is already a page for the battle {self._battles.name(battle)}. "
                    "Choose another battle there first"
                )

    def _set_flag(self, battle: int, on: bool) -> None:
        record = bytearray(self._session.entries(TABLE)[battle])
        record[_RUNS] = record[_RUNS] & ~_AUTO_FLAG | (_AUTO_FLAG if on else 0)
        self._session.set_entry(TABLE, battle, bytes(record))

    def _set_auto(self, index: int, battle: int) -> None:
        """The battle needs a mark too, or the game does not look for its script."""
        self._set_flag(self.special(DataRef(AUTO, index)), False)
        self._session.set_entry(_AUTO, index, battle.to_bytes(2, "little"))
        self._set_flag(battle, True)

    def auto_sections(self, index: int) -> list[Section]:
        ref = DataRef(AUTO, index)
        forms = Forms(self._session, ref, "automatic battle")
        battle = self._battle_entry(forms, ref, lambda new: self._set_auto(index, new))
        scripts = self._scripts(index)
        titles = ["What the party does"]
        if len(scripts) > 1:
            titles = ["What the others do", f"What {self._catalog.member(20)} does"]
        note = "After the last step it begins again."
        return [
            Section("Battle", (battle,), "Nobody can give commands in this battle."),
            *(
                Section(title, tuple(self._steps(forms, index, number)), note)
                for number, title in enumerate(titles)
            ),
        ]

    def _scripts(self, index: int) -> list[list[bytes]]:
        """The steps of the scripts in an entry. The last battles have two."""
        data, result = self._session.entries(_SCRIPTS)[index], [[]]
        at = 0
        while at < len(data):
            if data[at] == _END:
                result.append([])
                at += 1
            else:
                result[-1].append(data[at : at + 2])
                at += 2
        return result[:-1]

    def used_by_itself(self, index: int) -> list[DataRef]:
        """The spells, items and commands of a battle that runs by itself."""
        found = []
        for kind, what in (step for script in self._scripts(index) for step in script):
            if kind == _SPELL:
                found.append(DataRef(SPELL if what < SPELLS else ATTACK, what))
            elif kind == _ITEM:
                found.append(DataRef(ITEM, what))
            elif kind >= _COMMAND:
                found.append(DataRef(COMMAND, kind - _COMMAND))
        return found

    def _steps(self, forms: Forms, index: int, number: int) -> list[Entry]:
        steps = self._scripts(index)[number]
        named = [(i, self._catalog.command(i)) for i in range(30)]
        acts = tuple((_COMMAND + i, name) for i, name in named if name not in _NEED_MORE)
        acts = ((_SPELL, "Cast a spell"), (_ITEM, "Use an item"), *acts)
        entries = []

        def put(place: int, step: bytes | None) -> None:
            scripts = self._scripts(index)
            scripts[number][place : place + 1] = [step] if step else []
            if not scripts[number]:
                raise DataError("There has to be at least one step")
            data = b"".join(b"".join(script) + bytes((_END,)) for script in scripts)
            with forms.step(f"step {number} {place}"):
                self._session.set_entry(_SCRIPTS, index, data)
                if (more := -room_for(self._session, _SCRIPTS).free) > 0:
                    raise DataError(
                        f"All these scripts together are {more} bytes too long. A step has two. "
                        "Take one away from another of these battles first"
                    )

        for place in range(min(len(steps) + 1, _MOST_STEPS)):
            step = steps[place] if place < len(steps) else None
            kind = _NOTHING if step is None else step[0]
            choices: Choices = ((_NOTHING, "Nothing more"), *acts)

            def change(new: int, at: int = place) -> None:
                first = {_SPELL: 1, _ITEM: 0xC0}.get(new, 0)
                put(at, None if new == _NOTHING else bytes((new, first)))

            entries.append(choice(f"Step {place + 1}", kind, change, choices))
            if kind in (_SPELL, _ITEM):
                things = self._catalog.spells(attacks=True) if kind == _SPELL else \
                    self._catalog.items()  # fmt: skip
                entries.append(
                    choice("Which one", step[1],
                           lambda new, at=place, k=kind: put(at, bytes((k, new))), things)
                )  # fmt: skip
        return entries

    # Battles with a part of the party

    def solo_name(self, index: int) -> str:
        return f"{self._battles.name(self.special(DataRef(SOLO, index)))}: {self._who(index)}"

    def _who(self, index: int) -> str:
        if index >= _BOTH:
            both = (self._session.entries(_WHO)[i][0] for i in (_BOTH, _BOTH + 1))
            return " and ".join(self._catalog.member(i - 1) for i in both)
        return self._member(self._session.entries(_WHO)[index][0])

    def _member(self, who: int) -> str:
        if who == _ALL_BUT:
            return "Everyone but Rydia"
        return self._catalog.member(who - 1)

    def solo_sections(self, index: int) -> list[Section]:
        ref = DataRef(SOLO, index)
        forms = Forms(self._session, ref, "battle with a part of the party")

        def change(battle: int) -> None:
            self._session.set_entry(_SOLO, index, battle.to_bytes(2, "little"))

        def change_who(who: int) -> None:
            with forms.step("who"):
                self._session.set_entry(_WHO, index, bytes((who,)))

        entries = [self._battle_entry(forms, ref, change)]
        note = "The others wait outside. This only works when an event starts the battle."
        if index < _BOTH:
            people = tuple((i, self._member(i)) for i in range(1, _CHARACTERS + 1))
            now = self._session.entries(_WHO)[index][0]
            tip = "They have to be in the party, and get all HP and MP back"
            entries.append(choice("Who fights", now, change_who, people, tip))
        else:
            note = f"{self._who(index)} fight this battle. {note}"
        return [Section("Battle", tuple(entries), note)]

    # The original game

    def _tables(self, ref: DataRef) -> tuple[str, ...]:
        return {AUTO: (_AUTO, _SCRIPTS), SOLO: (_SOLO, _WHO)}.get(
            ref.kind, (self.table(ref.kind),)
        )  # fmt: skip

    def is_changed(self, ref: DataRef) -> bool:
        return any(
            self._session.entries(table)[ref.index] != self._session.original(table)[ref.index]
            for table in self._tables(ref)
        )

    def restore(self, ref: DataRef) -> None:
        if ref.kind in (AUTO, SOLO):
            first = self._session.original(_AUTO if ref.kind == AUTO else _SOLO)[ref.index]
            before = int.from_bytes(first, "little")
            self._check_free(ref, before)
            if ref.kind == AUTO and before != self.special(ref):
                self._set_auto(ref.index, before)
        for table in self._tables(ref):
            before = self._session.original(table)[ref.index]
            if self._session.entries(table)[ref.index] != before:
                self._session.set_entry(table, ref.index, before)
