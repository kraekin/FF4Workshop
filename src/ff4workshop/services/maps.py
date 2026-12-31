"""Reading field maps and world maps from the open project."""

import re

from ff4workshop.codecs.record import Field, fields
from ff4workshop.codecs.tilemap import unpack_field, unpack_world_row
from ff4workshop.model.entries import Entries
from ff4workshop.model.maps import (
    FIRST_WORLD_MAP,
    WORLD_COUNT,
    Chest,
    Door,
    EventTrigger,
    Facing,
    GameMap,
    MapObject,
    Npc,
    TileFlags,
    is_high,
    world_of,
)
from ff4workshop.model.scripts import read_choices
from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import FIRST_PALETTE, FIRST_TILESET
from ff4workshop.services.labels import Labels
from ff4workshop.services.own_graphics import COLOUR_NAMES, TILESET_NAMES, own_name

WORLDS = ("Overworld", "Underground", "Moon")
WORLD_LAYOUTS = ("worldLayout1", "worldLayout2", "worldLayout3")
WORLD_GRAPHICS = 16
"""World maps have tilesets of their own, which are counted after the 16 of the field maps.
The project's own tilesets for field maps come after these."""
WORLD_MAPS = "World maps"
NEW_ROOMS = "New rooms"
OTHER_MAPS = "Other maps"
EMPTY_MAPS = "Empty maps"
_HALF = 256
_CHEST = 0xFE
_EVENT = 0xFF
_FIRST_WORLD = 0xFB
_BATTLE_BASE = 448


