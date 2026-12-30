"""The order in which an event does its steps, and on which map each one happens."""

from collections.abc import Iterator

from ff4workshop.codecs.script import Command, ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.branches import END_IF, IF, OTHERWISE, STOP
from ff4workshop.model.maps import FIRST_WORLD_MAP, WORLD_COUNT
from ff4workshop.model.scripts import HALF, Block, EventScript, Spot, event_place
from ff4workshop.services.maps import Maps

FIRST_WORLD = 0xFB
"""Map numbers from here on mean a world map."""
_LEAVES_THE_MAP = (0x0A, 0x0B)
"""Cutscenes that take the party back to where it came from."""


def event_of(data: bytes) -> int:
    """The event that a step runs."""
    return data[2] | data[3] << 8


def map_after(
    command: Command, number: int | None, maps: Maps, inside: frozenset[int] = frozenset()
) -> int | None:
    """The map after a step, starting from the one before it.

    inside has the events that run already, in case they run each other.
    """
    data = command.data
    if command.key == "runEvent":
        return _map_after_event(event_of(data), number, maps, inside)
    if command.key == "cinematic" and data[1] in _LEAVES_THE_MAP:
        return None
    if command.key != "map":
        return number
    if data[1] >= FIRST_WORLD:
        world = data[1] - FIRST_WORLD
        return FIRST_WORLD_MAP + world if world < WORLD_COUNT else None
    target = data[1] + (HALF if data[4] & 0x80 else 0)
    return target if maps.exists(target) else None


def _map_after_event(
    event: int, number: int | None, maps: Maps, inside: frozenset[int]
) -> int | None:
    if event in inside:
        return number
    table, index = event_place(event)
    data = maps.session.entries(table)[index]
    try:
        script = EventScript.parse(ScriptCodec(maps.session.schema, "event"), data)
    except DataError:
        return number
    ways = _Ways(number)
    for block in script.parts[0]:
        ways.step(block)
        for command in block.commands:
            ways.number = map_after(command, ways.number, maps, inside | {event})
    return ways.number


class _Ways:
    """Follows the map through the two sides of every "if"."""

    def __init__(self, number: int | None) -> None:
        self.number = number
        self._open: list[list] = []
        """The map before an "if", the one after its first side, and whether the event has
        ended there."""
        self._stopped = False

    def step(self, block: Block) -> None:
        if block.key == IF:
            self._open.append([self.number, self.number, False])
            self._stopped = False
        elif block.key == OTHERWISE and self._open:
            before, _, _ = self._open[-1]
            self._open[-1] = [before, self.number, self._stopped]
            self.number, self._stopped = before, False
        elif block.key == END_IF and self._open:
            _, other, other_stopped = self._open.pop()
            if self._stopped:
                self.number = other
            elif not other_stopped and other != self.number:
                self.number = None
            self._stopped = self._stopped and other_stopped
        elif block.key == STOP:
            self._stopped = True


def flow(
    script: EventScript, number: int | None, maps: Maps
) -> Iterator[tuple[Spot, Command, int | None]]:
    """Every command with its place in the event and the map where it happens."""
    for part, blocks in enumerate(script.parts):
        asked_on = number
        ways = _Ways(number)
        for index, block in enumerate(blocks):
            ways.number = number
            ways.step(block)
            number = ways.number
            for child, command in enumerate(block.commands):
                spot = (part, index) if block.times is None else (part, index, child)
                yield spot, command, number
                if command.key == "dialogYesNo":
                    asked_on = number
                number = map_after(command, number, maps)
        number = asked_on
