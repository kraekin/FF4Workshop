"""What an "if" covers in an event.

An event is a flat row of steps, also inside of an "if". The marks between the steps say where
the steps for "otherwise" start and where it ends. The game skips by a number of bytes, which
is worked out again whenever an event is kept.
"""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace

from ff4workshop.codecs.script import Command
from ff4workshop.errors import DataError
from ff4workshop.model.scripts import Block, EventScript, Part

IF, OTHERWISE, END_IF, STOP = "if", "otherwise", "endIf", "stop"
_BROKEN = 'An "if" in this event has no end, or an end has no "if"'
_LONGEST = 0x3FFF


@dataclass(frozen=True)
class Branch:
    """The places of the marks in a part."""

    start: int
    otherwise: int | None
    end: int

    def __contains__(self, place: int) -> bool:
        return self.start <= place <= self.end


def branches(part: Part) -> list[Branch]:
    """Every "if" of a part. One inside of another comes first."""
    found: list[Branch] = []
    open_: list[tuple[int, int | None]] = []
    for place, block in enumerate(part):
        if block.key == IF:
            open_.append((place, None))
        elif block.key == OTHERWISE:
            if not open_ or open_[-1][1] is not None:
                raise DataError(_BROKEN)
            open_[-1] = open_[-1][0], place
        elif block.key == END_IF:
            if not open_:
                raise DataError(_BROKEN)
            found.append(Branch(*open_.pop(), place))
    if open_:
        raise DataError(_BROKEN)
    return found


def is_balanced(part: Part) -> bool:
    try:
        branches(part)
    except DataError:
        return False
    return True


def branch_at(part: Part, place: int) -> Branch | None:
    """The "if" that a mark belongs to."""
    for branch in branches(part):
        if place in (branch.start, branch.otherwise, branch.end):
            return branch
    return None


def whole(part: Part, places: Iterable[int]) -> set[int]:
    """The places, with all that goes along with a chosen mark. An "if" brings everything in it,
    "otherwise" its steps, and an end by itself nothing."""
    places = set(places)
    result = set(places)
    if not is_balanced(part):
        return result
    for branch in branches(part):
        if branch.start in places:
            result.update(range(branch.start, branch.end + 1))
    for branch in branches(part):
        if branch.start in result:
            continue
        result.discard(branch.end)
        if branch.otherwise in places:
            result.update(range(branch.otherwise, branch.end))
    return result


def skipped(part: Part, place: int) -> set[int]:
    """The places that are not on the way to a step. What comes after an "if" can follow on both
    sides. This takes the first one, where the answer is yes."""
    result: set[int] = set()
    if not is_balanced(part):
        return result
    for branch in branches(part):
        if branch.otherwise is None:
            continue
        if branch.otherwise < place < branch.end:
            result.update(range(branch.start + 1, branch.otherwise))
        elif place >= branch.end:
            result.update(range(branch.otherwise + 1, branch.end))
    return result


def taken(part: Part, decide: Callable[[Command], bool]) -> Iterator[Command]:
    """The commands that run, one by one. Each "if" is decided when it is reached."""
    ends = {branch.start: branch for branch in branches(part)}
    after = {branch.otherwise: branch.end for branch in ends.values()}
    place = 0
    while place < len(part):
        block = part[place]
        if block.key == STOP:
            return
        if place in ends:
            branch = ends[place]
            if not decide(block.commands[0]):
                place = branch.end if branch.otherwise is None else branch.otherwise
        elif place in after:
            place = after[place]
        elif block.key != END_IF:
            for _ in range(block.times or 1):
                yield from block.commands
        place += 1


def with_lengths(script: EventScript) -> EventScript:
    """The same event, with how many bytes the game has to skip."""
    parts = []
    for part in script.parts:
        blocks = list(part)
        for branch in branches(part):
            last = branch.end if branch.otherwise is None else branch.otherwise
            _skip(blocks, branch.start, last)
            if branch.otherwise is not None:
                _skip(blocks, branch.otherwise, branch.end)
        parts.append(tuple(blocks))
    return replace(script, parts=tuple(parts))


def _skip(blocks: list[Block], start: int, last: int) -> None:
    size = sum(len(block.data) for block in blocks[start + 1 : last + 1])
    if size > _LONGEST:
        raise DataError('There are too many steps in an "if"')
    command = blocks[start].commands[0]
    data = command.data[:-2] + bytes((size & 0x7F, size >> 7))
    blocks[start] = Block((Command(command.key, data),))


def marks(command: Command) -> bool:
    return command.key in (IF, OTHERWISE, END_IF)
