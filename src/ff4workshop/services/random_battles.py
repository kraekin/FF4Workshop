"""The random battles of a map: how often they start, and which ones."""

from ff4workshop.errors import DataError
from ff4workshop.services.maps import Maps
from ff4workshop.services.records import HALF

CHANCES = (43, 43, 43, 43, 32, 32, 16, 4)
"""Out of 256, for the eight battles of a group. (BattleProb)"""


class RandomBattles:
    def __init__(self, maps: Maps) -> None:
        self._maps = maps
        self._session = maps.session

    def rate(self, number: int) -> int:
        """The chance of a battle on each step, out of 256. 0 means none."""
        return self._session.entries("mapBattleProbability")[number][0]

    def set_rate(self, number: int, rate: int) -> None:
        self._set("mapBattleProbability", number, rate, 256, "Change how often battles start")

    def group(self, number: int) -> int:
        return self._session.entries("mapBattle")[number][0]

    def set_group(self, number: int, group: int) -> None:
        count = len(self._session.entries("battleGroup"))
        self._set("mapBattle", number, group, count, "Change random battles")

    def battles(self, group: int, high: bool) -> list[tuple[str, int]]:
        """The battles in a group, by their monsters, with their chances out of 256."""
        data = self._session.entries("battleGroup")[group]
        base = HALF if high else 0
        names = [self._maps.labels.battle(battle + base) for battle in data[: len(CHANCES)]]
        return list(zip(names, CHANCES, strict=True))

    def group_names(self, high: bool) -> list[str]:
        """Groups by the monsters in them, most common first."""
        result = []
        for group in range(len(self._session.entries("battleGroup"))):
            battles = self.battles(group, high)
            monsters = dict.fromkeys(m for name, _ in battles for m in name.split(" and "))
            result.append(", ".join(monsters))
        return result

    def _set(self, table: str, number: int, value: int, limit: int, name: str) -> None:
        if not 0 <= value < limit:
            raise DataError(f"This must be from 0 to {limit - 1}")
        with self._session.step(name, number):
            self._session.set_entry(table, number, bytes((value,)))
