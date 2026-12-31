"""Where each battle happens, and which of its two attack lists a monster uses there.

On some maps the game takes what monsters do from a second list. It goes by the map, so nothing
in the data of a monster tells which list it needs. Here it follows from the maps where the
monster's battles happen, and the user can correct it.
"""

from operator import is_

from ff4workshop.model.data_refs import BATTLE, GROUP, WORLD_GROUP, DataRef
from ff4workshop.model.entries import Entries
from ff4workshop.model.maps import FIRST_WORLD_MAP, Chest, GameMap, is_high
from ff4workshop.project.session import Session
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.random_battles import CHANCES
from ff4workshop.services.use import Use
from ff4workshop.services.world_battles import WorldBattles

HALF = 256
MOON_MAPS = (range(0x15A, 0x15D), range(0x167, 0x17F))
"""The maps where monsters use the second list. (ExecBattle, $00:8757)"""
LISTS = "monsterLists"
BY_MAPS, NORMAL, MOON, BOTH = b"", b"\0", b"\1", b"\2"
_CHOSEN = {NORMAL: {False}, MOON: {True}, BOTH: {False, True}}
NOBODY = 0xFF
_TITAN_SCENE, _TITAN = 0x04, 0xEC
"""A scene that starts a battle by itself. (Special_04 in special.asm)"""
_WHO = "battleProperties"
_PLACES = (
    "mapProperties", "mapTriggers1", "mapTriggers2", "npcProperties", "npcScript",
    "triggerScript", "eventScript", "moreEvents", "mapLayouts1", "mapLayouts2",
    "worldTriggers", "battleGroup", "battleGroupWorld", "mapBattle",
    "mapBattleProbability", "worldBattle", "worldBattleProbability",
)  # fmt: skip
SOURCES = (*_PLACES, _WHO)
"""What decides where battles happen, and who is in them."""
_NAMES = ("eventNames", "npcNames", "npcGraphicsProperties", "spriteNames", "mapTitle")


