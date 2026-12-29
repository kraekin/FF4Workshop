"""The graphics of maps: tiles, characters and vehicles."""

from collections import Counter, defaultdict
from collections.abc import Sequence

from ff4workshop.model.data_refs import (
    LIGHTS,
    MOVING_PICTURE,
    SPRITE_PICTURE,
    TILE_PICTURE,
    VEHICLE_PICTURE,
    WORLD_PICTURE,
    DataRef,
)
from ff4workshop.model.maps import Npc
from ff4workshop.model.pictures import Cell, Colours, Form, Picture, View
from ff4workshop.project.session import Session
from ff4workshop.services.map_choices import choices
from ff4workshop.services.maps import WORLDS, Maps
from ff4workshop.services.pictures.pages import (
    IN_GAME,
    PIECES,
    WHOLE,
    Page,
    PageTools,
    in_blocks,
    line_up,
    numbered,
    some_names,
)
from ff4workshop.services.sprites import NAMED_CHARACTERS
from ff4workshop.services.tiles import (
    FOUR_BIT_SETS,
    FOUR_BIT_TILES,
    LOADED_TILES,
    TILE_COUNT,
)

TILESETS = 16
TILES, WORLD, MOVING, SPRITES, VEHICLES, LIGHT = (
    "Map tiles", "World map tiles", "Animated map tiles", "Characters on maps",
    "Ships and other vehicles", "Animated colours",
)  # fmt: skip
_ACROSS = 16
"""Tiles of 16 by 16 next to each other."""
_LOADED = {Form.THREE_BITS: LOADED_TILES, Form.FOUR_BITS: FOUR_BIT_TILES}
_MOVING_FIRST, _MOVING_COUNT, _FRAMES = 288, 16, 4
_ROWS = 8
_PLAYER = "The player chooses this colour in the menu Custom"
_CHANGES = "The game changes this colour all the time. It is listed under Animated colours"
_BLACK = "The game makes this colour black, and lights it up in a scene"
_WINDOW_COLOUR = 0x3000
_TOWERS, _UNDERGROUND = (8, 10, 11), 9
_LIT = {_UNDERGROUND: ((1, 1), (1, 2), (1, 3), (5, 1), (5, 2))}
_LIT |= dict.fromkeys(_TOWERS, ((1, 1), (2, 1), (4, 1), *((7, c) for c in range(1, 8))))
"""The row and number of colours that UpdateTowerPal and UpdateMonsterCavePal replace."""
_LAVA = range(18, 26)
_TOWER_LIGHT = {0: 15, 1: 63}
_FIRST_MAP_PALETTE = 13
_VEHICLE_PALETTES = (4, 5, 6, 7)
_KNOWN_PALETTES = {
    0: "Party 1", 1: "Party 2", 2: "Party 3", 3: "Party 4", 4: "Vehicles 1", 5: "Vehicles 2",
    6: "Vehicles 3", 7: "Vehicles 4", 12: "Menus", 31: "Explosion 1", 32: "Explosion 2",
    33: "Whirlpool 1", 34: "Whirlpool 2",
}  # fmt: skip
_LIGHTS = (
    ("towerBlueLight", "Tower: blue light"), ("towerRedLight", "Tower: red light"),
    ("towerYellowLight", "Tower: yellow light"), ("towerBlueShift", "Tower: running light"),
    ("undergroundLights", "Underground cave"), ("sylvanLights", "Sylvan Cave"),
    ("lavaColours", "Lava on the underground map"),
)  # fmt: skip


def _by_use(counts: Counter) -> list[int]:
    """The colours that are used most come first."""
    return [palette for palette, _ in counts.most_common()]


def npc_colours(session: Session, choices: Sequence[int], npc: Npc) -> int:
    """Which palette a character has on a map that chooses these two."""
    if npc.sprite < NAMED_CHARACTERS:
        return session.entries("playerPaletteNumbers")[npc.sprite][0]
    return _FIRST_MAP_PALETTE + choices[npc.palette >> 1] * 2 + (npc.palette & 1)


