"""New map tiles in unused places, and the row of colours of tiles and pieces.

The game keeps the row with each corner of a tile, and on world maps with each piece.
"""

from operator import is_

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import TILE_PICTURE, WORLD_PICTURE, DataRef
from ff4workshop.rom.graphics import PIECES
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import is_empty_kind, tileset_like
from ff4workshop.services.pictures.store import Store, pieces_of
from ff4workshop.services.tiles import TILE_COUNT

_PIECE, _ROW = 0x3FF, 0x1C00
_CORNERS, _ROWS = 4, 8
PLACED_BY_THE_GAME = {
    96: "Hidden door", 100: "Hidden door, open", 101: "Hidden door, open",
    102: "Hidden door, open", 103: "Hidden door, open", 111: "Open door", 119: "Open chest",
    120: "Closed chest",
}  # fmt: skip
"""The game puts these on the map itself, so a tile can be needed even if no map has it."""
_WALKED_ON = bytes((1, 0))
"""The properties of a plain floor."""
_SOURCES = "mapProperties", "mapLayouts1", "mapLayouts2"


class TileMaker:
    def __init__(self, maps: Maps) -> None:
        self._maps, self.session = maps, maps.session
        self._session = maps.session
        self._editor = MapEditor(maps)
        self.pieces = self._pieces = self._editor.pieces
        self._read_from: tuple = ()
        self._placed: dict[int, frozenset[int]] = {}

    # The row of colours

    def tile_row(self, ref: DataRef, tile: int, corner: int) -> int:
        if ref.kind == WORLD_PICTURE:
            piece = self._pieces.corners(ref, tile)[corner]
            return self._editor.worlds.colours(ref.index, piece)
        return (self._editor.tile_words(ref.index, tile)[corner] & _ROW) >> 10

    def set_tile_rows(self, ref: DataRef, tile: int, rows: dict[int, int], merge=None) -> None:
        """Give corners of a tile other rows. On world maps, everything with the piece changes."""
        if ref.kind == WORLD_PICTURE:
            corners = self._pieces.corners(ref, tile)
            self._set_world(ref, {corners[corner]: row for corner, row in rows.items()}, merge)
        else:
            places = {tile + corner * TILE_COUNT: row for corner, row in rows.items()}
            self._set_words(ref, places, merge)

    def set_piece_row(self, ref: DataRef, piece: int, old: int, new: int) -> None:
        """Give a piece another row in every tile that shows it in the old one."""
        if ref.kind == WORLD_PICTURE:
            self._set_world(ref, {piece: new}, None)
            return
        places = {
            tile + corner * TILE_COUNT: new
            for tile in range(TILE_COUNT)
            for corner, word in enumerate(self._editor.tile_words(ref.index, tile))
            if word & _PIECE == piece and (word & _ROW) >> 10 == old
        }
        if not places:
            raise DataError(
                "No tile shows this piece, so it has no row of its own yet. Choose the row when "
                "you put it into a tile"
            )
        self._set_words(ref, places, None)

    def _set_words(self, ref: DataRef, rows: dict[int, int], merge) -> None:
        _check(rows.values(), _ROWS)
        data = bytearray(self._session.entries("mapTilesets")[ref.index])
        for place, row in rows.items():
            at = place * 2
            word = (data[at] | data[at + 1] << 8) & ~_ROW | row << 10
            data[at : at + 2] = word.to_bytes(2, "little")
        with self._session.step("Change the row of colours", ref, merge):
            self._session.set_entry("mapTilesets", ref.index, bytes(data))

    def _set_world(self, ref: DataRef, rows: dict[int, int], merge) -> None:
        with self._session.step("Change the row of colours", ref, merge):
            for piece, row in rows.items():
                self._editor.worlds.set_colours(ref.index, piece, row)

    # New tiles

    def on_maps(self, tileset: int) -> frozenset[int]:
        """Every tile that a map with this tileset has somewhere."""
        source = tuple(map(self._session.entries, _SOURCES))
        if len(self._read_from) != len(source) or not all(map(is_, source, self._read_from)):
            self._placed, self._read_from = {}, source
        if tileset not in self._placed:
            found = set()
            for number in self._editor.maps_with(tileset):
                found.add(self._editor.property(number, "fill"))
                for tiles in self._editor.layers(number).values():
                    found.update(tiles)
            self._placed[tileset] = frozenset(found)
        return self._placed[tileset]

    def unused(self, ref: DataRef) -> list[int]:
        """Tiles that no map has and that are empty, or still as in the original game.

        Those that only fill places, so that many look the same, come first.
        """
        if ref.kind != TILE_PICTURE:
            return []
        session, own = self._session, ref.index
        like = tileset_like(session, own)
        taken = self.on_maps(own) | PLACED_BY_THE_GAME.keys()
        empty = set(self.empty(ref)) - taken
        if is_empty_kind(session, own):
            return sorted(empty)
        taken |= self.on_maps(like)
        words, first = self._words(session.entries, own), self._words(session.original, like)
        flags = session.entries("mapTileProperties")[own]
        before = session.original("mapTileProperties")[like]
        store = Store(session)
        now, then = pieces_of(session, own).start, pieces_of(session, like).start
        size = self._pieces.size(ref)

        def is_original(tile: int) -> bool:
            at = tile * 2
            return (
                words[tile] == first[tile]
                and flags[at : at + 2] == before[at : at + 2]
                and all(
                    store.read(now + place, size) == store.original(then + place, size)
                    for place in ((word & _PIECE) * size for word in words[tile])
                    if place < PIECES  # Unused places can name pieces that are never loaded.
                )
            )

        found = [tile for tile in range(TILE_COUNT) if tile not in taken and is_original(tile)]
        found += empty.difference(found)
        return sorted(found, key=lambda tile: (-words.count(words[tile]), tile))

    def empty(self, ref: DataRef) -> list[int]:
        """Tiles that show nothing and that no map has. In a copy, those that maps with the
        original show stay out: it can be a black tile that a map with the copy will need."""
        tileset, session = ref.index, self._session
        needed = self.on_maps(tileset)
        if not is_empty_kind(session, tileset):
            like = tileset_like(session, tileset)
            now, before = self._words(session.entries, tileset), self._words(session.original, like)
            needed |= {t for t in self.on_maps(like) if now[t] == before[t]}
        return [t for t in range(TILE_COUNT) if t not in needed and self.is_empty(ref, t)]

    def is_empty(self, ref: DataRef, tile: int) -> bool:
        """Whether a tile shows nothing at all, and does nothing."""
        flags = self._session.entries("mapTileProperties")[ref.index]
        if any(flags[tile * 2 : tile * 2 + 2]):
            return False
        return all(self._pieces.is_blank(ref, piece) for piece in self._pieces.corners(ref, tile))

    @staticmethod
    def _words(entries, tileset: int) -> list[tuple[int, ...]]:
        data = entries("mapTilesets")[tileset]
        words = [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]
        return [tuple(words[tile::TILE_COUNT]) for tile in range(TILE_COUNT)]

    def room(self, ref: DataRef) -> int:
        """How many new tiles there can be."""
        return min(len(self.unused(ref)), len(self._pieces.free(ref)) // _CORNERS)

    def why_no_tile(self, ref: DataRef) -> str:
        """Empty if there can be a new one."""
        if ref.kind != TILE_PICTURE:
            return "Only the tilesets under Map tiles have places for new tiles"
        if len(self._pieces.free(ref)) < _CORNERS:
            return (
                "This tileset has no room for more graphics. One of your own has: click New "
                "tileset from this one"
            )
        if not self.unused(ref):
            return (
                "The maps use every tile of this tileset, and there cannot be more than "
                f"{TILE_COUNT}. Open a tile that you do not need, and draw over it"
            )
        return ""

    def new_tile(self, ref: DataRef, row: int) -> int:
        """Make an empty tile with four pieces of its own in place of an unused one."""
        if why := self.why_no_tile(ref):
            raise DataError(why)
        _check([row], _ROWS)
        session, tile = self._session, self.unused(ref)[0]
        pieces, size = self._pieces.free(ref)[:_CORNERS], self._pieces.size(ref)
        start = pieces_of(session, ref.index).start
        data = bytearray(session.entries("mapTilesets")[ref.index])
        flags = bytearray(session.entries("mapTileProperties")[ref.index])
        for corner, piece in enumerate(sorted(pieces)):
            at = (tile + corner * TILE_COUNT) * 2
            data[at : at + 2] = (piece | row << 10).to_bytes(2, "little")
        flags[tile * 2 : tile * 2 + 2] = _WALKED_ON
        with session.step(f"New tile {tile}", ref):
            Store(session).write({start + piece * size: bytes(size) for piece in pieces})
            session.set_entry("mapTilesets", ref.index, bytes(data))
            session.set_entry("mapTileProperties", ref.index, bytes(flags))
        return tile


def _check(rows, most: int) -> None:
    if not all(0 <= row < most for row in rows):
        raise DataError("There is no such row of colours")
