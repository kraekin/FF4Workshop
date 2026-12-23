"""Where each text is used: which events, characters, maps, items and monsters."""

from dataclasses import dataclass
from operator import is_

from ff4workshop.codecs.monster import unpack_monster
from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.model.maps import Chest, GameMap, Npc, is_high, world_of
from ff4workshop.model.texts import TextRef
from ff4workshop.services.events import Events, Script

_HALF = 256
_FIRST_DESCRIBED_ITEM = 0xCE
"""The game only looks up a description for items from here on. (DrawItemDesc)"""
_MOON_SCRIPTS = (range(0x15A, 0x15D), range(0x167, 0x17F))
"""The maps where monsters use a second list of actions. (ExecBattle, $00:8757)"""
_SOURCES = (
    "mapProperties", "mapTriggers1", "mapTriggers2", "npcProperties", "npcScript",
    "triggerScript", "eventScript", "moreEvents", "mapLayouts1", "mapLayouts2",
    "worldTriggers", "mapTitle",
    "itemDescriptionIndex", "itemNames", "monsterProperties", "monsterScript", "monsterAction",
    "monsterActionMoon", "monsterName", "battleProperties", "battleGroup", "mapBattle",
    "mapBattleProbability",
)  # fmt: skip
_BY_THE_GAME = {
    1: "Finding an item in a chest",
    2: "Finding GP in a chest",
    3: "Opening a chest with a monster",
    4: "Opening an empty chest",
    20: "Choosing the wrong item",
    22: "Finding an item somewhere else",
    23: "Finding GP somewhere else",
    25: "An inn, without enough GP",
    26: "An inn, when asking to stay",
    27: "An inn, after saying no",
    362: "A cutscene",
    464: "A cutscene",
}
"""Event dialogue that the program itself asks for by number."""

_SCROLLS = {0x37: "prophecyText", 0x39: "creditsText"}
"""The scenes with a text that scrolls. (Special_37 and Special_39 in special.asm)"""


@dataclass(frozen=True)
class Use:
    text: str
    place: tuple[int, int, int] | None = None
    """The map and tile to show."""
    event: int | None = None
    data: DataRef | None = None
    """An item, spell, shop or character to show."""


