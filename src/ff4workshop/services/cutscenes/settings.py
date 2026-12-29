"""Values in the program's code that decide what the cutscenes without a timeline do.

Some cutscenes of the original game are programs of their own, such as the end credits. Others
only change a value, such as where a ship is parked. What can be set in them are numbers in
their code. The project keeps a changed value under the number of its setting, and an export
writes it to all places that belong together. Each place was found in the 1.1 ROM and checked
against the everything8215/ff4 disassembly (GPL-3.0).
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session

TABLE = "cutsceneSettings"
_SIZE = 4
"""Bytes of a value in the project."""
ANGLE_STEP = 4
"""The program looks for some places in the circle, so nothing may jump over them."""
Writes = tuple[tuple[int, bytes], ...]


@dataclass(frozen=True)
class Setting:
    number: int
    """Its place in the project, which must never change."""
    key: str
    scenes: tuple[int, ...]
    """The cutscenes it changes."""
    group: str
    name: str
    value: int
    """What the original game has."""
    writes: Callable[[int], Writes]
    """What has to be where in the ROM for a value."""
    shape: str = "number"
    least: int = 0
    most: int = 255
    choices: tuple[tuple[int, str], ...] = ()
    suffix: str = ""
    step: int = 1
    tip: str = ""
    world: int = 0
    """The map of a place that cannot be in another world."""


# Ways to write a value


def byte(*places: int, add: int = 0) -> Callable[[int], Writes]:
    return lambda value: tuple((place, bytes((value + add,))) for place in places)


def word(*places: int, times: int = 1, add: int = 0) -> Callable[[int], Writes]:
    def writes(value: int) -> Writes:
        data = (value * times + add & 0xFFFF).to_bytes(2, "little")
        return tuple((place, data) for place in places)

    return writes


def halves(low: int, high: int) -> Callable[[int], Writes]:
    """The two bytes of a number that the code loads one after the other."""
    return lambda value: ((low, bytes((value & 0xFF,))), (high, bytes((value >> 8,))))


def together(*parts: Callable[[int], Writes]) -> Callable[[int], Writes]:
    return lambda value: tuple(one for part in parts for one in part(value))


# The values of a project


class SettingValues:
    def __init__(self, session: Session, settings: Iterable[Setting]) -> None:
        self._session = session
        self._settings = {setting.key: setting for setting in settings}

    def __getitem__(self, key: str) -> int:
        setting = self._settings[key]
        data = self._session.entries(TABLE)[setting.number]
        return int.from_bytes(data, "little") if data else setting.value

    def __setitem__(self, key: str, value: int) -> None:
        setting = self._settings[key]
        if not is_allowed(setting, value):
            raise DataError(f"{setting.name} cannot be {value}")
        data = b"" if value == setting.value else value.to_bytes(_SIZE, "little")
        self._session.set_entry(TABLE, setting.number, data)

    def is_changed(self, key: str) -> bool:
        return bool(self._session.entries(TABLE)[self._settings[key].number])

    def changes(self) -> list[tuple[int, bytes, bytes, str]]:
        """What an export has to write: the place, what is there before, what to write, a name.
        Some values need the same routine, which is only written once."""
        result, routines = [], set()
        for key, setting in self._settings.items():
            if not self.is_changed(key):
                continue
            now, name = self[key], f"Cutscenes, {setting.name}"
            if not is_allowed(setting, now):
                raise DataError(f"{setting.name} cannot be {now}")
            before, after = dict(setting.writes(setting.value)), dict(setting.writes(now))
            for place, data in after.items():
                old = before[place]
                if data != old and (place, data) not in routines:
                    routines.add((place, data))
                    result.append((place, old, data, name))
        return result


def is_allowed(setting: Setting, value: int) -> bool:
    if setting.choices:
        return value in dict(setting.choices)
    if setting.shape == "angle" and value % ANGLE_STEP:
        return False
    return setting.least <= value <= setting.most
