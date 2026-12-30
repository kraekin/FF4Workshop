"""Story points: how far the player has come when a test starts.

A story point is a list of events in the order they happen. Running their switch, party and
item commands gives the same result as playing to that point, except for chests and shops.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from importlib import resources

from ff4workshop.codecs.script import Command
from ff4workshop.errors import DataError
from ff4workshop.model.branches import taken
from ff4workshop.model.maps import GameMap
from ff4workshop.services.events import Clause, Events, Script
from ff4workshop.services.extra_checks import DEEPEST
from ff4workshop.services.extra_text import (
    ADD,
    AT_LEAST,
    EXACTLY,
    GP,
    ITEM,
    MEMBER,
    NOT,
    SET,
    SWITCH,
    gp_of,
    person,
)
from ff4workshop.services.game_state import GameState
from ff4workshop.services.maps import Maps
from ff4workshop.services.step_flow import event_of

_FIRST_WORLD = 0xFB


@dataclass(frozen=True)
class StoryPoint:
    name: str
    level: int
    events: tuple[tuple[int, int], ...]
    """Every event so far, each with the map it starts on."""
    before: tuple[int, int]
    """The map and event that come next. The party starts beside it."""
    note: str = ""


def load_points() -> tuple[StoryPoint, ...]:
    text = resources.files("ff4workshop.data").joinpath("story_points.json").read_text("utf-8")
    events: list[tuple[int, int]] = []
    points = []
    for item in json.loads(text)["points"]:
        events += [(number, int(event, 16)) for number, event in item["events"]]
        number, event = item["before"]
        points.append(
            StoryPoint(
                item["name"],
                item["level"],
                tuple(events),
                (number, int(event, 16)),
                item.get("note", ""),
            )
        )
    return tuple(points)


def matches(state: GameState, clause: Clause) -> bool:
    return all(state.switch(number) == on for number, on in clause.conditions)


def chosen_clause(state: GameState, script: Script) -> Clause | None:
    """The clause the game would run: the first one whose switches are right."""
    return next((clause for clause in script.clauses if matches(state, clause)), None)


def holds(state: GameState, data: bytes) -> bool:
    """What an "if" would find. A chance comes true if it is at least one half."""
    kind, value = data[2] & ~NOT, data[3]
    if kind == SWITCH:
        yes = state.switch(value)
    elif kind == ITEM:
        yes = value in state.items
    elif kind == GP:
        yes = state.gp >= gp_of(data) * 100
    elif kind == MEMBER:
        yes = value in map(person, state.party)
    elif kind == AT_LEAST:
        yes = state.counter(value) >= data[4]
    elif kind == EXACTLY:
        yes = state.counter(value) == data[4]
    else:
        yes = value >= 50
    return yes != bool(data[2] & NOT)


class Story:
    def __init__(self, maps: Maps, events: Events) -> None:
        self._maps = maps
        self._events = events

    @cached_property
    def points(self) -> tuple[StoryPoint, ...]:
        return load_points()

    def state_at(self, point: StoryPoint) -> GameState:
        """The party, items and switches at a story point. Not placed on a map yet."""
        state = GameState.new_game(self._maps.session)
        state.join(1)
        for number, event in point.events:
            self.run(state, event, self._maps.get(number))
        state.raise_to_level(point.level)
        state.gp = max(state.gp, point.level * 500)
        state.set_leader()
        # Cure2, Life, Ether1, Heal and Tent, so that a test party can keep going.
        for item in (0xCF, 0xD4, 0xD1, 0xDD, 0xE2):
            state.give_item(item, 20)
        return state

    def run(self, state: GameState, event: int, game_map: GameMap | None) -> None:
        """Apply what an event changes for good."""
        high = game_map.high_npcs if game_map else state.high_npcs
        for command in self._steps(state, event):
            data = command.data
            if command.key == "map":
                if data[1] < _FIRST_WORLD:
                    high = self._maps.get(data[1] + (256 if data[4] & 0x80 else 0)).high_npcs
                else:
                    high = high or data[1] > _FIRST_WORLD
            elif command.key == "switch":
                on = not data[0] & 1
                if data[0] & 4:
                    state.show_npc(data[1] + (256 if high else 0), on)
                else:
                    state.set_switch(data[1], on)
            elif command.key == "characterParty":
                (state.join if data[0] == 0xE7 else state.leave)(data[1])
            elif command.key == "item":
                (state.give_item if data[0] == 0xE0 else state.take_item)(data[1])
            elif command.key == "spell":
                state.give_spell(data[1], data[2])
            elif command.key == "gp":
                state.gp += data[1] * (100 if data[0] == 0xE5 else -100)
            elif command.key == "counter":
                now, amount = state.counter(data[3]), data[4]
                value = {SET: amount, ADD: now + amount}.get(data[2], now - amount)
                state.set_counter(data[3], value)
            elif command.key == "characterGraphics":
                state.lead_with(data[1])
        state.high_npcs = high

    def _steps(self, state: GameState, event: int, depth: int = 0) -> Iterator[Command]:
        """What runs, one by one, because a step can decide about the ones after it."""
        try:
            part = self._events.script(event).parts[0]
            for command in taken(part, lambda command: holds(state, command.data)):
                if command.key != "runEvent":
                    yield command
                elif depth < DEEPEST:
                    yield from self._steps(state, event_of(command.data), depth + 1)
        except DataError:
            return

    def find(self, number: int, event: int) -> tuple[Script, Clause]:
        """The first thing on a map that can run an event."""
        for script in self._events.on_map(self._maps.get(number)):
            for clause in script.clauses:
                if clause.event == event:
                    return script, clause
        raise DataError(f"Nothing on map {number} runs event {event}")
