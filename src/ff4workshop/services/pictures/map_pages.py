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
from ff4workshop.services.map_choices import options
from ff4workshop.services.maps import WORLDS, Maps
from ff4workshop.services.own_graphics import (
    colours_made_for,
    is_own_tileset,
    sprite_like,
    sprite_numbers,
    tileset_like,
)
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
from ff4workshop.services.pictures.store import Store, moving_of, pieces_of, second_half
from ff4workshop.services.sprites import own_colours, walk_kind
from ff4workshop.services.tiles import (
    FOUR_BIT_SETS,
    FOUR_BIT_TILES,
    LOADED_TILES,
    TILE_COUNT,
)

TILES, WORLD, MOVING, SPRITES, VEHICLES, LIGHT = (
    "Map tiles", "World map tiles", "Animated map tiles", "Characters on maps",
    "Ships and other vehicles", "Animated colours",
)  # fmt: skip
_ACROSS = 16
"""Tiles of 16 by 16 next to each other."""
_LOADED = {Form.THREE_BITS: LOADED_TILES, Form.FOUR_BITS: FOUR_BIT_TILES}
_MOVING_FIRST, _MOVING_COUNT, _FRAMES = 288, 16, 4
_ROWS = 8
_FILLER = 4
"""A tile that is there more often than this only fills unused places."""
_PLAYER = "The player chooses this colour in the menu Custom"
_CHANGES = "The game changes this colour all the time. It is listed under Animated colours"
_BLACK = "The game makes this colour black, and lights it up in a scene"
_WINDOW_COLOUR = 0x3000
_TOWERS, _UNDERGROUND = (8, 10, 11), 9
LIT = {_UNDERGROUND: ((1, 1), (1, 2), (1, 3), (5, 1), (5, 2))}
LIT |= dict.fromkeys(_TOWERS, ((1, 1), (2, 1), (4, 1), *((7, c) for c in range(1, 8))))
"""The row and number of colours that UpdateTowerPal and UpdateMonsterCavePal replace."""
_OWN_PIECES = 32, 4, 8, 16
"""How many pieces of an own sprite can be seen, for each way to move."""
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


def _rows(words: list[int]) -> dict[int, int]:
    """The row of colours of each piece, from the first tile that shows it.

    Tiles that are there many times come last: the original fills unused places with them, and
    they have the pieces of other tiles in wrong colours.
    """
    tiles = [tuple(words[tile::TILE_COUNT]) for tile in range(TILE_COUNT)]
    often = Counter(tiles)
    rows: dict[int, int] = {}
    for tile in sorted(tiles, key=lambda tile: often[tile] > _FILLER):
        for word in tile:
            rows.setdefault(word & 0x3FF, word >> 10 & 7)
    return rows


def npc_colours(session: Session, choices: Sequence[int], npc: Npc) -> int:
    """Which palette a character has on a map that chooses these two."""
    own = own_colours(session, npc.sprite)
    if own is not None:
        return own
    return _FIRST_MAP_PALETTE + choices[npc.palette >> 1] * 2 + (npc.palette & 1)


