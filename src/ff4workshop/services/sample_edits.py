"""Ready-made edits for test sheets. They are made on a copy, never in the user's project."""

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import MEMBER, DataRef
from ff4workshop.model.maps import (
    Chest,
    Door,
    EventTrigger,
    Facing,
    GameTrigger,
    MapObject,
    Npc,
    grid_of,
)
from ff4workshop.model.scripts import HALF, Choice, EventScript
from ff4workshop.model.texts import TextRef
from ff4workshop.project.session import Session
from ff4workshop.services import records
from ff4workshop.services.animations.book import AnimationBook
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.forms import Entry
from ff4workshop.services.data.levels import Growth
from ff4workshop.services.event_editing import EventEditor
from ff4workshop.services.events import Events
from ff4workshop.services.extras import set_change, set_weather
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import NewRooms, usual_room
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_tiles import ObjectTiles
from ff4workshop.services.own_backdrops import BACKDROP
from ff4workshop.services.own_effects import OwnEffects
from ff4workshop.services.own_graphics import COLOURS, SPRITE, TILESET, OwnGraphics
from ff4workshop.services.painting import LAYER1, Pattern, block, paint
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.tile_taking import ACROSS, TileTaker
from ff4workshop.services.random_battles import RandomBattles
from ff4workshop.services.ready_made import ReadyMade
from ff4workshop.services.room_styles import sized
from ff4workshop.services.sample_animations import AnimationEdits
from ff4workshop.services.sample_battles import BattleEdits
from ff4workshop.services.sample_cutscenes import CutsceneEdits
from ff4workshop.services.sample_music import MusicEdits
from ff4workshop.services.sample_pictures import PictureEdits
from ff4workshop.services.sound.book import SoundBook
from ff4workshop.services.texts import Texts
from ff4workshop.services.world_battles import WorldBattles

_KINDS = {"chest": Chest, "door": Door, "event": EventTrigger, "npc": Npc}


def sample(session: Session, edits: Sequence[Sequence[Any]]) -> Maps:
    """Open the original game again and make some edits to it."""
    maps = Maps(Session.new(session.rom, "Sample"))
    things = _Things(maps)
    for name, *values in edits:
        try:
            edit = _EDITS.get(name) or _THINGS[name]
        except KeyError:
            raise DataError(f"There is no sample edit called {name}") from None
        edit(things.editor if name in _EDITS else things, *values)
    return maps


def _paint(editor: MapEditor, number: int, layer: int, tile: int, *area: int) -> None:
    layers, grid = editor.layers(number), grid_of(number)
    cells = block(*area, grid)
    editor.set_layers(number, paint(layers, Pattern.single(tile), layer, cells, area[:2], grid))


def _rows(editor: MapEditor, number: int, x: int, y: int, rows: Sequence[str]) -> None:
    """Place tiles written as hexadecimal, one text for each row. Dots stay as they are."""
    grid, cells = grid_of(number), {}
    for down, row in enumerate(rows):
        for right, tile in enumerate(row.split()):
            if tile != "..":
                cells[grid.cell(x + right, y + down)] = int(tile, 16)
    editor.set_cells(number, LAYER1, cells)


def _world_flag(editor: MapEditor, world: int, tile: int, bit: int, on: bool) -> None:
    editor.worlds.set_tile_flag(world, tile, bit, on)


def _world_look(editor: MapEditor, world: int, tile: int, source: int) -> None:
    for corner, graphic in enumerate(editor.worlds.corners(world, source)):
        editor.worlds.set_corner(world, tile, corner, graphic)


def _look(editor: MapEditor, graphics: int, tile: int, source: int, place: int) -> None:
    """Make a tile look like another one."""
    for corner, word in enumerate(editor.tile_words(graphics, source)):
        editor.set_tile_word(graphics, tile, corner, word, place)


