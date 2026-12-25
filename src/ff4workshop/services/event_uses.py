"""Where each event, story switch and character is used."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from operator import is_

from ff4workshop.model.maps import EventTrigger, Npc
from ff4workshop.model.scripts import HALF, LAST_EVENT
from ff4workshop.services.events import Events, Script
from ff4workshop.services.step_text import has_high_npcs
from ff4workshop.services.use import Use

_SOURCES = (
    "mapProperties", "mapTriggers1", "mapTriggers2", "npcProperties", "npcScript",
    "triggerScript", "eventScript", "moreEvents", "mapLayouts1", "mapLayouts2", "worldTriggers",
    "eventNames", "switchNames", "npcNames", "npcGraphicsProperties", "mapTitle",
)  # fmt: skip
EVENTS_BY_THE_GAME = {
    16: "Runs when a new game starts",
    118: "Runs when the party steps on a save point",
    119: "Runs when a tent is used",
    120: "Runs when a cabin is used",
    134: "Runs when Exit is cast",
    135: "Runs when Warp is cast",
    198: "Runs at the passage to the underground",
    219: "Runs for an item that the US game left out",
    251: "Runs when Sight is cast",
}
"""Events that the program runs by number. ($00:8080, $8287, $9421, $9A11)"""
_TRIGGERS_BY_THE_GAME = {
    45: "Checked all the time while the Enterprise flies over the overworld",
    47: "Checked all the time while the Enterprise flies over the underground",
    82: "Runs when the Big Whale lands",
    84: "Runs when the party boards the Big Whale",
}
"""Trigger scripts that the program runs by number. ($00:9B52, $9B5E, $A633, $A0DB)"""
SWITCHES_BY_THE_GAME = {
    10: "Decides whether the Enterprise can be seen and entered",
    14: "Draws the mountains near Mist on the overworld",
    20: "Draws Damcyan in ruins on the overworld",
    48: "Draws the passage to the underground on the overworld",
    50: "Keeps the party from entering the Enterprise",
    54: "The Enterprise carries the hovercraft",
    57: "The Falcon can fly over lava",
    61: "The Falcon can drill",
    62: "Shows tanks on the underground map",
    66: "Makes the colours flash",
    86: "Shows more characters than usual on a map",
    225: "Magnetism: whoever wears metal cannot move in battle",
}
"""Switches that the program itself looks at, with what they do there."""


@dataclass
class SwitchUses:
    """Everything that has to do with a switch."""

    on: dict[Use, None] = field(default_factory=dict)
    off: dict[Use, None] = field(default_factory=dict)
    tests: dict[Use, None] = field(default_factory=dict)
    """What depends on it."""

    @property
    def any(self) -> bool:
        return bool(self.on or self.off or self.tests)


class EventUses:
    def __init__(self, events: Events) -> None:
        self._events = events
        self._maps = events.maps
        self._session = events.maps.session
        self._read_from: tuple = ()
        self._by_event: dict[int, dict[Use, None]] = {}
        self._switches: dict[int, SwitchUses] = {}
        self._people: dict[int, SwitchUses] = {}

    def of_event(self, event: int) -> list[Use]:
        """What runs an event."""
        self._look_up()
        return list(self._by_event.get(event, ()))

    def of_switch(self, switch: int) -> SwitchUses:
        self._look_up()
        return self._switches.get(switch, SwitchUses())

    def of_character(self, who: int) -> SwitchUses:
        """What shows and hides a character. The tests are the places it is in."""
        self._look_up()
        return self._people.get(who, SwitchUses())

    def is_referenced(self, event: int) -> bool:
        """Whether anything can run an event, even a script that no map uses."""
        self._look_up()
        return event in self._by_event or event in self._in_scripts

    def _look_up(self) -> None:
        source = tuple(self._session.entries(key) for key in _SOURCES)
        if self._read_from and all(map(is_, source, self._read_from)):
            return
        self._by_event, self._switches, self._people = {}, {}, {}
        self._in_scripts: set[int] = set()
        self._shown: set[tuple[int, int]] = set()
        for event, text in EVENTS_BY_THE_GAME.items():
            self._add_event(event, Use(text, event=event))
        for switch, text in SWITCHES_BY_THE_GAME.items():
            self._switch(switch).tests[Use(text)] = None
        for number in self._maps.numbers:
            if self._maps.is_used(number):
                game_map = self._maps.get(number)
                for script in self._events.on_map(game_map):
                    self._add_script(number, script)
                for npc in game_map.objects:
                    if isinstance(npc, Npc):
                        use = Use(self._maps.name(number), (number, npc.x, npc.y))
                        self._person(npc.number).tests[use] = None
        self._add_unused_scripts()
        ran = set(self._by_event)
        for event in self._events.numbers:
            if event not in ran:
                self._follow(event, None, Use(self._events.name(event), event=event))
        self._read_from = source

    def _switch(self, number: int) -> SwitchUses:
        return self._switches.setdefault(number, SwitchUses())

    def _person(self, number: int) -> SwitchUses:
        return self._people.setdefault(number, SwitchUses())

    def _add_script(self, number: int, script: Script) -> None:
        item, where = script.source, self._maps.name(number)
        place = (number, item.x, item.y)
        what = "Stepping on a tile" if isinstance(item, EventTrigger) else f"Talk to {script.name}"
        for clause in script.clauses:
            if clause.event:
                self._add_event(clause.event, Use(f"{what}, {where}", place, clause.event), number)
            for switch, _ in clause.conditions:
                text = f"{what}, {where}: {self._events.name(clause.event)}"
                self._switch(switch).tests[Use(text, place, clause.event)] = None

    def _add_unused_scripts(self) -> None:
        """Scripts can name events although nothing on a map leads to them."""
        tables = (("triggerScript", _TRIGGERS_BY_THE_GAME), ("npcScript", {}))
        for table, by_the_game in tables:
            entries = self._session.entries(table)
            for index in range(len(entries)):
                for choice in self._events.choices_in(entries[index]):
                    self._in_scripts.add(choice.event)
                    if index not in by_the_game or not choice.event:
                        continue
                    use = Use(by_the_game[index], event=choice.event)
                    self._add_event(choice.event, use)
                    for switch, _ in choice.conditions:
                        text = f"{use.text}: {self._events.name(choice.event)}"
                        self._switch(switch).tests[Use(text, event=choice.event)] = None

    def _add_event(self, event: int, use: Use, number: int | None = None) -> None:
        self._by_event.setdefault(event, {})[use] = None
        self._follow(event, number, use)

    def _follow(self, event: int, number: int | None, use: Use) -> None:
        """Look for the switches that an event changes."""
        text = f"{self._events.name(event)} ({use.text})" if use.place else use.text
        use = Use(text if use.place else self._events.name(event), use.place, event)
        for _, command, here in self._events.flow(event, number):
            if command.key != "switch":
                continue
            which, changed = command.data[1], self._switch
            if command.data[0] & 4:
                changed = self._person
                which += HALF if here is not None and has_high_npcs(self._maps, here) else 0
            uses = changed(which)
            (uses.off if command.data[0] & 1 else uses.on)[use] = None

    # Free numbers

    def free_events(self) -> Iterable[int]:
        """Events that can become new ones: the leftovers of the original game come first."""
        same, now = self._session.original("eventScript"), self._session.entries("eventScript")
        for event in range(1, HALF - 1):
            old = now[event] == same[event] or now[event] == b"\xff"
            if old and not self.is_referenced(event) and not self._named(event):
                yield event
        if self._session.expanded:
            more = self._session.entries("moreEvents")
            for event in range(HALF, LAST_EVENT + 1):
                empty = more[event - HALF] == b"\xff"
                if empty and not self.is_referenced(event) and not self._named(event):
                    yield event

    def _named(self, event: int) -> bool:
        return bool(self._session.entries("eventNames")[event])
