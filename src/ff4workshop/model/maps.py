"""A field map and the things on it, as plain values."""

from dataclasses import dataclass, field
from enum import Enum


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
    """1,024 tile numbers, or None if the map has no layout and is unused."""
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
        return self.number >= 256 or bool(self.properties[10] & 0x80)
