"""What the switch browser lists: story switches, characters and events, with their uses."""

from dataclasses import dataclass

from ff4workshop.model.scripts import HALF, LAST_EVENT, LAST_SWITCH
from ff4workshop.services import extras
from ff4workshop.services.event_editing import EventEditor
from ff4workshop.services.use import Use

SWITCHES, COUNTERS, CHARACTERS, EVENTS = "Story switches", "Counters", "Characters", "Events"
SCOPES = (SWITCHES, COUNTERS, CHARACTERS, EVENTS)


@dataclass(frozen=True)
class Row:
    number: int
    name: str
    used: bool


@dataclass(frozen=True)
class Group:
    title: str
    uses: tuple[Use, ...]
    empty: str
    """What to say if there are none."""


class SwitchList:
    def __init__(self, editor: EventEditor) -> None:
        self.editor = editor
        self._labels = editor.events.labels
        self._people = editor.maps

    def rows(self, scope: str) -> list[Row]:
        uses = self.editor.uses
        if scope == SWITCHES:
            return [
                Row(i, self._labels.switch(i), uses.of_switch(i).any)
                for i in range(LAST_SWITCH + 1)
            ]
        if scope == COUNTERS:
            return [
                Row(i, self._labels.counter(i), uses.of_counter(i).any)
                for i in range(extras.COUNTERS)
            ]
        if scope == CHARACTERS:
            numbers = (i for i in range(1, 2 * HALF) if i != HALF)
            return [Row(i, self._people.npc_name(i), uses.of_character(i).any) for i in numbers]
        events = self.editor.events
        more = {i for i in range(HALF, LAST_EVENT + 1) if uses.is_referenced(i)}
        numbers = sorted(more.union(events.numbers))
        return [Row(i, events.name(i), uses.is_referenced(i)) for i in numbers]

    def groups(self, scope: str, number: int) -> tuple[Group, ...]:
        """Where one of them is used, in the order that explains it best."""
        uses = self.editor.uses
        if scope == EVENTS:
            nothing = "Nothing on a map runs this event."
            return (Group("Runs from", tuple(uses.of_event(number)), nothing),)
        if scope == SWITCHES:
            found = uses.of_switch(number)
            return (
                Group("Turned on by", tuple(found.on), "No event turns it on."),
                Group("Turned off by", tuple(found.off), "No event turns it off."),
                Group("Decides", tuple(found.tests), "Nothing depends on it."),
            )
        if scope == COUNTERS:
            found = uses.of_counter(number)
            return (
                Group("Changed by", tuple(found.on), "No event changes it."),
                Group("Looked at by", tuple(found.tests), "Nothing depends on it."),
            )
        found = uses.of_character(number)
        return (
            Group("Is on", tuple(found.tests), "This character is on no map."),
            Group("Shown by", tuple(found.on), "No event shows it."),
            Group("Hidden by", tuple(found.off), "No event hides it."),
        )

    def own_name(self, scope: str, number: int) -> str:
        """The name that the user has given, if there is one."""
        table = {
            SWITCHES: "switchNames",
            COUNTERS: "counterNames",
            CHARACTERS: "npcNames",
            EVENTS: "eventNames",
        }[scope]
        return self._labels.own(table, number)

    def rename(self, scope: str, number: int, name: str) -> None:
        """An empty name brings the old one back."""
        rename = {
            SWITCHES: self.editor.name_switch,
            COUNTERS: self.editor.name_counter,
            CHARACTERS: self.editor.name_character,
            EVENTS: self.editor.set_name,
        }[scope]
        rename(number, name)

    def at_start(self, scope: str, number: int) -> bool | None:
        """Whether it is on, or shown, when a new game starts."""
        if scope == SWITCHES:
            return self.editor.is_on_at_start(number)
        if scope == CHARACTERS:
            return self.editor.is_shown_at_start(number)
        return None

    def set_at_start(self, scope: str, number: int, on: bool) -> None:
        if scope == SWITCHES:
            self.editor.set_on_at_start(number, on)
        else:
            self.editor.set_shown_at_start(number, on)
