"""The conditions in a monster's script, in words and as values to change.

A condition has a kind, a target and two values. The target can be one of several. Usually it is
enough if one of them fits. (CheckAICond in ai_cond.asm)
"""

from collections.abc import Callable

from ff4workshop.services.data.acts import choice
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.forms import CHECK, FLAGS, NUMBER, Entry, bits, names_in
from ff4workshop.services.data.script_cases import IS_HURT, Condition

HP, STATUS, HIT_BY, HIT, DAMAGE, VARIABLE, THERE, MONSTER, ALONE, ONLY_KIND, RAN, BATTLE = (
    1, 0, 7, 8, 10, 2, 3, 4, 11, 6, 9, 5,
)  # fmt: skip
KINDS = (
    (HP, "Someone has little HP"),
    (STATUS, "Someone has a status"),
    (HIT_BY, "The last attack was"),
    (HIT, "One of the last attacks was"),
    (DAMAGE, "It was hurt"),
    (VARIABLE, "A variable has a value"),
    (THERE, "Someone is there"),
    (MONSTER, "A kind of monster is there"),
    (ALONE, "It is the last monster"),
    (ONLY_KIND, "Only its kind is left"),
    (RAN, "The party tries to run away"),
    (BATTLE, "It is a certain battle"),
)
_SELF, _ANY_CHARACTER = 0x17, 0x19
_NEW = {
    HP: Condition(bytes((HP, _SELF, 0, 0)), 1000), STATUS: Condition(bytes((STATUS, _SELF, 1, 8))),
    HIT_BY: Condition(bytes((HIT_BY, _ANY_CHARACTER, 0xC0, 0))),
    HIT: Condition(bytes((HIT, _ANY_CHARACTER, 0xC2, 0))),
    THERE: Condition(bytes((THERE, 1, 0, 0))), MONSTER: Condition(bytes((MONSTER, 0, 1, 0))),
}  # fmt: skip
_ALL = 0x80
_CHARACTERS = 21
_TARGETS = {
    _SELF: "Itself", 0x16: "A monster of its kind", _ANY_CHARACTER: "Any character",
    0x21: "A character in front", 0x22: "A character in the back", 0x1F: "Any monster",
    0x20: "Another monster", 0x1A: "The battle's first monster", 
    0x1B: "The battle's second monster",
    0x1C: "The battle's third monster", 0x1D: "Anyone", 0x1E: "Anyone else",
}  # fmt: skip
_SAME = {
    0x18: _ANY_CHARACTER, 0x2E: _ANY_CHARACTER, 0x23: 0x20, 0x24: 0x1F, 0x2F: 0x1F, 0x25: 0x1A,
    0x26: 0x1B, 0x27: 0x1C, 0x28: 0x21, 0x29: 0x22,
}  # fmt: skip
"""Numbers that mean the same as another one. The original game uses some of them."""
_FEW = frozenset((_SELF, *range(_CHARACTERS + 1)))
"""Targets that are only one."""
_GROUPS = (
    ("Swoon, Stone, Toad and others", None),
    ("Curse, Sleep, Charm and others", None),
    ("What someone is doing", ("Counting down", "Jumping", "Twin magic", "Charging up",
                               "Defending", "In an egg", "Stopped", "Magnetized")),
    ("Protection and others", ("Nearly dead", "Covering", "One illusion", "Two illusions",
                               "Barrier", "Wall", "Losing HP", "Hiding")),
)  # fmt: skip
"""The four bytes of conditions. The first two have names in the game."""
_THERE = ((0, "is there"), (1, "is not there"), (2, "is the last of the party"))
_LEFT = ((0, "is there with others"), (1, "is gone or was not there"), (2, "is the only kind left"))
_MAGIC, _MAGIC_COMMANDS, _LANDING, _MOST_COMMAND = 0xC2, (0xC2, 0xC3), 0xDE, 30
_VARIABLES = 4
Change = Callable[[Condition], None]


