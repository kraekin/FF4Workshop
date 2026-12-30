"""Changing events, and what decides which one a character or tile runs."""

from collections.abc import Sequence

from ff4workshop.codecs.extras import EXTRA, OTHERWISE
from ff4workshop.codecs.script import Command
from ff4workshop.errors import DataError
from ff4workshop.model.branches import with_lengths
from ff4workshop.model.maps import EventTrigger, GameTrigger, Npc, Source
from ff4workshop.model.scripts import (
    HALF,
    LAST_EVENT,
    LAST_SWITCH,
    NOTHING,
    Block,
    Choice,
    EventScript,
    Spot,
    event_place,
    read_choices,
    split_lines,
    write_choices,
)
from ff4workshop.services import records
from ff4workshop.services import step_editing as steps
from ff4workshop.services.event_uses import EventUses
from ff4workshop.services.events import Events
from ff4workshop.services.game_triggers import GAME_TRIGGERS
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.use import Use

EMPTY = b"\xff"
NAME_LENGTH = 60


class NoFreeEvent(DataError):
    """Every event number is in use. In 2 MB there are 255 more."""


def _closed(choices: Sequence[Choice]) -> list[Choice]:
    """The last choice has no conditions. If there is none like that, nothing happens."""
    choices = list(choices)
    if not choices or choices[-1].conditions:
        choices.append(Choice(NOTHING))
    return choices


