"""Going from spells, attacks and items to their animations, and back."""

from ff4workshop.model.data_refs import (
    ATTACK,
    ATTACK_PICTURE,
    ITEM,
    LOOK,
    SPELL,
    SWING,
    USED,
    WEAPON_PICTURE,
    DataRef,
)
from ff4workshop.project.session import Session
from ff4workshop.services.animations.library import EFFECT, GRAPHICS, LOOKS
from ff4workshop.services.animations.names import NOTHING
from ff4workshop.services.data.catalog import FIRST_ATTACK, FIRST_USABLE, LAST_USABLE, Catalog

FIRST_CALL, ASURA, BAHAMUT = 49, 62, 63
"""The spells that call monsters."""
FIRST_CALLED, LAST_CALLED = 77, 93
"""The attacks that called monsters use. Asura has three."""
WEAPONS = 0x60
"""How many items can hit."""
ITEM_LOOKS = "itemSpellAnimation"


def called_attack(spell: int) -> int:
    """The attack of the monster that a spell calls."""
    return LAST_CALLED if spell == BAHAMUT else spell - FIRST_CALL + FIRST_CALLED


def calling_spell(attack: int) -> int:
    if attack == LAST_CALLED:
        return BAHAMUT
    return min(attack - FIRST_CALLED + FIRST_CALL, ASURA)


def name_of(catalog: Catalog, ref: DataRef) -> str:
    """The name of an animation, after what has it."""
    index = ref.index
    if ref.kind != LOOK:
        return catalog.item(index) if index else "Bare hands"
    if FIRST_CALLED <= index <= LAST_CALLED:
        name = catalog.spell(spell := calling_spell(index))
        return f"{name} (attack {index - called_attack(ASURA) + 1})" if spell == ASURA else name
    name = catalog.spell(index)
    # Some items use spells that share their name with a called monster.
    return f"{name} (as an item)" if FIRST_CALL <= index <= BAHAMUT else name


def is_listed(session: Session, ref: DataRef) -> bool:
    """Whether a weapon or an attack has a page. The others are never shown in the game."""
    return ref.index < WEAPONS if ref.kind == SWING else has_look(session, ref.index)


def has_look(session: Session, attack: int) -> bool:
    """Some records are never used, because the game has another one for the same spell."""
    looks = session.original(LOOKS)
    return 1 <= attack <= len(looks) and looks[attack - 1] != bytes(4) and (
        looks[attack - 1][EFFECT] != NOTHING
    )  # fmt: skip


def is_used(session: Session, item: int) -> bool:
    if FIRST_USABLE <= item <= LAST_USABLE:
        return True
    tables = session.original(ITEM_LOOKS), session.entries(ITEM_LOOKS)
    return 0 < item < len(tables[0]) and any(table[item][0] for table in tables)


def animation_of(session: Session, ref: DataRef) -> DataRef | None:
    """The page for something that has a page in another window."""
    index = ref.index
    if ref.kind in (SPELL, ATTACK):
        if FIRST_CALL <= index <= BAHAMUT:
            index = called_attack(index)
        return DataRef(LOOK, index) if has_look(session, index) else None
    if ref.kind == ITEM and 0 < index < WEAPONS:
        return DataRef(SWING, index)
    if ref.kind == ITEM and is_used(session, index):
        return DataRef(USED, index)
    return None


def home_of(ref: DataRef) -> DataRef | None:
    """The page with the rest about a spell, an attack or an item."""
    index = ref.index
    if ref.kind != LOOK:
        return DataRef(ITEM, index) if index else None
    if FIRST_CALLED <= index <= LAST_CALLED:
        return DataRef(SPELL, calling_spell(index))
    return DataRef(SPELL if index < FIRST_ATTACK else ATTACK, index)


def graphics_of(session: Session, ref: DataRef, attack: int | None) -> tuple[DataRef, int] | None:
    """The page in the graphics window, and the number of the colours to show it in."""
    if ref.kind == SWING:
        record = session.entries("weaponAnimationProperties")[ref.index]
        return DataRef(WEAPON_PICTURE, record[1]), record[0]
    if attack is None:
        return None
    look = session.entries(LOOKS)[attack - 1]
    return DataRef(ATTACK_PICTURE, look[GRAPHICS]), look[0]


def swing_with(session: Session, picture: int) -> DataRef | None:
    """The first weapon that has some picture."""
    records = session.entries("weaponAnimationProperties")
    found = (i for i in range(WEAPONS) if records[i] != bytes(4) and records[i][1] == picture)
    return next((DataRef(SWING, item) for item in found), None)


def look_with(session: Session, graphics: int) -> DataRef | None:
    """The first attack that has some graphics."""
    looks = session.entries(LOOKS)
    for attack in range(1, len(looks) + 1):
        if has_look(session, attack) and looks[attack - 1][GRAPHICS] == graphics:
            return DataRef(LOOK, attack)
    return None
