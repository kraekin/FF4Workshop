"""Finding mistakes in the steps that only the expanded ROM has."""

from ff4workshop.codecs.script import Command
from ff4workshop.model.maps import world_of
from ff4workshop.model.scripts import NOTHING
from ff4workshop.services.events import Events
from ff4workshop.services.extra_text import THE_PARTY
from ff4workshop.services.extras import has_own_mist
from ff4workshop.services.step_flow import event_of
from ff4workshop.services.weather import FOG

DEEPEST = 8
"""How many events can wait for the one that they run. The game skips any more."""


def extra_problem(events: Events, command: Command, here: int, people: int) -> str | None:
    """What is wrong with a step on a map with that many characters."""
    data = command.data
    if command.key == "runEvent":
        if event_of(data) == NOTHING:
            return "Choose the event that this step runs"
        if _is_too_deep(events, event_of(data), 1):
            return (
                "The events here run each other in a circle or are too deep. "
                f"The game leaves out everything after {DEEPEST}"
            )
    if command.key in ("look", "mark") and people <= data[2] != THE_PARTY:
        return f"There is no character {data[2] + 1} on this map"
    if command.key == "weather" and data[2] == FOG:
        maps = events.maps
        if world_of(here) is None and has_own_mist(maps.session, maps.get(here)):
            return "Fog cannot be seen here, because this map has mist of its own"
    return None


def _is_too_deep(events: Events, event: int, depth: int) -> bool:
    if depth > DEEPEST:
        return True
    others = {
        event_of(command.data)
        for command in events.commands(event, everything=True)
        if command.key == "runEvent"
    }
    return any(_is_too_deep(events, other, depth + 1) for other in others)