class BattlePlaces:
    def __init__(self, events: Events) -> None:
        self._events = events
        self._maps = events.maps
        self._session = events.maps.session
        self._worlds = WorldBattles(events.maps)
        self._read_from: tuple = ()
        self._battles_from: Entries | None = None
        self._read_at: int | None = None
        self._first: BattlePlaces | None = None
        self._lists: dict[int, set[bool]] = {}
        self._lists_from: Entries | None = None

    def of_battle(self, battle: int) -> list[Use]:
        """The maps, chests, events and lists of random battles that have a battle."""
        self._refresh()
        return list(self._uses.get(DataRef(BATTLE, battle), ()))

    def of_group(self, ref: DataRef) -> list[Use]:
        """The maps or areas that use a list of random battles."""
        self._refresh()
        return list(self._uses.get(ref, ()))

    def halves(self, ref: DataRef) -> set[bool]:
        """Whether a list is used on the overworld side, on the other one, or both.

        The other one is the underground and the moon, which have battles of their own.
        """
        self._refresh()
        return self._halves.get(ref, set())

    def maps_of(self, battle: int) -> list[int]:
        """The maps where a battle can happen."""
        self._refresh()
        return list(self._found_on.get(battle, ()))

    def battles_of(self, monster: int) -> list[int]:
        self._refresh()
        return self._battles.get(monster, [])

    # The two attack lists

    def found_lists(self, monster: int) -> set[bool]:
        """What the maps say. True is the second list."""
        battles = self.battles_of(monster)
        found = {moon for battle in battles for moon in self._fights.get(battle, ())}
        if found:
            return found
        # In no battle now. It keeps the list it had, so that nothing it does is lost.
        first = self._original()
        return {False} if first is self else first.found_lists(monster)

    def first_lists(self, monster: int) -> set[bool]:
        """The lists that a monster uses in the original game."""
        return self._original().found_lists(monster)

    def _original(self) -> "BattlePlaces":
        """The same for the game without any change."""
        session = self._session
        if all(session.entries(key) is session.original(key) for key in SOURCES):
            return self
        if self._first is None:
            self._first = BattlePlaces(Events(Maps(Session.new(session.rom, "Original"))))
        return self._first

    def lists(self, monster: int) -> set[bool]:
        """The same, unless the user knows better."""
        self._refresh()
        chosen = self._session.entries(LISTS)
        if chosen is not self._lists_from:
            self._lists_from, self._lists = chosen, {}
        if monster not in self._lists:
            self._lists[monster] = _CHOSEN.get(chosen[monster]) or self.found_lists(monster)
        return set(self._lists[monster])

    # Looking

    def _refresh(self) -> None:
        if self._read_at == self._session.version:
            return
        if (battles := self._session.entries(_WHO)) is not self._battles_from:
            self._look_at_battles(battles)
            self._battles_from, self._lists = battles, {}
        source = tuple(self._session.entries(key) for key in (*_PLACES, *_NAMES))
        if not self._read_from or not all(map(is_, source, self._read_from)):
            self._look()
            self._read_from, self._lists = source, {}
        self._read_at = self._session.version

    def _add(self, ref: DataRef, use: Use) -> None:
        self._uses.setdefault(ref, {})[use] = None

    def _look_at_battles(self, entries: Entries) -> None:
        self._battles: dict[int, list[int]] = {}
        for battle in range(len(entries)):
            for monster in dict.fromkeys(entries[battle][1:4]):
                if monster != NOBODY:
                    self._battles.setdefault(monster, []).append(battle)

    def _look(self) -> None:
        self._uses: dict[DataRef, dict[Use, None]] = {}
        self._halves: dict[DataRef, set[bool]] = {}
        self._fights: dict[int, set[bool]] = {}
        self._found_on: dict[int, dict[int, None]] = {}
        ran: set[int] = set()
        for number in self._maps.numbers:
            if self._maps.is_used(number):
                game_map = self._maps.get(number)
                self._add_map(number, game_map)
                ran |= self._add_events(number, game_map)
        for event in set(self._events.numbers) - ran:
            self._follow(event, None, Use(self._events.name(event), event=event))

    def _add_map(self, number: int, game_map: GameMap) -> None:
        name, high = self._maps.name(number), is_high(number)
        if game_map.world is not None:
            world = game_map.world
            for area in self._worlds.areas(world):
                if self._worlds.rate(area):
                    ref = DataRef(WORLD_GROUP, self._worlds.group(area))
                    x, y, width, height = area.tiles
                    place = (FIRST_WORLD_MAP + world, x + width // 2, y + height // 2)
                    text = f"{name}, columns {x} to {x + width - 1}, rows {y} to {y + height - 1}"
                    self._add_group(ref, Use(text, place), number)
            return
        for thing in game_map.objects:
            if isinstance(thing, Chest) and thing.battle is not None:
                use = Use(f"Chest, {name}", (number, thing.x, thing.y))
                self._add_battle(thing.battle, use, number)
        if self._session.entries("mapBattleProbability")[number][0]:
            ref = DataRef(GROUP, self._session.entries("mapBattle")[number][0])
            self._add_group(ref, Use(name, (number, 0, 0)), number, high)

    def _add_group(self, ref: DataRef, use: Use, number: int, high: bool | None = None) -> None:
        high = is_high(number) if high is None else high
        self._add(ref, use)
        self._halves.setdefault(ref, set()).add(high)
        table = "battleGroup" if ref.kind == GROUP else "battleGroupWorld"
        entries = self._session.entries(table)
        if ref.index >= len(entries):
            return
        for battle in entries[ref.index][: len(CHANCES)]:
            random = Use(f"Random battles, {use.text}", use.place, data=ref)
            self._add_battle(battle + (HALF if high else 0), random, number)

    def _add_battle(self, battle: int, use: Use, number: int) -> None:
        self._add(DataRef(BATTLE, battle), use)
        moon = any(number in maps for maps in MOON_MAPS)
        self._fights.setdefault(battle, set()).add(moon)
        self._found_on.setdefault(battle, {})[number] = None

    def _add_events(self, number: int, game_map: GameMap) -> set[int]:
        ran = set()
        for script in self._events.on_map(game_map):
            source = script.source
            for clause in script.clauses:
                text = f"{clause.event_name}, {self._maps.name(number)}"
                use = Use(text, (number, source.x, source.y), clause.event)
                self._follow(clause.event, number, use)
                ran.add(clause.event)
        return ran

    def _follow(self, event: int, number: int | None, use: Use) -> None:
        for _, command, here in self._events.flow(event, number) if event else ():
            if command.key == "battle" and here is not None:
                battle = command.data[1] + (HALF if is_high(here) else 0)
                self._add_battle(battle, use, here)
            elif command.key == "cinematic" and command.data[1] == _TITAN_SCENE:
                self._add_battle(_TITAN, use, here or 0)
