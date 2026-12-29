"""The scripts of monsters: when they do something, and what they do then.

The game stores a script as a list of cases. Each case has the number of a list of conditions
and the number of a list of steps. Those lists have numbers of conditions, and conditions about
HP have the number of an amount. Everything can be used by several others, and all numbers are
one byte. Here a script is only its cases, and the numbers are chosen when it is stored.

On some maps the game takes the steps from another table, with the same numbers. So a monster
that is on both kinds of maps has two lists of steps for a number.
"""

from collections.abc import Callable, Iterable
from dataclasses import replace
from functools import cache, lru_cache
from typing import Any

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.services.data.forms import SharedSets
from ff4workshop.services.data.script_cases import (
    END,
    KIND_HP,
    Attacks,
    Case,
    Condition,
    check,
)
from ff4workshop.services.export import room_for

SCRIPTS, _WHEN, _CONDITIONS, _AMOUNTS = (
    "monsterScript", "monsterConditionScript", "monsterCondition", "monsterConditionHP",
)  # fmt: skip
ACTIONS = {False: "monsterAction", True: "monsterActionMoon"}
_TABLES = (SCRIPTS, _WHEN, _CONDITIONS, _AMOUNTS, *ACTIONS.values())
_ALWAYS = 0
_FULL = "The game has room for {} different {}, and all are in use"


