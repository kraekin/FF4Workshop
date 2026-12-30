"""Preparing a test: which party, where it stands, and what runs."""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations

from ff4workshop.codecs.cutscene import unpack_cutscene
from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import End, Start
from ff4workshop.model.maps import (
    FIRST_WORLD_MAP,
    EventTrigger,
    Facing,
    GameMap,
    Npc,
    Source,
    is_high,
    world_of,
)
from ff4workshop.model.texts import TextRef
from ff4workshop.project.session import Session
from ff4workshop.services.battle_places import BattlePlaces
from ff4workshop.services.cutscenes.originals import ORIGINALS, original
from ff4workshop.services.cutscenes.setting_list import values_of
from ff4workshop.services.cutscenes.showing import showing
from ff4workshop.services.events import Clause, Events, Script
from ff4workshop.services.game_state import GameState
from ff4workshop.services.maps import Maps
from ff4workshop.services.routes import Routes, beside
from ff4workshop.services.saves import SavedGame, state_from
from ff4workshop.services.step_fields import with_place
from ff4workshop.services.story import Story, StoryPoint, matches
from ff4workshop.services.test_rom import TestStart, build_test_rom, copy_of, replace_event
from ff4workshop.services.world_rules import Vehicle

_HALF = 256
_CUTSCENE, _GO_TO = 0xFD, 0xFE
"""Steps of events."""
_GETS_BRIGHT = 0x20
_TILE = 16


def _go_to(number: int, x: int, y: int, flags: int = 0) -> bytes:
    return with_place(bytes((_GO_TO, 0, 0, 0, flags)), number, x, y, Facing.DOWN.value)


@dataclass(frozen=True)
class Options:
    point: StoryPoint | SavedGame
    random_battles: bool = False
    strong_party: bool = False


