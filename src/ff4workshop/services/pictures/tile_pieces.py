"""The 8 by 8 pieces that map tiles are put together from: which are free, and copies of them."""

from collections import defaultdict
from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import TILE_PICTURE, WORLD_PICTURE, DataRef
from ff4workshop.model.entries import Entries
from ff4workshop.model.pictures import Form
from ff4workshop.project.session import Session
from ff4workshop.services.own_graphics import (
    FOUR_BIT_SETS,
    TILESET_KINDS,
    tileset_like,
    tileset_numbers,
)
from ff4workshop.services.pictures.pages import PageTools
from ff4workshop.services.pictures.store import Store, pieces_of
from ff4workshop.services.tiles import (
    ANIMATED,
    FOUR_BIT_TILES,
    LOADED_TILES,
    TILE_COUNT,
    WATER,
    WATER_REWRITES,
    WATER_SET,
)
from ff4workshop.services.world_tiles import MOVING_GRAPHICS

_PIECE = 0x3FF
_CORNERS = 4


@dataclass(frozen=True)
class _Kind:
    """Where the pieces of a tileset are."""

    table: str
    index: int
    start: int
    size: int
    own: int
    """How many it has itself. The game may load more, which belong to something else."""
    loaded: int
    moving: frozenset[int]


class TilePieces:
    def __init__(self, session: Session) -> None:
        self._session, self._tools = session, PageTools(session)
        self._found: dict[DataRef, _Kind] = {}
        self._found_in: Entries | None = None
        self._read_from: tuple = ()
        self._users: dict[int, set[tuple[DataRef, int]]] = {}
        self._used: set[int] = set()
        """Every byte that any tile shows."""

    @property
    def _kinds(self) -> dict[DataRef, _Kind]:
        """Every tileset there is now. The project can have more than the original."""
        source = self._session.entries(TILESET_KINDS)
        if source is not self._found_in:
            numbers = tileset_numbers(self._session)
            self._found = {DataRef(TILE_PICTURE, i): self._field(i) for i in numbers}
            self._found |= {DataRef(WORLD_PICTURE, i): self._world(i) for i in range(3)}
            self._found_in, self._users = source, {}
        return self._found

    def _field(self, number: int) -> _Kind:
        like = tileset_like(self._session, number)
        four = like in FOUR_BIT_SETS
        form = Form.FOUR_BITS if four else Form.THREE_BITS
        loaded = FOUR_BIT_TILES if four else LOADED_TILES
        place = pieces_of(self._session, number)
        own = min(self._tools.count(place.table, form, place.index), loaded)
        moving = set(ANIMATED) if like else set()
        moving |= set(WATER) if like == WATER_SET else set()
        return _Kind(
            place.table, place.index, place.start, form.size, own, loaded, frozenset(moving)
        )

    def _world(self, world: int) -> _Kind:
        table, size = "worldGraphics", Form.WORLD.size
        own = self._tools.count(table, Form.WORLD, world)
        start = self._tools.start(table, world)
        return _Kind(table, world, start, size, own, own, frozenset(MOVING_GRAPHICS[world]))

    def size(self, ref: DataRef) -> int:
        """How many bytes a piece has."""
        return self._kinds[ref].size

    # Who uses what

    def corners(self, ref: DataRef, tile: int) -> list[int]:
        """The pieces of a tile."""
        if ref.kind == WORLD_PICTURE:
            data = self._session.entries("worldTilesets")[ref.index]
            return [data[tile + corner * TILE_COUNT] for corner in range(_CORNERS)]
        data = self._session.entries("mapTilesets")[ref.index]
        places = [(tile + corner * TILE_COUNT) * 2 for corner in range(_CORNERS)]
        return [(data[at] | data[at + 1] << 8) & _PIECE for at in places]

    def _look_up(self) -> dict[int, set[tuple[DataRef, int]]]:
        """Which tiles show each place in the ROM. Some tilesets have the same graphics."""
        kinds = self._kinds
        source = tuple(map(self._session.entries, ("mapTilesets", "worldTilesets")))
        if not self._users or any(a is not b for a, b in zip(source, self._read_from, strict=True)):
            self._users, self._used, self._read_from = defaultdict(set), set(), source
            for ref, kind in kinds.items():
                for tile in range(TILE_COUNT):
                    for piece in self.corners(ref, tile):
                        if piece not in kind.moving and piece < kind.loaded:
                            at = kind.start + piece * kind.size
                            self._users[at].add((ref, tile))
                            self._used.update(range(at, at + kind.size))
        return self._users

    def users(self, ref: DataRef, piece: int) -> set[tuple[DataRef, int]]:
        """The tiles that show a piece, also in other tilesets with the same graphics."""
        kind = self._kinds[ref]
        if piece in kind.moving or piece >= kind.loaded:
            return {(ref, t) for t in range(TILE_COUNT) if piece in self.corners(ref, t)}
        return set(self._look_up().get(kind.start + piece * kind.size, ()))

    def usable(self, ref: DataRef) -> set[int]:
        """The pieces that a tileset can change and that stay as they are in the game."""
        kind = self._kinds[ref]
        found = set(range(kind.own)) - kind.moving
        if ref.kind == TILE_PICTURE and tileset_like(self._session, ref.index) == WATER_SET:
            found -= set(WATER_REWRITES)
        return found

    def is_blank(self, ref: DataRef, piece: int) -> bool:
        """Whether nothing is on a piece. One that moves counts as something."""
        kind = self._kinds[ref]
        if piece in kind.moving:
            return False
        at = piece * kind.size
        data = self._session.entries(kind.table)[kind.index][at : at + kind.size]
        return piece >= kind.loaded or (piece < kind.own and not any(data))

    def free(self, ref: DataRef) -> list[int]:
        """Pieces that no tile shows. The empty ones come first, and what the user drew last."""
        kind, found = self._kinds[ref], []
        self._look_up()
        like = tileset_like(self._session, ref.index) if ref.kind == TILE_PICTURE else None
        for piece in sorted(self.usable(ref)):
            at = kind.start + piece * kind.size
            # Another tileset may read this place with pieces that begin somewhere else.
            if self._used.isdisjoint(range(at, at + kind.size)):
                found.append(piece)
        data = self._session.entries(kind.table)[kind.index]
        # The original one, which an own one began as.
        first = kind.start if like is None else pieces_of(self._session, like).start
        original, blank = self._session.rom.data, bytes(kind.size)

        def order(piece: int) -> tuple[int, int]:
            at = piece * kind.size
            now = data[at : at + kind.size]
            drawn = now != original[first + at : first + at + kind.size]
            return (0 if now == blank else 2 if drawn else 1), piece

        return sorted(found, key=order)

    def why_no_drawing(self, ref: DataRef, piece: int) -> str:
        """Empty if a piece can be drawn on the page of its tileset."""
        kind = self._kinds[ref]
        if piece in kind.moving:
            return "This piece moves. Its pictures are in the group Animated map tiles"
        if piece >= kind.own:
            return "The game has no picture of its own for this piece"
        return ""

    # Copies

    def shared(self, ref: DataRef, tile: int) -> list[int]:
        """The pieces of a tile that other tiles show too, without those that move or that
        the game never loads."""
        kind = self._kinds[ref]
        return [
            piece for piece in dict.fromkeys(self.corners(ref, tile))
            if piece not in kind.moving and piece < kind.loaded
            and self.users(ref, piece) != {(ref, tile)}
        ]  # fmt: skip

    def why_no_copy(self, ref: DataRef, tile: int) -> str:
        """Empty if a tile can have a copy of its own."""
        shared, free = self.shared(ref, tile), len(self.free(ref))
        if not shared:
            return "No other tile shows these pieces"
        if free < len(shared):
            rest = f"only {free} are" if free > 1 else "only 1 is" if free else "none is"
            return f"The tile shares {len(shared)} pieces, but {rest} free in this tileset"
        return ""

    def own_copy(self, ref: DataRef, tile: int, place: int) -> None:
        """Copy the shared pieces of a tile to free places, so that it can change alone."""
        if why := self.why_no_copy(ref, tile):
            raise DataError(why)
        kind, session = self._kinds[ref], self._session
        store = Store(session)
        new = dict(zip(self.shared(ref, tile), self.free(ref), strict=False))
        with session.step(f"Give tile {tile} its own pieces", place):
            store.write({
                kind.start + to * kind.size: store.read(kind.start + piece * kind.size, kind.size)
                for piece, to in new.items()
            })  # fmt: skip
            if ref.kind == WORLD_PICTURE:
                self._point_world(ref.index, tile, new)
            else:
                self._point_field(ref.index, tile, new)

    def _point_field(self, tileset: int, tile: int, new: dict[int, int]) -> None:
        data = bytearray(self._session.entries("mapTilesets")[tileset])
        for corner in range(_CORNERS):
            at = (tile + corner * TILE_COUNT) * 2
            word = data[at] | data[at + 1] << 8
            word = word & ~_PIECE | new.get(word & _PIECE, word & _PIECE)
            data[at : at + 2] = word.to_bytes(2, "little")
        self._session.set_entry("mapTilesets", tileset, bytes(data))

    def _point_world(self, world: int, tile: int, new: dict[int, int]) -> None:
        """On world maps the colours belong to the piece, so the copy gets the same."""
        data = bytearray(self._session.entries("worldTilesets")[world])
        colours = bytearray(self._session.entries("worldPaletteAssignments")[world])
        for corner in range(_CORNERS):
            at = tile + corner * TILE_COUNT
            data[at] = new.get(data[at], data[at])
        for piece, to in new.items():
            colours[to] = colours[to] & 0x0F | colours[piece] & 0xF0
        self._session.set_entry("worldTilesets", world, bytes(data))
        self._session.set_entry("worldPaletteAssignments", world, bytes(colours))


def tileset_of(graphics: int, world: int | None) -> DataRef:
    """The page of the graphics window for the tiles of a map."""
    return DataRef(TILE_PICTURE, graphics) if world is None else DataRef(WORLD_PICTURE, world)
