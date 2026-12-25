"""Adding monsters to the game, and taking them away again."""

from collections.abc import Callable, Iterable

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import MONSTER, DataRef
from ff4workshop.schema.tables import NEW_MONSTERS
from ff4workshop.services.battle_places import BY_MAPS, LISTS
from ff4workshop.services.data.behaviours import Behaviours
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.looks import MonsterLooks
from ff4workshop.services.data.monsters import TURN, Monsters
from ff4workshop.services.monster_numbers import (
    FIRST_NEW,
    LAST,
    PROPERTIES,
    is_new,
    monster_numbers,
)

_SIMPLE = ("monsterName", "monsterGP", "monsterExperience")
FULL = f"The game has room for {NEW_MONSTERS} new monsters, and all are in use"


class NewMonsters:
    def __init__(
        self,
        catalog: Catalog,
        monsters: Monsters,
        behaviours: Behaviours,
        looks: MonsterLooks,
        battles_of: Callable[[int], Iterable[int]],
    ) -> None:
        self._session = catalog.session
        self._monsters = monsters
        self._behaviours = behaviours
        self._looks = looks
        self._battles_of = battles_of

    def _free(self) -> int | None:
        there = set(monster_numbers(self._session))
        return next((i for i in range(FIRST_NEW, LAST) if i not in there), None)

    def why_not_add(self) -> str:
        return FULL if self._free() is None else ""

    def add(self, like: int) -> int:
        """Add a monster that begins as a copy of another one. Return its number."""
        session, number = self._session, self._free()
        if number is None:
            raise DataError(FULL)
        with session.step("Add monster", DataRef(MONSTER, number)):
            for table in _SIMPLE:
                session.set_entry(table, number, session.entries(table)[like])
            self._monsters.copy(like, number)
            script = self._behaviours.scripts.free_script(new=True)
            self._monsters.set_script(number, TURN, script)
            self._behaviours.do_the_same(number, like)
            self._looks.look_like(number, like)
        return number

    def why_not_remove(self, monster: int) -> str:
        if not is_new(monster):
            return "This one belongs to the original game"
        count = len(set(self._battles_of(monster)))
        if count:
            return f"It is in {count} battle{'s' if count > 1 else ''}. Take it out of them first"
        return ""

    def remove(self, monster: int) -> None:
        if problem := self.why_not_remove(monster):
            raise DataError(problem)
        session = self._session
        with session.step("Remove monster", DataRef(MONSTER, monster)):
            self._looks.remove(monster)
            for table in _SIMPLE:
                session.set_entry(table, monster, session.original(table)[monster])
            if session.entries(LISTS)[monster]:
                session.set_entry(LISTS, monster, BY_MAPS)
            self._monsters.clear(monster)
            self._behaviours.scripts.tidy()
            self._behaviours.take_back()
            session.join(PROPERTIES)