class _Things:
    """Edits to the things on maps, with the tiles that go with them, as in the window."""

    def __init__(self, maps: Maps) -> None:
        self.maps = maps
        self.editor = MapEditor(maps)
        events = Events(maps)
        self.objects = ObjectEditor(maps, events, self.editor)
        self.events = EventEditor(events, self.objects)
        self.tiles = ObjectTiles(maps)
        self.texts = Texts(maps)
        self.books = DataBooks(events)
        self._pictures: PictureEdits | None = None
        self._animations: AnimationEdits | None = None

    def _tiles(self, number: int, cells: dict[int, int]) -> None:
        if cells:
            self.editor.set_cells(number, LAYER1, cells)

    def _tileset(self, number: int) -> int:
        return self.maps.get(number).graphics

    def _ready(self) -> ReadyMade:
        return ReadyMade(Maps(Session.new(self.maps.session.rom, "Original")))

    def _put(self, number: int, pattern: Pattern, x: int, y: int) -> None:
        cells = block(x, y, pattern.width, pattern.height)
        layers = paint(self.editor.layers(number), pattern, LAYER1, cells, (x, y))
        self.editor.set_layers(number, layers)

    def _add(self, number: int, kind: type[MapObject], x: int, y: int) -> MapObject:
        self._tiles(number, self.tiles.placing(self.maps.get(number), kind, x, y))
        return self.objects.add(number, kind, x, y)

    def _item(self, number: int, kind: str, place: int) -> MapObject:
        found = [o for o in self.maps.get(number).objects if isinstance(o, _KINDS[kind])]
        return found[place]

    def chest(self, number: int, x: int, y: int, contents: dict[str, int]) -> None:
        chest = self._add(number, Chest, x, y)
        self.objects.change(number, chest, records.refill(chest.raw, **contents))

    def event(self, number: int, x: int, y: int, event: str) -> None:
        trigger = self._add(number, EventTrigger, x, y)
        script = self.objects.script_for(int(event, 16))
        self.objects.change(number, trigger, records.run_event(trigger.raw, script))

    def npc(self, number: int, x: int, y: int, sprite: int, event: str, line: int | None) -> None:
        npc = self._add(number, Npc, x, y)
        self.objects.characters.set_sprite(npc.number, sprite)
        self.objects.characters.set_talk(npc.number, int(event, 16), line)

    def door(
        self, number: int, x: int, y: int, to: Sequence[int], facing: str,
        back: Sequence[int] | None = None,
    ) -> None:  # fmt: skip
        door = self._add(number, Door, x, y)
        record = records.door(x, y, number, *to, Facing[facing.upper()])
        self.objects.change(number, door, record)
        if back:
            target = to[0]
            self._tiles(target, self.tiles.placing(self.maps.get(target), Door, *back))
            self.objects.add_way_back(self.objects.find(number, door), number, *back)

    def room(self, number: int, like: int, things: bool = False) -> None:
        NewRooms(self.editor, self.objects).make(number, like, things=things)

    def walls(self, number: int, name: str, *area: int) -> None:
        """Draw a ready-made room, as the Room tool does."""
        room = next(r for r in self._ready().rooms(self._tileset(number)) if r.name == name)
        self._put(number, sized(room.pattern, room.border, *area[2:]), *area[:2])

    def stamp(self, number: int, name: str, x: int, y: int) -> None:
        """Paint with a ready-made stamp."""
        stamps = self._ready().stamps(self._tileset(number))
        self._put(number, next(stamp for stamp in stamps if stamp.name == name).pattern, x, y)

    def empty(self, number: int, graphics: int, **other: int) -> None:
        room = replace(usual_room(self.maps, graphics), **other)
        NewRooms(self.editor, self.objects).make_empty(number, room)

    def own(self, number: int, name: str) -> None:
        """Give a map its own tileset and colours. The first of each has number 32."""
        game_map, own = self.maps.get(number), OwnGraphics(self.maps.session)
        own.copy(TILESET, game_map.graphics, name, [number])
        own.copy(COLOURS, game_map.palette, name, [number])

    def sprite(self, like: int, name: str, people: Sequence[int], empty: bool = False) -> None:
        """Copy a sprite, for some characters. The first has number 128."""
        OwnGraphics(self.maps.session).copy(SPRITE, like, name, list(people), empty=empty)

    def backdrop(self, like: int, name: str, rooms: Sequence[int]) -> None:
        """Copy a battle background, for some maps. The first has number 17."""
        OwnGraphics(self.maps.session).copy(BACKDROP, like, name, list(rooms))

    def effect(
        self, what: str, like: int, name: str, users: Sequence[Sequence[Any]], empty: bool = False
    ) -> None:  # fmt: skip
        """Copy a picture of a weapon or of magic, or their colours, for some animations. The
        first picture of each has number 32, and the first colours have 64."""
        chosen = [DataRef(*user) for user in users]
        OwnEffects(self.maps.session).copy(what, like, name, chosen, empty=empty)

    def tileset(self, name: str) -> None:
        """Make an empty tileset with colours. The first of each has number 32."""
        OwnGraphics(self.maps.session).make_empty(name)

    def take(self, target: int, colours: int, source: int, *blocks: Sequence[int]) -> None:
        """Take tiles of another tileset. Each block is the first tile, a width and a height,
        and then the place in the new tileset if it is not the next free one."""
        taker = TileTaker(self.maps)
        for first, width, height, *at in blocks:
            tiles = [first + y * ACROSS + x for y in range(height) for x in range(width)]
            if at:
                places = {tile - first + at[0]: tile for tile in tiles}
            else:
                places = taker.places(target, tiles)
            taker.take(target, colours, source, usual_room(self.maps, source).palette, places)

    def tidy(self, tileset: int) -> None:
        """Clear every tile that no map has."""
        taker = TileTaker(self.maps)
        taker.clear(tileset, taker.not_needed(tileset))

    def move(self, number: int, kind: str, place: int, x: int, y: int) -> None:
        item = self._item(number, kind, place)
        self._tiles(number, self.tiles.moving(self.maps.get(number), item, x, y))
        self.objects.move(number, item, x, y)

    def delete(self, number: int, kind: str, place: int) -> None:
        item = self._item(number, kind, place)
        self._tiles(number, self.tiles.removing(self.maps.get(number), item))
        self.objects.delete(number, item)

    def text(self, table: str, index: int, line: int | None, text: str) -> None:
        self.texts.set(TextRef(table, index, line), text)

    def row(self, table: str, row: int, text: str) -> None:
        """Replace one row of a text that scrolls."""
        ref = TextRef(table, 0)
        rows = self.texts.get(ref).split("\n")
        rows[row] = text
        self.texts.set(ref, "\n".join(rows))

    def line(self, number: int, text: str) -> None:
        """Add a line to a map."""
        self.texts.add_line(number, text)

    def runs(self, number: int, kind: str, place: int, cases: Sequence[Sequence[Any]]) -> None:
        """Let a tile or character run events. Each case has the switches that must be on or
        off, and what to do: the commands of a new event as hexadecimal, or an event number.
        The place for "game" is the number of a script that the game runs by itself."""
        choices = []
        for conditions, does in cases:
            event = does if isinstance(does, int) else self._event(does)
            switches = tuple((int(switch), on) for switch, on in conditions.items())
            choices.append(Choice(event, switches))
            # Taken from here on, although nothing runs it yet.
            if not isinstance(does, int):
                self.events.set_name(event, f"Sample {event}")
        item = GameTrigger(place) if kind == "game" else self._item(number, kind, place)
        self.events.set_choices(number, item, choices, alone=kind == "event")

    def script(self, number: int, commands: str) -> None:
        """Write an event with a number of its own, so that others can run it."""
        codec = ScriptCodec(self.maps.session.schema, "event")
        self.events.store(number, EventScript.parse(codec, bytes.fromhex(commands)), "Sample")

    def _event(self, commands: str) -> int:
        """Make an event. In the 2 MB ROM, it is one that the original cannot have."""
        free = self.events.uses.free_events()
        first = HALF if self.maps.session.expanded else 1
        number = next(event for event in free if event >= first)
        self.script(number, commands)
        return number

    def fight(self, what: str, *values: Any) -> None:
        """Change the monsters, a place or a script. See sample_battles.py."""
        getattr(BattleEdits(self.books.fights), what)(*values)

    def picture(self, what: str, *values: Any) -> None:
        """Change graphics or colours. See sample_pictures.py."""
        if self._pictures is None:
            self._pictures = PictureEdits(PictureBook(self.maps, self.books.catalog))
        getattr(self._pictures, what)(*values)

    def animation(self, what: str, *values: Any) -> None:
        """Change how something looks in a battle. See sample_animations.py."""
        if self._animations is None:
            book = PictureBook(self.maps, self.books.catalog)
            self._animations = AnimationEdits(AnimationBook(self.books.catalog, book))
        getattr(self._animations, what)(*values)

    def music(self, what: str, *values: Any) -> None:
        """Change songs, sounds or instruments. See sample_music.py."""
        getattr(MusicEdits(SoundBook(self.books)), what)(*values)

    def cutscene(self, what: str, *values: Any) -> None:
        """Make or change cutscenes. The first gets number 65. See sample_cutscenes.py."""
        getattr(CutsceneEdits(CutsceneBook(self.books.events)), what)(*values)

    def data(self, kind: str, index: int, name: str, value: Any) -> None:
        """Change a value of an item, monster, battle and so on, by its name in the window."""
        self._entry(kind, index, name).set(value)
        if self._entry(kind, index, name).get() != value:
            raise DataError(f"{name} does not take {value}")

    def _entry(self, kind: str, index: int, name: str) -> Entry:
        for section in self.books.sections(DataRef(kind, index)):
            for entry in section.entries:
                if entry.name == name:
                    return entry
        raise DataError(f"There is no value called {name}")

    def spells(self, member: int, kind: int, spells: Sequence[Sequence[int]]) -> None:
        """Replace a character's list of one kind of magic by levels and spells."""
        for section in self.books.sections(DataRef(MEMBER, member)):
            if section.shape == "spells" and section.data.kind == kind:
                while section.data.rows():
                    section.data.remove(0)
                for level, spell in spells:
                    section.data.add(level, spell)

    def level(self, member: int, level: int, exp: int, hp: int, mp: int, points: int) -> None:
        """What growing from this level to the next brings. The points go to all abilities."""
        section = self.books.sections(DataRef(MEMBER, member))[-1]
        section.data.set(level, Growth(points, (True,) * 5, hp, mp, exp))

    def battles(self, number: int, rate: int, group: int) -> None:
        battles = RandomBattles(self.maps)
        battles.set_rate(number, rate)
        battles.set_group(number, group)

    def weather(self, number: int, kind: int) -> None:
        set_weather(self.maps.session, number, kind)

    def change(self, number: int, kind: int) -> None:
        """How the screen changes on the way to a map."""
        set_change(self.maps.session, number, kind)

    def area(self, world: int, x: int, y: int, rate: int, group: int) -> None:
        """Change the random battles of the part of a world map that has a tile."""
        battles = WorldBattles(self.maps)
        area = battles.area_at(world, x, y)
        battles.set_rate(area, rate)
        battles.set_group(area, group)


_EDITS = {
    "expand": MapEditor.expand,
    "paint": _paint,
    "rows": _rows,
    "look": _look,
    "world_flag": _world_flag,
    "world_look": _world_look,
    "property": MapEditor.set_property,
    "motion": MapEditor.set_motion,
    "flag": MapEditor.set_tile_flag,
    "separate": MapEditor.separate,
}
_THINGS = {
    name: getattr(_Things, name)
    for name in (
        "chest",
        "event",
        "runs",
        "script",
        "weather",
        "change",
        "npc",
        "door",
        "room",
        "walls",
        "stamp",
        "empty",
        "own",
        "sprite",
        "backdrop",
        "effect",
        "tileset",
        "take",
        "tidy",
        "move",
        "delete",
        "battles",
        "area",
        "text",
        "line",
        "row",
        "data",
        "fight",
        "picture",
        "animation",
        "music",
        "cutscene",
        "spells",
        "level",
    )
}
