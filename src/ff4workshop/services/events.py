"""Reading event scripts as plain sentences. Editing them comes in a later milestone."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ff4workshop.codecs.script import Command, ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.maps import EventTrigger, GameMap, Npc, is_high, world_of
from ff4workshop.model.texts import TextRef
from ff4workshop.services.details import title_of
from ff4workshop.services.maps import WORLDS, Maps
from ff4workshop.services.text_codes import CONTROL_CODES
from ff4workshop.services.verify import split_strings

_EVENT = 0xFF
_SWITCH_ON = 0xFE
_HALF = 256
_PARTY = 12
_FIRST_WORLD = 0xFB
"""Map numbers from here on mean a world map, or the way back."""
_ROOM_ONLY = {
    "battle", "dialogYesNo", "door", "eventDialog", "inn", "itemSelect", "mapDialog", "npcDialog",
}  # fmt: skip

_ACTIONS = (
    "walks up", "walks right", "walks down", "walks left",
    "faces up", "faces right", "faces down", "faces left", "appears or disappears",
)  # fmt: skip
_SIMPLE = {
    "bigChocobo": "The big chocobo appears",
    "command_D6": "Unknown command",
    "door": "Open the door",
    "moon": "Fly to or from the moon",
    "namingway": "Namingway renames a character",
    "screenBlur": "Blur the screen",
    "screenFade": "Fade the screen out, or back in",
    "screenFlash": "Flash the screen",
    "screenShake": "Shake the screen",
    "songFade": "Fade the music out, or back in",
    "speed": "Turn fast movement on or off",
    "end": "End",
}


@dataclass(frozen=True)
class Step:
    """One line of a script."""

    text: str
    kind: str = ""
    data: bytes = b""
    children: tuple["Step", ...] = ()
    npc: int | None = None
    """The position in the map's NPC list of the character this step moves."""
    says: TextRef | None = None
    """The text this step shows."""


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
    source: EventTrigger | Npc
    clauses: tuple[Clause, ...]
    lines: tuple[int, ...] = field(default=())
    """The lines of this map that an NPC can say."""


