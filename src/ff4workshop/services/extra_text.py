"""Describing the steps that only the expanded ROM has."""

from collections.abc import Callable

from ff4workshop.services.extras import CHANGES
from ff4workshop.services.maps import Maps
from ff4workshop.services.step_flow import event_of
from ff4workshop.services.weather import MARKS, WEATHER

NOT = 0x80
SWITCH, ITEM, GP, MEMBER, CHANCE, AT_LEAST, EXACTLY = range(7)
"""What an "if" can look at."""
SET, ADD, SUBTRACT = range(3)
THE_PARTY = 12


PEOPLE = {
    1: "Cecil", 2: "Kain", 3: "Rydia", 4: "Tellah", 5: "Edward", 6: "Rosa", 7: "Yang",
    8: "Palom", 9: "Porom", 14: "Cid", 18: "Edge", 19: "FuSoYa", 21: "Golbez",
}  # fmt: skip
"""By the number of the first time that they join. The patch looks for all the other ones too."""
_LATER = {10: 4, 11: 1, 12: 4, 13: 7, 15: 2, 16: 6, 17: 3, 20: 2}


def person(number: int) -> int:
    """Who it is, whenever they have joined."""
    return _LATER.get(number, number)


def gp_of(data: bytes) -> int:
    """The amount in an "if", in hundreds. It has 7 bits in each byte."""
    return data[3] | data[4] << 7


class ExtraText:
    def __init__(self, maps: Maps) -> None:
        self._maps = maps
        self._labels = maps.labels
        self.describe: dict[str, Callable[[bytes, int | None], str]] = {
            "if": lambda d, m: f"If {self.test(d)}",
            "otherwise": lambda d, m: "Otherwise",
            "endIf": lambda d, m: "End of if",
            "stop": lambda d, m: "End the event here",
            "runEvent": lambda d, m: f"Run event: {self._labels.event(event_of(d))}",
            "counter": self._counter,
            "camera": lambda d, m: f"Move the camera to {d[2]}, {d[3]}",
            "cameraBack": lambda d, m: "Move the camera back to the party",
            "look": self._look,
            "mark": self._mark,
            "weather": self._weather,
            "change": lambda d, m: (
                f"Next change of place: {CHANGES[d[2]].lower() if d[2] < len(CHANGES) else d[2]}"
            ),
            "showCounter": lambda d, m: f"Put {self._labels.counter(d[2])} into the next text",
        }

    def test(self, data: bytes) -> str:
        """What an "if" looks at, as the rest of a sentence."""
        kind, no, value = data[2] & ~NOT, bool(data[2] & NOT), data[3]
        if kind == SWITCH:
            return f"{self._labels.switch(value)} is {'off' if no else 'on'}"
        if kind == ITEM:
            return f"the party {'does not have' if no else 'has'} {self._labels.item(value)}"
        if kind == GP:
            return f"the party has {'less than' if no else 'at least'} {gp_of(data) * 100:,} GP"
        if kind == MEMBER:
            who = PEOPLE.get(value, "Someone unknown")
            return f"{who} is {'not ' if no else ''}in the party"
        if kind == CHANCE:
            return f"a chance of {100 - value if no else value}% comes true"
        counter = self._labels.counter(value)
        if kind == AT_LEAST:
            return f"{counter} is {'less than' if no else 'at least'} {data[4]}"
        return f"{counter} is {'not ' if no else ''}{data[4]}"

    def _counter(self, data: bytes, number: int | None) -> str:
        name = self._labels.counter(data[3])
        if data[2] == ADD:
            return f"Add {data[4]} to {name}"
        if data[2] == SUBTRACT:
            return f"Take {data[4]} from {name}"
        return f"Set {name} to {data[4]}"

    def _who(self, who: int, number: int | None) -> str:
        if who == THE_PARTY:
            return "The party"
        people = [] if number is None else self._maps.characters(number)
        return self._maps.npc_name(people[who].number) if who < len(people) else (
            f"Character {who + 1}"
        )  # fmt: skip

    def _look(self, data: bytes, number: int | None) -> str:
        return (
            f"{self._who(data[2], number)} looks like "
            f"{self._labels.of('mapSpriteGraphics', data[3])} from here on"
        )

    def _mark(self, data: bytes, number: int | None) -> str:
        what = MARKS[data[3]] if data[3] < len(MARKS) else str(data[3])
        return f"{self._who(data[2], number)} shows a bubble: {what}"

    def _weather(self, data: bytes, number: int | None) -> str:
        kind = data[2]
        if not kind:
            return "Stop the weather"
        return f"Start {WEATHER[kind].lower() if kind < len(WEATHER) else 'unknown weather'}"