class MonsterScripts:
    def __init__(
        self,
        session: Session,
        users: Callable[[], dict[int, list[int]]],
        lists: Callable[[int], set[bool]],
        first: Callable[[], dict[int, set[bool]]],
    ) -> None:
        self._session = session
        self._users = users
        """The monsters that use each script."""
        self._lists = lists
        """Which tables of steps a monster uses."""
        self._first_needed = cache(first)
        """Which ones each script needs in the original game."""
        self._first_new = len(session.entries(SCRIPTS)) // 2
        """The scripts and steps of new monsters are in the second half."""
        self._found: dict[str, Any] = {}
        self._found_at: int | None = None
        self._when = SharedSets(session, _WHEN, self._when_numbers, fixed=1)
        self._conditions = SharedSets(session, _CONDITIONS, self._condition_numbers, fixed=1)
        self._amounts = SharedSets(session, _AMOUNTS, self._amount_numbers)

    # Reading

    def cases(self, script: int, moon: bool, *, original: bool = False) -> list[Case]:
        source = self._session.original if original else self._session.entries
        if original:
            moon = self._first_table(script, moon)
        result = []
        for when, number in self._pairs(script, source):
            numbers = source(_WHEN)[when][:-1] if when != _ALWAYS else b""
            conditions = tuple(self._condition(i, source) for i in numbers)
            steps = source(ACTIONS[moon])[number][:-1]
            result.append(Case(conditions, steps, number, when or None))
        return result

    def _first_table(self, script: int, moon: bool) -> bool:
        """Where the original game has what a script does on these maps.

        If its monsters are not there in the original, the table has something of others there.
        """
        needed = self._first_needed().get(script)
        return moon if not needed or moon in needed else min(needed)

    def first_steps(self) -> list[bytes]:
        """All steps that any monster can do in the original game."""
        source = self._session.original
        return [
            source(ACTIONS[moon])[number]
            for script, needed in self._first_needed().items()
            for _, number in self._pairs(script, source) for moon in needed
        ]  # fmt: skip

    def _pairs(self, script: int, source=None) -> list[tuple[int, int]]:
        data = (source or self._session.entries)(SCRIPTS)[script]
        return list(_pairs_in(data, self._first(script)))

    def _first(self, script: int) -> int:
        """Where the numbers of steps in a script begin to count."""
        return self._first_new if script >= self._first_new else 0

    @staticmethod
    def _condition(number: int, source) -> Condition:
        data = source(_CONDITIONS)[number]
        if data[0] != KIND_HP:
            return Condition(data)
        return Condition(data[:3] + b"\0", int.from_bytes(source(_AMOUNTS)[data[3]], "little"))

    def needed(self, script: int) -> set[bool]:
        """The tables of steps that the monsters with this script use."""
        return self._needed(self._users().get(script, ()))

    def _needed(self, monsters: Iterable[int]) -> set[bool]:
        return {moon for monster in monsters for moon in self._lists(monster)}

    def steps(self) -> list[bytes]:
        """All steps that any monster can do."""
        numbers = self._step_numbers()
        return [self._session.entries(ACTIONS[moon])[i] for moon in numbers for i in numbers[moon]]

    # Numbers in use

    def _scripts(self) -> list[int]:
        count = len(self._session.entries(SCRIPTS))
        return [script for script in self._users() if script < count]

    def _once(self, what: str, find: Callable[[], Any]) -> Any:
        """Look only once as long as nothing changes. These are needed again and again."""
        if self._found_at != self._session.version:
            self._found_at, self._found = self._session.version, {}
        if what not in self._found:
            self._found[what] = find()
        return self._found[what]

    def _when_numbers(self) -> list[int]:
        return self._once("when", lambda: [
            when for script in self._scripts() for when, _ in self._pairs(script)
        ])  # fmt: skip

    def _condition_numbers(self) -> list[int]:
        when = self._session.entries(_WHEN)
        return self._once("conditions", lambda: [
            i for number in set(self._when_numbers()) for i in when[number][:-1]
        ])  # fmt: skip

    def _amount_numbers(self) -> list[int]:
        conditions = [self._conditions.value(i) for i in set(self._condition_numbers())]
        return [data[3] for data in conditions if data[0] == KIND_HP]

    def _step_numbers(self) -> dict[bool, list[int]]:
        """The steps in use, in each table."""
        return self._once("steps", self._find_steps)

    def _find_steps(self) -> dict[bool, list[int]]:
        result, users = {False: [], True: []}, self._users()
        for script in self._scripts():
            numbers = [number for _, number in self._pairs(script)]
            for moon in self._needed(users[script]):
                result[moon] += numbers
        return result

    def is_changed(self) -> bool:
        """Whether anything is not where the original game has it."""
        session = self._session
        return any(session.entries(table) is not session.original(table) for table in _TABLES)

    def put_back(self) -> None:
        """Store everything as in the original game."""
        for table in _TABLES:
            now = self._session.entries(table)
            for number, data in enumerate(self._session.original(table)):
                if now[number] != data:
                    self._session.set_entry(table, number, data)
            self._session.join(table)

    # Writing

    def free_script(self, *, new: bool = False) -> int:
        """A script that nothing uses. New monsters have some for themselves."""
        used, first = set(self._users()), self._first_new if new else 0
        # Number 0 means that a monster has no script for when it is attacked.
        numbers = range(first + 1, first + self._first_new)
        free = next((i for i in numbers if i not in used), None)
        if free is None:
            raise DataError(_FULL.format(self._first_new, "scripts"))
        return free

    def do_the_same(self, script: int, other: int) -> None:
        """Let a script do what one does that new monsters or old ones cannot share."""
        before, needed = self.needed(other), self.needed(script)
        known = min(before or needed)
        cases = [replace(c, number=None, when=None) for c in self.cases(other, known)]
        steps = [
            {
                moon: self._session.entries(ACTIONS[moon if moon in before else known])[number]
                for moon in needed
            }
            for _, number in self._pairs(other)
        ]
        self._write(script, [])
        self._store(script, cases, steps)
        self._check_room()

    def copy(self, script: int | None, to: int) -> None:
        """Let a script do the same as another one, with the same numbers. None is no case."""
        self._write(to, [] if script is None else self._pairs(script))

    def save(self, script: int, moon: bool, cases: list[Case], *, counter: bool = False) -> None:
        """Store cases with their steps for one kind of maps. The steps for the other stay."""
        check(cases, counter)
        other = self._session.entries(ACTIONS[not moon])
        steps = []
        for case in cases:
            data = {moon: case.steps + bytes((END,))}
            if (not moon) in self.needed(script):
                there = b"" if case.number is None else other[case.number]
                data[not moon] = there or data[moon]
            steps.append(data)
        self._store(script, cases, steps)
        self._check_room()

    def attacks(self, script: int) -> Attacks:
        """Ask before a change, and give it to fill afterwards."""
        needed = self.needed(script)
        steps = {moon: self.stored(script, moon) for moon in needed}
        return Attacks(self.cases(script, min(needed, default=False)), steps)

    def stored(self, script: int, moon: bool) -> list[bytes]:
        """The steps of its cases in one of the tables, even if nobody needs them there."""
        table = self._session.entries(ACTIONS[moon])
        return [table[number] for _, number in self._pairs(script)]

    def fill(self, script: int, before: Attacks) -> None:
        """Give a script steps in a table that its monsters did not use before."""
        needed = self.needed(script)
        if not needed - before.steps.keys() or not before.steps:
            return
        known, there = before.steps[min(before.steps)], before.left | before.steps
        steps = [
            {moon: there.get(moon, known)[place] for moon in needed}
            for place in range(len(before.cases))
        ]
        self._store(script, before.cases, steps)
        self._check_room()

    def has_other_numbers(self, script: int) -> bool:
        session = self._session
        return session.entries(SCRIPTS)[script] != session.original(SCRIPTS)[script]

    def is_original(self, script: int, first: int, moon: bool) -> bool:
        """Whether a script does what another number does in the original game."""
        session = self._session
        tables = (SCRIPTS, _WHEN, _CONDITIONS, _AMOUNTS, ACTIONS[moon])
        if (
            script == first and moon == self._first_table(first, moon)
            and all(session.entries(t) is session.original(t) for t in tables)
        ):  # fmt: skip
            return True
        now, before = self.cases(script, moon), self.cases(first, moon, original=True)
        return [(c.conditions, c.steps) for c in now] == [(c.conditions, c.steps) for c in before]

    def restore(self, script: int, first: int) -> None:
        """Let a script do everything that another number does in the original game."""
        cases = self.cases(first, False, original=True)
        tables = {
            moon: self._session.original(ACTIONS[self._first_table(first, moon)])
            for moon in self.needed(script)
        }
        steps = [{moon: table[case.number] for moon, table in tables.items()} for case in cases]
        self._write(script, [])
        self.tidy()
        self._store(script, cases, steps, back=True)

    def _store(
        self, script: int, cases: list[Case], steps: list[dict[bool, bytes]], back: bool = False
    ) -> None:
        # Until all is stored, the script has the new pairs and then the old ones, so that no
        # number that is still needed is given away.
        old, done = self._pairs(script), []
        for case, wanted in zip(cases, steps, strict=True):
            when = self._choose_when(case, back)
            done.append((when, self._choose_steps(script, wanted, case, back)))
            self._write(script, [*done, *old])
        self._write(script, done)
        self.tidy()

    def _write(self, script: int, pairs: list[tuple[int, int]]) -> None:
        first = self._first(script)
        data = b"".join(bytes((when, number - first)) for when, number in pairs) + bytes((END,))
        if data != self._session.entries(SCRIPTS)[script]:
            self._session.set_entry(SCRIPTS, script, data)

    def _choose_when(self, case: Case, back: bool) -> int:
        """The number of a list with these conditions. Back means the numbers of the original."""
        if not case.conditions:
            return _ALWAYS
        source = self._session.original if back else self._session.entries
        now = case.when
        numbers = source(_WHEN)[now][:-1] if now is not None else b""
        if len(numbers) != len(case.conditions):
            now, numbers = None, [None] * len(case.conditions)
        alone = now is not None and self._when_numbers().count(now) <= 1
        chosen = bytes(
            self._choose_condition(condition, number, alone, back)
            for condition, number in zip(case.conditions, numbers, strict=True)
        )
        wanted = chosen + bytes((END,))
        return self._when.choose(None if back else now, wanted, now if back else None)

    def _choose_condition(
        self, condition: Condition, now: int | None, alone: bool, back: bool
    ) -> int:
        """Alone means that nothing else has this list, so that a condition can change in place."""
        data, home = condition.data, now if back else None
        now = now if alone and not back else None
        if data[0] == KIND_HP:
            wanted, amount, its_home = condition.hp.to_bytes(2, "little"), None, None
            if home is not None:
                its_home = self._session.original(_CONDITIONS)[home][3]
            elif now is not None and self._condition_numbers().count(now) <= 1:
                before = self._conditions.value(now)
                amount = before[3] if before[0] == KIND_HP else None
            data = data[:3] + bytes((self._amounts.choose(amount, wanted, its_home),))
        return self._conditions.choose(now, data, home)

    def _choose_steps(self, script: int, wanted: dict[bool, bytes], case: Case, back: bool) -> int:
        """A number that has the wanted steps in every table, or can get them."""
        used, now = self._step_numbers(), case.number
        tables = {moon: self._session.entries(ACTIONS[moon]) for moon in wanted}

        def ready(number: int) -> bool:
            return all(tables[moon][number] == steps for moon, steps in wanted.items())

        def free(number: int, others: int = 0) -> bool:
            return all(
                tables[moon][number] == steps or used[moon].count(number) <= others
                for moon, steps in wanted.items()
            )

        first = self._first(script)
        numbers = range(first, first + self._first_new)
        found = [number for number in numbers if ready(number)]
        if now is not None and (ready(now) or free(now, 0 if back else 1)):
            number = now
        else:
            number = next(iter((*found, *filter(free, numbers))), None)
        if number is None:
            raise DataError(_FULL.format(len(numbers), "lists of steps"))
        for moon, steps in wanted.items():
            if tables[moon][number] != steps:
                self._session.set_entry(ACTIONS[moon], number, steps)
        return number

    def tidy(self) -> None:
        """Give everything that nothing needs any more its old value."""
        users, scripts = self._users(), self._session.original(SCRIPTS)
        for script in range(len(scripts)):
            if script not in users and self._session.entries(SCRIPTS)[script] != scripts[script]:
                self._session.set_entry(SCRIPTS, script, scripts[script])
        for sets in (self._when, self._conditions, self._amounts):
            sets.tidy()
        used = self._step_numbers()
        for moon, table in ACTIONS.items():
            now, before = self._session.entries(table), self._session.original(table)
            for number in set(range(len(before))) - set(used[moon]):
                if now[number] != before[number]:
                    self._session.set_entry(table, number, before[number])

    def _check_room(self) -> None:
        for table in (SCRIPTS, *ACTIONS.values()):
            if (more := -room_for(self._session, table).free) > 0:
                bigger = "" if self._session.expanded else ". The expanded 2 MB ROM has more"
                raise DataError(f"This needs {more} bytes more than there is room for{bigger}")


@lru_cache(maxsize=4096)
def _pairs_in(data: bytes, first: int) -> tuple[tuple[int, int], ...]:
    """The list of conditions and the steps of each case. First is added to their numbers."""
    return tuple((data[i], first + data[i + 1]) for i in range(0, len(data) - 1, 2))