class EventEditor:
    def __init__(self, events: Events, objects: ObjectEditor) -> None:
        self.events = events
        self.maps = events.maps
        self.session = events.maps.session
        self.uses = EventUses(events)
        self._objects = objects

    # Steps

    def store(self, event: int, script: EventScript, name: str, place: int | None = None) -> None:
        """Keep a changed event."""
        if event == NOTHING or event % HALF == HALF - 1 or event > LAST_EVENT:
            raise DataError("The game never runs this event, so it cannot be changed")
        steps.check(script)
        script = with_lengths(script)
        table, index = event_place(event)
        with self.session.step(name, place):
            self.session.separate(table, index)
            self.session.set_entry(table, index, script.data)

    def command(self, data: bytes) -> Command:
        (command,) = self.events.codec.decode(data)
        return command

    def add(
        self, event: int, spot: Spot | None, blocks: Sequence[Block], place: int | None = None
    ) -> tuple[Spot, ...]:
        """Put steps after another one. Return where they are."""
        script, spots = steps.insert(self.events.script(event), spot, blocks)
        self.store(event, script, "Add step", place)
        return spots

    def change(self, event: int, spot: Spot, data: bytes, place: int | None = None) -> None:
        script = steps.change(self.events.script(event), spot, self.command(data))
        self.store(event, script, "Change step", place)

    def set_times(self, event: int, spot: Spot, times: int, place: int | None = None) -> None:
        script = steps.set_times(self.events.script(event), spot, times)
        self.store(event, script, "Change step", place)

    def set_otherwise(self, event: int, spot: Spot, on: bool, place: int | None = None) -> None:
        mark = self.command(bytes((EXTRA, OTHERWISE, 0, 0))) if on else None
        script = steps.set_otherwise(self.events.script(event), spot, mark)
        self.store(event, script, "Change step", place)

    def delete(self, event: int, spots: Sequence[Spot], place: int | None = None) -> None:
        script = steps.delete(self.events.script(event), spots)
        self.store(event, script, "Delete step", place)

    def move(
        self, event: int, spots: Sequence[Spot], by: int, place: int | None = None
    ) -> tuple[Spot, ...]:
        script, spots = steps.move(self.events.script(event), spots, by)
        self.store(event, script, "Move step", place)
        return spots

    def join(self, event: int, spots: Sequence[Spot], place: int | None = None) -> tuple[Spot, ...]:
        script, spots = steps.join(self.events.script(event), spots)
        self.store(event, script, "Join steps", place)
        return spots

    def split(self, event: int, spot: Spot, place: int | None = None) -> tuple[Spot, ...]:
        script, spots = steps.split(self.events.script(event), spot)
        self.store(event, script, "Split steps", place)
        return spots

    # Whole events

    def new_event(self, like: int | None = None, name: str = "", place: int | None = None) -> int:
        """Take a free event, and make it empty or a copy of another one."""
        event = next(iter(self.uses.free_events()), None)
        if event is None:
            if self.session.expanded:
                raise DataError("Every event is in use. Delete one that you do not need any more")
            raise NoFreeEvent("The original ROM size has no unused event left")
        table, index = event_place(event)
        script = self.events.script(like) if like else EventScript()
        with self.session.step("Copy event" if like else "Add event", place):
            self.session.separate(table, index)
            self.session.set_entry(table, index, script.data)
            self.set_name(event, name or self._new_name(like))
        return event

    def _new_name(self, like: int | None) -> str:
        """A name that no event has yet."""
        base = f"{self.events.name(like)} (copy)" if like else "New event"
        base = base[: NAME_LENGTH - 4]
        entries = self.session.entries("eventNames")
        taken = {entries[index].decode("utf-8", "replace") for index in range(len(entries))}
        names = (base if number == 1 else f"{base} {number}" for number in range(1, 999))
        return next(name for name in names if name not in taken)

    def set_name(self, event: int, name: str, place: int | None = None) -> None:
        self._name("eventNames", event, name, "Rename event", place)

    def _name(self, table: str, index: int, name: str, step: str, place: int | None) -> None:
        name = " ".join(name.split())
        if len(name) > NAME_LENGTH:
            raise DataError(f"A name can have at most {NAME_LENGTH} letters")
        with self.session.step(step, place):
            self.session.set_entry(table, index, name.encode("utf-8"))

    def others_that_run(self, event: int, number: int, item: Source | None) -> list[Use]:
        """What else runs an event, apart from one character or tile."""
        found = self.uses.of_event(event)
        if isinstance(item, GameTrigger):
            own = [use for use in found if use.trigger == item.script]
        else:
            own = [use for use in found if item and use.place == (number, item.x, item.y)]
        if own:
            # Only one: something else on the same tile counts as well.
            found.remove(own[0])
        return found

    # What decides which event runs

    def choices(self, item: Source) -> tuple[Choice, ...]:
        return read_choices(self._data(item)[0])

    def _data(self, item: Source) -> tuple[bytes, tuple[int, ...]]:
        if isinstance(item, EventTrigger | GameTrigger):
            return self.session.entries("triggerScript")[item.script], ()
        return split_lines(self.session.entries("npcScript")[item.number])

    def sharers(self, number: int, item: Source) -> list[Use]:
        """Other things that change along with what one runs."""
        if isinstance(item, Npc):
            # Some maps have the same character several times.
            twins = [
                Use(f"{self.maps.name(number)}, column {npc.x}, row {npc.y}",
                    (number, npc.x, npc.y))
                for npc in self.maps.characters(number)
                if npc.number == item.number and npc.index != item.index
            ]  # fmt: skip
            uses = self.uses.of_character(item.number).tests
            return [*twins, *(use for use in uses if use.place[0] != number)]
        known = GAME_TRIGGERS.get(item.script) if isinstance(item, EventTrigger) else None
        found = [Use(known.text, trigger=item.script)] if known else []
        for other, thing in self._tiles_with(item.script):
            if isinstance(item, GameTrigger) or (other, thing.x, thing.y) != (
                number, item.x, item.y
            ):  # fmt: skip
                found.append(Use(self.maps.name(other), (other, thing.x, thing.y)))
        return found

    def _tiles_with(self, script: int) -> list[tuple[int, EventTrigger]]:
        """The tiles that run a trigger script, with their maps."""
        return [
            (number, thing)
            for number in self.maps.numbers
            if self.maps.is_used(number)
            for thing in self.maps.get(number).objects
            if isinstance(thing, EventTrigger) and thing.script == script
        ]

    def set_choices(
        self, number: int, item: Source, choices: Sequence[Choice], *,
        alone: bool = False, lines: tuple[int, ...] | None = None, name: str = "Change conditions",
    ) -> None:  # fmt: skip
        """Change which events run when. alone leaves everything that shares them as it is."""
        choices = _closed(choices)
        if any(choice.event >= HALF for choice in choices) and not self.session.expanded:
            raise DataError("Events from 256 on need the expanded 2 MB ROM")
        with self.session.step(name, number):
            if isinstance(item, EventTrigger | GameTrigger):
                self._set_trigger(number, item, write_choices(choices), alone)
                return
            if alone:
                self._objects.make_someone_new(number, item)
                item = self._objects.find(number, item)
            said = self._data(item)[1] if lines is None else lines
            needed = max(self._objects.characters.lines_needed(c.event) for c in choices)
            said = (*said, *(0,) * needed)[:needed]
            self.session.separate("npcScript", item.number)
            self.session.set_entry("npcScript", item.number, write_choices(choices, said))

    def _set_trigger(
        self, number: int, item: EventTrigger | GameTrigger, data: bytes, alone: bool
    ) -> None:
        if alone and isinstance(item, GameTrigger):
            # The program knows its number, so the tiles get another script instead.
            other = self._objects.script_with(self._data(item)[0])
            for place, tile in self._tiles_with(item.script):
                self._objects.change(place, tile, records.run_event(tile.raw, other))
        elif alone:
            script = self._objects.script_with(data)
            self._objects.change(number, item, records.run_event(item.raw, script))
            return
        self.session.separate("triggerScript", item.script)
        self.session.set_entry("triggerScript", item.script, data)

    def set_line(self, number: int, npc: Npc, which: int, line: int) -> None:
        """Choose what a character says for one of its own lines."""
        lines = [*self._data(npc)[1]]
        lines += [0] * (which + 1 - len(lines))
        lines[which] = line
        data = write_choices(_closed(self.choices(npc)), tuple(lines))
        with self.session.step("Change what a character says", number):
            self.session.separate("npcScript", npc.number)
            self.session.set_entry("npcScript", npc.number, data)

    # Switches

    def is_on_at_start(self, switch: int) -> bool:
        return bool(self.session.entries("initEventSwitch")[0][switch >> 3] >> (switch & 7) & 1)

    def set_on_at_start(self, switch: int, on: bool, place: int | None = None) -> None:
        data = bytearray(self.session.entries("initEventSwitch")[0])
        mask = 1 << (switch & 7)
        data[switch >> 3] = data[switch >> 3] | mask if on else data[switch >> 3] & ~mask
        with self.session.step("Change a switch at game start", place):
            self.session.set_entry("initEventSwitch", 0, bytes(data))

    def is_shown_at_start(self, who: int) -> bool:
        return bool(self.session.entries("initNPCSwitch")[0][who >> 3] >> (who & 7) & 1)

    def set_shown_at_start(self, who: int, on: bool) -> None:
        self._objects.characters.set_visible(who, on)

    def name_switch(self, switch: int, name: str, place: int | None = None) -> None:
        self._name("switchNames", switch, name, "Rename switch", place)

    def name_counter(self, counter: int, name: str, place: int | None = None) -> None:
        self._name("counterNames", counter, name, "Rename counter", place)

    def name_character(self, who: int, name: str, place: int | None = None) -> None:
        self._name("npcNames", who, name, "Rename character", place)

    def free_switch(self) -> int:
        """A switch that nothing uses, for a new condition."""
        names = self.session.entries("switchNames")
        for switch in range(LAST_SWITCH + 1):
            known = self.events.labels.has("initEventSwitch", switch) or names[switch]
            if not (known or self.uses.of_switch(switch).any or self.is_on_at_start(switch)):
                return switch
        raise DataError("Every switch is in use")
