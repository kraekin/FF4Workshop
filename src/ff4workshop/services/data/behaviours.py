"""What each monster does in its turn and when it is attacked, and who shares it."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import MONSTER, DataRef
from ff4workshop.services.battle_places import (
    BOTH,
    BY_MAPS,
    LISTS,
    MOON,
    NORMAL,
    BattlePlaces,
)  # fmt: skip
from ff4workshop.services.data import acts as steps_of
from ff4workshop.services.data.acts import Acts, choice
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.forms import CHOICE, Entry, Forms, Section
from ff4workshop.services.data.monsters import COUNTERS, MONSTERS, TURN, Monsters
from ff4workshop.services.data.script_lines import ScriptLines
from ff4workshop.services.data.scripts import (
    Case,
    MonsterScripts,
    check,
)  # fmt: skip
from ff4workshop.services.data.when import When
from ff4workshop.services.monster_numbers import is_new

_TITLES = {TURN: "What it does in its turn", COUNTERS: "What it does when it is attacked"}
_MOON_TITLE = " (on the moon's maps)"
_NOTES = {
    TURN: "The first case that fits is used, from its first turn on. After the last turn it "
          "begins again.",
    COUNTERS: "The first case that fits is used. A monster that is asleep, paralyzed or charmed "
              "does nothing.",
}  # fmt: skip
_OWN = -1
_TURN_BYTES = 60
"""The game has this much memory for one turn, where an attack needs a byte more."""


class Behaviours:
    """The scripts of all monsters."""

    def __init__(
        self, catalog: Catalog, monsters: Monsters, scripts: MonsterScripts, places: BattlePlaces,
        acts: Acts, when: When,
    ) -> None:  # fmt: skip
        self.session = catalog.session
        self.catalog = catalog
        self.monsters = monsters
        self.scripts = scripts
        self.places = places
        self.acts = acts
        self.when = when

    def users(self) -> dict[int, list[int]]:
        """The monsters with each script."""
        return self.monsters.with_script()

    def sections(self, monster: int) -> list[Section]:
        forms = Forms(self.session, DataRef(MONSTER, monster), "script")
        lists = sorted(self.places.lists(monster))
        found = [Section("Script", (self._like(forms, monster), self._list(forms, monster)))]
        for what in (TURN, COUNTERS):
            for moon in lists:
                title = _TITLES[what] + (_MOON_TITLE if moon and len(lists) > 1 else "")
                data = ScriptLines(self, monster, what, moon)
                found.append(Section(title, note=_NOTES[what], shape="behaviour", data=data))
        return found

    # Which script

    def own(self, monster: int, what: str) -> int:
        """The number of a script that only this monster has."""
        number, users = self.monsters.script(monster, what), self.users()
        if number is not None and len(users[number]) == 1:
            return number
        free = self.scripts.free_script(new=is_new(monster))
        self.scripts.copy(number, free)
        self.monsters.set_script(monster, what, free)
        return free

    def _like(self, forms: Forms, monster: int) -> Entry:
        def now() -> int:
            number = self.monsters.script(monster, TURN)
            others = [i for i in self.users()[number] if i != monster]
            return others[0] if others else _OWN

        def change(other: int) -> None:
            if other == now():
                return
            with forms.step("like"):
                if other == _OWN:
                    self.own(monster, TURN)
                    return
                if is_new(monster) != is_new(other):
                    self.do_the_same(monster, other)
                    return
                for what in (TURN, COUNTERS):
                    number = self.monsters.script(other, what)
                    before = set() if number is None else self.scripts.needed(number)
                    self.monsters.set_script(monster, what, number)
                    if number is not None:
                        self.scripts.fill(number, before)
                self.scripts.tidy()

        names = ((_OWN, "Nobody, it has its own script"),
                 *(pair for pair in self.catalog.monsters() if pair[0] != monster))  # fmt: skip
        return Entry("Does the same as", CHOICE, now, change, names,
                     tip="Changing the script below gives it its own again")  # fmt: skip

    def do_the_same(self, monster: int, other: int) -> None:
        """Give a monster its own copy of what another one does."""
        for what in (TURN, COUNTERS):
            if (source := self.monsters.script(other, what)) is None:
                self.monsters.set_script(monster, what, None)
                continue
            users, number = self.users(), self.monsters.script(monster, what)
            if number is None or len(users[number]) > 1:
                number = self.scripts.free_script(new=is_new(monster))
                self.monsters.set_script(monster, what, number)
            self.scripts.do_the_same(number, source)
        self.scripts.tidy()

    def _list(self, forms: Forms, monster: int) -> Entry:
        found = self.places.found_lists(monster)
        text = {frozenset((False,)): "the usual one", frozenset((True,)): "the moon's"}
        by_maps = f"As its battles need it: {text.get(frozenset(found), 'both')}"
        choices = {BY_MAPS: by_maps, NORMAL: "The usual one", MOON: "The moon's", BOTH: "Both"}
        values = list(choices)

        def change(value: int) -> None:
            with forms.step("list"), self.following((monster,)):
                self.session.set_entry(LISTS, monster, values[value])

        return choice(
            "List of attacks", values.index(self.session.entries(LISTS)[monster]), change,
            tuple(enumerate(choices.values())),
            "On the last maps of the moon and in Bahamut's cave, the game takes the attacks of "
            "monsters from a second list",
        )  # fmt: skip

    @contextmanager
    def following(self, monsters: Iterable[int]) -> Iterator[None]:
        """Do something that can change on which maps monsters are.

        A monster that needs its attacks in the other list too gets the same ones there.
        """
        scripts = {
            number for monster in monsters for what in (TURN, COUNTERS)
            if (number := self.monsters.script(monster, what)) is not None
        }  # fmt: skip
        before = {number: self.scripts.needed(number) for number in scripts}
        yield
        moved = [number for number in before if self.scripts.needed(number) != before[number]]
        for number in moved:
            self.scripts.fill(number, before[number])
        if moved:
            self.scripts.tidy()
            self._take_back()

    # Cases

    def cases(self, monster: int, what: str, moon: bool | None = None) -> list[Case]:
        number = self.monsters.script(monster, what)
        moon = min(self.places.lists(monster)) if moon is None else moon
        return [] if number is None else self.scripts.cases(number, moon)

    def save(self, monster: int, what: str, cases: list[Case], moon: bool | None = None) -> None:
        moon = min(self.places.lists(monster)) if moon is None else moon
        if [(c.conditions, c.steps) for c in cases] == [
            (c.conditions, c.steps) for c in self.cases(monster, what, moon)
        ]:
            return
        check(cases, what == COUNTERS)
        self._check_turns(cases)
        if not cases and what == COUNTERS:
            self.monsters.set_script(monster, what, None)
            self.scripts.tidy()
            return
        self.scripts.save(self.own(monster, what), moon, cases, counter=what == COUNTERS)

    def _check_turns(self, cases: list[Case]) -> None:
        for case in cases:
            size = 1
            for step in self.acts.split(case.steps):
                kind = self.acts.kind(step)
                size = 1 if kind == steps_of.NEXT_TURN else \
                    size + len(step) + (kind == steps_of.ATTACK)  # fmt: skip
                if size > _TURN_BYTES:
                    raise DataError("This is too much for one turn")

    # The original game

    def differs(self, monster: int) -> bool:
        """Whether a monster does something else than in the original game."""
        session = self.session
        if session.entries(LISTS)[monster]:
            return True
        lists = self.places.lists(monster)
        for what in (TURN, COUNTERS):
            now = self.monsters.script(monster, what)
            before = self.monsters.script(monster, what, original=True)
            if (now is None) != (before is None):
                return True
            if now is None:
                continue
            for moon in lists:
                if not self.scripts.is_original(now, before, moon):
                    return True
        return False

    def restore(self, monster: int) -> None:
        self._restore(monster)
        self._take_back()

    def _take_back(self) -> None:
        """Give monsters that do the same as in the original game their old numbers.

        They may have a copy, because those numbers were taken for a while.
        """
        for other in range(MONSTERS):
            if self._is_copy(other) and not self.differs(other):
                self._restore(other)

    def _is_copy(self, monster: int) -> bool:
        """Whether a monster has other numbers than in the original game."""
        for what in (TURN, COUNTERS):
            home = self.monsters.script(monster, what, original=True)
            if home is not None and (
                self.monsters.script(monster, what) != home or self.scripts.has_other_numbers(home)
            ):
                return True
        return False

    def _restore(self, monster: int) -> None:
        if self.session.entries(LISTS)[monster]:
            self.session.set_entry(LISTS, monster, BY_MAPS)
        lists = self.places.lists(monster)
        for what in (TURN, COUNTERS):
            home = self.monsters.script(monster, what, original=True)
            now = self.monsters.script(monster, what)
            if home is None:
                if now is not None:
                    self.monsters.set_script(monster, what, None)
                continue
            others = [user for user in self.users().get(home, ()) if user != monster]
            same = all(self.scripts.is_original(home, home, moon) for moon in lists)
            if not others or same:
                self.monsters.set_script(monster, what, home)
                number = home
            else:
                number = self.own(monster, what)
            if self.scripts.has_other_numbers(number) or not all(
                self.scripts.is_original(number, home, moon) for moon in lists
            ):
                self.scripts.restore(number, home)
        self.scripts.tidy()