class TextUses:
    def __init__(self, events: Events) -> None:
        self._events = events
        self._maps = events.maps
        self._session = events.maps.session
        self._read_from: tuple = ()
        self._uses: dict[TextRef, dict[Use, None]] = {}

    def of(self, ref: TextRef) -> list[Use]:
        self._refresh()
        return list(self._uses.get(ref, ()))

    def monster_lists(self) -> dict[int, set[bool]]:
        """For each monster, whether it fights with the first list of actions, the moon's or both"""
        self._refresh()
        return self._monsters()

    def _refresh(self) -> None:
        source = tuple(self._session.entries(key) for key in _SOURCES)
        if not self._read_from or not all(map(is_, source, self._read_from)):
            self._look_up()
            self._read_from = source

    def _add(self, table: str, index: int, use: Use, line: int | None = None) -> None:
        self._uses.setdefault(TextRef(table, index, line), {})[use] = None

    def _look_up(self) -> None:
        self._uses = {}
        self._fights: dict[int, set[bool]] = {}
        for number, text in _BY_THE_GAME.items():
            self._add("eventDialog1", number, Use(text))
        ran: set[int] = set()
        for number in self._maps.numbers:
            if self._maps.is_used(number):
                game_map = self._maps.get(number)
                for script in self._events.on_map(game_map):
                    ran |= self._add_script(number, script)
                self._add_title(number, game_map)
                self._add_fights(number, game_map)
        for event in set(self._events.numbers) - ran:
            self._add_event(event, Use(self._events.name(event), event=event))
        self._add_descriptions()
        self._add_monsters()

    def _add_title(self, number: int, game_map: GameMap) -> None:
        if game_map.world is None and not game_map.title_hidden:
            title = self._maps.map_fields["title"].read(game_map.properties)
            self._add("mapTitle", title, Use(self._maps.name(number), (number, 0, 0)))

    # Events

    def _add_script(self, number: int, script: Script) -> set[int]:
        source, where = script.source, self._maps.name(number)
        place = (number, source.x, source.y)
        lines = ()
        if isinstance(source, Npc):
            lines = self._events.line_numbers(source.number)
        for clause in script.clauses:
            text = f"{script.name}, {where}"
            if not isinstance(source, Npc):
                text = f"{clause.event_name}, {where}"
            self._add_event(clause.event, Use(text, place, clause.event), number, lines)
        return {clause.event for clause in script.clauses}

    def _add_event(
        self, event: int, use: Use, number: int | None = None, lines: tuple[int, ...] = ()
    ) -> None:
        """Follow an event. The map can change on the way, and so do the lines it can use."""
        for _, command, here in self._events.flow(event, number) if event else ():
            data = command.data
            room = here if here is not None and world_of(here) is None else None
            if command.key == "eventDialog" and data[0] == 0xF6:
                self._add("eventDialog2", data[1], use)
            elif command.key in ("eventDialog", "dialogYesNo"):
                second = command.key == "dialogYesNo" or data[0] == 0xF1
                self._add("eventDialog1", data[1] + (_HALF if second else 0), use)
            elif command.key == "cinematic" and data[1] in _SCROLLS:
                self._add(_SCROLLS[data[1]], 0, use)
            elif command.key == "battle" and here is not None:
                self._add_fight(data[1] + (_HALF if is_high(here) else 0), here)
            elif command.key == "mapDialog" and room is not None:
                self._add("mapDialog", room, use, data[1])
            elif command.key == "npcDialog" and room is not None and data[1] < len(lines):
                self._add("mapDialog", room, use, lines[data[1]])

    # Items and monsters

    def _add_descriptions(self) -> None:
        entries = self._session.entries("itemDescriptionIndex")
        for place in range(len(entries)):
            item = _FIRST_DESCRIBED_ITEM + place
            name = self._events.labels.item(item)
            self._add("itemDescription", entries[place][0], Use(name))

    def _add_monsters(self) -> None:
        """What monsters say. The same action number does other things on some maps."""
        speech = {}
        action = ScriptCodec(self._session.schema, "monsterAction")
        for table in ("monsterAction", "monsterActionMoon"):
            entries = self._session.entries(table)
            for index in range(len(entries)):
                try:
                    commands = action.decode(entries[index])
                except DataError:
                    continue
                speech[table, index] = [c.data[1] for c in commands if c.key == "dialog"]
        monsters = self._monsters()
        scripts = self._session.entries("monsterScript")
        for monster in range(len(self._session.entries("monsterProperties"))):
            record = unpack_monster(self._session.entries("monsterProperties")[monster])
            use = Use(self._events.labels.of("monsterName", monster))
            for moon in monsters.get(monster, ()):
                table = "monsterActionMoon" if moon else "monsterAction"
                for script in {record[8], record[19]}:
                    if script < len(scripts):
                        # Pairs of a condition and an action.
                        for number in scripts[script][1:-1:2]:
                            for line in speech.get((table, number), ()):
                                self._add("battleDialog", line, use)

    def _add_fights(self, number: int, game_map: GameMap) -> None:
        """The random battles of a map, and the monsters in its chests."""
        if game_map.world is not None:
            return
        for item in game_map.objects:
            if isinstance(item, Chest) and item.battle is not None:
                self._add_fight(item.battle, number)
        if self._session.entries("mapBattleProbability")[number][0]:
            group = self._session.entries("mapBattle")[number][0]
            for battle in self._session.entries("battleGroup")[group][:8]:
                self._add_fight(battle + (_HALF if is_high(number) else 0), number)

    def _add_fight(self, battle: int, number: int) -> None:
        moon = any(number in maps for maps in _MOON_SCRIPTS)
        self._fights.setdefault(battle, set()).add(moon)

    def _monsters(self) -> dict[int, set[bool]]:
        """For each monster, which of the two lists of actions it uses."""
        result: dict[int, set[bool]] = {}
        entries = self._session.entries("battleProperties")
        for battle in range(len(entries)):
            for monster in entries[battle][1:4]:
                if monster != 0xFF:
                    result.setdefault(monster, set()).update(self._fights.get(battle, {False}))
        return result
