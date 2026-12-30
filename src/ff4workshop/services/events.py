"""What can happen on a map: who runs which event, and what the events do."""

from dataclasses import dataclass, field

from ff4workshop.codecs.script import Command, ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.maps import EventTrigger, GameMap, GameTrigger, Npc, Source, world_of
from ff4workshop.model.scripts import (
    HALF,
    LAST_EVENT,
    Choice,
    EventScript,
    Spot,
    event_place,
    read_choices,
    split_lines,
)
from ff4workshop.services.details import title_of
from ff4workshop.services.game_triggers import GAME_TRIGGERS, triggers_of
from ff4workshop.services.maps import Maps
from ff4workshop.services.step_flow import FIRST_WORLD, event_of, flow
from ff4workshop.services.step_text import Step, StepText

_EMPTY = b"\xff"
_ROOM_ONLY = {
    "battle", "dialogYesNo", "door", "eventDialog", "inn", "itemSelect", "mapDialog", "npcDialog",
}  # fmt: skip


@dataclass(frozen=True)
class Clause:
    """An event, and the switches that must be right for it to run."""

    event: int
    event_name: str
    conditions: tuple[tuple[int, bool], ...]
    text: str


@dataclass(frozen=True)
class Script:
    name: str
    source: Source | None
    """None for an event that the game runs by itself."""
    clauses: tuple[Clause, ...]
    lines: tuple[int, ...] = field(default=())
    """The lines of this map that an NPC can say."""


