"""Changing the steps of an event. Works on the event alone, without touching the project."""

from collections.abc import Iterable, Sequence

from ff4workshop.codecs.script import Command
from ff4workshop.errors import DataError
from ff4workshop.model.scripts import (
    LONGEST_GROUP,
    SKIPS_TO_END,
    SONGS,
    Block,
    EventScript,
    Spot,
)

MOST_TIMES = 254
_END = 0xFF
Edit = tuple[EventScript, tuple[Spot, ...]]
"""An event after a change, and where the steps that the user works on are now."""


def check(script: EventScript) -> None:
    """Refuse what the game would misread."""
    for part in script.parts:
        asked = False
        for block in part:
            if block.times is not None:
                inside = sum(len(command.data) for command in block.commands)
                if inside > LONGEST_GROUP:
                    raise DataError(
                        f"At most {LONGEST_GROUP} movements can happen at the same time"
                    )
                if not 1 <= block.times <= MOST_TIMES:
                    raise DataError(f"A step can run 1 to {MOST_TIMES} times")
            for command in block.commands:
                if command.key == "song" and command.data[1] >= SONGS:
                    raise DataError(
                        f"There is no music {command.data[1]}, and the game would freeze. "
                        f"The last one is {SONGS - 1}"
                    )
            if asked and any(_END in command.data[1:] for command in block.commands):
                raise DataError(
                    "This choice has the number 255. After a question the game takes that for the "
                    "end of the event. Choose something else, or put the step before the question"
                )
            asked = asked or block.key in SKIPS_TO_END


def after(script: EventScript, spot: Spot | None) -> Spot:
    """Where a new step goes: after the chosen one, or at the end of the chosen part."""
    if spot is None:
        spot = (0,)
    part = min(spot[0], len(script.parts) - 1)
    if len(spot) == 1:
        return part, len(script.parts[part])
    return part, min(spot[1] + 1, len(script.parts[part]))


def insert(script: EventScript, spot: Spot | None, blocks: Sequence[Block]) -> Edit:
    """Put steps after the chosen one. A movement chosen in a group gets company there."""
    if spot and len(spot) == 3 and all(map(_moves, blocks)):
        block = script.block(spot)
        new = [command for each in blocks for command in each.commands]
        place = spot[2] + 1
        commands = (*block.commands[:place], *new, *block.commands[place:])
        spots = tuple((*spot[:2], place + i) for i in range(len(new)))
        return script.with_block(spot[:2], Block(commands, block.times)), spots
    part, index = after(script, spot)
    old = script.parts[part]
    result = script.with_part(part, (*old[:index], *blocks, *old[index:]))
    return result, tuple((part, index + i) for i in range(len(blocks)))


def change(script: EventScript, spot: Spot, command: Command) -> EventScript:
    block = script.block(spot)
    child = spot[2] if len(spot) == 3 else 0
    commands = (*block.commands[:child], command, *block.commands[child + 1 :])
    return script.with_block(spot[:2], Block(commands, block.times))


def set_times(script: EventScript, spot: Spot, times: int) -> EventScript:
    block = script.block(spot)
    alone = times == 1 and len(block.commands) == 1
    return script.with_block(spot[:2], Block(block.commands, None if alone else times))


def times_of(script: EventScript, spot: Spot) -> int:
    return script.block(spot).times or 1


def delete(script: EventScript, spots: Iterable[Spot]) -> EventScript:
    """Take steps away. Several of one group can go together."""
    chosen = set(spots)
    # The last part comes first, because deleting a question takes the part after it away.
    for number in reversed(range(len(script.parts))):
        kept = []
        for index, block in enumerate(script.parts[number]):
            if (number, index) in chosen:
                continue
            left = tuple(
                command
                for child, command in enumerate(block.commands)
                if (number, index, child) not in chosen
            )
            if left:
                kept.append(block if len(left) == len(block.commands) else Block(left, block.times))
        if len(kept) != len(script.parts[number]) or tuple(kept) != script.parts[number]:
            script = script.with_part(number, kept)
    return script


