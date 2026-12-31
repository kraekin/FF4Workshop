"""A tileset while tiles of another one go into it. See tile_taking.py."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cached_property

from ff4workshop.codecs.graphics import pack_tiles, unpack_tiles
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import TILE_PICTURE, DataRef
from ff4workshop.services.own_graphics import FOUR_BIT_SETS, tileset_like
from ff4workshop.services.pictures.map_pages import LIT
from ff4workshop.services.pictures.store import TILESET_MOVING, Store, moving_of, pieces_of
from ff4workshop.services.pictures.tile_colours import IN_ROW, Fit, TargetColours, Wish
from ff4workshop.services.pictures.tile_making import TileMaker
from ff4workshop.services.tiles import ANIMATED, TILE_COUNT, WATER, WATER_SET, TileSet

GROUPS, IN_GROUP, _FRAMES = 4, 4, 4
_CORNERS, _SHOWN = 4, 64
_PIECE, _FRONT, _FLIP_X, _FLIP_Y = 0x3FF, 0x2000, 0x4000, 0x8000
_HALF = IN_ROW // 2


@dataclass(frozen=True)
class Taken:
    """What happened when tiles were taken over."""

    tiles: tuple[int, ...]
    """Their places in the new tileset."""
    matched: int
    """How many of them have other colours now, because theirs are not here."""
    rows: tuple[int, ...]
    """The rows of colours that came along."""
    still: int
    """How many moved or lit up before, and do not here."""


def _flipped(pixels: bytes, flip: int) -> bytes:
    rows = [pixels[at : at + 8] for at in range(0, _SHOWN, 8)]
    if flip & _FLIP_Y:
        rows.reverse()
    return b"".join(row[::-1] if flip & _FLIP_X else row for row in rows)


class TilesetWork:
    """A tileset while it changes. Nothing is in the project until it is saved."""

    def __init__(
        self, maker: TileMaker, tileset: int, palette: int, free: set[int], gone: Iterable[int]
    ) -> None:
        """Free are rows of colours that can be filled, and gone the tiles that are replaced."""
        self._session = maker.session
        self._tileset, session = tileset, self._session
        self._ref = DataRef(TILE_PICTURE, tileset)
        self._like = tileset_like(session, tileset)
        self._depth = 4 if self._like in FOUR_BIT_SETS else 3
        store, place = Store(session), pieces_of(session, tileset)
        data = unpack_tiles(store.read(place.start, place.length), self._depth)
        self._pixels = [data[i : i + _SHOWN] for i in range(0, len(data), _SHOWN)]
        place = moving_of(session, tileset)
        data = unpack_tiles(store.read(place.start, place.length), 3)
        size = _SHOWN * _FRAMES * IN_GROUP
        self._groups = [data[i : i + size] for i in range(0, len(data), size)]
        words = session.entries("mapTilesets")[tileset]
        self._words = [words[i] | words[i + 1] << 8 for i in range(0, len(words), 2)]
        self._flags = bytearray(session.entries("mapTileProperties")[tileset])
        colours, lit = TileSet(session, tileset, palette).base_colours, LIT.get(self._like, ())
        self.colours = TargetColours(colours, free, frozenset(lit))
        gone, usable = set(gone), maker.pieces.usable(self._ref)
        kept = {word & _PIECE for i, word in enumerate(self._words) if i % TILE_COUNT not in gone}
        order = maker.pieces.free(self._ref)
        order += sorted(usable - kept - set(order))
        self._free = dict.fromkeys(piece for piece in order if piece not in kept)
        """In the order in which they are taken."""
        self._places: dict[bytes, int] = {}
        for piece in (*self._free, *(kept & usable)):
            self._places[self._pixels[piece]] = piece
        self._free_groups = [
            group for group in range(GROUPS)
            if self._like and kept.isdisjoint(ANIMATED[group * IN_GROUP :][:IN_GROUP])
        ]  # fmt: skip

    # Taking tiles

    def take(self, source: TileSet, places: Mapping[int, int]) -> Taken:
        reader = _Source(source)
        words = dict.fromkeys(w for tile in places.values() for w in source.corners(tile))
        self.colours.bring(self._wish(reader, word) for word in words)
        matched, still = set(), set()
        for to, tile in sorted(places.items()):
            for corner, word in enumerate(source.corners(tile)):
                new, exact, moves = self._corner(reader, word)
                self._words[to + corner * TILE_COUNT] = new
                if not exact:
                    matched.add(to)
                if not moves:
                    still.add(to)
            flags = self._session.entries("mapTileProperties")[source.graphics]
            self._flags[to * 2 : to * 2 + 2] = flags[tile * 2 : tile * 2 + 2]
        return Taken(tuple(sorted(places)), len(matched), tuple(self.colours.brought), len(still))

    def _can_move(self, source: "_Source", piece: int) -> bool:
        return source.moves(piece) and self._like != 0

    def _wish(self, source: "_Source", word: int) -> Wish:
        """The colours of a corner of a tile."""
        piece, row = word & _PIECE, word >> 10 & 7
        most = IN_ROW if self._depth == 4 and not self._can_move(source, piece) else _HALF
        same = source.lights(row) if source.like == self._like else frozenset()
        return Wish(row, source.colours(row), source.used(piece), most, same)

    def _corner(self, source: "_Source", word: int) -> tuple[int, bool, bool]:
        """The new word, whether the colours are the same, and whether it still moves."""
        piece, moving = word & _PIECE, source.moves(word & _PIECE)
        can_move, wish = self._can_move(source, piece), self._wish(source, word)
        fit = self.colours.fit(wish)
        exact = not fit.wrong
        lost = any(c in source.lights(wish.row) - wish.lights for c, _ in wish.used)
        keep = word & (_FRONT | _FLIP_X | _FLIP_Y) | fit.row << 10
        if can_move and (group := self._group(source.group(piece), fit)) is not None:
            number = ANIMATED.start + group * IN_GROUP + (piece - ANIMATED.start) % IN_GROUP
            return keep | number, exact, not lost
        pixels = source.pixels(piece).translate(fit.table())
        if piece in WATER and source.like == self._like == WATER_SET:
            if self._pixels[piece] == pixels:
                return keep | piece, exact, not lost
            lost = True
        number, flip = self._piece(pixels)
        flows = piece in WATER and source.like == WATER_SET != self._like
        return keep ^ flip | number, exact, not (lost or moving or flows)

    def _piece(self, pixels: bytes) -> tuple[int, int]:
        """The place of a piece, and how it has to be mirrored there."""
        for flip in (0, _FLIP_X, _FLIP_Y, _FLIP_X | _FLIP_Y):
            piece = self._places.get(_flipped(pixels, flip))
            if piece is not None:
                self._free.pop(piece, None)
                return piece, flip
        if not self._free:
            raise DataError(
                "This tileset has no room for more graphics. Clear tiles that you do not need, "
                "or take fewer at once"
            )
        piece = next(iter(self._free))
        del self._free[piece]
        if self._places.get(self._pixels[piece]) == piece:
            del self._places[self._pixels[piece]]
        self._pixels[piece], self._places[pixels] = pixels, piece
        return piece, 0

    def _group(self, pixels: bytes, fit: Fit) -> int | None:
        """The place of a group of moving pieces. None if there is no room."""
        pixels = pixels.translate(fit.table())
        if pixels in self._groups:
            group = self._groups.index(pixels)
            if group in self._free_groups:
                self._free_groups.remove(group)
            return group
        if not self._free_groups:
            return None
        group = self._free_groups.pop(0)
        self._groups[group] = pixels
        return group

    def clear(self, tile: int) -> None:
        number, _ = self._piece(bytes(_SHOWN))
        for corner in range(_CORNERS):
            self._words[tile + corner * TILE_COUNT] = number
        self._flags[tile * 2 : tile * 2 + 2] = bytes(2)

    def save(self) -> None:
        session, own = self._session, pieces_of(self._session, self._tileset)
        words = b"".join(word.to_bytes(2, "little") for word in self._words)
        for table, index, data in (
            (own.table, own.index, pack_tiles(b"".join(self._pixels), self._depth)),
            (TILESET_MOVING, own.index, pack_tiles(b"".join(self._groups), 3)),
            ("mapTilesets", self._tileset, words),
            ("mapTileProperties", self._tileset, bytes(self._flags)),
        ):
            if data != session.entries(table)[index]:
                session.set_entry(table, index, data)


class _Source:
    """The tileset that tiles come from."""

    def __init__(self, tiles: TileSet) -> None:
        self._tiles, self.like = tiles, tiles.like
        self._used: dict[int, tuple[tuple[int, int], ...]] = {}

    @cached_property
    def _colours(self) -> list[int]:
        return self._tiles.base_colours

    def colours(self, row: int) -> tuple[int, ...]:
        return tuple(self._colours[row * IN_ROW : (row + 1) * IN_ROW])

    def lights(self, row: int) -> frozenset[int]:
        """The colours of a row that light up."""
        return frozenset(c for at, c in LIT.get(self.like, ()) if at == row)

    def moves(self, piece: int) -> bool:
        return self.like != 0 and piece in ANIMATED

    def pixels(self, piece: int) -> bytes:
        return self._tiles.pixels(piece)

    def group(self, piece: int) -> bytes:
        return self._tiles.moving((piece - ANIMATED.start) // IN_GROUP)

    def used(self, piece: int) -> tuple[tuple[int, int], ...]:
        """How often a piece shows each colour. One that moves has those of its whole group."""
        if piece not in self._used:
            pixels = self.group(piece) if self.moves(piece) else self.pixels(piece)
            found = Counter(pixels)
            del found[0]
            self._used[piece] = tuple(sorted(found.items()))
        return self._used[piece]
