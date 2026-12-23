"""Naming one item, spell, shop, party member or rule of the game."""

from dataclasses import dataclass

ITEM, RULE = "item", "rule"
SPELL, ATTACK, COMMAND = "spell", "attack", "command"
SHOP, MEMBER = "shop", "member"


@dataclass(frozen=True, order=True)
class DataRef:
    kind: str
    index: int
