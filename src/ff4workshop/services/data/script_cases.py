"""What a script of a monster is made of: cases, each with conditions and steps."""

from dataclasses import dataclass, field

from ff4workshop.errors import DataError

END = 0xFF
MOST_CASES, MOST_CONDITIONS, MOST_BYTES = 9, 4, 60
"""What the game has memory for. (InitMonster)"""
KIND_HP, IS_HURT = 1, 0xFFFF


@dataclass(frozen=True)
class Condition:
    data: bytes
    """Kind, target and two values. For HP the last is not used."""
    hp: int = 0


@dataclass(frozen=True)
class Case:
    """If all conditions hold, the steps are done. Without conditions it is the usual case."""

    conditions: tuple[Condition, ...]
    steps: bytes
    number: int | None = None
    """The number of the steps that this case has now."""
    when: int | None = None
    """The number of its list of conditions."""


@dataclass(frozen=True)
class Attacks:
    """What a script does now, to have it when its monsters need another table."""

    cases: list[Case]
    steps: dict[bool, list[bytes]]
    """The steps of its cases, in each table that its monsters need."""
    left: dict[bool, list[bytes]] = field(default_factory=dict)
    """The same in a table that they needed before."""

    @property
    def differ(self) -> bool:
        """Whether its monsters do something else on some maps."""
        first, *others = self.steps.values()
        return any(steps != first for steps in others)


def check(cases: list[Case], counter: bool) -> None:
    """Refuse what the game has no memory for, or what would never end."""
    if len(cases) > MOST_CASES:
        raise DataError(f"A script can have {MOST_CASES} cases")
    for place, case in enumerate(cases):
        if len(case.conditions) > MOST_CONDITIONS:
            raise DataError(f"A case can have {MOST_CONDITIONS} conditions")
        if len(case.steps) >= MOST_BYTES:
            raise DataError("The steps of this case are too many. Move some to another case")
        if END in case.steps:
            raise DataError("A step cannot have the number 255, because it would end the script")
        if not case.conditions and counter:
            raise DataError("What a monster does when attacked needs a condition")
        if bool(case.conditions) != (place < len(cases) - 1) and not counter:
            raise DataError("Only the last case can be without conditions, and it has to be")
    if not cases and not counter:
        raise DataError("A monster needs something to do")
