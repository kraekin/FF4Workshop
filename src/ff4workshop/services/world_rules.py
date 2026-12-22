"""What the tiles of the world maps allow: walking, vehicles, battles, and story changes.

The masks are the game's own. (CheckPlayerMoveWorld, VehiclePassBit and the landing code)
"""

from dataclasses import dataclass
from enum import Enum

from ff4workshop.model.maps import TileFlags

OVERWORLD, UNDERGROUND, MOON = range(3)
GROUND_BIT, LAVA_BIT, UPPER_BIT = 0, 1, 6
LANDS_BIT, BATTLES_BIT, RUNS_BIT = 12, 14, 15


class Vehicle(Enum):
    """The way the party travels. The value is the game's own number for it."""

    FOOT = 0
    CHOCOBO = 1
    BLACK_CHOCOBO = 2
    HOVERCRAFT = 3
    ENTERPRISE = 4
    FALCON = 5
    WHALE = 6


NAMES = {
    Vehicle.FOOT: "On foot",
    Vehicle.CHOCOBO: "Yellow chocobo",
    Vehicle.BLACK_CHOCOBO: "Black chocobo",
    Vehicle.HOVERCRAFT: "Hovercraft",
    Vehicle.ENTERPRISE: "Enterprise",
    Vehicle.FALCON: "Falcon",
    Vehicle.WHALE: "Lunar Whale",
}
_PASS = {
    Vehicle.FOOT: 0x41,
    Vehicle.CHOCOBO: 0x02,
    Vehicle.BLACK_CHOCOBO: 0x04,
    Vehicle.HOVERCRAFT: 0x10,
    Vehicle.ENTERPRISE: 0x20,
    Vehicle.FALCON: 0x20,
    Vehicle.WHALE: 0x80,
}
_ALL = tuple(Vehicle)
_ON_WORLD = (
    _ALL,
    (Vehicle.FOOT, Vehicle.HOVERCRAFT, Vehicle.ENTERPRISE, Vehicle.FALCON),
    (Vehicle.FOOT, Vehicle.WHALE),
)


def vehicles(world: int) -> tuple[Vehicle, ...]:
    """The ways to travel that a world has in the game."""
    return _ON_WORLD[world]


def can_cross(flags: TileFlags, vehicle: Vehicle) -> bool:
    """Whether a vehicle can go over a tile."""
    return bool(flags.raw[0] & _PASS[vehicle])


def can_leave(flags: TileFlags, vehicle: Vehicle) -> bool:
    """Whether the party can get out of a vehicle on a tile."""
    first, second = flags.raw
    if vehicle in (Vehicle.CHOCOBO, Vehicle.HOVERCRAFT):
        return bool(first & 0x01)
    if vehicle is Vehicle.BLACK_CHOCOBO:
        return bool(first & 0x08)
    return vehicle is Vehicle.FOOT or bool(second & 0x10)


_FOOT = (GROUND_BIT, "On foot", "People can walk here. A chocobo or hovercraft can stop here too.")
_HIGH = (
    UPPER_BIT,
    "On foot, second level",
    "Walking only works between tiles that share a level. Tiles with both levels join them.",
)
_HOVER = (4, "Hovercraft", "The hovercraft can cross this, like shallow water")
_SHIPS = (5, "Airships fly over", "The Enterprise and the Falcon can cross this")
_WHALE = (7, "Lunar Whale flies over", "The Lunar Whale can cross this")
_LAND = (LANDS_BIT, "Airships can land", "The Enterprise, the Falcon and the Lunar Whale can land")

TRAVEL = (
    (
        _FOOT,
        _HIGH,
        (1, "Yellow chocobo", "A yellow chocobo can cross this"),
        (2, "Black chocobo flies over", "A black chocobo can cross this"),
        (3, "Black chocobo lands", "In the game it only lands in forests"),
        _HOVER,
        _SHIPS,
        _WHALE,
        _LAND,
    ),
    (
        _FOOT,
        _HIGH,
        _HOVER,
        _SHIPS,
        (LAVA_BIT, "Airships that stand lava", "An airship can cross this once it is lava-proof"),
        _LAND,
    ),
    (_FOOT, _HIGH, _WHALE, _LAND),
)
"""For each world, the properties about travel: bit, name and explanation."""
EFFECTS = (
    (RUNS_BIT, "Runs an entrance or event", "The game looks for one on this tile when stepped on"),
    (BATTLES_BIT, "Random battles", "Battles can start here"),
    (11, "Hides feet", "The lower half of people is hidden, like in a forest"),
)

BACKGROUNDS = ("Field", "Beach", "Forest", "Desert", "Underground", "Moon")
"""Where battles take place, by the lowest three bits of the second byte. (WorldBattleBGTbl)"""


@dataclass(frozen=True)
class Place:
    """An area that the game's code treats in its own way, whatever is painted there."""

    x: int
    y: int
    width: int
    height: int
    text: str

    def contains(self, x: int, y: int) -> bool:
        return 0 <= x - self.x < self.width and 0 <= y - self.y < self.height


_PASSAGE = "Airships change between the overworld and the underground here"
PLACES = (
    (
        Place(118, 57, 2, 2, "Story: the ruins of Damcyan are drawn here after the bombing"),
        Place(97, 118, 5, 3, "Story: mountains are drawn here after the package is opened"),
        Place(104, 210, 5, 5, "Story: solid ground is drawn here until the passage opens"),
        Place(105, 211, 3, 3, _PASSAGE),
    ),
    (Place(112, 15, 3, 3, _PASSAGE),),
    (),
)
"""For each world. (ModOverworldTilemap and ChangeVehicle)"""


def places_at(world: int, x: int, y: int) -> list[Place]:
    return [place for place in PLACES[world] if place.contains(x, y)]
