"""Every way through an event: both sides of an "if", both answers, and the events that it runs."""

from collections.abc import Callable, Hashable

from ff4workshop.codecs.script import Command
from ff4workshop.errors import DataError
from ff4workshop.model.branches import END_IF, IF, OTHERWISE, STOP, Branch, branches
from ff4workshop.model.scripts import SKIPS_TO_END, Block, EventScript, Part, Spot
from ff4workshop.services.events import Events
from ff4workshop.services.extra_checks import DEEPEST
from ff4workshop.services.extra_text import AT_LEAST, EXACTLY, NOT, SWITCH
from ff4workshop.services.step_flow import event_of

_MOST = 3000
"""How many places are looked at. An event with more ways than that is not checked to the end."""
_OWN = 0

_At = tuple[tuple[int, int, int], ...]
"""An event, its part and the place there, after those of the events that wait for it."""
_Known = frozenset[tuple[tuple[int, int, int], bool]]
"""What each "if" has found so far. The next one with the same question finds the same."""


def endings[Memory: Hashable](
    events: Events, script: EventScript, begin: Memory,
    step: Callable[[Memory, Command, Spot, bool], Memory],
) -> set[Memory]:  # fmt: skip
    """What is remembered at the end of each way.

    step gets every command with the place of the step in this event that it belongs to, and
    whether it is a step of this event itself.
    """
    ends: set[Memory] = set()
    todo: list[tuple[_At, _Known, Memory]] = [(((_OWN, 0, 0),), frozenset(), begin)]
    seen = set(todo)

    def go(at: _At, known: _Known, memory: Memory) -> None:
        if (state := (at, known, memory)) not in seen:
            seen.add(state)
            todo.append(state)

    while todo and len(seen) < _MOST:
        at, known, memory = todo.pop()
        event, number, place = at[-1]
        part = (script if event == _OWN else events.script(event)).parts[number]
        block = part[place] if place < len(part) else None

        def to(where: int, *, at: _At = at, number: int = number) -> _At:
            return (*at[:-1], (at[-1][0], number, where))

        if block is None or block.key == STOP:
            if len(at) == 1:
                ends.add(memory)
            else:
                waiting, its_part, its_place = at[-2]
                go((*at[:-2], (waiting, its_part, its_place + 1)), known, memory)
        elif block.key == IF and (branch := _branch(part, place)):
            for yes, now_known in _answers(block.commands[0], known):
                other = branch.end if branch.otherwise is None else branch.otherwise
                go(to(place + 1 if yes else other + 1), now_known, memory)
        elif block.key == OTHERWISE and (branch := _branch(part, place)):
            go(to(branch.end + 1), known, memory)
        elif block.key in (IF, OTHERWISE, END_IF):
            go(to(place + 1), known, memory)
        elif block.key == "runEvent":
            other = event_of(block.commands[0].data)
            runs = _can_run(events, other, at)
            go((*at, (other, 0, 0)) if runs else to(place + 1), known, memory)
        else:
            for child, command in enumerate(block.commands):
                memory = step(memory, command, _spot(at, block, child), len(at) == 1)
                known = _after(command, known)
            go(to(place + 1), known, memory)
            if block.key in SKIPS_TO_END and number + 1 < len(_parts(events, script, event)):
                go(to(0, number=number + 1), known, memory)
    return ends


def _parts(events: Events, script: EventScript, event: int) -> tuple[Part, ...]:
    return (script if event == _OWN else events.script(event)).parts


def _spot(at: _At, block: Block, child: int) -> Spot:
    _, part, place = at[0]
    return (part, place) if block.times is None or len(at) > 1 else (part, place, child)


def _branch(part: Part, place: int) -> Branch | None:
    try:
        return next(each for each in branches(part) if place in (each.start, each.otherwise))
    except DataError:
        return None


def _can_run(events: Events, event: int, at: _At) -> bool:
    if event == _OWN or len(at) > DEEPEST or event in (other for other, _, _ in at):
        return False
    try:
        return bool(events.script(event).parts)
    except DataError:
        return False


def _answers(command: Command, known: _Known) -> list[tuple[bool, _Known]]:
    """Whether an "if" is true, or both if that cannot be told."""
    data = command.data
    kind, turned = data[2] & ~NOT, bool(data[2] & NOT)
    test = kind, data[3], 0 if kind == SWITCH else data[4]
    if kind not in (SWITCH, AT_LEAST, EXACTLY):
        return [(True, known), (False, known)]
    for asked, found in known:
        if asked == test:
            return [(found != turned, known)]
    return [(found != turned, known | {(test, found)}) for found in (True, False)]


def _after(command: Command, known: _Known) -> _Known:
    """What is known after a step that changes a switch or counter."""
    data = command.data
    if command.key == "switch":
        test = SWITCH, data[1], 0
        return frozenset(each for each in known if each[0] != test) | {(test, not data[0] & 1)}
    if command.key == "counter":
        return frozenset(
            (test, found) for test, found in known if test[0] == SWITCH or test[1] != data[3]
        )
    return known
