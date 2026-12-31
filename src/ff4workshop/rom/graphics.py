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


def sprite_place(own: int) -> int:
    """Where an own sprite begins, counted from 0."""
    bank, rest = divmod(own, _SPRITES_IN_BANK)
    return _SPRITES + bank * BANK_SIZE + rest * SPRITE_SIZE


def tileset_place(own: int) -> int:
    """Where an own tileset begins, counted from 0."""
    return _SETS + own * TILESET_ROOM