class Testing:
    __test__ = False  # Not a pytest class.

    def __init__(self, maps: Maps, events: Events) -> None:
        self._session: Session = maps.session
        self._maps = maps
        self._events = events
        self._routes = Routes(maps, events)
        self.story = Story(maps, events)
        self._places = BattlePlaces(events)

    @property
    def session(self) -> Session:
        return self._session

    def with_maps(self, maps: Maps) -> "Testing":
        """The same tests for another edited copy of the game."""
        return Testing(maps, Events(maps))

    # The three kinds of test. Each returns a finished ROM.

    def on_tile(
        self,
        options: Options,
        number: int,
        x: int,
        y: int,
        vehicle: Vehicle = Vehicle.FOOT,
    ) -> bytes:
        """Start on a tile. On a world map a vehicle can wait there."""
        state = self._state(options)
        self._place(state, number, x, y)
        if vehicle is not Vehicle.FOOT and world_of(number) is not None:
            state.bring(vehicle)
        return self._build(options, state)

    def script(
        self, options: Options, number: int, script: Script, clause: Clause, run: bool = False
    ) -> bytes:
        """Start beside a script's trigger or character, with its switches set."""
        state = self._state(options)
        self._prepare(state, script, clause)
        game_map = self._maps.get(number)
        x, y, facing = self._where_to_start(state, game_map, script.source, run)
        self._place(state, number, x, y, facing)
        return self._build(options, state, event=clause.event if run else None)

    def _where_to_start(
        self, state: GameState, game_map: GameMap, source: Source | None, run: bool
    ) -> tuple[int, int, Facing]:
        if not isinstance(source, EventTrigger | Npc):
            return (*self._somewhere_to_stand(game_map), Facing.DOWN)
        x, y, facing = self._stand_beside(state, game_map, source)
        if run and isinstance(source, EventTrigger):
            # The party is on the tile when it runs, and walks on from there.
            return source.x, source.y, facing
        return x, y, facing

    def text(self, options: Options, ref: TextRef, number: int) -> bytes:
        """Show a dialogue as soon as the map appears. Lines of a map need their own map."""
        number = ref.index if ref.table == "mapDialog" else number
        if world_of(number) is not None or not self._maps.is_used(number):
            raise DataError("The game never uses this map, so its lines cannot be shown")
        return self._with_event(options, number, bytes(_say(ref)))

    def _with_event(
        self, options: Options, number: int, steps: bytes, known: Sequence[tuple[int, int]] = ()
    ) -> bytes:
        """Run steps as soon as a map appears. The state of the game can be told more before."""
        maps = Maps(copy_of(self._session))
        copy = self.with_maps(maps)
        # The copy is only for this test, so any event that the map does not need will do.
        scripts = self._events.on_map(self._maps.get(number))
        needed = {clause.event for script in scripts for clause in script.clauses}
        event = next(event for event in range(1, _HALF) if event not in needed)
        replace_event(maps.session, event, steps + b"\xff")
        state = copy._state(options)
        copy._place(state, number, *copy._somewhere_to_stand(maps.get(number)))
        for address, value in known:
            state.remember(address, value)
        return copy._build(options, state, event=event)

    def cutscene(self, options: Options, cutscene: int, number: int | None = None) -> bytes:
        """Play a cutscene as soon as the map appears."""
        if number is None or world_of(number) is not None or not self._maps.is_used(number):
            number = 0
        data = self._session.entries("cutscenes")[cutscene]
        if not data and cutscene not in ORIGINALS:
            return self._program(options, cutscene, number)
        scene = unpack_cutscene(data) if data else original(cutscene)
        steps = b""
        if scene.is_room or scene.start is Start.HERE:
            # It begins on the map that is there, so go to the right one first.
            camera = scene.camera[0]
            place = scene.room if scene.is_room else FIRST_WORLD_MAP + scene.world
            steps += _go_to(place, camera.x // _TILE, camera.y // _TILE)
        steps += bytes((_CUTSCENE, cutscene))
        if scene.stays_dark:
            # An event would go to another place. This one comes back.
            x, y = self._somewhere_to_stand(self._maps.get(number))
            steps += _go_to(number, x, y, _GETS_BRIGHT if scene.end is End.BLACK else 0)
        return self._with_event(options, number, steps)

    def _program(self, options: Options, cutscene: int, number: int) -> bytes:
        """Play a cutscene of the original game that has no timeline."""
        how, testing = showing(self._session, cutscene), self
        if how.begins_with:
            maps = Maps(copy_of(self._session))
            key, value = how.begins_with
            values_of(maps.session)[key] = value
            testing = self.with_maps(maps)
        steps = how.before + bytes((_CUTSCENE, cutscene)) + how.after
        if how.goes_back:
            x, y = self._somewhere_to_stand(self._maps.get(number))
            steps += _go_to(number, x, y, _GETS_BRIGHT)
        return testing._with_event(options, number, steps, how.state)

    def battle(self, options: Options, battle: int, number: int | None = None) -> bytes:
        """Start a battle at once. The map decides the background."""
        state = self._state(options)
        number = self.battle_map(battle, number)
        game_map = self._maps.get(number)
        x, y = self._somewhere_to_stand(game_map)
        self._place(state, number, x, y)
        return self._build(options, state, battle=battle)

    def story_point(self, options: Options) -> bytes:
        """Start where the story point is, ready for what happens next."""
        if isinstance(options.point, SavedGame):
            return self._build(options, self._state(options))
        number, event = options.point.before
        script, clause = self.story.find(number, event)
        state = self._state(options)
        x, y, facing = self._stand_beside(state, self._maps.get(number), script.source)
        self._prepare(state, script, clause)
        self._place(state, number, x, y, facing)
        return self._build(options, state)

    def party_at(self, point: StoryPoint | SavedGame) -> list[int]:
        """Who is in the party."""
        return [who for who in self._state(Options(point)).party if who]

    def summary(self, point: StoryPoint | SavedGame) -> list[tuple[str, str]]:
        """Describe a starting point in plain words."""
        labels = self._events.labels
        state = self._state(Options(point))
        party = [labels.of("CharInitEquip", who - 1) for who in state.party if who]
        levels = state.levels()
        rows = [("Party", "\n".join(f"{a}, level {b}" for a, b in zip(party, levels, strict=True)))]
        if isinstance(point, StoryPoint):
            number, event = point.before
            rows += [("Starts in", self._maps.name(number)), ("Next", self._events.name(event))]
        elif state.map is None:
            rows.append(("Saved in", "An unknown map"))
        else:
            rows.append(("Saved in", self._maps.name(state.map)))
        rows.append(("GP", f"{state.gp:,}"))
        items = [f"{labels.item(i)} x{n}" for i, n in state.items.items() if i < 0xFE]
        rows.append(("Items", ", ".join(items) or "None"))
        return rows

    def map_name(self, number: int) -> str:
        return self._maps.name(number)

    def battle_map(self, battle: int, number: int | None) -> int:
        """The map to fight on: one where the battle happens, or else the wanted one.

        It decides the background, and which of their attack lists the monsters use.
        """
        high = battle >= _HALF
        known = [other for other in self._places.maps_of(battle) if world_of(other) is None]
        found = [other for other in known if is_high(other) == high]
        if found:
            return number if number in found else found[0]
        # A chest of an upper map has a battle that only a map below can start by itself. There
        # its monsters need the same attack list.
        fits = number is not None and world_of(number) is None and is_high(number) == high
        if known or not fits or not self._maps.is_used(number):
            return _HALF + 9 if high else 0
        return number

    def battles(self) -> list[str]:
        """Every battle, named by its monsters."""
        count = len(self._session.entries("battleProperties"))
        return [self._events.labels.battle(index) for index in range(count)]

    # Parts

    def _prepare(self, state: GameState, script: Script, clause: Clause) -> None:
        """Set the switches, and give what the event asks the player to choose."""
        prepare(state, script, clause)
        for command in self._events.commands(clause.event, everything=True):
            if command.key == "itemSelect" and command.data[1] not in state.items:
                state.give_item(command.data[1])

    def _state(self, options: Options) -> GameState:
        if isinstance(options.point, SavedGame):
            state = state_from(self._session, options.point)
        else:
            state = self.story.state_at(options.point)
        if options.strong_party:
            state.make_strong()
        return state

    def _place(
        self, state: GameState, number: int, x: int, y: int, facing: Facing = Facing.DOWN
    ) -> None:
        if not self._maps.is_used(number):
            raise DataError("This map has no layout, so the game cannot show it")
        way_out = () if world_of(number) is not None else self._routes.way_out(number)
        state.place(number, x, y, facing, way_out)

    def _stand_beside(
        self, state: GameState, game_map: GameMap, source: EventTrigger | Npc
    ) -> tuple[int, int, Facing]:
        others = {
            (npc.x, npc.y)
            for npc in game_map.objects
            if isinstance(npc, Npc) and state.npc_shown(npc.number)
        }
        return beside(self._maps, game_map, source.x, source.y, others)

    def _somewhere_to_stand(self, game_map: GameMap) -> tuple[int, int]:
        flags = self._maps.tile_flags(game_map.graphics)
        for index, tile in enumerate(game_map.layer1):
            if flags[tile].upper and not flags[tile].trigger:
                return game_map.grid.place(index)
        return 0, 0

    def _build(
        self,
        options: Options,
        state: GameState,
        event: int | None = None,
        battle: int | None = None,
    ) -> bytes:
        start = TestStart(state, event, battle, options.random_battles)
        return build_test_rom(self._session, start)


def _say(ref: TextRef) -> tuple[int, int]:
    """The event command that shows a text."""
    if ref.table == "mapDialog":
        return 0xEF, ref.line
    if ref.table == "eventDialog2":
        return 0xF6, ref.index
    if ref.table == "eventDialog1":
        return 0xF0 + (ref.index >= _HALF), ref.index % _HALF
    raise DataError("Only dialogue can be shown this way")


def prepare(state: GameState, script: Script, clause: Clause) -> None:
    """Set the switches so that this clause is the one the game picks."""
    for number, on in clause.conditions:
        state.set_switch(number, on)
    fixed = {number for number, _ in clause.conditions}
    earlier = script.clauses[: script.clauses.index(clause)]
    free = {number for other in earlier for number, _ in other.conditions} - fixed
    # Change as few other switches as possible.
    for count in range(len(free) + 1):
        for chosen in combinations(sorted(free), count):
            trial = state.copy()
            for number in chosen:
                trial.set_switch(number, not state.switch(number))
            if not any(matches(trial, other) for other in earlier):
                state.data[:] = trial.data
                break
        else:
            continue
        break
    if isinstance(script.source, Npc):
        state.show_npc(script.source.number, True)
