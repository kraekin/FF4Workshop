"""Where the party and the characters walk during an event, for drawing it on the map.

One movement is always one tile, however fast someone is. A jump is two tiles to the left or
right, or none for someone who looks up or down. Whoever has two movements at the same time
only makes the last one. All of this was measured by running the game's code.
"""

from dataclasses import dataclass

from ff4workshop.codecs.script import Command
from ff4workshop.model.branches import skipped
from ff4workshop.model.maps import EventTrigger, Npc, Source, world_of
from ff4workshop.model.scripts import Block, EventScript, Spot
from ff4workshop.services.events import Events
from ff4workshop.services.routes import beside
from ff4workshop.services.step_fields import place_of
from ff4workshop.services.step_flow import map_after
from ff4workshop.services.step_text import PARTY

_WAYS = ((0, -1), (1, 0), (0, 1), (-1, 0))
_WALKS, _TURNS = range(4), range(4, 8)
_JUMP = 9
_JUMPS = {1: 2, 3: -2}
Tile = tuple[int, int]


@dataclass(frozen=True)
class Walk:
    who: int
    """The place in the map's list of characters, or PARTY."""
    before: tuple[Tile, ...]
    """The tiles from the start of the event up to the chosen step."""
    now: tuple[Tile, ...]
    """The tiles of the chosen step, beginning with the one it starts on."""


@dataclass
class _Someone:
    trail: list[Tile]
    facing: int

    def do(self, what: int, party: bool) -> None:
        x, y = self.trail[-1]
        if what in _WALKS:
            self.facing = what
            dx, dy = _WAYS[what]
            self.trail.append((x + dx, y + dy))
        elif what in _TURNS:
            self.facing = what - _TURNS[0]
        elif what == _JUMP and not party and self.facing in _JUMPS:
            self.trail.append((x + _JUMPS[self.facing], y))

    def copy(self) -> "_Someone":
        return _Someone([*self.trail], self.facing)


_Stage = dict[int, _Someone]


def walks(
    events: Events, script: EventScript, number: int, item: Source | None, spot: Spot
) -> list[Walk]:
    """The walks in a step, if it happens on the map where the event starts or one it leads to."""
    if len(spot) < 2:
        return []
    here: int | None = number
    stage = _enter(events, number, item)
    for part, blocks in enumerate(script.parts):
        asked = here, {who: someone.copy() for who, someone in stage.items()}
        passed = skipped(blocks, spot[1]) if part == spot[0] else ()
        for index, block in enumerate(blocks):
            if index in passed:
                continue
            if (part, index) == spot[:2]:
                chosen = [block.commands[spot[2]]] if len(spot) == 3 else block.commands
                return _chosen(stage, block, chosen)
            _run(stage, block)
            for command in block.commands:
                if command.key == "dialogYesNo":
                    asked = here, {who: someone.copy() for who, someone in stage.items()}
                new = map_after(command, here, events.maps)
                if command.key == "map" or new != here:
                    stage = _arrive(events, command, new)
                here = new
        here, stage = asked
    return []


def _chosen(stage: _Stage, block: Block, chosen: tuple[Command, ...] | list[Command]) -> list[Walk]:
    movers = dict.fromkeys(c.data[0] >> 4 for c in chosen if c.key == "action")
    before = {who: len(stage[who].trail) for who in movers if who in stage}
    _run(stage, block)
    return [
        Walk(who, tuple(stage[who].trail[:count]), tuple(stage[who].trail[count - 1 :]))
        for who, count in before.items()
    ]


def _run(stage: _Stage, block: Block) -> None:
    turn = {c.data[0] >> 4: c.data[0] & 15 for c in block.commands if c.key == "action"}
    for _ in range(block.times or 1):
        for who, what in turn.items():
            if who in stage:
                stage[who].do(what, who == PARTY)


def _people(events: Events, number: int) -> _Stage:
    if world_of(number) is not None:
        return {}
    npcs = events.maps.characters(number)
    return {i: _Someone([(npc.x, npc.y)], npc.facing.value) for i, npc in enumerate(npcs[:PARTY])}


def _enter(events: Events, number: int, item: Source | None) -> _Stage:
    stage = _people(events, number)
    if isinstance(item, EventTrigger):
        stage[PARTY] = _Someone([(item.x, item.y)], 2)
    elif isinstance(item, Npc):
        others = {(npc.x, npc.y) for npc in events.maps.characters(number)}
        x, y, facing = beside(events.maps, events.maps.get(number), item.x, item.y, others)
        stage[PARTY] = _Someone([(x, y)], facing.value)
    return stage


def _arrive(events: Events, command: Command, number: int | None) -> _Stage:
    """Everybody on another map is where the map puts them."""
    if number is None:
        return {}
    stage = _people(events, number)
    place = place_of(command.data) if command.key == "map" else None
    if place:
        stage[PARTY] = _Someone([place[1:]], command.data[2] >> 6)
    return stage
