"""The objects that a cutscene can show, and how each is put together.

The game keeps the pictures of all vehicles and effects in memory on every world map. How they are
put together comes from the everything8215/ff4 disassembly (field/sprite.asm, field/special.asm
and field/field_data.asm, GPL-3.0). services/cutscenes/pictures.py finds their pixels.
"""

from dataclasses import dataclass
from functools import cache

from ff4workshop.model.cutscene import Turn

FIRE = 19
"""The number of an object."""
WHITE, FLASHING, PARTY = 0xF0, 0xF1, 0xF2
"""Colours that are no set of the game: all white, the changing ones of the Lunar Whale, and those
of the character that is seen on the map."""
FLIP, UPSIDE_DOWN, EFFECTS, BIG = 0x40, 0x80, 0x01, 0x02
"""Looks of a part: mirrored, upside down, from the second half of the pictures, and 16 by 16."""
_IN_FRONT = 0x20
_FIRST_OF_CHARACTERS, _FIRST_OF_EFFECTS = 0x20, 0x1A0
"""On a map with rooms, the pieces between these belong to its characters."""


@dataclass(frozen=True, slots=True)
class Part:
    x: int
    y: int
    tile: int
    look: int

    @property
    def size(self) -> int:
        return 16 if self.look & BIG else 8


@dataclass(frozen=True, slots=True)
class Picture:
    frames: tuple[tuple[Part, ...], ...]
    """1, 2, 4 or 8 of them, shown one after another."""
    speed: int = 0
    """Each is shown for 1, 2, 4... screens. This is how often to double."""

    def frame(self, time: int) -> tuple[Part, ...]:
        return self.frames[time >> self.speed & len(self.frames) - 1]

    @property
    def box(self) -> tuple[int, int, int, int]:
        """Left, top, right and bottom."""
        parts = [part for frame in self.frames for part in frame]
        return (
            min(p.x for p in parts), min(p.y for p in parts),
            max(p.x + p.size for p in parts), max(p.y + p.size for p in parts),
        )  # fmt: skip


@dataclass(frozen=True, slots=True)
class ObjectKind:
    number: int
    name: str
    colours: int
    pictures: tuple[Picture, ...]
    """One, or one for each direction."""
    turns: bool = False
    """Its colours go around, as in the whirlpool."""
    flies: bool = False
    from_start: bool = False
    """Its first picture is shown when it appears."""
    standing: tuple[Picture, ...] = ()
    """Other pictures for while it does not move."""

    @property
    def has_directions(self) -> bool:
        return len(self.pictures) > 1

    @property
    def in_rooms(self) -> bool:
        """Whether the game has its pieces on a map with rooms. The others are for the worlds."""
        parts = (part for one in self.pictures for frame in one.frames for part in frame)
        return all(_is_in_rooms(part) for part in parts)

    def picture(self, turn: Turn, start: int = 0, moves: bool = True) -> Picture:
        pictures = self.pictures if moves or not self.standing else self.standing
        found = pictures[turn if self.has_directions and turn < 4 else 0]
        return _later(found, start) if self.from_start else found

    @property
    def all_pictures(self) -> tuple[Picture, ...]:
        """Also those that begin at another time."""
        if not self.from_start:
            return self.pictures + self.standing
        return tuple(
            _later(one, i << one.speed) for one in self.pictures for i in range(len(one.frames))
        )


def _is_in_rooms(part: Part) -> bool:
    piece = part.tile | (part.look & EFFECTS) << 8
    return piece < _FIRST_OF_CHARACTERS or piece >= _FIRST_OF_EFFECTS


@cache
def _later(picture: Picture, start: int) -> Picture:
    """The game counts all pictures with one clock, so this puts them in another order."""
    count, first = len(picture.frames), start >> picture.speed
    return Picture(tuple(picture.frames[(i - first) % count] for i in range(count)), picture.speed)


VEHICLES_1, VEHICLES_2, VEHICLES_3, VEHICLES_4 = 4, 5, 6, 7
EXPLOSION, GROUND_EXPLOSION, WHIRLPOOL, SEA, GIANT = 31, 32, 33, 34, 35
"""Sets of colours, as they are numbered in the graphics editor."""