class When:
    def __init__(self, catalog: Catalog, conditions: tuple[tuple[int, str], ...]) -> None:
        self._catalog = catalog
        self._session = catalog.session
        named = [
            tuple((bit >> shift, name) for bit, name in conditions if 0 < bit >> shift < 256)
            for shift in (0, 8)
        ]
        named[0] = tuple((bit, name) for bit, name in conditions if bit < 256)
        self._statuses = [*named, *(bits(names) for _, names in _GROUPS[2:])]
        self._elements = bits(names_in(self._session.schema.tables["element"].labels, 7))

    @staticmethod
    def new(kind: int) -> Condition:
        return _NEW.get(kind) or Condition(bytes((kind, 0, 0, 0)))

    @staticmethod
    def kind(condition: Condition) -> int:
        return condition.data[0]

    # Names

    def _who(self, number: int) -> str:
        number &= ~_ALL
        if 1 <= number <= _CHARACTERS:
            return self._catalog.member(number - 1)
        return _TARGETS.get(_SAME.get(number, number), f"Target {number}")

    def _command(self, command: int) -> str:
        if command == _MAGIC:
            return "Magic"
        if command == _LANDING:
            return "Jump, when landing"
        if 0xC0 <= command < _LANDING:
            name = self._catalog.command(command - 0xC0)
            return f"Dummy {command - 0xC0}" if name == "Dummy" else name
        return f"Command {command - 0xC0}" if command > 0xC0 else f"Command {command}"

    def _names(self, value: int, choices) -> str:
        return " or ".join(name for bit, name in choices if value & bit) or "nothing"

    def describe(self, condition: Condition) -> str:
        kind, target, first, second = condition.data
        who = self._who(target)
        every = f'All of "{who}"' if target & _ALL else who
        if kind == HP:
            amount = "less than all its HP" if condition.hp == IS_HURT else \
                f"{condition.hp:,} HP or less"  # fmt: skip
            return f"{every}: {amount}"
        if kind == STATUS:
            return f"{every}: {self._names(second, self._statuses[first & 3])}"
        if kind == VARIABLE:
            return f"Variable {first + 1} is {second}"
        if kind == THERE:
            return f"{who} {dict(_THERE).get(min(first, 2))}"
        if kind == MONSTER:
            return f"{self._catalog.monster(second)} {dict(_LEFT).get(first, 'is never found')}"
        if kind == BATTLE:
            battle = first << 8 | second
            return f"Battle {battle}, {self._catalog.labels.battle(battle)}"
        if kind in (HIT_BY, HIT):
            what = self._command(first)
            if second:
                what += f" with {self._names(second, self._elements)}"
            by = f" by {who[:1].lower()}{who[1:]}" if target > _CHARACTERS else f" by {who}"
            return f"The last attack: {what}{by}" if kind == HIT_BY else f"Attacked with {what}"
        return dict(KINDS).get(kind, f"Condition {kind}")

    # Values

    def entries(self, condition: Condition, change: Change) -> list[Entry]:
        kind, target, first, second = data = condition.data

        def put(place: int, value: int) -> None:
            change(Condition(data[:place] + bytes((value,)) + data[place + 1 :], condition.hp))

        if kind == HP:
            return [*self._target(target, put, several=True), *self._hp(condition, change)]
        if kind == STATUS:
            names = tuple((i, name) for i, (name, _) in enumerate(_GROUPS))
            return [
                *self._target(target, put, several=True),
                choice("Kind of status", first, lambda new: change(
                    Condition(bytes((kind, target, new, self._statuses[new][0][0])))), names),
                Entry("One of these", FLAGS, lambda: second, lambda new: put(3, new),
                      self._statuses[first & 3]),
            ]  # fmt: skip
        if kind == VARIABLE:
            variables = tuple((i, f"Variable {i + 1}") for i in range(_VARIABLES))
            return [
                choice("Variable", first, lambda new: put(2, new), variables,
                       "All monsters of a battle have the same four. They begin at 0"),
                Entry("Is", NUMBER, lambda: second, lambda new: put(3, new)),
            ]  # fmt: skip
        if kind == THERE:
            return [
                *self._target(target, put),
                choice("What to check", min(first, 2), lambda new: put(2, new), _THERE,
                       "Those who are fallen, hiding or jumping do not count"),
            ]  # fmt: skip
        if kind == MONSTER:
            return [
                choice("Monster", second, lambda new: put(3, new), self._catalog.monsters()),
                choice("What to check", first, lambda new: put(2, new), _LEFT),
            ]
        if kind == BATTLE:
            return [self._battle(first << 8 | second, change)]
        if kind in (HIT_BY, HIT):
            return self._attack(condition, put)
        return []

    def _target(self, target: int, put, *, several: bool = False) -> list[Entry]:
        now, every = target & ~_ALL, target & _ALL
        now = _SAME.get(now, now)
        people = tuple((i, self._who(i)) for i in range(1, _CHARACTERS + 1))

        def choose(new: int) -> None:
            put(1, new | (0 if new in _FEW else every))

        found = [choice("Who", now, choose, (*_TARGETS.items(), *people))]
        if several and now not in _FEW:
            found.append(
                Entry("It has to be true for all of them", CHECK, lambda: int(bool(every)),
                      lambda on: put(1, now | (_ALL if on else 0)))
            )  # fmt: skip
        return found

    @staticmethod
    def _hp(condition: Condition, change: Change) -> list[Entry]:
        hurt = condition.hp == IS_HURT

        def put(hp: int) -> None:
            change(Condition(condition.data, hp))

        amount = Entry("HP at most", NUMBER, lambda: condition.hp, put, most=IS_HURT - 1)
        return [
            *([] if hurt else [amount]),
            Entry("Any lost HP is enough", CHECK, lambda: int(hurt),
                  lambda on: put(IS_HURT if on else 1000)),
        ]  # fmt: skip

    def _battle(self, now: int, change: Change) -> Entry:
        count = len(self._session.entries("battleProperties"))
        battles = tuple((i, f"{i}, {self._catalog.labels.battle(i)}") for i in range(count))
        return choice(
            "Battle", now, lambda new: change(Condition(bytes((BATTLE, 0, new >> 8, new & 0xFF)))),
            battles,
        )  # fmt: skip

    def _attack(self, condition: Condition, put) -> list[Entry]:
        kind, target, command, elements = condition.data
        numbers = [i for i in range(0xC0, _LANDING + 1) if i not in _MAGIC_COMMANDS[1:]]
        names = [(i, self._command(i)) for i in numbers]
        commands = tuple((i, name) for i, name in names if not name.startswith("Dummy"))
        if command not in dict(commands):
            commands = (*commands, (command, self._command(command)))
        # The game does not look at who it was for the other kind.
        who = self._target(target, put) if kind == HIT_BY else []
        return [
            choice("Attack", command, lambda new: put(2, new), commands),
            Entry("With one of these", FLAGS, lambda: elements, lambda new: put(3, new),
                  self._elements, tip="With none of them chosen, every element counts"),
            *who,
        ]  # fmt: skip
