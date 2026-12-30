"""Finding events that end with a dark screen, or with a sound that never stops."""

from typing import NamedTuple

from ff4workshop.codecs.cutscene import unpack_cutscene
from ff4workshop.codecs.script import Command
from ff4workshop.model.cutscene import End
from ff4workshop.model.scripts import ENDLESS_SOUNDS, EventScript, Spot
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.names import DARK_AT_THE_END, is_own
from ff4workshop.services.events import Events
from ff4workshop.services.step_fields import fades_in
from ff4workshop.services.step_ways import endings

_ENDS_SOUND = {"song", "battle", "cinematic", "map"}
"""Steps that can bring other music, which also stops a sound."""
_STAYS_DARK = "This cutscene ends in the dark, so the next step has to go to another place"
_MAP_STAYS_DARK = (
    "It stays black here, because the cutscene before ends in the dark. "
    'Tick "Fades instead of closing in"'
)
_NEVER_STOPS = "This sound goes on after the event. Stop it with sound 0"


class _Memory(NamedTuple):
    """The steps after which something is still to be done."""

    dark: Spot | None = None
    """A cutscene that needs a step to bring the picture back."""
    black_map: Spot | None = None
    """A step to another place that has left the screen dark after such a cutscene."""
    leaves: Spot | None = None
    """A cutscene after which the very next step has to go elsewhere."""
    sound: Spot | None = None


def problems_at_the_end(events: Events, script: EventScript) -> dict[Spot, str]:
    """What is wrong on at least one of the ways through an event, by the place of the step."""
    session = events.maps.session
    found: dict[Spot, str] = {}

    def step(memory: _Memory, command: Command, spot: Spot, own: bool) -> _Memory:
        key, data = command.key, command.data
        if memory.leaves:
            if key not in ("map", "cinematic"):
                found[memory.leaves] = _STAYS_DARK
            memory = memory._replace(leaves=None)
        if key in _ENDS_SOUND:
            memory = memory._replace(sound=None)
        if key == "soundEffect":
            starts = own and data[1] in ENDLESS_SOUNDS
            memory = memory._replace(sound=spot if starts else None)
        elif key == "screenFade":
            memory = memory._replace(dark=None, black_map=None)
        elif key == "cinematic":
            end = _end_of(session, data[1]) if own else None
            memory = memory._replace(
                dark=spot if end is End.BLACK else None,
                leaves=spot if end is End.DARK else None,
            )
        elif key == "map" and memory.dark:
            if fades_in(data):
                memory = memory._replace(dark=None)
            elif own:
                memory = memory._replace(dark=None, black_map=spot)
        return memory

    ends = endings(events, script, _Memory(), step)
    for memory in ends:
        if memory.black_map:
            found[memory.black_map] = _MAP_STAYS_DARK
        for spot in filter(None, (memory.dark, memory.leaves)):
            found[spot] = _STAYS_DARK
    for memory in ends:
        if memory.sound:
            found.setdefault(memory.sound, _NEVER_STOPS)
    return found


def _end_of(session: Session, number: int) -> End | None:
    """How a cutscene leaves the screen. Most of the original ones leave it black."""
    if is_own(session, number) and (data := session.entries("cutscenes")[number]):
        return unpack_cutscene(data).end
    return End.BLACK if number in DARK_AT_THE_END else None