def _square(first: int, look: int = 0) -> tuple[Part, ...]:
    """Four pieces, stored row by row."""
    parts = [Part(i % 2 * 8, i // 2 * 8, first + i, look | _IN_FRONT) for i in range(4)]
    if look & FLIP:
        parts = [Part(8 - part.x, part.y, part.tile, part.look) for part in parts]
    return tuple(parts)


def _vehicle(first: int, speed: int = 1) -> tuple[Picture, ...]:
    """The order in memory is down, up, and to the side. (VehicleSpriteTbl)"""

    def picture(at: int, look: int = 0) -> Picture:
        return Picture((_square(first + at, look), _square(first + at + 4, look)), speed)

    return picture(8), picture(16, FLIP), picture(0), picture(16)


def _chocobo() -> tuple[Picture, ...]:
    """Up and down, the second step is the first one mirrored. (ChocoSpriteTbl)"""
    up, down, side = 0x24, 0x20, 0x28
    return (
        Picture((_square(up), _square(up, FLIP)), 2),
        Picture((_square(side, FLIP), _square(side + 4, FLIP)), 2),
        Picture((_square(down), _square(down, FLIP)), 2),
        Picture((_square(side), _square(side + 4)), 2),
    )


def _with_drill(pictures: tuple[Picture, ...]) -> tuple[Picture, ...]:
    """The drill turns in front of the Falcon. (DrawFalcon)"""
    places = ((4, -4, 0xF4, 0), (16, 8, 0xF0, FLIP), (5, 13, 0xF2, 0), (-8, 8, 0xF0, 0))
    return tuple(
        Picture(
            tuple(
                (*frame, Part(x, y, tile + i, look | _IN_FRONT))
                for i, frame in enumerate(picture.frames)
            ),
            picture.speed,
        )
        for picture, (x, y, tile, look) in zip(pictures, places, strict=True)
    )


_WHALE = (
    (0x0A, 0x0B, 0x0C, -0x0A, 0x0E, 0x0F, 0x10, -0x0E,
     0x12, 0x13, 0x14, -0x12, 0x16, 0x17, 0x18, 0x19),
    (0x1D, 0x0D, 0x1B, 0x1A, 0x21, 0x20, 0x1F, 0x1E,
     0x25, 0x24, 0x23, 0x22, 0x0D, 0x28, 0x27, 0x26),
    (0xFA, 0xFB, 0xFC, -0xFA, 0xFE, 0xFF, 0x00, 0x0D,
     0x02, 0x03, 0x04, -0x02, 0x06, 0x07, 0x08, -0x06),
    (0x1A, 0x1B, 0x0D, 0x1D, 0x1E, 0x1F, 0x20, 0x21,
     0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x0D),
)  # fmt: skip
"""The pieces of the Lunar Whale for each direction. A minus means mirrored. To the right, all are
mirrored. (WhaleSpriteTiles)"""


def _whale() -> tuple[Picture, ...]:
    result = []
    for turn, tiles in enumerate(_WHALE):
        parts = []
        for i, tile in enumerate(tiles):
            mirrored = tile < 0 or turn == Turn.RIGHT or (turn == Turn.DOWN and tile == 0x0D)
            look = (FLIP if mirrored else 0) | (0 if abs(tile) >= 0xF0 else EFFECTS) | _IN_FRONT
            parts.append(Part(i % 4 * 8 - 8, i // 4 * 8 - 8, abs(tile), look))
        result.append(Picture((tuple(parts),)))
    return tuple(result)


def _big(*places: tuple[int, int, int, int]) -> tuple[Part, ...]:
    return tuple(Part(x, y, tile, look | BIG | EFFECTS | _IN_FRONT) for x, y, tile, look in places)


def _one(*tiles: int, speed: int = 0) -> tuple[Picture, ...]:
    """A picture of 16 by 16 pixels."""
    return (Picture(tuple(_big((0, 0, tile, 0)) for tile in tiles), speed),)


def _giant(first: tuple[int, int, int], look: int = 0) -> tuple[Part, ...]:
    """Two pieces next to each other in three rows. (_14f58e)"""
    return _big(*(
        ((16 - x if look & FLIP else x), y * 16, tile + x // 8, look)
        for y, tile in enumerate(first) for x in (0, 16)
    ))  # fmt: skip


_WALKING, _STANDING = (0x38, 0x3C, 0x50), (0x54, 0x58, 0x5C)

_WHIRL = (0xA0, 0xA2, 0xA8, 0xAA, 0xA4, 0xA6, 0xAC, 0xAE)
"""The upper half of the whirlpool. The lower half is the same, turned. (WhirlpoolSpriteTbl)"""


def _whirlpool(*, back: bool = True, front: bool = True) -> tuple[Picture, ...]:
    upper = [(i % 4 * 16, i // 4 * 16, tile, 0) for i, tile in enumerate(_WHIRL)]
    lower = [(48 - x, 48 - y, tile, FLIP | UPSIDE_DOWN) for x, y, tile, _ in upper]
    return (Picture((_big(*upper * back, *lower * front),)),)


def _blast() -> tuple[Picture, ...]:
    """The four stages of an explosion, around the middle. (_14f9d6)"""

    def quarters(tiles: tuple[int, int, int, int], size: int) -> tuple[Part, ...]:
        a, b, c, d = tiles
        return _big(
            (-size, -size, a, 0), (0, -size, b, 0),
            (-size, 0, c, UPSIDE_DOWN), (0, 0, d, UPSIDE_DOWN),
        )  # fmt: skip

    return (
        Picture(
            (
                _big((-8, -8, 0xC8, 0)), _big((-8, -8, 0xCA, 0)),
                quarters((0xCC, 0xCE, 0xCC, 0xCE), 16), quarters((0xE0, 0xE2, 0xE0, 0xE2), 16),
            ),
            3,
        ),
    )  # fmt: skip


EXPLOSION_STAGES = _blast()[0].frames


def _long_blast() -> tuple[Picture, ...]:
    """It flares up twice. (_00e1b4)"""
    return (Picture(tuple(EXPLOSION_STAGES[i] for i in (0, 1, 2, 3, 2, 3, 2, 3)), 3),)


def _step() -> tuple[Picture, ...]:
    """The Giant stands, or has a foot in the air."""
    stands = Picture((_giant(_STANDING),))
    return stands, Picture((_giant(_WALKING, FLIP),)), stands, Picture((_giant(_WALKING),))


def _tail() -> tuple[Picture, ...]:
    left, right = (Picture((_big((0, 0, 0x30, look)),)) for look in (0, FLIP))
    return left, right, left, left


_ABOVE_TILE = -3
"""The party is drawn a bit higher than the tile where it stands."""
_WALKS = (
    ((4, 5, 6, 7), (4, 5, -7, -6)), ((-9, -8, -11, -10), (-13, -12, -15, -14)),
    ((0, 1, 2, 3), (0, 1, -3, -2)), ((8, 9, 10, 11), (12, 13, 14, 15)),
)  # fmt: skip
"""The pieces of both steps for each direction. A minus means mirrored. (PlayerSpriteTiles)"""


def _person(tiles: tuple[int, ...], higher: int = 0) -> tuple[Part, ...]:
    return tuple(
        Part(i % 2 * 8, i // 2 * 8 + _ABOVE_TILE - higher, abs(tile),
             _IN_FRONT | (FLIP if tile < 0 else 0))
        for i, tile in enumerate(tiles)
    )  # fmt: skip


def _walking() -> tuple[Picture, ...]:
    """To the side, the second step is one pixel higher. (DrawPlayerWorld)"""
    return tuple(
        Picture((_person(first), _person(second, turn in (Turn.RIGHT, Turn.LEFT))), 3)
        for turn, (first, second) in enumerate(_WALKS)
    )


def _standing() -> tuple[Picture, ...]:
    return tuple(Picture((_person(first),)) for first, _ in _WALKS)


def _pose(*firsts: int) -> tuple[Picture, ...]:
    return (Picture(tuple(_person(tuple(range(at, at + 4))) for at in firsts), 3),)


def _small_whale() -> tuple[Picture, ...]:
    return (Picture((_square(0x44),)),)


@cache
def object_kinds() -> dict[int, ObjectKind]:
    """All objects by number. The numbers are in projects, so they must never change."""
    airship, falcon = _vehicle(0x78), _vehicle(0xD8)
    # The Giant lifts one foot, then the other.
    walk = _giant(_WALKING), _giant(_WALKING, FLIP)
    kinds = (
        ObjectKind(1, "Enterprise", VEHICLES_1, airship, flies=True),
        ObjectKind(2, "Red Wings airship", VEHICLES_3, airship, flies=True),
        ObjectKind(3, "Falcon", VEHICLES_3, falcon, flies=True),
        ObjectKind(4, "Falcon with drill", VEHICLES_3, _with_drill(falcon), flies=True),
        ObjectKind(5, "Lunar Whale", VEHICLES_4, _whale(), flies=True),
        ObjectKind(6, "Lunar Whale, far away", VEHICLES_4, _small_whale(), flies=True),
        ObjectKind(7, "Hovercraft", VEHICLES_1, _vehicle(0x48)),
        ObjectKind(8, "Ship", VEHICLES_1, _vehicle(0x60, 2)),
        ObjectKind(9, "Dwarf tank", VEHICLES_1, _vehicle(0xA8)),
        ObjectKind(10, "Chocobo", VEHICLES_1, _chocobo()),
        ObjectKind(11, "Black Chocobo", VEHICLES_2, _vehicle(0x90, 2), flies=True),
        ObjectKind(12, "Giant of Bab-il", GIANT, (Picture((_giant(_STANDING),)),)),
        ObjectKind(13, "Giant of Bab-il, walking", GIANT, (Picture(walk, 4),)),
        ObjectKind(14, "Leviatan", SEA, (Picture((_big(
            (0, 0, 0x30, 0), (16, 0, 0x32, 0), (32, 0, 0x34, 0), (48, 0, 0x36, 0)
        ),)),)),
        ObjectKind(15, "Leviatan's tail", SEA, _tail()),
        ObjectKind(16, "Whirlpool", WHIRLPOOL, _whirlpool(), turns=True),
        ObjectKind(17, "Splashing water", SEA, _one(0xE4, 0xE6, speed=3)),
        ObjectKind(18, "Explosion", EXPLOSION, _blast(), from_start=True),
        ObjectKind(FIRE, "Fire", EXPLOSION, _one(0xEC)),
        ObjectKind(20, "Bomb", EXPLOSION, _one(0xC4)),
        ObjectKind(21, "Sparkle", EXPLOSION, _one(0xC0, 0xC2, speed=2)),
        ObjectKind(22, "Mist", SEA, _one(0xC6)),
        ObjectKind(23, "Tent", 1, _one(0xE8)),
        ObjectKind(24, "Cabin", 2, _one(0xEA)),
        ObjectKind(25, "Hook of the Enterprise", 0, (Picture((
            (Part(4, 8, 0x2E, EFFECTS | _IN_FRONT),),
        )),), flies=True),
        ObjectKind(26, "Whirlpool, back half", WHIRLPOOL, _whirlpool(front=False), turns=True),
        ObjectKind(27, "Whirlpool, front half", WHIRLPOOL, _whirlpool(back=False), turns=True),
        ObjectKind(28, "Giant of Bab-il, step by step", GIANT, _step()),
        ObjectKind(29, "Long explosion", EXPLOSION, _long_blast(), from_start=True),
        ObjectKind(30, "Splashing water, second part", SEA, _one(0xE6, 0xE4, speed=3)),
        ObjectKind(31, "Party", PARTY, _walking(), standing=_standing()),
        ObjectKind(32, "Party, raises a hand", PARTY, _pose(0x14, 0x18)),
        ObjectKind(33, "Party, holds a hand up high", PARTY, _pose(0x18)),
        ObjectKind(34, "Party, looks down", PARTY, _pose(0x10)),
        ObjectKind(35, "Party, lies on the ground", PARTY, _pose(0x1C)),
    )  # fmt: skip
    return {kind.number: kind for kind in kinds}


SHADOW_COLOURS = VEHICLES_1


@cache
def shadow(size: int) -> Picture:
    """The shadow of something that flies, 0 near the ground to 3 high up. (_15b8c9)"""
    tile = 0x3B - size
    left = Part(0, 0, tile, _IN_FRONT)
    return Picture(((left, Part(8, 0, tile, _IN_FRONT | FLIP)),))


@cache
def faint_shadow(size: int) -> Picture:
    """A shadow that is only there on every second screen, so one can see through it."""
    return Picture((shadow(size).frames[0], ()))


def shadow_of(distance: int) -> Picture:
    """The shadow of something so many pixels above it."""
    return shadow(min(distance // 5, 3))


def shadow_below(distance: int, usual: int) -> Picture:
    """The shadow of something that rises or lands."""
    if distance >= min(usual, _HIGH_UP):
        return shadow(3)
    return faint_shadow(min(max((distance - 6) // 4, 0), 3))


_HIGH_UP = 22
"""An airship of the original cutscenes is so far above its shadow."""
ALL_SHADOWS = (*map(shadow, range(4)), *map(faint_shadow, range(4)))