class Maps:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.labels = Labels(session)
        tables = session.schema.tables
        self.map_fields = fields(tables["mapProperties"].layout)
        self._npc = fields(tables["npcProperties"].layout["assembly"])
        self._worlds: dict[int, tuple[Entries, bytes]] = {}

    @property
    def count(self) -> int:
        """How many field maps there are."""
        return len(self.session.entries("mapProperties"))

    @property
    def numbers(self) -> list[int]:
        """Every map, with the world maps first."""
        return [*range(FIRST_WORLD_MAP, FIRST_WORLD_MAP + WORLD_COUNT), *range(self.count)]

    def exists(self, number: int) -> bool:
        return 0 <= number < self.count or 0 <= number - FIRST_WORLD_MAP < WORLD_COUNT

    # Names

    def name(self, number: int) -> str:
        """Prefer the known name of a map, then its in-game title."""
        if (world := world_of(number)) is not None:
            return WORLDS[world]
        if self.labels.has("mapProperties", number):
            return self.labels.of("mapProperties", number)
        title = self.title(number)
        hidden = self.map_fields["hideTitle"].read(self.session.entries("mapProperties")[number])
        if hidden and self.is_new(number):
            # A copied title that the game never shows would only be confusing.
            return f"New room (map {number})"
        # Titles such as "D" and "1F" say too little on their own.
        return f"{title} (map {number})" if len(title) > 3 else f"Map {number}"

    def title(self, number: int) -> str:
        """The title the game shows. A few empty maps have a title number out of range."""
        data = self.session.entries("mapProperties")[number]
        index = self.map_fields["title"].read(data)
        in_range = index < len(self.session.entries("mapTitle"))
        return self.labels.of("mapTitle", index) if in_range else ""

    def tileset_name(self, graphics: int) -> str:
        if graphics >= FIRST_TILESET:
            return own_name(self.session, TILESET_NAMES, graphics - FIRST_TILESET)
        return self.labels.of(self.map_fields["graphics"].source["stringTable"], graphics)

    def colours_name(self, palette: int) -> str:
        if palette >= FIRST_PALETTE:
            return own_name(self.session, COLOUR_NAMES, palette - FIRST_PALETTE)
        return self.labels.of("mapPalettes", palette)

    def npc_name(self, who: int) -> str:
        """The name of a character, or what it looks like."""
        if name := self.labels.npc(who):
            return name
        sprite = self.session.entries("npcGraphicsProperties")[who][0]
        return f"{self.labels.sprite(sprite)} ({who})"

    def trigger_name(self, script: int) -> str:
        """The known name of a trigger's script, or the event it runs in the end."""
        data = self.session.entries("triggerScript")[script]
        same = data == self.session.original("triggerScript")[script]
        if same and self.labels.has("triggerScript", script):
            return self.labels.of("triggerScript", script)
        events = [choice.event for choice in read_choices(data) if choice.event]
        return self.labels.event(events[-1]) if events else "Nothing"

    def group(self, number: int) -> str:
        """The area a map belongs to, taken from names such as "Fabul: 1F"."""
        if world_of(number) is not None:
            return WORLD_MAPS
        if not self.is_used(number):
            return EMPTY_MAPS
        if self.is_new(number):
            return NEW_ROOMS
        if not self.labels.has("mapProperties", number):
            return OTHER_MAPS
        area = self.name(number).split(":")[0]
        return re.sub(r" (\d+F?|B\d+F?)$", "", area)

    def is_used(self, number: int) -> bool:
        """False for map numbers with no layout, which the game never loads."""
        return world_of(number) is not None or bool(self._layout(number, "layout1"))

    def is_new(self, number: int) -> bool:
        """Whether a map was made from a number that the original game does not use."""
        if world_of(number) is not None:
            return False
        return self.is_used(number) and not self._layout(number, "layout1", original=True)

    # Maps

    def get(self, number: int) -> GameMap:
        if (world := world_of(number)) is not None:
            return self._world(number, world)
        data = self.session.entries("mapProperties")[number]
        value = {key: item.read(data) for key, item in self.map_fields.items()}
        layer1, layer2 = self._layout(number, "layout1"), self._layout(number, "layout2")
        return GameMap(
            number=number,
            name=self.name(number),
            title=self.title(number),
            title_hidden=bool(value["hideTitle"]),
            layer1=unpack_field(layer1) if layer1 else None,
            layer2=unpack_field(layer2) if layer2 else None,
            layout1=value["layout1"],
            layout2=value["layout2"],
            graphics=value["graphics"],
            palette=value["palette"],
            npc_palettes=(value["npcPalette1"], value["npcPalette2"]),
            song=value["song"],
            fill_tile=value["fill"],
            fill_blocked=bool(value["passableFill"]),
            translucent=bool(value["addition"]),
            layer2_motion=data[self.map_fields["layer2Scroll"].begin] & 0xFE,
            can_warp=bool(value["spellFlags"] & 1),
            can_exit=bool(value["spellFlags"] & 2),
            objects=(*self._triggers(number), *self.characters(number)),
            properties=data,
        )

    def _world(self, number: int, world: int) -> GameMap:
        """A world map. What only field maps have is left empty."""
        return GameMap(
            number=number,
            name=WORLDS[world],
            title="",
            title_hidden=True,
            layer1=self.world_tiles(world),
            layer2=None,
            layout1=0,
            layout2=0,
            graphics=WORLD_GRAPHICS + world,
            palette=world,
            npc_palettes=(0, 0),
            song=0,
            fill_tile=0,
            fill_blocked=False,
            translucent=False,
            layer2_motion=0,
            can_warp=False,
            can_exit=False,
            objects=tuple(self._triggers(number)),
        )

    def world_tiles(self, world: int) -> bytes:
        """The tiles of a world map, unpacked. They are kept until an edit changes them."""
        entries = self.session.entries(WORLD_LAYOUTS[world])
        known = self._worlds.get(world)
        if known is None or known[0] is not entries:
            rows = (unpack_world_row(entries[row], world == 0) for row in range(len(entries)))
            known = self._worlds[world] = entries, b"".join(rows)
        return known[1]

    def tile_flags(self, graphics: int) -> tuple[TileFlags, ...]:
        if WORLD_GRAPHICS <= graphics < FIRST_TILESET:
            data = self.session.entries("worldTileProperties")[graphics - WORLD_GRAPHICS]
            return tuple(_world_flags(data[at : at + 2]) for at in range(0, len(data), 2))
        data = self.session.entries("mapTileProperties")[graphics]
        result = []
        for at in range(0, len(data), 2):
            one, two = data[at], data[at + 1]
            bits = [bool(one >> i & 1) for i in range(5)]
            # Bit 1 of the second byte has no known meaning.
            bits += [bool(two >> i & 1) for i in (0, 2, 3, 4, 5, 6, 7)]
            result.append(TileFlags(*bits, raw=data[at : at + 2]))
        return tuple(result)

    def _layout(self, number: int, key: str, *, original: bool = False) -> bytes:
        read = self.session.original if original else self.session.entries
        data = read("mapProperties")[number]
        high = number >= _HALF or self.map_fields["layoutMSB"].read(data)
        layouts = read("mapLayouts2" if high else "mapLayouts1")
        index = self.map_fields[key].read(data)
        return layouts[index] if index < len(layouts) else b""

    def _triggers(self, number: int) -> list[MapObject]:
        high = is_high(number)
        table, place = trigger_table(number)
        data = self.session.entries(table)[place]
        result: list[MapObject] = []
        for index, at in enumerate(range(0, len(data) - 4, 5)):
            raw = data[at : at + 5]
            x, y, kind, a, b = raw
            if kind == _CHEST:
                result.append(_chest(index, raw, high))
            elif kind == _EVENT:
                result.append(EventTrigger(index, x, y, a, raw))
            elif kind >= _FIRST_WORLD:
                world = kind - _FIRST_WORLD
                result.append(Door(index, x, y, None, world, a, b, None, raw))
            else:
                target = kind + _HALF if high else kind
                result.append(Door(index, x, y, target, None, a & 0x3F, b, Facing(a >> 6), raw))
        return result

    def npc_list(self, number: int) -> int:
        """Which list of characters a map uses. From 256 on, their numbers get 256 added."""
        data = self.session.entries("mapProperties")[number]
        high = number >= _HALF or self.map_fields["npcMSB"].read(data)
        return self.map_fields["npc"].read(data) + (_HALF if high else 0)

    def characters(self, number: int) -> list[Npc]:
        """The characters of a map. World maps cannot have any."""
        if world_of(number) is not None:
            return []
        index = self.npc_list(number)
        high = index >= _HALF
        lists = self.session.entries("npcProperties")
        data = lists[index] if index < len(lists) else b""
        result: list[Npc] = []
        for order, at in enumerate(range(0, len(data) - 3, 4)):
            raw = data[at : at + 4]
            if raw[0] == 0:
                break
            result.append(self._one_npc(order, raw, _HALF if high else 0))
        return result

    def _one_npc(self, index: int, raw: bytes, base: int) -> Npc:
        def read(key: str) -> int:
            item: Field = self._npc[key]
            return item.read(raw)

        number = raw[0] + base
        switches = self.session.entries("initNPCSwitch")[0]
        return Npc(
            index=index,
            x=read("x"),
            y=read("y"),
            number=number,
            sprite=self.session.entries("npcGraphicsProperties")[number][0],
            facing=Facing(read("direction")),
            palette=read("palette"),
            speed=read("speed"),
            wanders=bool(read("randomMovement")),
            animated=bool(read("animated")),
            faces_player=bool(read("reaction")),
            visible_at_start=bool(switches[number >> 3] >> (number & 7) & 1),
            raw=raw,
        )


