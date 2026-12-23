"""Scripts in a form that can be edited: the steps of an event, and what decides which one runs.

An event is a row of commands. It ends at the first $FF, unless it asks yes or no: after a
"no" the game skips past that $FF and carries on there. So an event is one or more parts, and
each part that asks something is followed by the part for "no".

What a trigger or character runs is a list of clauses. The game takes the first one whose
switches are right.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from ff4workshop.codecs.script import Command, ScriptCodec
from ff4workshop.errors import DataError

END = 0xFF
REPEAT = 0xEB
ASK = 0xF8
LONGEST_GROUP = 63
"""The game copies what a repeat covers, and an end mark, to 64 bytes. ($00:DFB3)"""
SONGS = 70
SOUNDS = 128
SILENCE = 0
"""The sound that plays nothing, which stops the one before it."""
ENDLESS_SOUNDS = frozenset({47, 50, 60, 70, 71, 80, 81, 84, 94, 96, 125, 127})
"""Sounds that jump back to their own start, so only another sound or music stops them."""
SKIPS_TO_END = {"inn", "itemSelect", "dialogYesNo"}
"""Commands after which the game may look for the next $FF byte by byte."""

HALF = 256
NOTHING = 0
"""The game skips event 0, whatever is in it."""
LAST_EVENT = 2 * HALF - 2
_EVENT = 0xFF
_SWITCH_ON = 0xFE
_HIGH = 0xFD
"""Twice in front of an event, this means that its number is 256 higher. The game reads it as
"switch 253 is off", which is always true because nothing uses that switch."""
LAST_SWITCH = _HIGH - 1
_LAST_LINE = _HIGH - 1

Spot = tuple[int, ...]
"""Where a step is: the part, its place there, and its place in a group if it is in one."""


@dataclass(frozen=True)
class Block:
    """A command, or several that a repeat runs together."""

    commands: tuple[Command, ...]
    times: int | None = None
    """How often a repeat runs them. None means there is no repeat."""

    @property
    def data(self) -> bytes:
        inside = ScriptCodec.encode(list(self.commands))
        if self.times is None:
            return inside
        return bytes((REPEAT, self.times, len(inside))) + inside

    @property
    def key(self) -> str:
        return self.commands[0].key if self.times is None else "repeat"


Part = tuple[Block, ...]


@dataclass(frozen=True)
class EventScript:
    parts: tuple[Part, ...] = ((),)
    rest: bytes = field(default=b"")
    """Bytes at the end that the game never gets to."""

    @classmethod
    def parse(cls, codec: ScriptCodec, data: bytes) -> "EventScript":
        parts: list[Part] = []
        at = 0
        while True:
            part, at = _read_part(codec, data, at)
            parts.append(part)
            if not _asks(part):
                return cls(tuple(parts), data[at:])

    @property
    def data(self) -> bytes:
        parts = (b"".join(block.data for block in part) + bytes((END,)) for part in self.parts)
        return b"".join(parts) + self.rest

    def block(self, spot: Spot) -> Block:
        return self.parts[spot[0]][spot[1]]

    def command(self, spot: Spot) -> Command:
        return self.block(spot).commands[spot[2] if len(spot) > 2 else 0]

    def with_part(self, number: int, part: Iterable[Block]) -> "EventScript":
        """Change a part. Parts for "no" come and go with the questions."""
        parts = [*self.parts]
        parts[number] = tuple(part)
        kept: list[Part] = []
        for each in parts:
            kept.append(each)
            if not _asks(each):
                break
        else:
            kept.append(())
        # What was never reached must not become the answer to a new question.
        return replace(self, parts=tuple(kept), rest=b"")

    def with_block(self, spot: Spot, *blocks: Block) -> "EventScript":
        """Put other blocks, or none, in the place of one."""
        part = self.parts[spot[0]]
        return self.with_part(spot[0], (*part[: spot[1]], *blocks, *part[spot[1] + 1 :]))


def _asks(part: Part) -> bool:
    return any(block.key == "dialogYesNo" for block in part)


def _read_part(codec: ScriptCodec, data: bytes, at: int) -> tuple[Part, int]:
    blocks: list[Block] = []
    while at < len(data):
        command = codec.command_at(data, at)
        at += len(command.data)
        if command.key == "end":
            return tuple(blocks), at
        if command.key != "repeat":
            blocks.append(Block((command,)))
            continue
        end = at + command.data[2]
        inside = []
        while at < end:
            inside.append(codec.command_at(data, at))
            at += len(inside[-1].data)
        if at != end or not inside:
            raise DataError("This event has a repeat that ends inside a command")
        blocks.append(Block(tuple(inside), command.data[1]))
    raise DataError("This event has no end")


# What decides which event runs


@dataclass(frozen=True)
class Choice:
    """An event, and the switches that must be right for it to run."""

    event: int
    conditions: tuple[tuple[int, bool], ...] = ()


def event_place(event: int) -> tuple[str, int]:
    """The table that holds an event, and its number there."""
    return ("eventScript", event) if event < HALF else ("moreEvents", event - HALF)


def split_lines(data: bytes) -> tuple[bytes, tuple[int, ...]]:
    """Separate a character's choices from the lines it can say, which follow the last one."""
    end = data.rfind(_EVENT) + 2
    return data[:end], tuple(data[end:])


def read_choices(data: bytes) -> tuple[Choice, ...]:
    result = []
    conditions: list[tuple[int, bool]] = []
    at = 0
    while at < len(data):
        value = data[at]
        if value in (_EVENT, _SWITCH_ON) and at + 1 >= len(data):
            break
        if value == _EVENT:
            event = data[at + 1]
            if conditions[-2:] == [(_HIGH, False)] * 2:
                del conditions[-2:]
                event += HALF
            result.append(Choice(event, tuple(conditions)))
            conditions = []
            at += 2
        elif value == _SWITCH_ON:
            conditions.append((data[at + 1], True))
            at += 2
        else:
            conditions.append((value, False))
            at += 1
    return tuple(result)


def write_choices(choices: Iterable[Choice], lines: tuple[int, ...] = ()) -> bytes:
    """The opposite. Refuses what the game would misread."""
    choices = tuple(choices)
    if not choices or choices[-1].conditions:
        raise DataError("The last event must run whatever the switches are")
    if any(line > _LAST_LINE for line in lines):
        raise DataError(f"A character can only say the first {_LAST_LINE + 1} lines of a map")
    result = bytearray()
    for choice in choices:
        if not 0 <= choice.event <= LAST_EVENT or choice.event % HALF == _EVENT:
            raise DataError(f"Event {choice.event} cannot be used, because 255 marks the end")
        for switch, on in choice.conditions:
            if not 0 <= switch <= LAST_SWITCH:
                raise DataError(f"Switch {switch} cannot be used here")
            result += bytes((_SWITCH_ON, switch)) if on else bytes((switch,))
        if choice.event >= HALF:
            result += bytes((_HIGH, _HIGH))
        result += bytes((_EVENT, choice.event % HALF))
    return bytes(result) + bytes(lines)
