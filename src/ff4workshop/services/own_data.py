"""What the 3 MB ROM holds: the project's own tilesets, colours and sprites for maps, battle
backgrounds, and pictures and colours of weapons and magic."""

from collections.abc import Iterator

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import (
    BACKDROP_COLOURS,
    BACKDROP_NUMBERS,
    BACKDROP_PIECES,
    COLOURS_LIKE,
    COLOURS_OF_BACKDROPS,
    DARKEN,
    EFFECT_COLOURS,
    FIRST_BACKDROP,
    FIRST_EFFECT,
    FIRST_EFFECT_COLOURS,
    FIRST_SPRITE,
    FIRST_TILESET,
    HALVES,
    LAYOUTS,
    MAGIC_SIZE,
    MAP_COLOURS,
    NUMBERS,
    OLD_DARKEN,
    ORIGINAL_TILESETS,
    OTHER_COLOURS,
    OWN_BACKDROPS,
    OWN_EFFECT_COLOURS,
    OWN_MAGIC,
    OWN_PALETTE,
    OWN_PALETTES,
    OWN_SPRITES,
    OWN_TILESETS,
    OWN_WEAPONS,
    PALETTE_SIZE,
    PALETTES,
    PIECES,
    PROPERTIES,
    PROPERTY_SIZE,
    ROOM_BACKDROPS,
    SPRITE_COLOURS,
    SPRITE_MOVES,
    SPRITE_SIZE,
    TILES,
    TILESETS_LIKE,
    WEAPON_SIZE,
    backdrop_colours,
    backdrop_place,
    magic_place,
    sprite_place,
    tileset_place,
    weapon_place,
)
from ff4workshop.services import own_backdrops as backdrops
from ff4workshop.services import own_effects as effects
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

_ROW = 32
"""Bytes of the colours of a battle background."""
_BOTH = 2 * _ROW
_EFFECT_ROW = 16


def room_taken(session: Session) -> list[tuple[str, int, int]]:
    """For each kind, how many bytes are taken, and how many there are."""
    each = PIECES + TILES + PROPERTY_SIZE, OWN_PALETTE
    return [
        (name, sum(map(bool, session.entries(key))) * size, most * size)
        for name, key, size, most in (
            ("Own tilesets", TILESET_KINDS, each[0], OWN_TILESETS),
            ("Own colours of maps", COLOUR_KINDS, each[1], OWN_PALETTES),
            ("Own sprites of characters", SPRITE_KINDS, SPRITE_SIZE, OWN_SPRITES),
            ("Own battle backgrounds", backdrops.KINDS, BACKDROP_PIECES + _BOTH, OWN_BACKDROPS),
            ("Own weapon pictures", "weaponPictureKinds", WEAPON_SIZE, OWN_WEAPONS),
            ("Own magic pictures", "magicPictureKinds", MAGIC_SIZE, OWN_MAGIC),
            (
                "Own colours of weapons and magic",
                "effectColourKinds",
                _EFFECT_ROW,
                OWN_EFFECT_COLOURS,
            ),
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
    yield from _backdrops(session)
    yield from _effects(session)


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


def _backdrops(session: Session) -> Iterator[tuple[int, bytes, str]]:
    entries, numbers = session.entries, range(BACKDROP_NUMBERS)
    layouts = b"".join(entries(backdrops.LAYOUTS)[i] or bytes(4) for i in numbers)
    others = bytes(backdrop_colours((entries(backdrops.OTHERS)[i] or b"\0")[0]) for i in numbers)
    old = session.rom.data[OLD_DARKEN : OLD_DARKEN + FIRST_BACKDROP]
    colours = bytearray(BACKDROP_COLOURS * _ROW)
    for number in range(BACKDROP_COLOURS):
        if data := entries(backdrops.COLOURS)[number]:
            at = backdrop_colours(number) * _ROW
            colours[at : at + _ROW] = _sized(data, _ROW)
    yield ROOM_BACKDROPS, b"".join(entries(backdrops.ROOMS).blocks), "Battle backgrounds of maps"
    yield LAYOUTS, layouts, "Layouts of battle backgrounds"
    yield OTHER_COLOURS, others, "Other colours of battle backgrounds"
    yield DARKEN, bytes(old[backdrops.drawn_like(session, i)] for i in numbers), "Dark backgrounds"
    yield COLOURS_OF_BACKDROPS, bytes(colours), "Colours of battle backgrounds"
    for number in backdrops.own_backdrops(session):
        own = number - FIRST_BACKDROP
        data = _sized(entries(backdrops.PIECES)[number], BACKDROP_PIECES)
        yield backdrop_place(own), data, f"Own battle background {own + 1}"


def _effects(session: Session) -> Iterator[tuple[int, bytes, str]]:
    colours = b"".join(data or bytes(_EFFECT_ROW) for data in session.entries(effects.PALETTE))
    size = (FIRST_EFFECT_COLOURS + OWN_EFFECT_COLOURS) * _EFFECT_ROW
    yield EFFECT_COLOURS, _sized(colours, size), "Colours of weapons and magic"
    for what, table, size, place, name in (
        (effects.WEAPON, "weaponPictures", WEAPON_SIZE, weapon_place, "Own weapon picture"),
        (effects.MAGIC, "magicPictures", MAGIC_SIZE, magic_place, "Own magic picture"),
    ):
        for number in effects.own_effects(session, what):
            own = number - FIRST_EFFECT
            yield place(own), _sized(session.entries(table)[own], size), f"{name} {own + 1}"


def _sized(data: bytes, size: int) -> bytes:
    if len(data) != size:
        raise DataError("A part of the own graphics has a wrong size")
    return data
