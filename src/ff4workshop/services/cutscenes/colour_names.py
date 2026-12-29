"""What the objects and the sets of colours are called, and which ones a cutscene can have."""

from ff4workshop.model.cutscene import Cutscene
from ff4workshop.services.cutscenes.kinds import (
    EXPLOSION,
    FLASHING,
    GIANT,
    GROUND_EXPLOSION,
    PARTY,
    SEA,
    VEHICLES_1,
    VEHICLES_2,
    VEHICLES_3,
    VEHICLES_4,
    WHIRLPOOL,
    WHITE,
    object_kinds,
)
from ff4workshop.services.cutscenes.rows import MAP_COLOURS
from ff4workshop.services.data.forms import Choices

_SETS = (
    (VEHICLES_1, "Enterprise, ship, hovercraft"), (VEHICLES_2, "Black Chocobo"),
    (VEHICLES_3, "Red Wings, Falcon"), (VEHICLES_4, "Lunar Whale"), (EXPLOSION, "Fire"),
    (GROUND_EXPLOSION, "Fire, second set"), (WHIRLPOOL, "Whirlpool"), (SEA, "Water, Leviatan"),
    (GIANT, "Giant of Bab-il"), (PARTY, "Party, whoever is seen"), (WHITE, "White"),
    (FLASHING, "All colours in turn"),
)  # fmt: skip
_CAMPING = ((1, "Tent"), (2, "Cabin"))
_ON_A_MAP = (
    *((number, f"Party, set {number + 1}") for number in range(4)),
    *((number, f"Characters of the map, set {i}") for i, number in enumerate(MAP_COLOURS, 1)),
)


def colour_choices(scene: Cutscene, now: int) -> Choices:
    """The sets that something in this cutscene can have. The one it has is always there."""
    found = (*_SETS, *(_ON_A_MAP if scene.is_room else _CAMPING))
    return found if now in dict(found) else (*found, (now, f"Colours {now}"))


def kind_choices(scene: Cutscene, now: int) -> Choices:
    """The objects that this cutscene can show, and the one that is there."""
    return tuple(
        (kind.number, kind.name) for kind in object_kinds().values()
        if kind.in_rooms or not scene.is_room or kind.number == now
    )  # fmt: skip
