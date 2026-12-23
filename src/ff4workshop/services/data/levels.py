"""How a character grows from level to level.

A record tells what a level brings: points for some of the five abilities, HP, MP and the
experience that it takes. From level 70 on HP, MP and experience stay as for the last record,
and the abilities are one of eight choices by chance. (LevelUp in win.asm)
"""

from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.project.session import Session

TABLE = "LevelUpProp"
LAST_LEVEL, CHANCES, _SIZE = 69, 8, 5
ABILITIES = ("Strength", "Agility", "Vitality", "Wisdom", "Will")
_LOSES = 7
_MOST_EXP = 0x7FFFF
AMOUNTS = (0, 1, 2, 3, 4, 5, 6, -1)


@dataclass(frozen=True)
class Growth:
    """What reaching a level brings."""

    points: int
    """Added to each of the abilities below."""
    abilities: tuple[bool, ...]
    hp: int = 0
    mp: int = 0
    exp: int = 0


class Levels:
    """The growth of one party member. Several can share it."""

    def __init__(self, session: Session, index: int, place: DataRef | None = None) -> None:
        self._session = session
        self.index = index
        self._place = place
        size = len(session.entries(TABLE)[index]) - CHANCES
        self.first = LAST_LEVEL + 1 - size // _SIZE
        """The lowest level with a record. Below it the game would read something else."""

    @property
    def _data(self) -> bytes:
        return self._session.entries(TABLE)[self.index]

    def of(self, level: int) -> Growth:
        """What growing from this level to the next brings."""
        stats, hp, mp, low, high = self._data[self._at(level) :][:_SIZE]
        points, abilities = _stats(stats)
        return Growth(points, abilities, hp, mp & 0x1F, low | high << 8 | mp >> 5 << 16)

    def chance(self, number: int) -> Growth:
        """One of the eight things that can happen from level 70 on."""
        return Growth(*_stats(self._data[len(self._data) - CHANCES + number]))

    def set(self, level: int, growth: Growth) -> None:
        if not (0 <= growth.hp <= 255 and 0 <= growth.mp <= 31 and 0 <= growth.exp <= _MOST_EXP):
            raise DataError(
                f"A level can bring 255 HP and 31 MP, and take {_MOST_EXP:,} experience at most"
            )
        exp = growth.exp
        mp = growth.mp | exp >> 16 << 5
        record = bytes((_stats_byte(growth), growth.hp, mp, exp & 0xFF, exp >> 8 & 0xFF))
        self._write(self._at(level), record)

    def set_chance(self, number: int, growth: Growth) -> None:
        self._write(len(self._data) - CHANCES + number, bytes((_stats_byte(growth),)))

    def exp_between(self, low: int, high: int) -> int:
        return sum(self.of(level).exp for level in range(low, high))

    def _at(self, level: int) -> int:
        if not self.first <= level <= LAST_LEVEL:
            raise DataError(f"Levels go from {self.first} to {LAST_LEVEL} here")
        return (level - self.first) * _SIZE

    def _write(self, at: int, new: bytes) -> None:
        data = self._data
        with self._session.step("Change level growth", self._place):
            self._session.set_entry(TABLE, self.index, data[:at] + new + data[at + len(new) :])


def _stats(byte: int) -> tuple[int, tuple[bool, ...]]:
    return AMOUNTS[byte & 7], tuple(bool(byte & 0x80 >> place) for place in range(5))


def _stats_byte(growth: Growth) -> int:
    if growth.points not in AMOUNTS:
        raise DataError("A level can give 0 to 6 points, or take 1 away")
    flags = sum(0x80 >> place for place, on in enumerate(growth.abilities) if on)
    return flags | AMOUNTS.index(growth.points)
