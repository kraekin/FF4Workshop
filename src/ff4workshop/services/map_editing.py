"""Changing maps: layouts, map properties, tile properties and tilesets.

World maps are stored in another way. Their own editor does the work for them.
"""

from dataclasses import dataclass
from operator import is_

from ff4workshop.codecs.record import Field
from ff4workshop.codecs.tilemap import FIELD_SIZE, pack, unpack_field
from ff4workshop.errors import DataError
from ff4workshop.model.entries import Entries
from ff4workshop.model.maps import FIRST_WORLD_MAP, world_of
from ff4workshop.rom.graphics import FIRST_BACKDROP, FIRST_TILESET
from ff4workshop.services.export import room_for
from ff4workshop.services.maps import WORLD_GRAPHICS, WORLD_LAYOUTS, Maps
from ff4workshop.services.own_backdrops import BACKDROP, own_one_of, set_own_one
from ff4workshop.services.own_graphics import colours_made_for
from ff4workshop.services.painting import LAYER1, LAYER2, Layers
from ff4workshop.services.pictures.tile_pieces import TilePieces
from ff4workshop.services.tiles import TILE_COUNT
from ff4workshop.services.world_editing import WorldEditor

LAYER_NAMES = ("layer 1", "layer 2")
_KEYS = {LAYER1: "layout1", LAYER2: "layout2"}
_TABLES = ("mapLayouts1", "mapLayouts2")
_HALF = 256
_LAST = {"mapLayouts1": 254, "mapLayouts2": 126}
"""The game finds a layout's end from the next pointer, so the very last one is not safe."""


@dataclass(frozen=True)
class Use:
    """One layer of one map that shows a layout."""

    map: int
    layer: int


