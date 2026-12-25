"""Ready-made edits of monsters and battles, for the test sheets."""

from collections.abc import Sequence

from ff4workshop.services.data.battle_books import BattleBooks
from ff4workshop.services.data.formation import KINDS, NOBODY
from ff4workshop.services.data.script_cases import Case, Condition


class BattleEdits:
    def __init__(self, fights: BattleBooks) -> None:
        self._fights = fights

    def monsters(self, battle: int, wanted: Sequence[Sequence[int]]) -> None:
        """Who is in a battle: up to three monsters, each with how many."""
        rest = KINDS - len(wanted)
        kinds = [monster for monster, _ in wanted] + [NOBODY] * rest
        counts = [count for _, count in wanted] + [0] * rest
        self._fights.battles.set_monsters(battle, kinds, counts)

    def new(self, like: int) -> None:
        """Add a monster that begins as a copy of another one. The first has number 224."""
        self._fights.new.add(like)

    def own(self, monster: int, size: int | None = None) -> None:
        """Give a monster a picture and colours of its own, and maybe another size."""
        looks = self._fights.looks
        looks.give_own_picture(monster)
        looks.give_own_colours(monster)
        if size is not None:
            looks.resize(monster, size)

    def place(self, battle: int, slot: int, column: int, row: int) -> None:
        self._fights.formations.move(battle, slot, column, row)

    def script(self, monster: int, what: str, cases: Sequence[Sequence]) -> None:
        """What a monster does in its turn or when it is attacked.

        Each case has its conditions, as hexadecimal and the HP they ask for, and its steps.
        """
        self._fights.behaviours.save(monster, what, [
            Case(tuple(Condition(bytes.fromhex(data), hp) for data, hp in conditions),
                 bytes.fromhex(steps))
            for conditions, steps in cases
        ])  # fmt: skip
