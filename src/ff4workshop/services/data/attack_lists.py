"""Monsters keep their attacks when a battle comes to other maps than before.

On some maps the game takes what monsters do from a second list. Many changes can bring a battle
to those maps: the random battles of a map, a chest, an event, or where a character with that
event stands. So this looks after every step at which lists the monsters need now, and gives
them the same attacks in a list that they did not need before.
"""

from collections.abc import Callable
from dataclasses import replace

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session, Step
from ff4workshop.services.battle_places import LISTS, SOURCES, BattlePlaces
from ff4workshop.services.data.behaviours import Behaviours
from ff4workshop.services.data.monsters import TABLE as MONSTERS
from ff4workshop.services.data.scripts import ACTIONS, SCRIPTS, MonsterScripts
from ff4workshop.services.monster_numbers import LAST

_LAYOUTS = ("mapLayouts1", "mapLayouts2")
_HANDLED = {MONSTERS, SCRIPTS, LISTS, *ACTIONS.values()}
"""Steps that change these have given the monsters their attacks themselves."""


class AttackLists:
    def __init__(
        self, session: Session, places: BattlePlaces, behaviours: Callable[[], Behaviours]
    ) -> None:
        self._session = session
        self._places = places
        self._behaviours = behaviours
        """Only needed when something has to change."""
        self._known: tuple[tuple, list[set[bool]]] | None = None
        self._cut: dict[int, dict[bool, list[bytes]]] = {}
        """What scripts did on maps where their monsters are not any more."""

    def after(self, step: Step) -> None:
        changed = {key for key, before in step.before.items() if self._matters(key, before)}
        if not changed or changed & _HANDLED:
            return
        with self._session.earlier(step):
            before = self._lists()
        now = self._lists()
        moved = [monster for monster, lists in enumerate(now) if lists != before[monster]]
        if not moved:
            return
        behaviours = self._behaviours()
        with self._session.earlier(step):
            known = behaviours.attacks(moved)
        needs_more = any(
            behaviours.scripts.needed(number) - attacks.steps.keys()
            for number, attacks in known.items()
        )
        if not needs_more and any(attacks.differ for attacks in known.values()):
            # Something cut out may be pasted again, and then its attacks should still be there.
            self._cut |= {number: attacks.steps for number, attacks in known.items()}
            return
        known = {
            number: replace(attacks, left=self._still_there(number, behaviours.scripts))
            for number, attacks in known.items()
        }
        try:
            behaviours.follow(known)
        except DataError as error:
            raise DataError(
                "This brings monsters to maps where the game takes their attacks from a second "
                f"list, and they do not fit there. {error}"
            ) from None

    def _still_there(self, script: int, scripts: MonsterScripts) -> dict[bool, list[bytes]]:
        """What it did in the tables, unless something else is there now."""
        cut = self._cut.get(script, {})
        return {moon: steps for moon, steps in cut.items() if scripts.stored(script, moon) == steps}

    def _matters(self, key: str, before) -> bool:
        now = self._session.entries(key)
        if now is before or key not in SOURCES and key not in _HANDLED:
            return False
        if key in _LAYOUTS:
            # Painting changes nothing here, only a map that is there or not.
            return any(bool(a) != bool(b) for a, b in zip(now, before, strict=True))
        return True

    def _lists(self) -> list[set[bool]]:
        source = tuple(self._session.entries(key) for key in (*SOURCES, LISTS))
        if self._known is None or any(
            a is not b for a, b in zip(source, self._known[0], strict=True)
        ):
            self._known = source, [self._places.lists(monster) for monster in range(LAST)]
        return self._known[1]
