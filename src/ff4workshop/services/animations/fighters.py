"""Who does something in the preview: someone who could do it in the game."""

from ff4workshop.project.session import Session
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.items import can_equip

CECIL_DARK, KAIN, GIRL, TELLAH, EDWARD, ROSA, YANG = range(7)
PALOM, POROM, CECIL, CID, RYDIA, EDGE, FUSOYA = range(7, 14)
"""The numbers of their pictures, which are also the bits for who can equip an item."""
_ORDER = (
    CECIL_DARK, YANG, ROSA, RYDIA, CECIL, KAIN, EDGE,
    CID, EDWARD, TELLAH, PALOM, POROM, GIRL, FUSOYA,
)  # fmt: skip
"""Who is chosen first, so that most weapons are with the one who is known for them."""
_BARE_HANDS, _CLAW, _MOVEMENT = 0, 3, 3
_NINJA = range(66, 72)
"""The spells that only Edge knows."""
_LAST_WHITE = 24


def who_hits(session: Session, item: int) -> int:
    if item == _BARE_HANDS:
        return YANG
    able = can_equip(session, item)
    # The rest can only be thrown, which is what Edge does.
    return next((who for who in _ORDER if who in able), EDGE)


def who_casts(spell: int) -> int:
    if spell in _NINJA:
        return EDGE
    return ROSA if spell <= _LAST_WHITE else RYDIA


def hands(catalog: Catalog, item: int, any_bow: int, any_arrow: int) -> tuple[int, int]:
    """What to hold in the right and in the left hand. Claws come in pairs."""
    rules = catalog.rules
    if item and rules.is_bow(item):
        return any_arrow, item
    if item and rules.is_arrow(item):
        return item, any_bow
    swing = catalog.session.entries("weaponAnimationProperties")[item]
    return item, item if item and swing[_MOVEMENT] == _CLAW else 0
