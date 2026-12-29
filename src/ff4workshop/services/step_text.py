"""Describing the steps of an event as plain sentences."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from ff4workshop.codecs.script import Command
from ff4workshop.model.maps import FIRST_WORLD_MAP, WORLD_COUNT, Npc, is_high, world_of
from ff4workshop.model.scripts import ENDLESS_SOUNDS, HALF, SILENCE, EventScript, Spot
from ff4workshop.model.texts import TextRef
from ff4workshop.services.cutscenes.names import title as cutscene_title
from ff4workshop.services.maps import WORLDS, Maps
from ff4workshop.services.text_codes import CONTROL_CODES
from ff4workshop.services.verify import split_strings

PARTY = 12
FIRST_WORLD = 0xFB
"""Map numbers from here on mean a world map."""
_LEAVES_THE_MAP = (0x0A, 0x0B)
"""Cutscenes that take the party back to where it came from."""

ACTIONS = (
    "walks up", "walks right", "walks down", "walks left",
    "faces up", "faces right", "faces down", "faces left", "appears or disappears",
    "jumps two tiles left or right", "spins around", "jumps and spins around",
    "holds a hand up high", "raises a hand", "looks down", "lies on the ground",
)  # fmt: skip
"""What a character can do. The last four only have pictures for the main characters."""
PARTY_ACTIONS = (
    *ACTIONS[:8], "disappears", "appears", *ACTIONS[12:],
    "stops or starts turning while walking", "starts or stops spinning around",
)  # fmt: skip
_SIMPLE = {
    "bigChocobo": "Open the big chocobo's storage",
    "command_D6": "Jolt the screen",
    "door": "Open the secret door next to the party",
    "moon": "Fly to or from the moon",
    "namingway": "Namingway renames a character",
    "screenBlur": "Blur the screen",
    "screenFade": "Fade the screen out, or back in",
    "screenFlash": "Flash the screen",
    "screenShake": "Start or stop shaking the screen",
    "songFade": "Fade the music out",
    "speed": "Start or stop moving fast",
    "end": "End",
}
_ANSWER_NO = 'If the answer is "no"'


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
    spot: Spot | None = None
    """Where it is in the event. A heading only has the number of its part."""
    map: int | None = None
    """The map where it happens, if that can be told."""


def map_after(command: Command, number: int | None, maps: Maps) -> int | None:
    """The map after a step, starting from the one before it."""
    data = command.data
    if command.key == "cinematic" and data[1] in _LEAVES_THE_MAP:
        return None
    if command.key != "map":
        return number
    if data[1] >= FIRST_WORLD:
        world = data[1] - FIRST_WORLD
        return FIRST_WORLD_MAP + world if world < WORLD_COUNT else None
    target = data[1] + (HALF if data[4] & 0x80 else 0)
    return target if maps.exists(target) else None


def flow(
    script: EventScript, number: int | None, maps: Maps
) -> Iterator[tuple[Spot, Command, int | None]]:
    """Every command with its place in the event and the map where it happens."""
    for part, blocks in enumerate(script.parts):
        asked_on = number
        for index, block in enumerate(blocks):
            for child, command in enumerate(block.commands):
                spot = (part, index) if block.times is None else (part, index, child)
                yield spot, command, number
                if command.key == "dialogYesNo":
                    asked_on = number
                number = map_after(command, number, maps)
        number = asked_on


class StepText:
    def __init__(self, maps: Maps) -> None:
        self._maps = maps
        self._session = maps.session
        self.labels = maps.labels
        self._lines: tuple[int, ...] = ()
        self._npcs: dict[int, list[Npc]] = {}
        self._map_lines: dict[int, tuple[bytes, list[str]]] = {}
        self._describe: dict[str, Callable[[bytes, int | None], str]] = {
            "action": lambda d, m: self._action(d, m)[0],
            "battle": self._battle,
            "characterGraphics": lambda d, m: f"Walk around as {self._member(d[1])}",
            "characterHP": lambda d, m: f"Restore {_amount(d[1])} HP to everyone",
            "characterMP": lambda d, m: f"Restore {_amount(d[1])} MP to everyone",
            "characterParty": self._party,
            "characterStatus": self._status,
            "cinematic": lambda d, m: f"Play cutscene: {cutscene_title(self._session, d[1])}",
            "eventDialog": self._dialogue,
            "dialogYesNo": lambda d, m: f"Ask yes or no: {self._event_text(d[1] + HALF)}",
            "gp": lambda d, m: f"{'Give' if d[0] == 0xE5 else 'Take'} {d[1] * 100:,} GP",
            "inn": self._inn,
            "item": self._item,
            "itemSelect": lambda d, m: f"Ask the player for {self.labels.item(d[1])}",
            "map": self._map_change,
            "mapDialog": self._map_line,
            "npcDialog": self._npc_line,
            "screenTint": lambda d, m: tint_name(d[1]),
            "shop": lambda d, m: f"Open {self.labels.of('shopProperties', d[1])}",
            "song": lambda d, m: f"Play music: {self.labels.song(d[1])}",
            "soundEffect": lambda d, m: self._sound(d[1]),
            "spell": self._spell,
            "switch": self._switch,
            "unknownFC": lambda d, m: "Unknown command, which would crash the game",
            "wait": lambda d, m: f"Wait {seconds(d[1])}",
        }

    def steps(
        self, script: EventScript, number: int | None, lines: tuple[int, ...] = ()
    ) -> tuple[Step, ...]:
        """Describe an event. The lines are what the character who runs it can say."""
        self._lines, self._npcs = lines, {}
        found: dict[Spot, Step] = {}
        for spot, command, place in flow(script, number, self._maps):
            found[spot] = self._step(command, spot, place)
        result: list[Step] = []
        for part, blocks in enumerate(script.parts):
            steps = [
                found[part, index] if block.times is None
                else self._repeat(block.times, block.data, (part, index), tuple(
                    found[part, index, child] for child in range(len(block.commands))
                ))
                for index, block in enumerate(blocks)
            ]  # fmt: skip
            if part:
                result.append(Step(_ANSWER_NO, "no", children=tuple(steps), spot=(part,)))
            else:
                result += steps
        return tuple(result)

    @staticmethod
    def _repeat(times: int, data: bytes, spot: Spot, inside: tuple[Step, ...]) -> Step:
        first = inside[0]
        text = first.text if len(inside) == 1 else "At the same time"
        if times != 1:
            text += f", {times} times"
        # One command that is repeated needs only one line.
        npc = first.npc if len(inside) == 1 else None
        children = inside if len(inside) > 1 else ()
        return Step(text, "repeat", data, children, npc, spot=spot, map=first.map)

    def _step(self, command: Command, spot: Spot, number: int | None) -> Step:
        npc = None
        if command.key == "action":
            text, npc = self._action(command.data, number)
        else:
            text = self.text(command, number)
        says = self._text_of(command, number)
        return Step(text, command.key, command.data, (), npc, says, spot, number)

    def text(self, command: Command, number: int | None) -> str:
        if command.key in _SIMPLE:
            return _SIMPLE[command.key]
        return self._describe[command.key](command.data, number)

    # Movement

    def npcs(self, number: int | None) -> list[Npc]:
        if number is None:
            return []
        if number not in self._npcs:
            self._npcs[number] = self._maps.characters(number)
        return self._npcs[number]

    def _action(self, data: bytes, number: int | None) -> tuple[str, int | None]:
        who, what = data[0] >> 4, data[0] & 15
        if who == PARTY:
            return f"The party {PARTY_ACTIONS[what]}", None
        npcs = self.npcs(number)
        if who < len(npcs):
            return f"{self._maps.npc_name(npcs[who].number)} {ACTIONS[what]}", who
        return f"Character {who + 1} {ACTIONS[what]}", None

    # Party

    def _member(self, number: int) -> str:
        return self.labels.of("CharInitEquip", number - 1)

    def _party(self, data: bytes, number: int | None) -> str:
        return f"{self._member(data[1])} {'joins' if data[0] == 0xE7 else 'leaves'} the party"

    def _status(self, data: bytes, number: int | None) -> str:
        bits = data[1] ^ 0xFF if data[0] == 0xE3 else data[1]
        names = ", ".join(status_names(self._maps, bits)) or "nothing"
        if data[0] == 0xE3:
            return "Cure every status" if bits == 0xFF else f"Cure {names}"
        return f"{'Give' if data[0] == 0xE4 else 'Switch'} everyone the status {names}"

    def _sound(self, number: int) -> str:
        return _sound_step(number, self.labels.own("soundNames", number))

    def _spell(self, data: bytes, number: int | None) -> str:
        who, spell = self.labels.of("spellList", data[1]), self.labels.of("spellNames", data[2])
        return f"Teach {who} {spell}"

    def _item(self, data: bytes, number: int | None) -> str:
        return f"{'Give' if data[0] == 0xE0 else 'Take'} {self.labels.item(data[1])}"

    def _inn(self, data: bytes, number: int | None) -> str:
        return f"Stay at the inn for {inn_prices(self._maps).get(data[1], 'an unknown price')}"

    # Places

    def _battle(self, data: bytes, number: int | None) -> str:
        high = number is not None and is_high(number)
        return f"Fight {self.labels.battle(data[1] + (HALF if high else 0))}"

    def _map_change(self, data: bytes, number: int | None) -> str:
        if data[1] >= FIRST_WORLD:
            world = data[1] - FIRST_WORLD
            name = WORLDS[world] if world < len(WORLDS) else "an unknown world"
            return f"Go to {name} at {data[2]}, {data[3]}"
        target = data[1] + (HALF if data[4] & 0x80 else 0)
        name = self._maps.name(target) if target < self._maps.count else f"map {target}"
        return f"Go to {name} at {data[2] & 0x3F}, {data[3]}"

    def _switch(self, data: bytes, number: int | None) -> str:
        on = not data[0] & 1
        if data[0] & 4:
            who = data[1] + (
                HALF if number is not None and has_high_npcs(self._maps, number) else 0
            )
            return f"{'Show' if on else 'Hide'} {self._maps.npc_name(who)}"
        return f"Turn {'on' if on else 'off'}: {self.labels.switch(data[1])}"

    # Dialogue

    def _text_of(self, command: Command, number: int | None) -> TextRef | None:
        """The text that a command shows, if it can be told."""
        data = command.data
        if command.key == "eventDialog" and data[0] == 0xF6:
            return TextRef("eventDialog2", data[1])
        if command.key in ("eventDialog", "dialogYesNo"):
            second = command.key == "dialogYesNo" or data[0] == 0xF1
            return TextRef("eventDialog1", data[1] + (HALF if second else 0))
        line = data[1] if command.key == "mapDialog" else None
        if command.key == "npcDialog" and data[1] < len(self._lines):
            line = self._lines[data[1]]
        if number is None or line is None or line >= len(self.map_lines(number)):
            return None
        return TextRef("mapDialog", number, line)

    def _dialogue(self, data: bytes, number: int | None) -> str:
        if data[0] == 0xF6:
            return f"Say: {self.clean(self.labels.of('eventDialog2', data[1]))}"
        return f"Say: {self._event_text(data[1] + (HALF if data[0] == 0xF1 else 0))}"

    def _map_line(self, data: bytes, number: int | None) -> str:
        if number is None:
            return f"Say line {data[1] + 1} of the map"
        return f"Say: {self.map_text(number, data[1])}"

    def _npc_line(self, data: bytes, number: int | None) -> str:
        if number is not None and data[1] < len(self._lines):
            return f"Say: {self.map_text(number, self._lines[data[1]])}"
        return f"Say the character's line {data[1] + 1}"

    def _event_text(self, number: int) -> str:
        return self.clean(self.labels.of("eventDialog1", number))

    def map_lines(self, number: int) -> list[str]:
        """The map's own dialogue, which its characters can say. World maps have none."""
        if world_of(number) is not None:
            return []
        source = self._session.entries("mapDialog")[number], self._session.entries("characterNames")
        known = self._map_lines.get(number)
        if known is None or known[0] != source:
            lines = split_strings(self.labels.dialogue_codec, source[0])
            known = self._map_lines[number] = source, [self.clean(line) for line in lines]
        return known[1]

    def map_text(self, number: int, line: int) -> str:
        """A line from the map's own dialogue."""
        lines = self.map_lines(number)
        return lines[line] if line < len(lines) else f"(line {line + 1} is missing)"

    def clean(self, text: str) -> str:
        """Show dialogue on one line, with names instead of codes."""
        text = re.sub(
            r"\{char(\d+)\}", lambda m: self.labels.of("characterNames", int(m.group(1))), text
        )
        text = CONTROL_CODES.sub(" ", text)
        return " ".join(text.split())


