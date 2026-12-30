"""A map and the things on it, as plain values.

Field maps have the numbers the game gives them. The three world maps have no number in the
game, so here they come after all field maps.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import NamedTuple

HALF = 256
"""Field maps from here on are underground or on the moon."""
WORLD_COUNT = 3
FIRST_WORLD_MAP = 512


def world_of(number: int) -> int | None:
    """0 for the overworld, 1 for the underground, 2 for the moon, None for a field map."""
    return number - FIRST_WORLD_MAP if number >= FIRST_WORLD_MAP else None


def is_high(number: int) -> bool:
    """Whether a map is on the side of the underground and moon.

    Many numbers in the game mean something else there, with 256 added to them.
    """
    world = world_of(number)
    return number >= HALF if world is None else world > 0


class Grid(NamedTuple):
    """The size of a map in tiles. A cell is a tile's place, counting row by row."""

    width: int
    height: int

    def cell(self, x: int, y: int) -> int:
        return y * self.width + x

    def place(self, cell: int) -> tuple[int, int]:
        return cell % self.width, cell // self.width

    def contains(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def nearest(self, x: int, y: int) -> tuple[int, int]:
        return min(max(x, 0), self.width - 1), min(max(y, 0), self.height - 1)


FIELD = Grid(32, 32)
WORLD_GRIDS = (Grid(256, 256), Grid(256, 256), Grid(64, 64))


def grid_of(number: int) -> Grid:
    world = world_of(number)
    return FIELD if world is None else WORLD_GRIDS[world]


class Facing(Enum):
    UP = 0
    RIGHT = 1
    DOWN = 2
    LEFT = 3

    @property
    def label(self) -> str:
        return self.name.capitalize()


@dataclass(frozen=True)
class Chest:
    index: int
    """Position in the map's trigger list."""
    x: int
    y: int
    item: int | None = None
    gp: int | None = None
    battle: int | None = None
    """A battle that guards the item."""
    raw: bytes = b""


@dataclass(frozen=True)
class Door:
    index: int
    x: int
    y: int
    to_map: int | None
    """None when it leads to a world map."""
    to_world: int | None
    to_x: int
    to_y: int
    facing: Facing | None
    raw: bytes = b""


@dataclass(frozen=True)
class EventTrigger:
    index: int
    x: int
    y: int
    script: int
    raw: bytes = b""


@dataclass(frozen=True)
class Npc:
    index: int
    x: int
    y: int
    number: int
    """The NPC's switch number, 0 to 511. It also decides the sprite and script."""
    sprite: int
    facing: Facing
    palette: int
    speed: int
    wanders: bool
    animated: bool
    faces_player: bool
    visible_at_start: bool
    raw: bytes = b""


MapObject = Chest | Door | EventTrigger | Npc


@dataclass(frozen=True)
class GameTrigger:
    """A trigger script that the program runs by itself. It has no place on a map."""

    script: int


Source = EventTrigger | Npc | GameTrigger
"""What decides which event runs."""


@dataclass(frozen=True)
class TileFlags:
    upper: bool
    """Can be walked on at the upper level."""
    lower: bool
    bridge: bool
    save_point: bool
    door: bool
    damage: bool
    hides_sprite: bool
    hides_feet: bool
    exit: bool
    through: bool
    battles: bool
    trigger: bool
    raw: bytes = b""

    @property
    def walkable(self) -> bool:
        return self.upper or self.lower


@dataclass(frozen=True)
class GameMap:
    number: int
    name: str
    title: str
    title_hidden: bool
    layer1: bytes | None
    """Tile numbers, row by row, or None if the map has no layout and is unused."""
    layer2: bytes | None
    layout1: int
    layout2: int
    graphics: int
    palette: int
    npc_palettes: tuple[int, int]
    song: int
    fill_tile: int
    fill_blocked: bool
    translucent: bool
    """Layer 2 is mixed with what is behind it."""
    layer2_motion: int
    """The bits that say how layer 2 scrolls."""
    can_warp: bool
    can_exit: bool
    objects: tuple[MapObject, ...] = field(default=())
    properties: bytes = b""

    @property
    def high_npcs(self) -> bool:
        """Whether NPC numbers on this map mean 256 and up."""
        return is_high(self.number) or bool(self.properties and self.properties[10] & 0x80)

    @property
    def world(self) -> int | None:
        return world_of(self.number)

    @property
    def grid(self) -> Grid:
        return grid_of(self.number)
