"""Party members: starting values, gear, commands, magic and growth.

The game has a list of 21 members. Someone who leaves and comes back is in it several times.
Coming back brings other gear and commands, but the values are the ones from before.
"""

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import MEMBER, DataRef
from ff4workshop.services.data.catalog import (
    ARMS,
    ARROWS,
    BODY,
    BOWS,
    HELMETS,
    NO_COMMAND,
    NOTHING,
    ONE_HAND,
    SHIELDS,
    TWO_HANDS,
    Catalog,
)  # fmt: skip
from ff4workshop.services.data.forms import (
    CHOICE,
    NUMBER,
    Choices,
    Entry,
    Forms,
    Records,
    Section,
)  # fmt: skip
from ff4workshop.services.data.joining import JOINS, LEAVES, Joining, class_of, place_before
from ff4workshop.services.data.levels import ABILITIES, LAST_LEVEL, TABLE, Levels
from ff4workshop.services.data.magic import MagicLists
from ff4workshop.services.data.member_lists import (
    BEFORE,
    GROWTH,
    MEMBERS,
    NO_NEW_GEAR,
    record_of,
)
from ff4workshop.services.sprites import NAMED_CHARACTERS

COMMANDS = 5
LOOKS, _COLOURS = "playerPaletteNumbers", 4
_KEYS = ("strength", "agility", "stamina", "intellect", "spirit")
_HANDS = ((1, "Left-handed"), (2, "Right-handed"), (3, "Uses both hands"))
_MOST_EXP = 9_999_999