def has_high_npcs(maps: Maps, number: int) -> bool:
    """Whether character numbers mean 256 and up on a map."""
    return is_high(number) if world_of(number) is not None else maps.npc_list(number) >= HALF


def seconds(value: int) -> str:
    """The game waits in steps of 8 frames."""
    time = value * 8 / 60
    return f"{time:.1f} second{'' if f'{time:.1f}' == '1.0' else 's'}"


def status_names(maps: Maps, bits: int = 0xFF) -> list[str]:
    """The conditions in a byte, beginning with its highest bit."""
    return [maps.labels.of("statusName", i) for i in range(8) if bits & 0x80 >> i]


def inn_prices(maps: Maps) -> dict[int, str]:
    prices = maps.session.entries("innPrices")
    return {i: f"{int.from_bytes(prices[i], 'little'):,} GP" for i in range(len(prices))}


_TINTS = {0xE0: "darker", 0x20: "blue-green", 0x40: "purple", 0x80: "yellow",
          0x60: "blue", 0xA0: "green", 0xC0: "red"}  # fmt: skip
"""The colour that is left when red ($20), green ($40) or blue ($80) is taken away."""


def tint_name(value: int) -> str:
    if value == 0:
        return "Remove the tint of the screen"
    return f"Make the screen {_TINTS.get(value & 0xE0, 'a little different')}, or remove the tint"


def _sound_step(number: int, own: str) -> str:
    if number == SILENCE:
        return "Stop the sound that is playing"
    endless = ", which goes on until it is stopped" if number in ENDLESS_SOUNDS else ""
    return f"Play sound {number}{f', {own}' if own else ''}{endless}"


def _amount(value: int) -> str:
    return "all" if value == 254 else str(value * 10)
