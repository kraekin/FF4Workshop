"""Naming one item, spell, monster, battle or other thing that has a page in a window."""

from dataclasses import dataclass

ITEM, RULE = "item", "rule"
SPELL, ATTACK, COMMAND = "spell", "attack", "command"
SHOP, MEMBER = "shop", "member"
MONSTER = "monster"
BATTLE, GROUP, WORLD_GROUP = "battle", "group", "world group"
"""A battle, and the lists that the random battles are chosen from."""
AUTO, SOLO = "auto", "solo"
"""Battles that run by themselves, and those with a part of the party."""


@dataclass(frozen=True, order=True)
class DataRef:
    kind: str
    index: int
