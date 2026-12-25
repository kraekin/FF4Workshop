"""One script of a monster as lines: its cases, with their conditions and steps."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ff4workshop.model.data_refs import MONSTER, DataRef
from ff4workshop.services.data import acts as steps_of
from ff4workshop.services.data.acts import choice
from ff4workshop.services.data.forms import Entry
from ff4workshop.services.data.monsters import COUNTERS, TURN
from ff4workshop.services.data.script_cases import MOST_CASES, MOST_CONDITIONS, Case, Condition
from ff4workshop.services.data.when import HIT_BY, HP, KINDS

if TYPE_CHECKING:
    from ff4workshop.services.data.behaviours import Behaviours

CASE, WHEN, STEP = "case", "when", "step"
_NO_PLACE = "There is no place for it there"


@dataclass(frozen=True)
class Spot:
    """A line: a case, or a condition or step in one."""

    case: int
    part: str = CASE
    place: int = 0


@dataclass(frozen=True)
class Line:
    spot: Spot
    text: str


class ScriptLines:
    """One script of a monster, as a window shows it."""

    def __init__(
        self, all_scripts: Behaviours, monster: int, what: str, moon: bool
    ) -> None:  # fmt: skip
        self._all = all_scripts
        self._monster = monster
        self._what = what
        self._moon = moon
        self._cases = all_scripts.cases(monster, what, moon)
        self._steps = [all_scripts.acts.split(case.steps) for case in self._cases]

    @property
    def is_empty(self) -> bool:
        return not self._cases

    def lines(self) -> list[tuple[Line, list[Line]]]:
        """Each case with its conditions and steps."""
        result = []
        for number, (case, steps) in enumerate(zip(self._cases, self._steps, strict=True)):
            title = "If" if case.conditions else "Otherwise"
            if self._what == TURN and len(self._cases) == 1:
                title = "Always"
            parts = [
                Line(Spot(number, WHEN, i), self._all.when.describe(condition))
                for i, condition in enumerate(case.conditions)
            ]
            parts += [
                Line(Spot(number, STEP, i), self._all.acts.describe(step))
                for i, step in enumerate(steps)
            ]
            result.append((Line(Spot(number), title), parts))
        return result

    def note(self) -> str:
        """What is probably not meant like this."""
        if self._what == COUNTERS:
            return ""
        notes = (self._all.acts.note(steps) for steps in self._steps)
        return next((note for note in notes if note), "")

    # One line

    def entries(self, spot: Spot) -> list[Entry]:
        """The kind of a line and its values."""
        if spot.part == WHEN:
            condition = self._cases[spot.case].conditions[spot.place]
            when = self._all.when

            def change(new: Condition) -> None:
                self._put_condition(spot, new)

            kinds = choice("If", when.kind(condition), lambda kind: change(when.new(kind)), KINDS)
            return [kinds, *when.entries(condition, change)]
        if spot.part == STEP:
            step, acts = self._steps[spot.case][spot.place], self._all.acts

            def change_step(new: bytes) -> None:
                self._put_step(spot, new)

            names = tuple(enumerate(text for _, text in steps_of.KINDS))
            keys = [key for key, _ in steps_of.KINDS]
            kinds = choice("Do", keys.index(acts.kind(step)),
                           lambda kind: change_step(acts.new(keys[kind])), names)  # fmt: skip
            return [kinds, *acts.entries(step, change_step)]
        return []

    def _put_condition(self, spot: Spot, new: Condition) -> None:
        conditions = list(self._cases[spot.case].conditions)
        conditions[spot.place] = new
        self._change(spot.case, conditions=conditions, name=f"{spot}")

    def _put_step(self, spot: Spot, new: bytes) -> None:
        steps = list(self._steps[spot.case])
        steps[spot.place] = new
        self._change(spot.case, steps=steps, name=f"{spot}")

    def _change(
        self, number: int, *, conditions: list[Condition] | None = None,
        steps: list[bytes] | None = None, name: str = "",
    ) -> None:  # fmt: skip
        case = self._cases[number]
        if conditions is not None:
            case = replace(case, conditions=tuple(conditions))
        if steps is not None:
            case = replace(case, steps=b"".join(steps))
        cases = list(self._cases)
        cases[number] = case
        self._save(cases, name)

    def _save(self, cases: list[Case], name: str = "") -> None:
        place = DataRef(MONSTER, self._monster)
        merge = (self._what, self._moon, name) if name else None
        with self._all.session.step("Change script", place, merge=merge):
            self._all.save(self._monster, self._what, cases, self._moon)

    # Adding, removing and moving. Each gives the line to choose afterwards.

    def why_not(self, action: str, spot: Spot | None) -> str:
        """Why an action is not possible now, or nothing if it is."""
        if action == "case":
            return "" if len(self._cases) < MOST_CASES else f"There can be {MOST_CASES} cases"
        if spot is None:
            return "Choose a line first" if self._cases else "Add a case first"
        case = self._cases[spot.case]
        usual = not case.conditions
        if action == "when":
            if usual:
                return "The last case is for everything else. Add a case before it"
            full = len(case.conditions) >= MOST_CONDITIONS
            return f"A case can have {MOST_CONDITIONS} conditions" if full else ""
        if action == "remove":
            if spot.part == CASE and usual:
                return "The last case is for everything else, and it has to be there"
            if spot.part == WHEN and len(case.conditions) == 1:
                return "A case needs a condition. Remove the whole case instead"
            return ""
        if action in ("up", "down"):
            return "" if self._target(spot, action) is not None else _NO_PLACE
        return ""

    def add_case(self, spot: Spot | None) -> Spot:
        """Add a case after this one, but before the one for everything else."""
        last = len(self._cases) - (self._what == TURN)
        at = min(spot.case + 1 if spot else last, last)
        kind = HP if self._what == TURN else HIT_BY
        steps = steps_of.Acts.new(steps_of.ACT)
        cases = list(self._cases)
        cases.insert(at, Case((self._all.when.new(kind),), steps))
        self._save(cases)
        return Spot(at, WHEN, 0)

    def add_condition(self, spot: Spot) -> Spot:
        conditions = list(self._cases[spot.case].conditions)
        at = spot.place + 1 if spot.part == WHEN else len(conditions)
        conditions.insert(at, self._all.when.new(HP))
        self._change(spot.case, conditions=conditions)
        return Spot(spot.case, WHEN, at)

    def add_step(self, spot: Spot) -> Spot:
        steps = list(self._steps[spot.case])
        at = spot.place + 1 if spot.part == STEP else len(steps)
        steps.insert(at, self._all.acts.new(steps_of.ATTACK))
        self._change(spot.case, steps=steps)
        return Spot(spot.case, STEP, at)

    def remove(self, spot: Spot) -> Spot:
        case = self._cases[spot.case]
        if spot.part == CASE:
            self._save([c for i, c in enumerate(self._cases) if i != spot.case])
            return Spot(max(0, spot.case - 1))
        if spot.part == WHEN:
            conditions = [c for i, c in enumerate(case.conditions) if i != spot.place]
            self._change(spot.case, conditions=conditions)
        else:
            steps = [s for i, s in enumerate(self._steps[spot.case]) if i != spot.place]
            self._change(spot.case, steps=steps)
        return replace(spot, place=spot.place - 1) if spot.place else Spot(spot.case)

    def _target(self, spot: Spot, way: str) -> int | None:
        by = -1 if way == "up" else 1
        case = self._cases[spot.case]
        if spot.part == CASE:
            count = len(self._cases) - (self._what == TURN)
            now = spot.case
            if now >= count:
                return None
        else:
            count = len(case.conditions if spot.part == WHEN else self._steps[spot.case])
            now = spot.place
        return now + by if 0 <= now + by < count else None

    def move(self, spot: Spot, way: str) -> Spot:
        target = self._target(spot, way)
        if target is None:
            return spot
        if spot.part == CASE:
            cases = list(self._cases)
            cases.insert(target, cases.pop(spot.case))
            self._save(cases)
            return Spot(target)
        parts = list(
            self._cases[spot.case].conditions if spot.part == WHEN else self._steps[spot.case]
        )
        parts.insert(target, parts.pop(spot.place))
        if spot.part == WHEN:
            self._change(spot.case, conditions=parts)
        else:
            self._change(spot.case, steps=parts)
        return replace(spot, place=target)