class Events:
    def __init__(self, maps: Maps) -> None:
        self.maps = self._maps = maps
        self._session = maps.session
        self.labels = maps.labels
        self._line_numbers: tuple[int, ...] = ()
        self._codec = ScriptCodec(self._session.schema, "event")
        self._describe: dict[str, Callable[[bytes, GameMap], str]] = {
            "battle": self._battle,
            "characterGraphics": lambda d, m: f"Change the leader's look to number {d[1]}",
            "characterHP": lambda d, m: f"Restore {_amount(d[1])} HP to everyone",
            "characterMP": lambda d, m: f"Restore {_amount(d[1])} MP to everyone",
            "characterParty": self._party,
            "characterStatus": lambda d, m: "Change the party's status",
            "cinematic": lambda d, m: f"Play cutscene {d[1]}",
            "eventDialog": self._dialogue,
            "dialogYesNo": lambda d, m: f"Ask: {self._event_text(d[1] + _HALF)}",
            "gp": lambda d, m: f"{'Give' if d[0] == 0xE5 else 'Take'} {d[1] * 100:,} GP",
            "inn": self._inn,
            "item": self._item,
            "itemSelect": lambda d, m: f"Ask the player for {self.labels.item(d[1])}",
            "map": self._map_change,
            "mapDialog": lambda d, m: f"Say: {self.map_text(m.number, d[1])}",
            "npcDialog": self._npc_line,
            "screenTint": lambda d, m: "Turn the screen tint on or off",
            "shop": lambda d, m: f"Open shop {d[1]}",
            "song": lambda d, m: f"Play music: {self.labels.song(d[1])}",
            "soundEffect": lambda d, m: f"Play sound {d[1]}",
            "spell": lambda d, m: f"Teach {self.labels.of('spellNames', d[2])}",
            "switch": self._switch,
            "unknownFC": lambda d, m: "Unknown command",
            "wait": lambda d, m: f"Wait {d[1]}",
        }

    # What runs on a map

    def on_map(self, game_map: GameMap) -> list[Script]:
        result = []
        for item in game_map.objects:
            if isinstance(item, EventTrigger):
                data = self._session.entries("triggerScript")[item.script]
                name = self.labels.of("triggerScript", item.script)
                result.append(Script(name, item, self._clauses(data)))
            elif isinstance(item, Npc):
                data = self._session.entries("npcScript")[item.number]
                if data:
                    result.append(self._npc_script(item, data, game_map))
        return result

    def line_numbers(self, who: int) -> tuple[int, ...]:
        """The lines of the map that a character can say. They follow its last event."""
        data = self._session.entries("npcScript")[who]
        return tuple(data[data.rfind(_EVENT) + 2 :])

    def _npc_script(self, npc: Npc, data: bytes, game_map: GameMap) -> Script:
        """An NPC's script ends with the numbers of the lines it can say."""
        lines = self.line_numbers(npc.number)
        body = data[: len(data) - len(lines)]
        return Script(title_of(self._maps, npc), npc, self._clauses(body), lines)

    def _clauses(self, data: bytes) -> tuple[Clause, ...]:
        result = []
        conditions: list[tuple[int, bool]] = []
        at = 0
        while at < len(data):
            value = data[at]
            if value in (_EVENT, _SWITCH_ON) and at + 1 >= len(data):
                break
            if value == _EVENT:
                result.append(self._clause(data[at + 1], tuple(conditions)))
                conditions = []
                at += 2
            elif value == _SWITCH_ON:
                conditions.append((data[at + 1], True))
                at += 2
            else:
                conditions.append((value, False))
                at += 1
        return tuple(result)

    def _clause(self, event: int, conditions: tuple[tuple[int, bool], ...]) -> Clause:
        tests = [
            f"{self.labels.switch(switch)} is {'on' if on else 'off'}" for switch, on in conditions
        ]
        text = f"When {' and '.join(tests)}" if tests else "Otherwise"
        return Clause(event, self.name(event), conditions, text)

    # Steps

    def commands(self, event: int) -> list[Command]:
        """The commands of an event, up to its first end."""
        commands = self._codec.decode(self._session.entries("eventScript")[event])
        end = next((i for i, c in enumerate(commands) if c.key == "end"), len(commands))
        return commands[:end]

    def name(self, event: int) -> str:
        return self.labels.of("eventScript", event)

    def needs_room(self, event: int) -> bool:
        """Whether an event cannot start on a world map.

        The window for text overwrites the picture of a world map, and after a battle the game
        always loads a room. Both work once the event has moved the party into one.
        """
        for command in self.commands(event) if event else ():
            if command.key in _ROOM_ONLY:
                return True
            if command.key == "map" and command.data[1] < _FIRST_WORLD:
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
        for event in range(1, _EVENT):
            if world and self.needs_room(event):
                continue
            if any(command.key == "npcDialog" for command in self.commands(event)):
                continue
            line = self.said_line(event)
            if line is not None and (not lines or line >= len(said)):
                continue
            names.append(self.name(event) if line is None else f"Says: {said[line]}")
            values.append(event)
        return names, values

    def steps(self, event: int, game_map: GameMap, lines: tuple[int, ...] = ()) -> tuple[Step, ...]:
        """Describe an event. The lines are what the character who runs it can say."""
        self._line_numbers = lines
        data = self._session.entries("eventScript")[event]
        # Bytes after the end belong to nothing.
        try:
            commands = self._codec.decode(data)
        except DataError as error:
            return (Step(str(error), data=data),)
        end = next((i for i, c in enumerate(commands) if c.key == "end"), len(commands) - 1)
        return tuple(self._group(commands[: end + 1], game_map))

    def _group(self, commands: list[Command], game_map: GameMap) -> list[Step]:
        """Put the steps a repeat covers inside it."""
        result = []
        at = 0
        same_map = True
        while at < len(commands):
            command = commands[at]
            at += 1
            if command.key != "repeat":
                result.append(self._step(command, game_map, same_map))
                same_map = same_map and command.key != "map"
                continue
            times, left = command.data[1], command.data[2]
            inside = []
            while at < len(commands) and left > 0:
                inside.append(self._step(commands[at], game_map, same_map))
                left -= len(commands[at].data)
                at += 1
            text = "Together" if times == 1 else f"Together, {times} times"
            result.append(Step(text, "repeat", command.data, tuple(inside)))
        return result

    def _step(self, command: Command, game_map: GameMap, same_map: bool) -> Step:
        if command.key == "action":
            return self._action(command, game_map, same_map)
        text = _SIMPLE.get(command.key)
        if text is None:
            text = self._describe[command.key](command.data, game_map)
        says = self._text_of(command, game_map, same_map)
        return Step(text, command.key, command.data, says=says)

    def _text_of(self, command: Command, game_map: GameMap, same_map: bool) -> TextRef | None:
        """The text that a command shows, if it can be told."""
        data = command.data
        if command.key == "eventDialog" and data[0] == 0xF6:
            return TextRef("eventDialog2", data[1])
        if command.key in ("eventDialog", "dialogYesNo"):
            second = command.key == "dialogYesNo" or data[0] == 0xF1
            return TextRef("eventDialog1", data[1] + (_HALF if second else 0))
        line = data[1] if command.key == "mapDialog" else None
        if command.key == "npcDialog" and data[1] < len(self._line_numbers):
            line = self._line_numbers[data[1]]
        found = same_map and line is not None and line < len(self.map_lines(game_map.number))
        return TextRef("mapDialog", game_map.number, line) if found else None

    def _action(self, command: Command, game_map: GameMap, same_map: bool) -> Step:
        who, what = command.data[0] >> 4, command.data[0] & 15
        action = _ACTIONS[what] if what < len(_ACTIONS) else f"does special action {what}"
        if who == _PARTY:
            return Step(f"The party {action}", "action", command.data)
        name = f"Character {who + 1}"
        npcs = [item for item in game_map.objects if isinstance(item, Npc)]
        if same_map and who < len(npcs):
            name = self.labels.npc(npcs[who].number)
            return Step(f"{name} {action}", "action", command.data, npc=who)
        return Step(f"{name} {action}", "action", command.data)

    def _battle(self, data: bytes, game_map: GameMap) -> str:
        number = data[1] + (_HALF if is_high(game_map.number) else 0)
        return f"Fight {self.labels.battle(number)}"

    def _party(self, data: bytes, game_map: GameMap) -> str:
        who = self.labels.of("CharInitEquip", data[1] - 1)
        return f"{who} joins the party" if data[0] == 0xE7 else f"{who} leaves the party"

    def _item(self, data: bytes, game_map: GameMap) -> str:
        return f"{'Give' if data[0] == 0xE0 else 'Take'} {self.labels.item(data[1])}"

    def _inn(self, data: bytes, game_map: GameMap) -> str:
        prices = self._session.schema.scripts["event"]["commands"]["inn"]["layout"]["price"]
        return f"Stay at the inn for {self.labels.of(prices['stringTable'], data[1])}"

    def _switch(self, data: bytes, game_map: GameMap) -> str:
        on = not data[0] & 1
        if data[0] & 4:
            number = data[1] + (_HALF if game_map.high_npcs else 0)
            return f"{'Show' if on else 'Hide'} {self.labels.npc(number)}"
        return f"Turn {'on' if on else 'off'}: {self.labels.switch(data[1])}"

    def _map_change(self, data: bytes, game_map: GameMap) -> str:
        if data[1] >= _FIRST_WORLD:
            world = data[1] - _FIRST_WORLD
            name = WORLDS[world] if world < len(WORLDS) else "the previous map"
            return f"Go to {name} at {data[2]}, {data[3]}"
        number = data[1] + (_HALF if data[4] & 0x80 else 0)
        name = self._maps.name(number) if number < self._maps.count else f"map {number}"
        return f"Go to {name} at {data[2] & 0x3F}, {data[3]}"

    # Dialogue

    def _dialogue(self, data: bytes, game_map: GameMap) -> str:
        if data[0] == 0xF6:
            return f"Say: {self._clean(self.labels.of('eventDialog2', data[1]))}"
        return f"Say: {self._event_text(data[1] + (_HALF if data[0] == 0xF1 else 0))}"

    def _npc_line(self, data: bytes, game_map: GameMap) -> str:
        if data[1] < len(self._line_numbers):
            return f"Say: {self.map_text(game_map.number, self._line_numbers[data[1]])}"
        return f"Say the character's line {data[1] + 1}"

    def _event_text(self, number: int) -> str:
        return self._clean(self.labels.of("eventDialog1", number))

    def map_lines(self, map_number: int) -> list[str]:
        """The map's own dialogue, which its characters can say. World maps have none."""
        if world_of(map_number) is not None:
            return []
        data = self._session.entries("mapDialog")[map_number]
        return [self._clean(line) for line in split_strings(self.labels.dialogue_codec, data)]

    def map_text(self, map_number: int, line: int) -> str:
        """A line from the map's own dialogue."""
        lines = self.map_lines(map_number)
        return lines[line] if line < len(lines) else f"(line {line + 1} is missing)"

    def _clean(self, text: str) -> str:
        """Show dialogue on one line, with names instead of codes."""
        text = re.sub(
            r"\{char(\d+)\}", lambda m: self.labels.of("characterNames", int(m.group(1))), text
        )
        text = CONTROL_CODES.sub(" ", text)
        return " ".join(text.split())


def _amount(value: int) -> str:
    return "all" if value == 254 else str(value * 10)
