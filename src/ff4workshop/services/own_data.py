"""What the 3 MB ROM holds: the project's own tilesets, colours and sprites for maps."""

from collections.abc import Iterator

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import (
    COLOURS_LIKE,
    FIRST_SPRITE,
    FIRST_TILESET,
    HALVES,
    MAP_COLOURS,
    NUMBERS,
    ORIGINAL_TILESETS,
    OWN_PALETTE,
    OWN_PALETTES,
    OWN_SPRITES,
    OWN_TILESETS,
    PALETTE_SIZE,
    PALETTES,
    PIECES,
    PROPERTIES,
    PROPERTY_SIZE,
    SPRITE_COLOURS,
    SPRITE_MOVES,
    SPRITE_SIZE,
    TILES,
    TILESETS_LIKE,
    sprite_place,
    tileset_place,
)
from ff4workshop.services.own_graphics import (
    COLOUR_KINDS,
    SPRITE_KINDS,
    SPRITE_PIECES,
    TILESET_KINDS,
    both_halves,
    colour_numbers,
    colours_like,
    tileset_like,
    tileset_numbers,
)
from ff4workshop.services.pictures.store import TILESET_MOVING, TILESET_PIECES
from ff4workshop.services.sprites import own_colours, walk_kind


def room_taken(session: Session) -> list[tuple[str, int, int]]:
    """For each kind, how many bytes are taken, and how many there are."""
    each = PIECES + TILES + PROPERTY_SIZE, OWN_PALETTE
    return [
        (name, sum(map(bool, session.entries(key))) * size, most * size)
        for name, key, size, most in (
            ("Own tilesets", TILESET_KINDS, each[0], OWN_TILESETS),
            ("Own colours of maps", COLOUR_KINDS, each[1], OWN_PALETTES),
            ("Own sprites of characters", SPRITE_KINDS, SPRITE_SIZE, OWN_SPRITES),
        )
    ]


def graphics_data(session: Session) -> Iterator[tuple[int, bytes, str]]:
    """Everything for the third megabyte: the place, the bytes and a name for each part."""
    tilesets = tileset_numbers(session)
    known, colours = set(tilesets), set(colour_numbers(session))
    for number in range(NUMBERS):
        flags = session.entries("mapTileProperties")[number] if number in known else b""
        flags = _sized(flags or bytes(PROPERTY_SIZE), PROPERTY_SIZE)
        yield PROPERTIES + number * PROPERTY_SIZE, flags, "Properties of tiles"
        both = both_halves(session, number) if number in colours else bytes(OWN_PALETTE)
        for start, half in ((PALETTES, both[:PALETTE_SIZE]), (HALVES, both[PALETTE_SIZE:])):
            yield start + number * PALETTE_SIZE, half, "Colours of maps"
    like = bytearray(NUMBERS)
    for number in tilesets:
        like[number] = tileset_like(session, number)
    yield TILESETS_LIKE, bytes(like), "Kinds of tilesets"
    yield COLOURS_LIKE, bytes(colours_like(session, i) for i in range(NUMBERS)), "Kinds of colours"
    for number in tilesets[ORIGINAL_TILESETS:]:
        own = number - FIRST_TILESET
        at = tileset_place(own)
        parts = (
            _sized(session.entries(TILESET_PIECES)[own], PIECES),
            _sized(session.entries("mapTilesets")[number], TILES),
            session.entries(TILESET_MOVING)[own],
        )
        yield at, b"".join(parts), f"Own tileset {own + 1}"

    yield from _sprites(session)


def _sprites(session: Session) -> Iterator[tuple[int, bytes, str]]:
    moves, colours = bytearray(OWN_SPRITES), bytearray([MAP_COLOURS]) * OWN_SPRITES
    for own, kind in enumerate(session.entries(SPRITE_KINDS)):
        if kind:
            number = FIRST_SPRITE + own
            moves[own] = walk_kind(session, number)
            palette = own_colours(session, number)
            colours[own] = MAP_COLOURS if palette is None else palette
            data = _sized(session.entries(SPRITE_PIECES)[number], SPRITE_SIZE)
            yield sprite_place(own), data, f"Own sprite {own + 1}"
    yield SPRITE_MOVES, bytes(moves), "How own sprites move"
    yield SPRITE_COLOURS, bytes(colours), "Colours of own sprites"


def _sized(data: bytes, size: int) -> bytes:
    if len(data) != size:
        raise DataError("A part of the own graphics has a wrong size")
    return data
