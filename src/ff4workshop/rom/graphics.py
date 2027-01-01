"""Where the project's own graphics are, in the third megabyte.

The places are listed at the top of patches/graphics.asm too. The tests compare them.
"""

from ff4workshop.rom.address import BANK_SIZE

ORIGINAL_TILESETS = 16
FIRST_TILESET, OWN_TILESETS = 32, 32
"""Numbers from 16 on are left out, because the editor uses them for the world maps. The game
multiplies the number by 4 in one byte, so 63 is the last."""
FIRST_PALETTE, OWN_PALETTES = 32, 32
"""Sets of colours for maps. The first own one follows the original ones."""
NUMBERS = 64
"""How many tilesets and sets of colours the lists have room for."""

_LISTS = 0x40 * BANK_SIZE
PROPERTIES, PALETTES = _LISTS, _LISTS + 0x4000
TILESETS_LIKE, COLOURS_LIKE = _LISTS + 0x6000, _LISTS + 0x6040
HALVES = 0x43 * BANK_SIZE + 0x4000
"""The second half of each row of colours. The original takes it from the next set."""
PROPERTY_SIZE, PALETTE_SIZE = 0x100, 0x80
OWN_PALETTE = 2 * PALETTE_SIZE
"""An own set has both halves, one after the other."""
PIECES, TILES, MOVING = 0x2400, 0x400, 0x600
"""How many bytes the parts of an own tileset have. They follow each other in this order."""
_SETS, TILESET_ROOM = 0x44 * BANK_SIZE, BANK_SIZE // 2

FIRST_SPRITE, OWN_SPRITES = 128, 64
"""Sprites of characters on maps. The original has 107."""
SPRITE_SIZE = 0x300
SPRITE_MOVES, SPRITE_COLOURS = _LISTS + 0x6080, _LISTS + 0x60C0
MAP_COLOURS = 0xFF
"""In the list of colours: the sprite has those that the map gives to its characters."""
_SPRITES, _SPRITES_IN_BANK = 0x54 * BANK_SIZE, 32

FIRST_BACKDROP, OWN_BACKDROPS = 17, 15
"""Battle backgrounds. A battle has 5 bits for the number."""
BACKDROP_PIECES = 0x3C0
"""The game loads 40 pieces for each."""
FIRST_BACKDROP_COLOURS, BACKDROP_COLOURS = 32, 64
"""Own ones have the numbers 32 to 46 in the editor, and 48 to 62 for the other colours."""
BACKDROP_NUMBERS = FIRST_BACKDROP + OWN_BACKDROPS
ROOM_BACKDROPS, LAYOUTS = _LISTS + 0x6100, _LISTS + 0x6280
OTHER_COLOURS, DARKEN = _LISTS + 0x6300, _LISTS + 0x6320
COLOURS_OF_BACKDROPS = _LISTS + 0x6800
OLD_DARKEN = 0x6FFED
"""The original list of how many steps darker each background gets. (DarkenBattleBGTbl)"""
_BACKDROPS, _BACKDROP_ROOM = 0x41 * BANK_SIZE, 0x400


FIRST_EFFECT = 32
"""The first own picture of a weapon, and of magic."""
OWN_WEAPONS, WEAPON_SIZE = 64, 8 * 24
OWN_MAGIC, MAGIC_SIZE = 40, 128 * 24
FIRST_EFFECT_COLOURS, OWN_EFFECT_COLOURS = 64, 64
"""Sets of 8 colours, which weapons and magic share."""
EFFECT_COLOURS = _LISTS + 0x7000
WEAPON_STARTS = 0xB7B6D
"""The original list of the first piece of each weapon's picture. (WeaponGfxOffsets)"""
_WEAPONS = 0x42 * BANK_SIZE
_MAGIC, _MAGIC_IN_BANK = 0x56 * BANK_SIZE, 10


def weapon_place(own: int) -> int:
    """Where an own picture of a weapon begins, counted from 0."""
    return _WEAPONS + own * WEAPON_SIZE


def magic_place(own: int) -> int:
    """Where an own picture of magic begins, counted from 0."""
    bank, rest = divmod(own, _MAGIC_IN_BANK)
    return _MAGIC + bank * BANK_SIZE + rest * MAGIC_SIZE


def backdrop_place(own: int) -> int:
    """Where the pieces of an own battle background begin, counted from 0."""
    return _BACKDROPS + own * _BACKDROP_ROOM


def backdrop_colours(number: int) -> int:
    """Where the game has some colours of battle backgrounds. The usual ones of a background
    must have its number, so the other ones of the original make room for them."""
    if FIRST_BACKDROP <= number < FIRST_BACKDROP_COLOURS:
        return number + OWN_BACKDROPS
    if FIRST_BACKDROP_COLOURS <= number < FIRST_BACKDROP_COLOURS + OWN_BACKDROPS:
        return number - OWN_BACKDROPS
    return number


def sprite_place(own: int) -> int:
    """Where an own sprite begins, counted from 0."""
    bank, rest = divmod(own, _SPRITES_IN_BANK)
    return _SPRITES + bank * BANK_SIZE + rest * SPRITE_SIZE


def tileset_place(own: int) -> int:
    """Where an own tileset begins, counted from 0."""
    return _SETS + own * TILESET_ROOM
