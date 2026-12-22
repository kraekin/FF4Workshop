"""The random battles of the world maps, which go by area instead of by map.

Every area is 32 by 32 tiles. On the overworld each has its own chance of a battle. The
underground has areas only in its first 128 by 128 tiles, and one chance for all, and so
has the moon. (CheckBattle)
"""

from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.model.maps import FIRST_WORLD_MAP, WORLD_GRIDS, is_high
from ff4workshop.services.maps import Maps
from ff4workshop.services.random_battles import CHANCES

AREA = 32
_COLUMNS = (8, 4, 2)
_ROWS = (8, 4, 2)
_FIRST = (0, 64, 80)
"""Where each world's areas begin in the table of battle groups."""
_UNDERGROUND_RATE = 64


@dataclass(frozen=True)
class Area:
    world: int
    column: int
    row: int

    @property
    def tiles(self) -> tuple[int, int, int, int]:
        """x, y, width, height."""
        return self.column * AREA, self.row * AREA, AREA, AREA


class WorldBattles:
    def __init__(self, maps: Maps) -> None:
        self._maps = maps
        self._session = maps.session

    @staticmethod
    def area_at(world: int, x: int, y: int) -> Area | None:
        """The area of a tile, or None where the game has none."""
        area = Area(world, x // AREA, y // AREA)
        if not WORLD_GRIDS[world].contains(x, y):
            return None
        inside = area.column < _COLUMNS[world] and area.row < _ROWS[world]
        return area if inside else None

    @staticmethod
    def areas(world: int) -> list[Area]:
        return [
            Area(world, column, row)
            for row in range(_ROWS[world])
            for column in range(_COLUMNS[world])
        ]

    @staticmethod
    def _index(area: Area) -> int:
        return area.row * _COLUMNS[area.world] + area.column

    def _rate_index(self, area: Area) -> int:
        return _UNDERGROUND_RATE - 1 + area.world if area.world else self._index(area)

    def rate(self, area: Area) -> int:
        """The chance of a battle on each step, out of 256. 0 means none."""
        return self._session.entries("worldBattleProbability")[self._rate_index(area)][0]

    def set_rate(self, area: Area, rate: int) -> None:
        self._set(
            "worldBattleProbability", self._rate_index(area), rate, 256, area,
            "Change how often battles start",
        )  # fmt: skip

    def group(self, area: Area) -> int:
        return self._session.entries("worldBattle")[_FIRST[area.world] + self._index(area)][0]

    def set_group(self, area: Area, group: int) -> None:
        count = len(self._session.entries("battleGroupWorld"))
        index = _FIRST[area.world] + self._index(area)
        self._set("worldBattle", index, group, count, area, "Change random battles")

    def battles(self, group: int, world: int) -> list[tuple[str, int]]:
        """The battles in a group, by their monsters, with their chances out of 256."""
        data = self._session.entries("battleGroupWorld")[group]
        base = 256 if is_high(FIRST_WORLD_MAP + world) else 0
        names = [self._maps.labels.battle(battle + base) for battle in data]
        return list(zip(names, CHANCES, strict=True))

    def group_names(self, world: int) -> list[str]:
        """Groups by the monsters in them, most common first."""
        result = []
        for group in range(len(self._session.entries("battleGroupWorld"))):
            battles = self.battles(group, world)
            monsters = dict.fromkeys(m for name, _ in battles for m in name.split(" and "))
            result.append(", ".join(monsters))
        return result

    def _set(self, table: str, index: int, value: int, limit: int, area: Area, name: str) -> None:
        if not 0 <= value < limit:
            raise DataError(f"This must be from 0 to {limit - 1}")
        with self._session.step(name, FIRST_WORLD_MAP + area.world):
            self._session.set_entry(table, index, bytes((value,)))