def copied(script: EventScript, spots: Iterable[Spot]) -> tuple[Block, ...]:
    """The chosen steps in their order. Those from inside a group become steps of their own."""
    whole = {spot for spot in spots if len(spot) == 2}
    result = []
    for spot in sorted(set(spots)):
        if len(spot) == 2:
            result.append(script.block(spot))
        elif len(spot) == 3 and spot[:2] not in whole:
            block = script.block(spot)
            alone = block.times == 1
            result.append(Block((script.command(spot),), None if alone else block.times))
    return tuple(result)


def may_move(script: EventScript, spots: Sequence[Spot], by: int) -> bool:
    return bool(_run_of(spots)) and _moved(script, spots, by) is not None


def move(script: EventScript, spots: Sequence[Spot], by: int) -> Edit:
    """Move neighbouring steps up or down, within their part or group."""
    result = _moved(script, spots, by) if _run_of(spots) else None
    if result is None:
        raise DataError("These steps cannot be moved there")
    return result


def _moved(script: EventScript, spots: Sequence[Spot], by: int) -> Edit | None:
    spots = sorted(spots)
    first, last = spots[0][-1], spots[-1][-1]
    inside = len(spots[0]) == 3
    block = script.block(spots[0]) if inside else None
    row = list(block.commands if inside else script.parts[spots[0][0]])
    if first + by < 0 or last + by >= len(row):
        return None
    held = row[first : last + 1]
    del row[first : last + 1]
    row[first + by : first + by] = held
    if inside:
        script = script.with_block(spots[0][:2], Block(tuple(row), block.times))
    else:
        script = script.with_part(spots[0][0], row)
    return script, tuple((*spot[:-1], spot[-1] + by) for spot in spots)


def _run_of(spots: Sequence[Spot]) -> bool:
    """Whether these are steps right below each other, in the same part or group."""
    spots = sorted(spots)
    if not spots or len(spots[0]) < 2 or len({(len(s), s[:-1]) for s in spots}) != 1:
        return False
    return spots[-1][-1] - spots[0][-1] == len(spots) - 1


def may_join(script: EventScript, spots: Sequence[Spot]) -> bool:
    """Whether steps can happen at the same time. The game can only do that with movement."""
    if len(spots) < 2 or not _run_of(spots) or len(spots[0]) != 2:
        return False
    return all(_moves(script.block(spot)) for spot in spots)


def join(script: EventScript, spots: Sequence[Spot]) -> Edit:
    """Let several movements happen at the same time."""
    if not may_join(script, spots):
        raise DataError("Only movements right below each other can happen at the same time")
    spots = sorted(spots)
    blocks = [script.block(spot) for spot in spots]
    times = {block.times or 1 for block in blocks}
    commands = tuple(command for block in blocks for command in block.commands)
    part, first, last = spots[0][0], spots[0][1], spots[-1][1]
    old = script.parts[part]
    group = Block(commands, times.pop() if len(times) == 1 else 1)
    return script.with_part(part, (*old[:first], group, *old[last + 1 :])), ((part, first),)


def split(script: EventScript, spot: Spot) -> Edit:
    """Let what a group does happen one after the other."""
    block, (part, index) = script.block(spot), spot[:2]
    times = None if block.times in (None, 1) else block.times
    blocks = tuple(Block((command,), times) for command in block.commands)
    spots = tuple((part, index + i) for i in range(len(blocks)))
    return script.with_block((part, index), *blocks), spots


def _moves(block: Block) -> bool:
    return all(command.key == "action" for command in block.commands)


def everyone_once(block: Block) -> bool:
    """Whether nobody is moved twice in a group. The game would do both in one step."""
    who = [command.data[0] >> 4 for command in block.commands if command.key == "action"]
    return len(set(who)) == len(who)