class MapPages:
    def __init__(self, maps: Maps) -> None:
        self._maps, self._session = maps, maps.session
        self._tools, self._store = PageTools(maps.session), Store(maps.session)

    def pages(self) -> list[Page]:
        maps = self._maps
        tilesets, palettes = options(maps, "graphics"), options(maps, "palette")
        used: dict[int, Counter] = defaultdict(Counter)
        for number in range(maps.count):
            if maps.is_used(number):
                data = self._session.entries("mapProperties")[number]
                graphics, palette = (
                    maps.map_fields[key].read(data) for key in ("graphics", "palette")
                )
                used[graphics][palette] += 1
        pages = {}
        for number, name in tilesets.items():
            # One that no map has yet is shown in the colours of the original it came from.
            counts = used[number] or used[tileset_like(self._session, number)]
            made_for = colours_made_for(self._session, number)
            first = [] if made_for is None else [made_for]
            by_use = list(dict.fromkeys(first + _by_use(counts)))
            pages[number] = self._tileset(number, name, palettes, by_use)
        result = list(pages.values())
        result += [self._world(world) for world in range(len(WORLDS))]
        result += self._moving(tilesets, pages)
        return result + self._sprites() + self._vehicles() + self._lights()

    # Tiles

    def _words(self, tileset: int) -> list[int]:
        data = self._session.entries("mapTilesets")[tileset]
        return [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]

    def _tileset(self, number: int, name: str, palettes: dict[int, str], used: list[int]) -> Page:
        form = (
            Form.FOUR_BITS
            if tileset_like(self._session, number) in FOUR_BIT_SETS
            else Form.THREE_BITS
        )
        size = form.colours
        words = self._words(number)
        cells: list[Cell | None] = [None] * (TILE_COUNT * 4)
        for tile in range(TILE_COUNT):
            for corner in range(4):
                word = words[tile + corner * TILE_COUNT]
                piece, row = word & 0x3FF, word >> 10 & 7
                x = tile % _ACROSS * 2 + corner % 2
                y = tile // _ACROSS * 2 + corner // 2
                cells[y * _ACROSS * 2 + x] = self._cell(number, form, piece, word >> 14, row)
        place = pieces_of(self._session, number)
        count = self._tools.count(place.table, form, place.index)
        rows = _rows(words)
        shown = set(range(count))
        if tileset_like(self._session, number):
            # Pieces that move take these places, and have a page of their own.
            shown.difference_update(range(_MOVING_FIRST, _MOVING_FIRST + _MOVING_COUNT))
        # Nothing drawn on an empty piece that no tile shows would ever be seen.
        shown -= self._empty(place.start, form.size, shown)
        shown.update(rows)
        pieces = [
            self._cell(number, form, i, 0, rows.get(i, 1)) if i in shown else None
            for i in range(LOADED_TILES)
        ]
        full = tuple(i for i in range(0, LOADED_TILES, _ACROSS) if any(pieces[i : i + _ACROSS]))
        pieces = [cell for i in full for cell in pieces[i : i + _ACROSS]]
        first = used or [0]
        order = [i for i in dict.fromkeys((*first, *palettes)) if i in palettes]
        return Page(
            DataRef(TILE_PICTURE, number), name, TILES,
            (
                View(IN_GAME, Picture(form, _ACROSS * 2, tuple(cells), size), True),
                View(PIECES, Picture(form, _ACROSS, tuple(pieces), size),
                     rows=tuple(i // _ACROSS for i in full)),
            ),
            tuple(self._map_colours(number, i, palettes[i], size) for i in order),
            size, len(used),
        )  # fmt: skip

    def _empty(self, start: int, size: int, pieces: set[int]) -> set[int]:
        image, blank = self._store.image, bytes(size)
        return {i for i in pieces if image[start + i * size : start + (i + 1) * size] == blank}

    def _cell(self, tileset: int, form: Form, piece: int, flip: int, row: int) -> Cell | None:
        """A piece of a tileset, or the first picture of a moving one."""
        moving = piece - _MOVING_FIRST
        if tileset_like(self._session, tileset) and 0 <= moving < _MOVING_COUNT:
            place = moving // 4 * 4 * _FRAMES + moving % 4
            at = moving_of(self._session, tileset).start + place * Form.THREE_BITS.size
            return Cell(at, flip, row, Form.THREE_BITS)
        if piece >= _LOADED[form]:
            return None
        at = pieces_of(self._session, tileset).start + piece * form.size
        return Cell(at, flip, row)

    def _map_colours(self, tileset: int, palette: int, name: str, size: int) -> Colours:
        """Row 0 is the text window's. The rows of 16 colours have two halves."""
        tools = self._tools
        places: list[int | None] = list(tools.places("windowPalette", 0, size))
        fixed = {at: _WINDOW_COLOUR for at in range(1, size, 4)}
        notes = dict.fromkeys(fixed, _PLAYER)
        half = second_half(self._session, palette)
        for row in range(1, _ROWS):
            places += tools.places("mapPalettes", palette, 8, row * 8)
            if size == 16:
                # Two bytes for each of the 8 colours.
                start = (half or 0) + row * 16
                places += range(start, start + 16, 2) if half else (None,) * 8
        taken = {}
        for row, colour in LIT.get(tileset_like(self._session, tileset), ()):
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

    def _moving(self, names: dict[int, str], tilesets: dict[int, Page]) -> list[Page]:
        """Four groups of four pieces, with four pictures of each next to each other.

        An own tileset has its own, under its number, which is past those of the original.
        """
        session = self._session
        users: dict[int, list[int]] = defaultdict(list)
        for tileset, entry in enumerate(self._session.entries("mapAnimationSets")):
            if tileset != 0:
                users[entry[0]].append(tileset)
        for tileset in names:
            if is_own_tileset(tileset) and tileset_like(session, tileset):
                users[tileset].append(tileset)
        form, result = Form.THREE_BITS, []
        for number, found in sorted(users.items()):
            by_bits = [i for i in found if tileset_like(session, i) not in FOUR_BIT_SETS]
            tileset = (by_bits or found)[0]
            start, rows = moving_of(session, tileset).start, _rows(self._words(tileset))
            cells = tuple(
                Cell(start + i * form.size, 0, rows.get(_MOVING_FIRST + i // 16 * 4 + i % 4, 1))
                for i in range(_MOVING_COUNT * _FRAMES)
            )
            name = some_names(names[i] for i in found)
            colours = tilesets[tileset].colours
            if tileset_like(session, tileset) in FOUR_BIT_SETS:
                colours = tuple(
                    self._map_colours(tileset, i, title, 8)
                    for i, title in options(self._maps, "palette").items()
                )
            views = (View("Four pictures of each", Picture(form, 16, cells, 8)),)
            ref = DataRef(MOVING_PICTURE, number)
            result.append(Page(ref, name, MOVING, views, colours, 8, tilesets[tileset].used))
        return result

    # Characters

    def _sprites(self) -> list[Page]:
        maps, tools, labels = self._maps, self._tools, self._maps.labels
        session = self._session
        names = {number: labels.sprite(number) for number in sprite_numbers(session)}
        fixed = {sprite: own_colours(session, sprite) for sprite in names}
        used: dict[int, Counter] = defaultdict(Counter)
        for sprite, palette in fixed.items():
            if palette is not None:
                used[sprite][palette] += 1
        for number in range(maps.count):
            if not maps.is_used(number):
                continue
            data = self._session.entries("mapProperties")[number]
            pairs = [maps.map_fields[key].read(data) for key in ("npcPalette1", "npcPalette2")]
            for npc in maps.characters(number):
                if fixed.get(npc.sprite, 0) is None:
                    used[npc.sprite][npc_colours(self._session, pairs, npc)] += 1
        self._titles = self._palette_names(used, names)
        form, result = Form.THREE_BITS, []
        for sprite, name in names.items():
            like, moves = sprite_like(session, sprite), walk_kind(session, sprite)
            pieces = tools.count("mapSpriteGraphics", form, sprite)
            if like != sprite:  # An own one has room for more than some can show.
                pieces, used[sprite] = _OWN_PIECES[moves], used[sprite] or used[like]
            across = min(4, max(1, pieces // 4))
            start = tools.start("mapSpriteGraphics", sprite)
            picture = in_blocks(start, pieces, form, across, row_size=8)
            colours = tools.choices("npcPalettes", self._titles, 8, _by_use(used[sprite]))
            views = (View(WHOLE, picture),)
            ref = DataRef(SPRITE_PICTURE, sprite)
            number = len(used[sprite])
            result.append(Page(ref, name, SPRITES, views, colours, 8, number, walks=not moves))
        return result

    def _palette_names(self, used: dict[int, Counter], names: dict[int, str]) -> list[str]:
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
