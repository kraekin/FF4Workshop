"""Rules about items and commands that the program has in its code.

The program does not look at what an item is. It compares item numbers: weapons from one number
on need both hands, those from another on are bows. The same number is in several places of the
code, sometimes as the last item before it. A rule is one such number, and the places to change
together. All of them were found in the 1.1 ROM and checked against the disassembly.
"""

from dataclasses import dataclass

from ff4workshop.errors import DataError, ExportError
from ff4workshop.project.session import Session

TABLE = "itemRules"
KINDS, KEPT, COMMANDS, MAGIC = range(4)
GROUPS = ("Kinds of items", "Selling and throwing away", "Weapons for commands", "Menus and magic")
GROUP_NOTES = (
    "The place of an item in the list decides what kind it is. Each kind starts with the item "
    "chosen here, and goes on until the next kind starts.",
    "Which items the party can lose, and what shops pay.",
    "Some commands can only be used with the right thing in hand.",
    "Where the items without a description and the black spells start.",
)
FIRST_SHIELD, LAST_GEAR, NO_ARMOR = 0x61, 0xAF, 0x60
"""Fixed: the game has records for 176 pieces of gear, and number $60 stands for no armor."""


@dataclass(frozen=True)
class Rule:
    key: str
    group: int
    name: str
    value: int
    """What the original game has."""
    places: tuple[int, ...]
    before: tuple[int, ...] = ()
    """Places with the last item before it."""
    least: int = 1
    most: int = 0xFE
    tip: str = ""


RULES = (
    Rule("two_handed", KINDS, "First two-handed weapon", 0x44,
         (0x0C02B, 0x0C03A, 0x1A30F, 0x1A31D, 0x1F316, 0x1F34C), (0x0C046, 0x0C076), 1, 0x5F,
         "Up to the first bow. Edward can also sing with any of these"),
    Rule("bows", KINDS, "First bow", 0x4D,
         (0x0BFBE, 0x0C07B, 0x0C097, 0x18F28, 0x18F42, 0x1A313, 0x1A321, 0x1A32B, 0x1F31E, 0x1F354),
         (0x0C02C, 0x0C03B), 1, 0x5F, "Bows go in one hand and need arrows in the other"),
    Rule("arrows", KINDS, "First arrow", 0x54,
         (0x01824, 0x0C086, 0x0C08C, 0x0C234, 0x0D473, 0x114A5, 0x18F2C, 0x18F46, 0x1E263,
          0x1F326, 0x1F35C), (0x0C07C, 0x0C098), 1, 0x5F,
         "Arrows are used up. The party finds ten at a time"),
    Rule("helmets", KINDS, "First helmet", 0x6D,
         (0x0BFDC, 0x18AB4, 0x1A166, 0x1EB34, 0x1F336, 0x1F36C),
         (0x0BFC7, 0x0C059, 0x0C06B), FIRST_SHIELD, LAST_GEAR, "Shields come before the helmets"),
    Rule("body", KINDS, "First body armor", 0x81, (0x0BFD2,), (0x0BFDD,), FIRST_SHIELD, LAST_GEAR),
    Rule("arms", KINDS, "First arm armor", 0x9C, (0x0BFD7,), (0x0BFD3,), FIRST_SHIELD, LAST_GEAR,
         "Gauntlets and rings, up to the last piece of armor"),
    Rule("keep1", KEPT, "Never sold or thrown away", 0x19,
         (0x0A25D, 0x0A277, 0x0A398, 0x0C928, 0x0CF95, 0x0D788, 0x0D7D4)),
    Rule("keep2", KEPT, "Never sold or thrown away, second item", 0xC8,
         (0x0A261, 0x0A27B, 0x0A39C, 0x0C92C, 0x0CF99, 0x0D78C, 0x0D7D8), tip=
         "In a battle, only number 200 breaks the last enemy's shield. That does not move"),
    Rule("no_trash", KEPT, "Not thrown away, from this item on", 0xEC, (0x0A27F, 0x0A3A0)),
    Rule("no_sale", KEPT, "Not sold, from this item on", 0xEE,
         (0x0C930, 0x0CF9D, 0x0D790, 0x0D7DC)),
    Rule("one_gp", KEPT, "Sold for 1 GP, from this item on", 0xD1, (0x0C984,)),
    Rule("one_gp_end", KEPT, "Sold for half its price again, from this item on", 0xD4, (0x0C980,)),
    Rule("any_weapon", COMMANDS, "Needs a weapon", 0x05, (0x1A28F,), least=2, most=0x19),
    Rule("two_hands", COMMANDS, "Needs a two-handed weapon", 0x08, (0x1A293, 0x1A2E8),
         least=2, most=0x19),
    Rule("bow_arrows", COMMANDS, "Needs a bow and arrows", 0x0C, (0x1A297, 0x1A2EC),
         least=2, most=0x19),
    Rule("no_description", MAGIC, "First item without a description", 0xE7, (0x0A7BF,),
         least=0xCF, most=0xF9, tip="Descriptions begin at Cure1"),
    Rule("black", MAGIC, "First black spell", 0x19, (0x1CD24, 0x1CEBD, 0x1F158), least=1, most=0x31,
         tip="Spells before it are white. They use will, and are learned in the white list"),
)  # fmt: skip
_ORDER = (("two_handed", "bows", "arrows"), ("helmets", "body", "arms"))
_BY_KEY = {rule.key: place for place, rule in enumerate(RULES)}
_TWIN = 0x10
"""The twins' command. The code looks for it after the three commands above."""


class ItemRules:
    def __init__(self, session: Session) -> None:
        self._session = session

    def __getitem__(self, key: str) -> int:
        place = _BY_KEY[key]
        return self.at(place)

    def at(self, place: int) -> int:
        """The number a rule has now."""
        data = self._session.entries(TABLE)[place]
        return data[0] if data else RULES[place].value

    def set(self, place: int, value: int) -> None:
        rule = RULES[place]
        if not rule.least <= value <= rule.most:
            raise DataError(f"{rule.name}: this cannot be chosen here")
        for keys in _ORDER:
            if rule.key in keys:
                numbers = [value if key == rule.key else self[key] for key in keys]
                if numbers != sorted(numbers):
                    raise DataError("The kinds have to stay in the same order")
        if rule.group == COMMANDS:
            others = [self.at(i) for i, r in enumerate(RULES) if r.group == COMMANDS and i != place]
            if value in (*others, _TWIN):
                raise DataError("This command already needs something else")
        data = b"" if value == rule.value else bytes((value,))
        self._session.set_entry(TABLE, place, data)

    def is_two_handed(self, item: int) -> bool:
        return self["two_handed"] <= item < self["bows"]

    def is_bow(self, item: int) -> bool:
        return self["bows"] <= item < self["arrows"]

    def is_arrow(self, item: int) -> bool:
        return self["arrows"] <= item < NO_ARMOR


@dataclass(frozen=True)
class RuleChange:
    offset: int
    before: int
    after: int
    name: str


def rule_changes(session: Session) -> list[RuleChange]:
    """What to change in the program. Refuses if the program is not the one we know."""
    rules, result = ItemRules(session), []
    for place, rule in enumerate(RULES):
        now = rules.at(place)
        if now == rule.value:
            continue
        for places, less in ((rule.places, 0), (rule.before, 1)):
            for offset in places:
                change = RuleChange(offset, rule.value - less, now - less, rule.name)
                if session.rom.data[offset] != change.before:
                    raise ExportError(f"{rule.name}: the code at 0x{offset:X} is not as expected")
                result.append(change)
    return result
