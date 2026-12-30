"""Clear names and lists of items, spells, commands and party members to choose from."""

from collections.abc import Iterable

from ff4workshop.codecs.record import fields
from ff4workshop.project.session import Session
from ff4workshop.services.data.forms import Choices
from ff4workshop.services.data.item_rules import FIRST_SHIELD, LAST_GEAR, NO_ARMOR, ItemRules
from ff4workshop.services.labels import Labels
from ff4workshop.services.monster_numbers import monster_numbers

NOTHING, NO_ITEM, NO_COMMAND = 0, 0xFF, 0xFF
FIRST_USABLE, LAST_USABLE = 0xB0, 0xDF
"""The items with a record of what they do in a battle."""
SPELLS, FIRST_ATTACK, LAST_ATTACK, LAST_UNNAMED = 72, 72, 175, 191
"""The attacks after LAST_ATTACK have no place for a name in the ROM."""
NO_MONSTER = 0xFF
_BLANK_ICON = 0x21 - 0x0C
_SORT = 0xFE

BARE, ONE_HAND, TWO_HANDS, BOWS, ARROWS, SHIELDS, HELMETS, BODY, ARMS, USABLE, OTHER = GROUPS = (
    "Bare hands", "Weapons", "Two-handed weapons", "Bows", "Arrows", "Shields", "Helmets",
    "Body armor", "Arm armor", "Used in battle", "Other items",
)  # fmt: skip


class Catalog:
    def __init__(self, session: Session, labels: Labels) -> None:
        self.session = session
        self.labels = labels
        self.rules = ItemRules(session)
        self._names_from: object = None
        self._monsters: list[str] = []
        icon = session.table("itemNames").layout["assembly"]["itemSymbol"]
        self._icons = {int(k): v for k, v in icon["stringTable"]["string"].items()}

    # Items

    def item(self, index: int) -> str:
        """An item with its icon in words, because six items are called Silver."""
        if index == NOTHING:
            return "Nothing"
        name = self.labels.item(index)
        if name == "Dummy":
            return f"Dummy {index}"
        icon = self.session.entries("itemNames")[index][0]
        kind = self._icons.get(icon, "") if icon != _BLANK_ICON else ""
        known = not kind or kind.casefold() in name.casefold()
        return name if known else f"{name} ({kind.lower()})"

    def items(self, first: str | None = None, blank: int = NOTHING) -> Choices:
        """Every item. The first choice means no item, if it has a name."""
        start = ((blank, first),) if first else ()
        return (*start, *((i, self.item(i)) for i in range(1, _SORT) if i != NO_ARMOR))

    def group(self, item: int) -> str:
        """What the game takes an item for."""
        rules = self.rules
        if item == NOTHING:
            return BARE
        if item < NO_ARMOR:
            if rules.is_arrow(item):
                return ARROWS
            if rules.is_bow(item):
                return BOWS
            return TWO_HANDS if rules.is_two_handed(item) else ONE_HAND
        if FIRST_SHIELD <= item <= LAST_GEAR:
            for name, key in ((ARMS, "arms"), (BODY, "body"), (HELMETS, "helmets")):
                if item >= rules[key]:
                    return name
            return SHIELDS
        return USABLE if FIRST_USABLE <= item <= LAST_USABLE else OTHER

    def items_in(self, groups: Iterable[str], first: str) -> Choices:
        found = [i for i, _ in self.items() if self.group(i) in groups]
        return ((NOTHING, first), *((i, self.item(i)) for i in found))

    # Magic

    def spell(self, index: int) -> str:
        """A spell or an attack of monsters. They are in one list for the game."""
        if index == 0:
            return "None"
        if index > LAST_ATTACK:
            return self._unnamed(index)
        name = (
            self.labels.of("spellNames", index)
            if index < SPELLS
            else self.labels.of("attackNames", index - FIRST_ATTACK)
        )
        return f"Dummy {index}" if name in ("", "Dummy") else name

    def spells(self, first: str | None = None, *, attacks: bool = False) -> Choices:
        """The spells that characters have, and the monsters' attacks if wanted."""
        start = ((0, first),) if first else ()
        numbers = range(1, LAST_ATTACK + 1 if attacks else SPELLS)
        return (*start, *((i, self.spell(i)) for i in numbers))

    def monster_attacks(self) -> Choices:
        """Everything that a monster can do with magic. The last ones have no names."""
        unnamed = range(LAST_ATTACK + 1, LAST_UNNAMED + 1)
        return (*self.spells(attacks=True), *((i, self.spell(i)) for i in unnamed))

    def _unnamed(self, index: int) -> str:
        """An attack without a name, by what it does."""
        effects = self.session.schema.tables["magicEffect"].labels["string"]
        effect = fields(self.session.table("attackProperties").layout)["effect"]
        number = effect.read(self.session.entries("attackProperties")[index])
        what = effects.get(str(number), "only a picture")
        words = (word if word.isupper() else word.lower() for word in what.split())
        return f"Unnamed {index}, {' '.join(words)}"

    def monster(self, index: int) -> str:
        """A monster, with its number if several have the same name."""
        entries = self.session.entries("monsterName")
        if entries is not self._names_from:
            self._names_from = entries
            names = [self.labels.of("monsterName", i) for i in range(len(entries))]
            # The names of those that are not there are empty.
            self._monsters = [
                f"{name or 'Dummy'} ({i})" if names.count(name) > 1 or not name else name
                for i, name in enumerate(names)
            ]
        return self._monsters[index]

    def monsters(self, first: str | None = None) -> Choices:
        start = ((NO_MONSTER, first),) if first else ()
        return (*start, *((i, self.monster(i)) for i in monster_numbers(self.session)))

    # Commands and members

    def command(self, index: int) -> str:
        return self.labels.of("battleCommandNames", index) or f"Command {index}"

    def commands(self, last: int, first: str | None = None) -> Choices:
        start = ((NO_COMMAND, first),) if first else ()
        return (*start, *((i, self.command(i)) for i in range(last + 1)))

    def member(self, index: int) -> str:
        return self.labels.of("CharInitEquip", index)

    def classes(self) -> Choices:
        return tuple((i, self.labels.of("className", i)) for i in range(14))
