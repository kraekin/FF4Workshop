"""Reading field maps from the open project."""

import re

from ff4workshop.codecs.record import Field, fields
from ff4workshop.codecs.tilemap import unpack_field
from ff4workshop.model.maps import (
    Chest,
    Door,
    EventTrigger,
    Facing,
    GameMap,
    MapObject,
    Npc,
    TileFlags,
)
from ff4workshop.project.session import Session
from ff4workshop.services.labels import Labels

WORLDS = ("Overworld", "Underground", "Moon")
NEW_ROOMS = "New rooms"
OTHER_MAPS = "Other maps"
UNUSED_MAPS = "Unused map numbers"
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

    @property
    def count(self) -> int:
        return len(self.session.entries("mapProperties"))

    # Names

    def name(self, number: int) -> str:
        """Prefer the known name of a map, then its in-game title."""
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
        """The title the game shows. A few unused maps have a title number out of range."""
        data = self.session.entries("mapProperties")[number]
        index = self.map_fields["title"].read(data)
        in_range = index < len(self.session.entries("mapTitle"))
        return self.labels.of("mapTitle", index) if in_range else ""

    def group(self, number: int) -> str:
        """The area a map belongs to, taken from names such as "Fabul: 1F"."""
        if not self.is_used(number):
            return UNUSED_MAPS
        if self.is_new(number):
            return NEW_ROOMS
        if not self.labels.has("mapProperties", number):
            return OTHER_MAPS
        area = self.name(number).split(":")[0]
        return re.sub(r" (\d+F?|B\d+F?)$", "", area)

    def is_used(self, number: int) -> bool:
        """False for map numbers with no layout, which the game never loads."""
        return bool(self._layout(number, "layout1"))

    def is_new(self, number: int) -> bool:
        """Whether a map was made from a number that the original game does not use."""
        return self.is_used(number) and not self._layout(number, "layout1", original=True)

    # Maps

    def get(self, number: int) -> GameMap:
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

    def tile_flags(self, graphics: int) -> tuple[TileFlags, ...]:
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
        high = number >= _HALF
        table = self.session.entries("mapTriggers2" if high else "mapTriggers1")
        data = table[number % _HALF]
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


def _chest(index: int, raw: bytes, high: bool) -> Chest:
    """A guarded chest gives its item after the battle, and never holds GP."""
    x, y, _, kind, value = raw
    if kind & 0x40:
        battle = _BATTLE_BASE + (kind & 0x1F) + (32 if high else 0)
        return Chest(index, x, y, item=value, battle=battle, raw=raw)
    if kind & 0x80:
        return Chest(index, x, y, item=value, raw=raw)
    return Chest(index, x, y, gp=(value & 0x7F) * (1000 if value & 0x80 else 10), raw=raw)