class MapEditor:
    def __init__(self, maps: Maps) -> None:
        self._maps = maps
        self._session = maps.session
        self.worlds = WorldEditor(maps)
        self.pieces = TilePieces(maps.session)
        self._read_from: tuple[Entries, ...] = ()
        self._uses: dict[tuple[str, int], list[Use]] = {}
        self._tilesets: dict[int, list[int]] = {}

    def _look_up(self) -> None:
        """List what every map uses. An edit makes new entries, so old lists are noticed."""
        source = tuple(self._session.entries(key) for key in ("mapProperties", *_TABLES))
        if len(self._read_from) == 3 and all(map(is_, source, self._read_from)):
            return
        self._uses, self._tilesets = {}, {}
        for number in range(self._maps.count):
            for layer in (LAYER1, LAYER2):
                self._uses.setdefault(self._place(number, layer), []).append(Use(number, layer))
            if self._maps.is_used(number):
                graphics = self.property(number, "graphics")
                self._tilesets.setdefault(graphics, []).append(number)
        self._read_from = source

    # Layouts

    def layers(self, number: int) -> Layers:
        """The layers a map has, unpacked."""
        if (world := world_of(number)) is not None:
            return {LAYER1: self.worlds.tiles(world)}
        found = {}
        for layer in (LAYER1, LAYER2):
            table, index = self._place(number, layer)
            entries = self._session.entries(table)
            if index < len(entries) and entries[index]:
                found[layer] = unpack_field(entries[index])
        return found

    def uses(self, number: int, layer: int) -> list[Use]:
        """Every map and layer that shows the same layout, including this one."""
        if world_of(number) is not None:
            return [Use(number, layer)]
        self._look_up()
        return list(self._uses[self._place(number, layer)])

    def set_layers(
        self, number: int, layers: Layers, name: str = "Paint tiles", merge: object = None
    ) -> None:
        """Change whole layers as one step. Other maps that share a layout change too.

        Changes in a row with the same value for merge are one step together.
        """
        with self._session.step(name, number, merge):
            if (world := world_of(number)) is not None:
                self.worlds.set_tiles(world, layers[LAYER1], name)
                return
            for layer, tiles in layers.items():
                table, index = self._place(number, layer)
                self._session.set_entry(table, index, self._packed(table, index, tiles))

    def set_cells(self, number: int, layer: int, cells: dict[int, int]) -> None:
        """Change some tiles of a layer."""
        tiles = bytearray(self.layers(number)[layer])
        for cell, tile in cells.items():
            tiles[cell] = tile
        self.set_layers(number, {layer: bytes(tiles)})

    def _packed(self, table: str, index: int, tiles: bytes) -> bytes:
        """Pack a layout. One that is back to how it was gets its original bytes."""
        if len(tiles) != FIELD_SIZE:
            raise DataError(f"A layout must have {FIELD_SIZE} tiles")
        original = self._session.original(table)[index]
        if original and unpack_field(original) == tiles:
            return original
        return pack(tiles)

    def expand(self) -> None:
        """Use the 2 MB ROM, which has more room."""
        self._session.set_expanded(True)

    def separate(self, number: int, layer: int, *, expand: bool = False) -> None:
        """Give a map its own copy of a layout that other maps use too."""
        table, index = self._place(number, layer)
        data = self._session.entries(table)[index]
        if not data:
            raise DataError(f"This map has no {LAYER_NAMES[layer]} to copy")
        name = f"Separate copy of {LAYER_NAMES[layer]}"
        with self._session.step(name, number):
            if expand:
                self.expand()
            self._own_layout(number, layer, table, data, name)

    def add_layer2(self, number: int, tile: int = 0) -> None:
        table, _ = self._place(number, LAYER2)
        self._own_layout(number, LAYER2, table, pack(bytes([tile]) * FIELD_SIZE), "Add layer 2")

    def _own_layout(self, number: int, layer: int, table: str, data: bytes, name: str) -> None:
        slot = self.free_slot(table)
        if slot is None:
            raise DataError("This part of the game has no unused layout left")
        with self._session.step(name, number):
            self._session.set_entry(table, slot, data)
            self.set_property(number, _KEYS[layer], slot)

    def separate_cost(self, number: int, layer: int) -> int:
        """How many bytes a separate copy takes in the ROM."""
        table, index = self._place(number, layer)
        return len(self._session.entries(table)[index])

    def copy_room(self, number: int, layer: int) -> int:
        """How many bytes are free where a separate copy would go."""
        table, index = self._place(number, layer)
        slot = self.free_slot(table)
        return room_for(self._session, table, index if slot is None else slot).free

    def free_slot(self, table: str) -> int | None:
        """A layout number with no data that no map refers to, not even an unused map."""
        entries = self._session.entries(table)
        self._look_up()
        taken = {index for place, index in self._uses if place == table}
        free = (i for i in range(_LAST[table] + 1) if not entries[i] and i not in taken)
        return next(free, None)

    def _place(self, number: int, layer: int) -> tuple[str, int]:
        data = self._session.entries("mapProperties")[number]
        fields = self._maps.map_fields
        high = number >= _HALF or fields["layoutMSB"].read(data)
        return _TABLES[1 if high else 0], fields[_KEYS[layer]].read(data)

    # Map properties

    def property(self, number: int, key: str) -> int:
        if key == BACKDROP and (own := own_one_of(self._session, number)):
            return own
        return self._field(key).read(self._session.entries("mapProperties")[number])

    def set_property(self, number: int, key: str, value: int, name: str = "") -> None:
        field = self._field(key)
        with self._session.step(name or f"Change {field.name.lower()}", number):
            if key == BACKDROP:
                own = value >= FIRST_BACKDROP
                set_own_one(self._session, number, value if own else None)
                if own:
                    return
            data = self._session.entries("mapProperties")[number]
            self._session.set_entry("mapProperties", number, field.write(data, value))

    def choose(self, number: int, key: str, value: int) -> None:
        """Change a property. A tileset brings the colours that were made for it, if there are
        any."""
        colours = colours_made_for(self._session, value) if key == "graphics" else None
        with self._session.step(f"Change {self._field(key).name.lower()}", number):
            self.set_property(number, key, value)
            if colours is not None:
                self.set_property(number, "palette", colours)

    def set_motion(self, number: int, bits: int) -> None:
        """Change how layer 2 moves. The bits are laid out as in the game."""
        with self._session.step("Change layer 2 movement", number):
            self.set_property(number, "parallaxType", bits >> 6)
            self.set_property(number, "scrollDirection", bits >> 4 & 3)
            self.set_property(number, "layer2Scroll", bits >> 1 & 3)

    def layout_of(self, number: int, layer: int) -> tuple[str, int]:
        """Identify a layout, to remember that the user agreed to change it everywhere."""
        if (world := world_of(number)) is not None:
            return WORLD_LAYOUTS[world], 0
        return self._place(number, layer)

    def _field(self, key: str) -> Field:
        try:
            return self._maps.map_fields[key]
        except KeyError:
            raise DataError(f"Maps have no property called {key}") from None

    # Tilesets, which many maps share

    def maps_with(self, graphics: int) -> list[int]:
        """The used maps that have a tileset."""
        if WORLD_GRAPHICS <= graphics < FIRST_TILESET:
            return [FIRST_WORLD_MAP + graphics - WORLD_GRAPHICS]
        self._look_up()
        return list(self._tilesets.get(graphics, ()))

    def set_tile_flag(self, graphics: int, tile: int, bit: int, on: bool, place: int) -> None:
        """Bits 0 to 7 are in the first byte of a tile's properties, 8 to 15 in the second."""
        data = bytearray(self._session.entries("mapTileProperties")[graphics])
        at, mask = tile * 2 + bit // 8, 1 << bit % 8
        data[at] = data[at] | mask if on else data[at] & ~mask
        with self._session.step(f"Change tile {tile}", place):
            self._session.set_entry("mapTileProperties", graphics, bytes(data))

    def tile_words(self, graphics: int, tile: int) -> tuple[int, ...]:
        """The four corners of a tile: graphic, colours, front and mirroring in one number."""
        data = self._session.entries("mapTilesets")[graphics]
        places = [(tile + corner * TILE_COUNT) * 2 for corner in range(4)]
        return tuple(data[at] | data[at + 1] << 8 for at in places)

    def set_tile_word(self, graphics: int, tile: int, corner: int, word: int, place: int) -> None:
        if not (0 <= tile < TILE_COUNT and 0 <= corner < 4 and 0 <= word <= 0xFFFF):
            raise DataError("There is no such part of a tileset")
        data = bytearray(self._session.entries("mapTilesets")[graphics])
        at = (tile + corner * TILE_COUNT) * 2
        data[at : at + 2] = word.to_bytes(2, "little")
        with self._session.step(f"Change how tile {tile} looks", place):
            self._session.set_entry("mapTilesets", graphics, bytes(data))
