"""Building a tileset from the tiles of others. Only the project's own ones can be built.

A tile brings its four pieces, what it does, and its movement. Pieces that are there already,
also mirrored ones, are used again.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ff4workshop.codecs.graphics import pack_palette
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import TILE_PICTURE, DataRef
from ff4workshop.rom.graphics import FIRST_PALETTE, PALETTE_SIZE
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import (
    colour_numbers,
    is_own_tileset,
    tileset_like,
)
from ff4workshop.services.pictures.tile_colours import IN_ROW, ROWS
from ff4workshop.services.pictures.tile_making import PLACED_BY_THE_GAME, TileMaker
from ff4workshop.services.pictures.tileset_work import GROUPS, IN_GROUP, Taken, TilesetWork
from ff4workshop.services.tiles import ANIMATED, TILE_COUNT, TileSet

ACROSS = 8
"""How many tiles the lists show side by side."""


@dataclass(frozen=True)
class Room:
    """How much of a tileset is taken, and how much there can be."""

    tiles: int
    pieces: int
    most_pieces: int
    moving: int
    most_moving: int
    rows: int
    most_rows: int = ROWS - 1
    most_tiles: int = TILE_COUNT


class TileTaker:
    def __init__(self, maps: Maps) -> None:
        self._maps, self._session = maps, maps.session
        self.maker = TileMaker(maps)
        self._pieces = self.maker.pieces

    # What there is

    def why_not(self, tileset: int) -> str:
        """Why no tiles can be put into a tileset, or nothing."""
        if is_own_tileset(tileset):
            return ""
        return "This tileset belongs to the original game. Make your own copy of it to add tiles"

    def empty(self, tileset: int) -> list[int]:
        """Tiles that show nothing and that no map needs."""
        return self.maker.empty(DataRef(TILE_PICTURE, tileset))

    def not_needed(self, tileset: int) -> list[int]:
        """Tiles that no map has, except for those the game puts on maps itself."""
        ref, kept = DataRef(TILE_PICTURE, tileset), PLACED_BY_THE_GAME.keys()
        kept |= self.maker.on_maps(tileset)
        return [t for t in range(TILE_COUNT) if t not in kept and not self.maker.is_empty(ref, t)]

    def room(self, tileset: int, palette: int) -> Room:
        ref = DataRef(TILE_PICTURE, tileset)
        shown = {piece for tile in range(TILE_COUNT) for piece in self._pieces.corners(ref, tile)}
        usable = self._pieces.usable(ref)
        moves = tileset_like(self._session, tileset) != 0
        groups = {(piece - ANIMATED.start) // IN_GROUP for piece in shown if piece in ANIMATED}
        return Room(
            sum(not self.maker.is_empty(ref, tile) for tile in range(TILE_COUNT)),
            len(shown & usable), len(usable),
            len(groups) if moves else 0, GROUPS if moves else 0,
            len(self.used_rows(tileset, palette)),
        )  # fmt: skip

    def used_rows(self, tileset: int, palette: int) -> set[int]:
        """The rows of colours that tiles show, also those of maps that have the same colours."""
        fields, found = self._maps.map_fields, set()
        sets = {tileset}
        for number, data in enumerate(self._session.entries("mapProperties")):
            if fields["palette"].read(data) == palette and self._maps.is_used(number):
                sets.add(fields["graphics"].read(data))
        for one in sets:
            ref = DataRef(TILE_PICTURE, one)
            for tile in range(TILE_COUNT):
                for corner, piece in enumerate(self._pieces.corners(ref, tile)):
                    if not self._pieces.is_blank(ref, piece):
                        found.add(self.maker.tile_row(ref, tile, corner))
        return found - {0}

    # Where tiles go

    def places(self, tileset: int, tiles: Iterable[int]) -> dict[int, int]:
        """Unused places for some tiles: which place gets which tile.

        Doors and chests keep their number, because the game looks for them there. A block
        stays together if there is room for it.
        """
        ref, tiles = DataRef(TILE_PICTURE, tileset), sorted(set(tiles))
        empty = set(self.empty(tileset))
        found = {t: t for t in tiles if t in PLACED_BY_THE_GAME and t in empty}
        rest = [t for t in tiles if t not in found]
        free = [t for t in self.maker.unused(ref) if t not in found]
        if len(rest) > len(free):
            room = f"There is room for {len(free)} more" if free else "There is no room for more"
            raise DataError(f"{room}. Clear tiles that you do not need, or put these over them")
        return found | (_as_block(rest, set(free)) or dict(zip(sorted(free[: len(rest)]), rest,
                                                               strict=True)))  # fmt: skip

    # Changing

    def take(
        self, target: int, palette: int, source: int, source_palette: int,
        places: Mapping[int, int], bring: bool = True,
    ) -> Taken:  # fmt: skip
        """Put tiles of another tileset at some places. Every call is one step.

        With bring, their colours go to free rows of the target's, if these are the project's own.
        """
        self._check(target, places)
        free: set[int] = set()
        if bring and palette >= FIRST_PALETTE and palette in colour_numbers(self._session):
            free = set(range(1, ROWS)) - self.used_rows(target, palette)
        work = TilesetWork(self.maker, target, palette, free, places)
        taken = work.take(TileSet(self._session, source, source_palette), places)
        name = f"Take {len(places)} tiles" if len(places) > 1 else "Take a tile"
        with self._session.step(name, DataRef(TILE_PICTURE, target)):
            work.save()
            if taken.rows:
                self._session.set_entry("mapPalettes", palette, self._with_rows(palette, work))
        return taken

    def clear(self, tileset: int, tiles: Iterable[int]) -> None:
        """Make tiles empty, so that their places and pieces can be used again."""
        tiles = sorted(set(tiles))
        self._check(tileset, tiles)
        work = TilesetWork(self.maker, tileset, 0, set(), tiles)
        for tile in tiles:
            work.clear(tile)
        name = f"Clear {len(tiles)} tiles" if len(tiles) > 1 else "Clear a tile"
        with self._session.step(name, DataRef(TILE_PICTURE, tileset)):
            work.save()

    def _with_rows(self, palette: int, work: TilesetWork) -> bytes:
        """An own set of colours with its new rows. All tilesets show the first half of a row,
        and the other halves follow after all the first ones."""
        data = bytearray(self._session.entries("mapPalettes")[palette])
        for row in work.colours.brought:
            colours = pack_palette(work.colours.values[row * IN_ROW :][:IN_ROW])
            for half in (0, 1):
                at, size = half * PALETTE_SIZE + row * IN_ROW, IN_ROW
                data[at : at + size] = colours[half * size :][:size]
        return bytes(data)

    def _check(self, tileset: int, tiles: Iterable[int]) -> None:
        if why := self.why_not(tileset):
            raise DataError(why)
        if not all(0 <= tile < TILE_COUNT for tile in tiles):
            raise DataError("There is no such place in a tileset")


def _as_block(tiles: list[int], free: set[int]) -> dict[int, int] | None:
    """Places with the same shape."""
    if not tiles:
        return {}
    columns = [tile % ACROSS for tile in tiles]
    left, top = min(columns), tiles[0] // ACROSS
    width, height = max(columns) - left + 1, tiles[-1] // ACROSS - top + 1
    for y in range(TILE_COUNT // ACROSS - height + 1):
        for x in range(ACROSS - width + 1):
            move = (y - top) * ACROSS + x - left
            if all(tile + move in free for tile in tiles):
                return {tile + move: tile for tile in tiles}
    return None
