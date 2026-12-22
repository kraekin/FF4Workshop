"""Characters by number: how they look, what they say, and where they are used.

A character's number decides the picture, the talk script and whether it is shown. The
same number can be placed on many maps, and then all of them change together.
"""

from operator import is_

from ff4workshop.errors import DataError
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.records import HALF

SAYS_LINE = 1
"""The event that says the first line of a character's own list."""
NOTHING = 0
_EVENT = 0xFF


class Characters:
    def __init__(self, maps: Maps, events: Events) -> None:
        self._maps = maps
        self._events = events
        self._session = maps.session
        self._read_from: tuple = ()
        self._places: dict[int, list[int]] = {}
        self._in_events: set[int] = set()

    def _look_up(self) -> None:
        keys = ("mapProperties", "npcProperties", "eventScript", "mapLayouts1", "mapLayouts2")
        source = tuple(self._session.entries(key) for key in keys)
        if self._read_from and all(map(is_, source, self._read_from)):
            return
        self._places, self._in_events = {}, set()
        for number in range(self._maps.count):
            if self._maps.is_used(number):
                for who in {npc.number for npc in self._maps.characters(number)}:
                    self._places.setdefault(who, []).append(number)
        for event in range(len(self._session.entries("eventScript"))):
            for command in self._events.commands(event):
                if command.key == "switch" and command.data[0] & 4:
                    self._in_events.add(command.data[1])
        self._read_from = source

    def places(self, who: int) -> list[int]:
        """The used maps a character is on."""
        self._look_up()
        return list(self._places.get(who, ()))

    def in_events(self, who: int) -> bool:
        """Whether an event shows or hides this character."""
        self._look_up()
        return who % HALF in self._in_events

    def free(self, high: bool) -> list[int]:
        """Numbers that no map and no event uses, so they can become someone new."""
        base = HALF if high else 0
        return [
            who
            for who in range(base + 1, base + HALF)
            if not self.places(who) and not self.in_events(who)
        ]

    def name(self, who: int) -> str:
        """A known name, or what the character looks like."""
        if self._maps.labels.has("initNPCSwitch", who):
            return self._maps.labels.npc(who)
        look = self._maps.labels.of("mapSpriteGraphics", self.sprite(who))
        return f"{look} ({who})"

    # Look and visibility

    def sprite(self, who: int) -> int:
        return self._session.entries("npcGraphicsProperties")[who][0]

    def sprite_names(self) -> list[str]:
        count = len(self._session.entries("mapSpriteGraphics"))
        return [self._maps.labels.of("mapSpriteGraphics", i) for i in range(count)]

    def set_sprite(self, who: int, sprite: int, place: int | None = None) -> None:
        if not 0 <= sprite < len(self._session.entries("mapSpriteGraphics")):
            raise DataError("There is no such picture for a character")
        with self._session.step("Change how a character looks", place):
            self._session.set_entry("npcGraphicsProperties", who, bytes((sprite,)))

    def set_visible(self, who: int, on: bool, place: int | None = None) -> None:
        data = bytearray(self._session.entries("initNPCSwitch")[0])
        mask = 1 << (who & 7)
        data[who >> 3] = data[who >> 3] | mask if on else data[who >> 3] & ~mask
        with self._session.step("Show or hide at game start", place):
            self._session.set_entry("initNPCSwitch", 0, bytes(data))

    # Talking

    def talk(self, who: int) -> tuple[int, int | None] | None:
        """The event and line of a character with one plain answer, or None for more.

        A line of the map can be said in two ways. Both give SAYS_LINE here.
        """
        data = self._session.entries("npcScript")[who]
        if len(data) == 2 and data[0] == _EVENT:
            line = self._events.said_line(data[1]) if data[1] else None
            return (data[1], None) if line is None else (SAYS_LINE, line)
        if len(data) == 3 and data[0] == _EVENT:
            return data[1], data[2]
        return None

    def set_talk(
        self, who: int, event: int, line: int | None = None, place: int | None = None
    ) -> None:
        """Make a character always run one event. SAYS_LINE says a line of the map."""
        if event == _EVENT or line == _EVENT:
            raise DataError("Number 255 marks the end of a talk script")
        if self.lines_needed(event) > (line is not None):
            raise DataError("This event needs a line to say")
        if event == SAYS_LINE:
            # The game has an event for each of the first lines, which takes less room.
            found = (e for e in range(1, _EVENT) if self._events.said_line(e) == line)
            event = next(found, SAYS_LINE)
            line = line if event == SAYS_LINE else None
        data = bytes((_EVENT, event)) + (b"" if line is None else bytes((line,)))
        with self._session.step("Change what a character does", place):
            self._session.set_entry("npcScript", who, data)

    def lines_needed(self, event: int) -> int:
        """How many lines of its own a character needs to run an event."""
        # The game skips event 0, whatever is in it. (ExecNPCScript)
        commands = self._events.commands(event) if event != NOTHING else []
        said = (command.data[1] + 1 for command in commands if command.key == "npcDialog")
        return max(said, default=0)

    def make_new(self, high: bool, sprite: int, place: int | None = None) -> int:
        """Take a free number for someone who is shown and does nothing yet."""
        free = self.free(high)
        if not free:
            raise DataError(
                "Every character number on this side of the game is in use. Choose an existing "
                "character instead. The same one can be on several maps."
            )
        who = free[0]
        with self._session.step("Add a new character", place):
            self.set_sprite(who, sprite)
            self.set_visible(who, True)
            self.set_talk(who, NOTHING)
        return who

    def make_copy(self, who: int, place: int | None = None) -> int:
        """Take a free number for someone who looks and talks like another character."""
        new = self.make_new(who >= HALF, self.sprite(who), place)
        shown = self._session.entries("initNPCSwitch")[0][who >> 3] >> (who & 7) & 1
        self.set_visible(new, bool(shown), place)
        script = self._session.entries("npcScript")[who]
        # An empty script breaks the game when the character is talked to.
        if len(script) >= 2:
            self._session.set_entry("npcScript", new, script)
        return new