def trigger_table(number: int) -> tuple[str, int]:
    """The table with a map's chests, doors and events, and the map's place in it."""
    if (world := world_of(number)) is not None:
        return "worldTriggers", world
    return ("mapTriggers2" if number >= _HALF else "mapTriggers1"), number % _HALF


def _world_flags(raw: bytes) -> TileFlags:
    """What means the same on a world map as on a field map. World_rules has the rest."""
    one, two = raw
    return TileFlags(
        upper=bool(one & 0x01),
        lower=bool(one & 0x40),
        bridge=False,
        save_point=False,
        door=False,
        damage=False,
        hides_sprite=False,
        hides_feet=bool(two & 0x08),
        exit=False,
        through=False,
        battles=bool(two & 0x40),
        trigger=bool(two & 0x80),
        raw=raw,
    )


def _chest(index: int, raw: bytes, high: bool) -> Chest:
    """A guarded chest gives its item after the battle, and never holds GP."""
    x, y, _, kind, value = raw
    if kind & 0x40:
        battle = _BATTLE_BASE + (kind & 0x1F) + (32 if high else 0)
        return Chest(index, x, y, item=value, battle=battle, raw=raw)
    if kind & 0x80:
        return Chest(index, x, y, item=value, raw=raw)
    return Chest(index, x, y, gp=(value & 0x7F) * (1000 if value & 0x80 else 10), raw=raw)