class Members:
    def __init__(self, catalog: Catalog, magic: MagicLists) -> None:
        self._session = catalog.session
        self._catalog = catalog
        self._magic = magic
        self._joining = Joining(catalog)

    def properties(self, who: int) -> int:
        """The record with the values that someone first joined with."""
        return record_of(who)

    def job(self, who: int) -> int:
        """The class, which decides what magic someone learns."""
        return class_of(self._session, who)

    def comes_back(self, who: int) -> bool:
        return who in BEFORE

    def _forms(self, who: int) -> Forms:
        return Forms(self._session, DataRef(MEMBER, who), "character")

    def sections(self, who: int) -> list[Section]:
        forms = self._forms(who)
        return [
            self._start(forms, who),
            *self._joining.sections(forms, who),
            *self._looks(forms, who),
            self._gear(forms, who),
            self._commands(forms, who),
            *self._magic.sections(forms, self.job(who), self._sharing(who)),
            *self._growth(who),
        ]

    # Starting values

    def _start(self, forms: Forms, who: int) -> Section:
        if self.comes_back(who):
            first = self._catalog.member(BEFORE[who])
            note = f"The same as for {first}. Change them there."
            return Section("Starting stats", (), note)
        index = self.properties(who)

        def number(name: str, key: str, **more) -> Entry:
            return forms.number(name, "CharProp", index, key, **more)

        entries = [
            Entry("Level", NUMBER, lambda: forms.read("CharProp", index, "level"),
                  lambda value: self._set_level(forms, who, value),
                  least=self._levels(who).first if GROWTH[who] is not None else 1,
                  most=LAST_LEVEL, tip="The experience changes with it, and nothing else"),
            self._full(forms, index, "HP", "currentHP", "hp", 9999),
            self._full(forms, index, "MP", "currentMP", "mp", 999),
            *(number(name, key, most=99) for name, key in zip(ABILITIES, _KEYS, strict=True)),
            number("Critical hits", "critPct", most=99, suffix="%"),
            number("Critical bonus", "critBonus", tip="Added to the attack of a critical hit"),
            Entry("Hands", CHOICE, lambda: self._hands(index),
                  lambda value: self._set_hands(forms, index, value), _HANDS),
        ]  # fmt: skip
        return Section("Starting stats", tuple(entries))

    def _full(self, forms: Forms, index: int, name: str, now: str, full: str, most: int) -> Entry:
        """Everyone joins with all of their HP and MP."""

        def change(value: int) -> None:
            with forms.step(name):
                forms.write("CharProp", index, now, value)
                forms.write("CharProp", index, full, value)

        get = lambda: forms.read("CharProp", index, full)  # noqa: E731
        return Entry(name, NUMBER, get, change, least=int(name == "HP"), most=most)

    def _levels(self, who: int) -> Levels:
        return Levels(self._session, GROWTH[who], DataRef(MEMBER, who))

    def _set_level(self, forms: Forms, who: int, level: int) -> None:
        """Move the experience with the level, so that the next one takes as much as it should."""
        index = self.properties(who)
        before = self._session.original("CharProp")[index]
        with forms.step("level"):
            now = forms.read("CharProp", index, "level")
            keys = ("experience", "expLastLevel")
            if level == forms.field("CharProp", "level").read(before):
                exp = [forms.field("CharProp", key).read(before) for key in keys]
            else:
                moved = 0
                if GROWTH[who] is not None:
                    levels = self._levels(who)
                    moved = levels.exp_between(now, level) - levels.exp_between(level, now)
                exp = [forms.read("CharProp", index, key) + moved for key in keys]
            forms.write("CharProp", index, "level", level)
            for key, value in zip(keys, exp, strict=True):
                forms.write("CharProp", index, key, min(max(value, 0), _MOST_EXP))

    def _hands(self, index: int) -> int:
        return self._session.entries("CharProp")[index][0] >> 6

    def _set_hands(self, forms: Forms, index: int, value: int) -> None:
        data = self._session.entries("CharProp")[index]
        with forms.step("hands"):
            first = bytes((data[0] & 0x3F | value << 6,))
            self._session.set_entry("CharProp", index, first + data[1:])

    # The look on a map

    def _looks(self, forms: Forms, who: int) -> list[Section]:
        job = self.job(who)
        if job >= NAMED_CHARACTERS:
            return []
        same = self._sharing(who)
        note = f"Also counts for {', '.join(same)}." if same else ""
        colours = tuple((i, f"Party {i + 1}") for i in range(_COLOURS))
        tip = "The colours themselves are in the graphics window, at Characters on maps"
        entry = forms.choice("Colours", LOOKS, job, "palette", colours, tip=tip)
        return [Section("On maps", (entry,), note)]

    # Gear

    def _gear(self, forms: Forms, who: int) -> Section:
        if who == NO_NEW_GEAR:
            new = place_before(self._session, who) is None
            note = "Joins without gear." if new else "Returns with the gear from before."
            return Section("Gear", (), note)
        catalog = self._catalog
        hand = catalog.items_in((ONE_HAND, TWO_HANDS, BOWS, ARROWS, SHIELDS), "Nothing")
        entries = []
        for name, count, key in (("Right hand", "rightHandQty", "rightHand"),
                                 ("Left hand", "leftHandQty", "leftHand")):  # fmt: skip
            entries.append(self._hand(forms, who, name, key, count, hand))
            if catalog.rules.is_arrow(forms.read("CharInitEquip", who, key)):
                entries.append(forms.number(f"Arrows, {name.lower()}", "CharInitEquip", who, count,
                                            least=1, most=99))  # fmt: skip
        for name, key, group in (("Head", "helmet", HELMETS), ("Body", "armor", BODY),
                                 ("Arms", "shield", ARMS)):  # fmt: skip
            choices = self._with_current(
                forms.read("CharInitEquip", who, key), catalog.items_in((group,), "Nothing")
            )
            entries.append(forms.choice(name, "CharInitEquip", who, key, choices))
        note = "The game does not check whether someone could equip it."
        return Section("Gear", tuple(entries), note)

    def _hand(self, forms: Forms, who: int, name: str, key: str, count: str, choices) -> Entry:
        def change(item: int) -> None:
            arrows = self._catalog.rules.is_arrow
            old = forms.read("CharInitEquip", who, key)
            if item == old:
                return
            with forms.step(key):
                forms.write("CharInitEquip", who, key, item)
                if arrows(item) != arrows(old) or NOTHING in (item, old):
                    number = 10 if arrows(item) else int(item != NOTHING)
                    forms.write("CharInitEquip", who, count, number)

        now = forms.read("CharInitEquip", who, key)
        return Entry(name, CHOICE, lambda: forms.read("CharInitEquip", who, key), change,
                     self._with_current(now, choices))  # fmt: skip

    def _with_current(self, item: int, choices: Choices) -> Choices:
        """Include what is worn now, even if it is not made for this place."""
        return choices if item in dict(choices) else (*choices, (item, self._catalog.item(item)))

    # Commands

    def commands(self, who: int) -> bytes:
        return self._session.entries("characterBattleCommands")[who]

    def _commands(self, forms: Forms, who: int) -> Section:
        choices = self._catalog.commands(28, "Nothing")
        entries = tuple(
            Entry(f"{place + 1}", CHOICE, lambda p=place: self.commands(who)[p],
                  lambda value, p=place: self._set_command(forms, who, p, value), choices)
            for place in range(COMMANDS)
        )  # fmt: skip
        note = "Magic commands show the lists below, and stay empty without one."
        return Section("Commands in battle", entries, note)

    def _set_command(self, forms: Forms, who: int, place: int, command: int) -> None:
        data = bytearray(self.commands(who))
        data[place] = command
        if all(value == NO_COMMAND for value in data):
            raise DataError("A character needs at least one command")
        with forms.step(f"command {place}"):
            self._session.set_entry("characterBattleCommands", who, bytes(data))

    # Magic and levels

    def _sharing(self, who: int) -> list[str]:
        job = self.job(who)
        return [self._catalog.member(i) for i in range(MEMBERS) if i != who and self.job(i) == job]

    def _growth(self, who: int) -> list[Section]:
        if GROWTH[who] is None:
            return []
        same = [self._catalog.member(i) for i in range(MEMBERS)
                if i != who and GROWTH[i] == GROWTH[who]]  # fmt: skip
        note = "What each level gives, and how much experience it takes."
        if same:
            note += f" Also counts for {', '.join(same)}."
        return [Section("Levels", (), note, "levels", self._levels(who))]

    def records(self, who: int) -> Records:
        places = [("characterBattleCommands", who), ("CharInitEquip", who)]
        if not self.comes_back(who):
            places.append(("CharProp", self.properties(who)))
        if who < len(self._session.entries(LEAVES)):
            places += [(JOINS, who), (LEAVES, who)]
        if self.job(who) < NAMED_CHARACTERS:
            places.append((LOOKS, self.job(who)))
        if GROWTH[who] is not None:
            places.append((TABLE, GROWTH[who]))
        return Records(self._forms(who), places + self._magic.places(self.job(who)))