class Events:
    def __init__(self, maps: Maps) -> None:
        self.maps = self._maps = maps
        self._session = maps.session
        self.labels = maps.labels
        self._text = StepText(maps)
        self.codec = ScriptCodec(self._session.schema, "event")
        self._read: dict[int, tuple[bytes, EventScript | DataError]] = {}

    # What runs on a map

    def on_map(self, game_map: GameMap) -> list[Script]:
        result = []
        for item in game_map.objects:
            if isinstance(item, EventTrigger):
                result.append(self.script_of(item))
            elif isinstance(item, Npc) and self._session.entries("npcScript")[item.number]:
                result.append(self.script_of(item))
        return result

    def by_the_game(self, number: int) -> list[Script]:
        """What the program itself runs on a map."""
        return [self.script_of(trigger) for trigger in triggers_of(number)]

    def trigger_with(self, event: int) -> GameTrigger | None:
        """The trigger script that the program runs by itself for an event."""
        scripts = self._session.entries("triggerScript")
        found = (
            i for i in GAME_TRIGGERS if any(c.event == event for c in read_choices(scripts[i]))
        )
        first = next(found, None)
        return None if first is None else GameTrigger(first)

    def script_of(self, item: Source) -> Script:
        """What a trigger or character runs."""
        if isinstance(item, EventTrigger | GameTrigger):
            data, lines = self._session.entries("triggerScript")[item.script], ()
        else:
            data, lines = split_lines(self._session.entries("npcScript")[item.number])
        clauses = tuple(map(self.clause, read_choices(data)))
        known = GAME_TRIGGERS[item.script].name if isinstance(item, GameTrigger) else None
        return Script(known or title_of(self._maps, item), item, clauses, lines)

    def script_alone(self, event: int) -> Script:
        """An event by itself, such as one that the program runs."""
        return Script(self.name(event), None, (self.clause(Choice(event)),))

    def line_numbers(self, who: int) -> tuple[int, ...]:
        """The lines of the map that a character can say. They follow its last event."""
        return split_lines(self._session.entries("npcScript")[who])[1]

    def clause(self, choice: Choice) -> Clause:
        tests = [
            f"{self.labels.switch(switch)} is {'on' if on else 'off'}"
            for switch, on in choice.conditions
        ]
        text = f"When {' and '.join(tests)}" if tests else "Otherwise"
        return Clause(choice.event, self.name(choice.event), choice.conditions, text)

    @staticmethod
    def choices_in(data: bytes) -> tuple[Choice, ...]:
        """The choices in a trigger or talk script."""
        return read_choices(split_lines(data)[0])

    # Events

    def data(self, event: int) -> bytes:
        table, index = event_place(event)
        return self._session.entries(table)[index]

    def script(self, event: int) -> EventScript:
        """An event in a form that can be edited."""
        data = self.data(event)
        known = self._read.get(event)
        if known is None or known[0] != data:
            try:
                script: EventScript | DataError = EventScript.parse(self.codec, data)
            except DataError as error:
                script = error
            known = self._read[event] = data, script
        if isinstance(known[1], DataError):
            raise known[1]
        return known[1]

    @property
    def numbers(self) -> list[int]:
        """Every event but the free ones from 256 on, which need the 2 MB ROM.

        A new event has a name before it has any steps.
        """
        more, names = self._session.entries("moreEvents"), self._session.entries("eventNames")
        used = [i for i in range(HALF, LAST_EVENT + 1) if more[i - HALF] != _EMPTY or names[i]]
        return [*range(1, HALF - 1), *used]

    def commands(self, event: int, *, everything: bool = False) -> list[Command]:
        """The commands of an event. Those after the answer "no" are only added if asked for."""
        try:
            parts = self.script(event).parts
        except DataError:
            return []
        parts = parts if everything else parts[:1]
        return [command for part in parts for block in part for command in block.commands]

    def flow(self, event: int, number: int | None) -> list[tuple[Spot, Command, int | None]]:
        """Every command, with the map where it happens if the event starts on a map."""
        try:
            return list(flow(self.script(event), number, self._maps))
        except DataError:
            return []

    def name(self, event: int) -> str:
        return self.labels.event(event)

    def needs_room(self, event: int, inside: frozenset[int] = frozenset()) -> bool:
        """Whether an event cannot start on a world map.

        The window for text overwrites the picture of a world map, and after a battle the game
        always loads a room. Both work once the event has moved the party into one.
        """
        for command in self.commands(event) if event and event not in inside else ():
            if command.key == "runEvent" and self.needs_room(
                event_of(command.data), inside | {event}
            ):
                return True
            if command.key in _ROOM_ONLY:
                return True
            if command.key == "map" and command.data[1] < FIRST_WORLD:
                return False
        return False

    def said_line(self, event: int) -> int | None:
        """The line of the map that an event says, if that is all it does."""
        commands = self.commands(event)
        only = len(commands) == 1 and commands[0].key == "mapDialog"
        return commands[0].data[1] if only else None

    def choices(self, map_number: int, *, lines: bool) -> tuple[list[str], list[int]]:
        """The events that anything can run, by name. The first one does nothing.

        lines includes the ones that only say a line of the map, by what they say.
        """
        names, values = ["Nothing"], [0]
        said = self.map_lines(map_number)
        world = world_of(map_number) is not None
        for event in self.numbers:
            if world and self.needs_room(event):
                continue
            commands = self.commands(event, everything=True)
            if any(command.key == "npcDialog" for command in commands):
                continue
            line = self.said_line(event)
            if line is not None and (not lines or line >= len(said)):
                continue
            names.append(self.name(event) if line is None else f"Says: {said[line]}")
            values.append(event)
        return names, values

    def all_choices(self, map_number: int) -> tuple[list[str], list[int]]:
        """Every event by name. Those that only say a line of the map are named after it."""
        names, values = ["Nothing"], [0]
        said = self.map_lines(map_number)
        for event in self.numbers:
            line = self.said_line(event)
            if line is not None and line >= len(said):
                continue
            names.append(self.name(event) if line is None else f"Says: {said[line]}")
            values.append(event)
        return names, values

    # Steps

    def steps(
        self, event: int, game_map: GameMap | None, lines: tuple[int, ...] = ()
    ) -> tuple[Step, ...]:
        """Describe an event. The lines are what the character who runs it can say."""
        try:
            script = self.script(event)
        except DataError as error:
            return (Step(str(error), data=self.data(event)),)
        return self._text.steps(script, game_map.number if game_map else None, lines)

    def step_text(self, command: Command, number: int | None) -> str:
        return self._text.text(command, number)

    def map_lines(self, map_number: int) -> list[str]:
        """The map's own dialogue, which its characters can say. World maps have none."""
        return self._text.map_lines(map_number)

    def map_text(self, map_number: int, line: int) -> str:
        """A line from the map's own dialogue."""
        return self._text.map_text(map_number, line)

    def shown_text(self, table: str, index: int) -> str:
        """A text of the event dialogue on one line."""
        return self._text.clean(self.labels.of(table, index))
