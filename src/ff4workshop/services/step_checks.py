"""Finding steps that would go wrong in the game."""

from ff4workshop.codecs.cutscene import unpack_cutscene
from ff4workshop.model.cutscene import End
from ff4workshop.model.maps import world_of
from ff4workshop.model.scripts import ENDLESS_SOUNDS, Block, EventScript, Spot
from ff4workshop.services.cutscenes.names import DARK_AT_THE_END, is_own, is_there
from ff4workshop.services.events import Events
from ff4workshop.services.step_editing import everyone_once
from ff4workshop.services.step_fields import fades_in
from ff4workshop.services.step_text import FIRST_WORLD, PARTY, flow

_ROOM_ONLY = {
    "eventDialog", "dialogYesNo", "mapDialog", "npcDialog", "battle", "inn", "itemSelect", "door",
}  # fmt: skip
_ENDS_SOUND = {"song", "battle", "cinematic", "map"}
"""Steps that can bring other music, which also stops a sound."""
_STAYS_DARK = "This cutscene ends in the dark, so the next step has to go to another place"
_MAP_STAYS_DARK = (
    "It stays black here, because the cutscene before ends in the dark. "
    'Tick "Fades instead of closing in"'
)


def problems(
    events: Events, script: EventScript, number: int, lines: tuple[int, ...] = ()
) -> dict[Spot, str]:
    """What is wrong with an event that starts on a map, by the place of the step."""
    found: dict[Spot, str] = {}
    counts: dict[int, tuple[int, int]] = {}
    for spot, command, here in flow(script, number, events.maps):
        if here is None:
            continue
        world = world_of(here) is not None
        if here not in counts:
            people = 0 if world else len(events.maps.characters(here))
            counts[here] = people, len(events.map_lines(here))
        people, texts = counts[here]
        data = command.data
        if world and command.key in _ROOM_ONLY:
            found[spot] = "The game can only do this inside a room, not on a world map"
        elif command.key == "action" and people <= data[0] >> 4 != PARTY:
            found[spot] = f"There is no character {(data[0] >> 4) + 1} on this map"
        elif command.key == "mapDialog" and data[1] >= texts:
            found[spot] = "This map does not have that line"
        elif command.key == "npcDialog" and data[1] >= len(lines):
            found[spot] = "Whoever runs this event has no line of its own for this"
        elif command.key == "npcDialog" and lines[data[1]] >= texts:
            found[spot] = "This map does not have the line that the character says here"
        elif command.key == "map" and data[1] < FIRST_WORLD:
            target = data[1] + (256 if data[4] & 0x80 else 0)
            if not events.maps.exists(target) or not events.maps.is_used(target):
                found[spot] = "This leads to a map that has no layout"
    found |= _cutscenes(events, script)
    for part, blocks in enumerate(script.parts):
        for index, block in enumerate(blocks):
            if not everyone_once(block):
                found[part, index] = (
                    "Someone moves twice at the same time. Only the last one counts"
                )
    for spot in _never_stopped(script):
        found.setdefault(spot, "This sound goes on after the event. Stop it with sound 0")
    return found


def _cutscenes(events: Events, script: EventScript) -> dict[Spot, str]:
    """New cutscenes that are gone, and those after which the screen would stay dark."""
    found: dict[Spot, str] = {}
    session = events.maps.session
    for part, blocks in enumerate(script.parts):
        for index, block in enumerate(blocks):
            command = block.commands[0]
            if command.key != "cinematic":
                continue
            number = command.data[1]
            if not is_there(session, number):
                found[part, index] = "This cutscene does not exist"
                continue
            data = session.entries("cutscenes")[number] if is_own(session, number) else b""
            end = unpack_cutscene(data).end if data else None
            if end is End.BLACK or (not data and number in DARK_AT_THE_END):
                found |= _still_dark(part, blocks, index)
            later = (one.key for after in blocks[index + 1 :] for one in after.commands)
            if end is End.DARK and next(later, None) not in ("map", "cinematic"):
                found[part, index] = _STAYS_DARK
    return found


def _still_dark(part: int, blocks: tuple[Block, ...], index: int) -> dict[Spot, str]:
    """After most original cutscenes, the picture only comes back if a step says so."""
    for later in range(index + 1, len(blocks)):
        command = blocks[later].commands[0]
        if command.key in ("cinematic", "screenFade"):
            return {}
        if command.key == "map":
            after = (one.key for block in blocks[later + 1 :] for one in block.commands)
            if fades_in(command.data) or "screenFade" in after:
                return {}
            return {(part, later): _MAP_STAYS_DARK}
    return {(part, index): _STAYS_DARK}


def _never_stopped(script: EventScript) -> set[Spot]:
    """Sounds that go on by themselves, and that nothing stops for one of the answers."""
    found: set[Spot] = set()
    playing: Spot | None = None
    for part, blocks in enumerate(script.parts):
        asked = playing
        for index, block in enumerate(blocks):
            for child, command in enumerate(block.commands):
                if command.key == "soundEffect":
                    spot = (part, index) if block.times is None else (part, index, child)
                    playing = spot if command.data[1] in ENDLESS_SOUNDS else None
                elif command.key in _ENDS_SOUND:
                    playing = None
                elif command.key == "dialogYesNo":
                    asked = playing
        if playing is not None:
            found.add(playing)
        playing = asked
    return found


class StepChecks:
    """Leaves out what the original game does too, because it has oddities of its own."""

    def __init__(self, events: Events, original: Events) -> None:
        self._events = events
        self._original = original

    def of(self, event: int, number: int, lines: tuple[int, ...]) -> dict[Spot, str]:
        script = self._events.script(event)
        found = problems(self._events, script, number, lines)
        if not found or not self._is_old(event, number):
            return found
        old = problems(self._original, self._original.script(event), number, lines)
        return {spot: text for spot, text in found.items() if old.get(spot) != text}

    def _is_old(self, event: int, number: int) -> bool:
        """Whether the original game runs the same event on this map."""
        if self._events.data(event) != self._original.data(event):
            return False
        scripts = self._original.on_map(self._original.maps.get(number))
        return any(clause.event == event for script in scripts for clause in script.clauses)
