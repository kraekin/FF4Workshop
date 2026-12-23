"""Which spells a class starts with and learns, and at what level.

A class has up to three lists: white, black and call. The menu and the battle each have their
own copy of which list that is, so both are always changed together.
"""

from ff4workshop.errors import DataError
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.forms import CHOICE, Entry, Forms, Section

KINDS = ("White", "Black", "Call")
_INITIAL, _LEARNED = "spellListInitial", "spellListLearned"
_OF_CLASS = ("classSpellLists", "classSpellListsMenu")
_NO_LIST, _END, ROOM = 0xFF, 0xFF, 24
_FIRST_CALL, _FIRST_OTHER = 0x31, 0x42
_MOST_LEVEL = 99


class MagicLists:
    def __init__(self, catalog: Catalog) -> None:
        self._session = catalog.session
        self._catalog = catalog

    # The lists

    def initial(self, number: int) -> list[int]:
        return list(self._session.entries(_INITIAL)[number].split(bytes((_END,)))[0])

    def learned(self, number: int) -> list[tuple[int, int]]:
        """Pairs of a level and a spell."""
        data, result = self._session.entries(_LEARNED)[number], []
        for at in range(0, len(data) - 1, 2):
            if data[at] == _END:
                break
            result.append((data[at], data[at + 1]))
        return result

    def set_initial(self, forms: Forms, number: int, spells: list[int]) -> None:
        self._check(spells + [spell for _, spell in self.learned(number)])
        with forms.step(f"start {number}"):
            self._session.set_entry(_INITIAL, number, bytes((*spells, _END)))

    def set_learned(self, forms: Forms, number: int, spells: list[tuple[int, int]]) -> None:
        """In the order of the levels. Spells of one level stay in the order they were given."""
        self._check(self.initial(number) + [spell for _, spell in spells])
        if any(not 1 <= level <= _MOST_LEVEL for level, _ in spells):
            raise DataError(f"Levels go from 1 to {_MOST_LEVEL}")
        data = b"".join(map(bytes, sorted(spells, key=lambda pair: pair[0])))
        with forms.step(f"learned {number}"):
            self._session.set_entry(_LEARNED, number, data + bytes((_END,)))

    @staticmethod
    def _check(spells: list[int]) -> None:
        if len(set(spells)) > ROOM:
            raise DataError(f"There is room for {ROOM} spells in a list")

    def kind_of(self, spell: int) -> int:
        """White, black or call, as the game divides them. (LevelUpMagic)"""
        if spell < self._catalog.rules["black"]:
            return 0
        return 2 if _FIRST_CALL <= spell < _FIRST_OTHER else 1

    def fits(self, kind: int) -> list[int]:
        """The spells that go in a list of this kind."""
        return [spell for spell, _ in self._catalog.spells() if self.kind_of(spell) == kind]

    # Classes

    def of_class(self, job: int) -> list[int | None]:
        """The lists of a class by kind. Golbez has a class without any."""
        lists = self._session.entries(_OF_CLASS[0])
        if job >= len(lists):
            return []
        data = lists[job]
        return [None if number == _NO_LIST else number for number in data]

    def set_of_class(self, forms: Forms, job: int, kind: int, number: int) -> None:
        with forms.step(f"list {kind}"):
            for table in _OF_CLASS:
                data = bytearray(self._session.entries(table)[job])
                data[kind] = number
                self._session.set_entry(table, job, bytes(data))

    def list_name(self, number: int) -> str:
        return self._catalog.labels.of("spellList", number)

    def sections(self, forms: Forms, job: int, sharing: list[str]) -> list[Section]:
        if job >= len(self._session.entries(_OF_CLASS[0])):
            return [Section("Magic", (), "This character cannot learn magic.")]
        count = len(self._session.entries(_INITIAL))
        names = [(_NO_LIST, "None"), *((i, self.list_name(i)) for i in range(count))]
        lists = self.of_class(job)
        entries = tuple(
            Entry(f"{name} magic", CHOICE,
                  lambda k=kind: self._session.entries(_OF_CLASS[0])[job][k],
                  lambda value, k=kind: self.set_of_class(forms, job, k, value), tuple(names))
            for kind, name in enumerate(KINDS)
        )  # fmt: skip
        note = "Each list is kept through the game. Two members with the same one share its spells."
        if sharing:
            note += f" This choice also counts for {', '.join(sharing)}."
        result = [Section("Magic", entries, note)]
        for kind, number in enumerate(lists):
            if number is not None:
                editor = SpellList(self, forms, kind, number)
                title = f"{KINDS[kind]} magic: {self.list_name(number)}"
                result.append(Section(title, (), "", "spells", editor))
        return result

    def places(self, job: int) -> list[tuple[str, int]]:
        lists = self.of_class(job)
        result = [(table, job) for table in _OF_CLASS if lists]
        for table in (_INITIAL, _LEARNED):
            result += [(table, number) for number in lists if number is not None]
        return result

    def spell_name(self, spell: int) -> str:
        return self._catalog.spell(spell)


class SpellList:
    """One list as the window shows it: spells with the level they are learned at.

    Level 0 stands for spells that are known from the start.
    """

    def __init__(self, lists: MagicLists, forms: Forms, kind: int, number: int) -> None:
        self._lists = lists
        self._forms = forms
        self.kind = kind
        self.number = number

    def rows(self) -> list[tuple[int, int]]:
        start = [(0, spell) for spell in self._lists.initial(self.number)]
        return start + self._lists.learned(self.number)

    def name(self, spell: int) -> str:
        return self._lists.spell_name(spell)

    def choices(self) -> list[tuple[int, str]]:
        return [(spell, self.name(spell)) for spell in self._lists.fits(self.kind)]

    def add(self, level: int, spell: int) -> None:
        if any(spell == known for _, known in self.rows()):
            raise DataError(f"{self.name(spell)} is already in this list")
        self._save([*self.rows(), (level, spell)])

    def change(self, place: int, level: int, spell: int) -> None:
        rows = self.rows()
        if any(spell == known for i, (_, known) in enumerate(rows) if i != place):
            raise DataError(f"{self.name(spell)} is already in this list")
        rows[place] = (level, spell)
        self._save(rows)

    def remove(self, place: int) -> None:
        rows = self.rows()
        del rows[place]
        self._save(rows)

    def _save(self, rows: list[tuple[int, int]]) -> None:
        start = [spell for level, spell in rows if level == 0]
        learned = [(level, spell) for level, spell in rows if level]
        # Written together, so that a spell can move from one list to the other.
        with self._forms.step(f"spells {self.number}"):
            if start != self._lists.initial(self.number):
                self._lists.set_initial(self._forms, self.number, start)
            if learned != self._lists.learned(self.number):
                self._lists.set_learned(self._forms, self.number, learned)