class MapPages:
    def __init__(self, maps: Maps) -> None:
        self._maps, self._session = maps, maps.session
        self._tools = PageTools(maps.session)

    def pages(self) -> list[Page]:
        maps = self._maps
        tilesets, palettes = choices(maps, "graphics"), choices(maps, "palette")
        used: dict[int, Counter] = defaultdict(Counter)
        for number in range(maps.count):
            if maps.is_used(number):
                data = self._session.entries("mapProperties")[number]
                graphics, palette = (
                    maps.map_fields[key].read(data) for key in ("graphics", "palette")
                )
                used[graphics][palette] += 1
        result = [
            self._tileset(i, tilesets[i], palettes, _by_use(used[i])) for i in range(TILESETS)
        ]
        result += [self._world(world) for world in range(len(WORLDS))]
        result += self._moving(tilesets, result[:TILESETS])
        return result + self._sprites() + self._vehicles() + self._lights()

    # Tiles

    def _words(self, tileset: int) -> list[int]:
        data = self._session.entries("mapTilesets")[tileset]
        return [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]

    def _tileset(self, number: int, name: str, palettes: list[str], used: list[int]) -> Page:
        form = Form.FOUR_BITS if number in FOUR_BIT_SETS else Form.THREE_BITS
        size = form.colours
        words = self._words(number)
        cells: list[Cell | None] = [None] * (TILE_COUNT * 4)
        rows: dict[int, int] = {}
        for tile in range(TILE_COUNT):
            for corner in range(4):
                word = words[tile + corner * TILE_COUNT]
                piece, row = word & 0x3FF, word >> 10 & 7
                rows.setdefault(piece, row)
                x = tile % _ACROSS * 2 + corner % 2
                y = tile // _ACROSS * 2 + corner // 2
                cells[y * _ACROSS * 2 + x] = self._cell(number, form, piece, word >> 14, row)
        table = f"mapGraphics{number}"
        start, count = self._tools.start(table), self._tools.count(table, form)
        pieces = tuple(Cell(start + i * form.size, 0, rows.get(i, 1)) for i in range(count))
        first = used or [0]
        order = dict.fromkeys((*first, *range(len(palettes))))
        return Page(
            DataRef(TILE_PICTURE, number), name, TILES,
            (
                View(IN_GAME, Picture(form, _ACROSS * 2, tuple(cells), size), True),
                View(PIECES, Picture(form, 16, pieces, size)),
            ),
            tuple(self._map_colours(number, i, palettes[i], size) for i in order),
            size, len(used),
        )  # fmt: skip

    def _cell(self, tileset: int, form: Form, piece: int, flip: int, row: int) -> Cell | None:
        """A piece of a tileset, or the first picture of a moving one."""
        moving = piece - _MOVING_FIRST
        if tileset != 0 and 0 <= moving < _MOVING_COUNT:
            first = self._session.entries("mapAnimationSets")[tileset][0] * 16
            place = first + moving // 4 * 4 * _FRAMES + moving % 4
            at = self._tools.start("mapAnimationGraphics") + place * Form.THREE_BITS.size
            return Cell(at, flip, row, Form.THREE_BITS)
        if piece >= _LOADED[form]:
            return None
        at = self._tools.start(f"mapGraphics{tileset}") + piece * form.size
        return Cell(at, flip, row)

    def _map_colours(self, tileset: int, palette: int, name: str, size: int) -> Colours:
        """Row 0 is the text window's. With 16 colours, half of a row is from the next palette."""
        tools = self._tools
        places: list[int | None] = list(tools.places("windowPalette", 0, size))
        fixed = {at: _WINDOW_COLOUR for at in range(1, size, 4)}
        notes = dict.fromkeys(fixed, _PLAYER)
        last = len(self._session.entries("mapPalettes")) - 1
        for row in range(1, _ROWS):
            places += tools.places("mapPalettes", palette, 8, row * 8)
            if size == 16:
                places += (
                    tools.places("mapPalettes", palette + 1, 8, row * 8)
                    if palette < last
                    else (None,) * 8
                )
        taken = {}
        for row, colour in _LIT.get(tileset, ()):
            at = row * size + colour
            taken[at] = places[at]
            notes[at] = _CHANGES
        for at in (*fixed, *taken):
            places[at] = None
        return Colours(name, tuple(places), fixed, notes, palette, taken)

    def _world(self, world: int) -> Page:
        tools, form = self._tools, Form.WORLD
        data = self._session.entries("worldTilesets")[world]
        sets = self._session.entries("worldPaletteAssignments")[world]
        start = tools.start("worldGraphics", world)

        def cell(piece: int) -> Cell:
            return Cell(start + piece * form.size, 0, sets[piece] >> 4)

        cells = [cell(0)] * (TILE_COUNT * 4)
        for tile in range(TILE_COUNT):
            for corner in range(4):
                x = tile % _ACROSS * 2 + corner % 2
                y = tile // _ACROSS * 2 + corner // 2
                cells[y * _ACROSS * 2 + x] = cell(data[tile + corner * TILE_COUNT])
        pieces = tuple(cell(i) for i in range(tools.count("worldGraphics", form, world)))
        places: list[int | None] = list(tools.places("worldPalettes", world, 64))
        fixed, notes, taken = {}, {}, {}
        if world in _TOWER_LIGHT:
            fixed[_TOWER_LIGHT[world]], notes[_TOWER_LIGHT[world]] = 0, _BLACK
        if world == 1:
            for i, at in enumerate(_LAVA):
                taken[at] = tools.start("lavaColours") + i * 2
                notes[at] = _CHANGES
        for at in (*fixed, *taken):
            places[at] = None
        return Page(
            DataRef(WORLD_PICTURE, world), WORLDS[world], WORLD,
            (
                View(IN_GAME, Picture(form, _ACROSS * 2, tuple(cells), 16, solid=True), True),
                View(PIECES, Picture(form, 16, pieces, 16, solid=True)),
            ),
            (Colours(WORLDS[world], tuple(places), fixed, notes, taken=taken),),
        )  # fmt: skip

    def _moving(self, names: list[str], tilesets: list[Page]) -> list[Page]:
        """Four groups of four pieces, with four pictures of each next to each other."""
        users: dict[int, list[int]] = defaultdict(list)
        for tileset, entry in enumerate(self._session.entries("mapAnimationSets")):
            if tileset != 0:
                users[entry[0]].append(tileset)
        start = self._tools.start("mapAnimationGraphics")
        form, result = Form.THREE_BITS, []
        for number, found in sorted(users.items()):
            by_bits = [i for i in found if i not in FOUR_BIT_SETS]
            tileset = (by_bits or found)[0]
            rows = {}
            for word in self._words(tileset):
                rows.setdefault((word & 0x3FF) - _MOVING_FIRST, word >> 10 & 7)
            cells = tuple(
                Cell(start + (number * 16 + i) * form.size, 0, rows.get(i // 16 * 4 + i % 4, 1))
                for i in range(_MOVING_COUNT * _FRAMES)
            )
            name = some_names(names[i] for i in found)
            colours = tilesets[tileset].colours
            if tileset in FOUR_BIT_SETS:
                colours = tuple(
                    self._map_colours(tileset, i, title, 8)
                    for i, title in enumerate(choices(self._maps, "palette"))
                )
            views = (View("Four pictures of each", Picture(form, 16, cells, 8)),)
            ref = DataRef(MOVING_PICTURE, number)
            result.append(Page(ref, name, MOVING, views, colours, 8, tilesets[tileset].used))
        return result

    # Characters

    def _sprites(self) -> list[Page]:
        maps, tools, labels = self._maps, self._tools, self._maps.labels
        count = len(self._session.entries("mapSpriteGraphics"))
        names = [labels.of("mapSpriteGraphics", i) for i in range(count)]
        used: dict[int, Counter] = defaultdict(Counter)
        for sprite in range(NAMED_CHARACTERS):
            used[sprite][self._session.entries("playerPaletteNumbers")[sprite][0]] += 1
        for number in range(maps.count):
            if not maps.is_used(number):
                continue
            data = self._session.entries("mapProperties")[number]
            pairs = [maps.map_fields[key].read(data) for key in ("npcPalette1", "npcPalette2")]
            for npc in maps.characters(number):
                if NAMED_CHARACTERS <= npc.sprite < count:
                    used[npc.sprite][npc_colours(self._session, pairs, npc)] += 1
        self._titles = self._palette_names(used, names)
        form, result = Form.THREE_BITS, []
        for sprite, name in enumerate(names):
            pieces = tools.count("mapSpriteGraphics", form, sprite)
            across = min(4, max(1, pieces // 4))
            start = tools.start("mapSpriteGraphics", sprite)
            picture = in_blocks(start, pieces, form, across, row_size=8)
            colours = tools.choices("npcPalettes", self._titles, 8, _by_use(used[sprite]))
            views = (View(WHOLE, picture),)
            ref = DataRef(SPRITE_PICTURE, sprite)
            result.append(Page(ref, name, SPRITES, views, colours, 8, len(used[sprite])))
        return result

    def _palette_names(self, used: dict[int, Counter], names: list[str]) -> list[str]:
        count = len(self._session.entries("npcPalettes"))
        users: dict[int, list[str]] = defaultdict(list)
        for sprite, found in used.items():
            for palette in found:
                if palette < count:
                    users[palette].append(names[sprite])
        titles = numbered(users, count)
        return [_KNOWN_PALETTES.get(i, title) for i, title in enumerate(titles)]

    def _vehicles(self) -> list[Page]:
        tools, form, result = self._tools, Form.THREE_BITS, []
        colours = tools.choices("npcPalettes", self._titles, 8, _VEHICLE_PALETTES)
        for index, (table, name) in enumerate(
            (("vehicleGraphics", "Vehicles"), ("worldSpriteGraphics", "Large pictures and effects"))
        ):
            start, count = tools.start(table), tools.count(table, form)
            blocks = View("In blocks", in_blocks(start, count, form, row_size=8))
            stored = View(PIECES, line_up(start, count, form, row_size=8))
            views = (stored, blocks) if index else (blocks, stored)
            ref = DataRef(VEHICLE_PICTURE, index)
            result.append(Page(ref, name, VEHICLES, views, colours, 8, 4))
        return result

    def _lights(self) -> list[Page]:
        result = []
        for index, (table, name) in enumerate(_LIGHTS):
            found = self._session.table(table)
            places = tuple(range(found.offset, found.end, 2))
            result.append(
                Page(DataRef(LIGHTS, index), name, LIGHT, (), (Colours(name, places),), 8)
            )
        return result
