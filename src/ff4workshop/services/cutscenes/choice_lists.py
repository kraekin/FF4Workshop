"""Long lists of names to choose from, kept until something in them changes."""

from collections.abc import Callable
from operator import is_

from ff4workshop.services.data.forms import Choices
from ff4workshop.services.events import Events

_BATTLES = ("battleProperties", "monsterName")
_MAPS = ("mapProperties", "mapTitle")
_SWITCHES = ("switchNames",)
_SWITCH_COUNT = 256
_TEXTS, _HALF = ("eventDialog1", "characterNames"), 256
_MEMBERS, _MEMBER_COUNT = ("CharInitEquip", "characterNames"), 21


class ChoiceLists:
    def __init__(self, events: Events) -> None:
        self._events = events
        self._found: dict[tuple[str, ...], tuple[tuple, Choices]] = {}

    def _kept(self, tables: tuple[str, ...], make: Callable[[], Choices]) -> Choices:
        """Naming hundreds of things takes too long to do it for every moment that is shown."""
        now = tuple(map(self._events.maps.session.entries, tables))
        before = self._found.get(tables)
        if before is None or not all(map(is_, before[0], now)):
            before = self._found[tables] = now, make()
        return before[1]

    @property
    def battles(self) -> Choices:
        """All battles, and -1 for none."""
        labels = self._events.labels
        count = len(self._events.maps.session.entries("battleProperties"))
        return self._kept(_BATTLES, lambda: (
            (-1, "None"), *((n, f"{labels.battle(n)} ({n})") for n in range(count)),
        ))  # fmt: skip

    @property
    def rooms(self) -> Choices:
        """All maps but the worlds."""
        maps = self._events.maps
        return self._kept(_MAPS, lambda: tuple(
            (n, maps.name(n)) for n in range(maps.count) if maps.is_used(n)
        ))  # fmt: skip

    @property
    def scrolls(self) -> Choices:
        """The texts that the prologue can scroll, by their number in the second half."""
        events = self._events
        return self._kept(_TEXTS, lambda: tuple(
            (n, events.shown_text(_TEXTS[0], _HALF + n) or f"Empty text {_HALF + n}")
            for n in range(_HALF)
        ))  # fmt: skip

    @property
    def members(self) -> Choices:
        """Everybody who can be in the party, some with several numbers."""
        labels = self._events.labels
        return self._kept(_MEMBERS, lambda: tuple(
            (n, f"{labels.of(_MEMBERS[0], n - 1)} ({n})") for n in range(1, _MEMBER_COUNT + 1)
        ))  # fmt: skip

    @property
    def switches(self) -> Choices:
        labels = self._events.labels
        return self._kept(
            _SWITCHES, lambda: tuple((n, labels.switch(n)) for n in range(_SWITCH_COUNT))
        )
