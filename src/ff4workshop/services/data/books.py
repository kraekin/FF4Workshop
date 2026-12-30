"""What each data window lists: its things by group, how to change them and where they are used."""

from collections.abc import Callable
from dataclasses import dataclass

from ff4workshop.model.data_refs import (
    ATTACK,
    AUTO,
    BATTLE,
    COMMAND,
    ITEM,
    MEMBER,
    MONSTER,
    RULE,
    SHOP,
    SOLO,
    SPEED,
    SPELL,
    TERRAIN,
    DataRef,
)
from ff4workshop.services.animations.links import FIRST_CALLED, LAST_CALLED, WEAPONS, animation_of
from ff4workshop.services.battle_places import BattlePlaces
from ff4workshop.services.data import battle_books, game_values
from ff4workshop.services.data import item_rules as rules
from ff4workshop.services.data.attack_lists import AttackLists
from ff4workshop.services.data.battle_books import BattleBooks
from ff4workshop.services.data.behaviours import Behaviours
from ff4workshop.services.data.catalog import (
    FIRST_ATTACK,
    GROUPS,
    LAST_UNNAMED,
    NO_ARMOR,
    SPELLS,
    Catalog,
)  # fmt: skip
from ff4workshop.services.data.effects import Effects
from ff4workshop.services.data.forms import CHOICE, Entry, Forms, Records, Section
from ff4workshop.services.data.game_values import GameValues
from ff4workshop.services.data.items import Items
from ff4workshop.services.data.magic import MagicLists
from ff4workshop.services.data.members import MEMBERS, Members
from ff4workshop.services.data.shops import SHOPS, Shops
from ff4workshop.services.data.spells import NAMED_COMMANDS, Spells
from ff4workshop.services.data.uses import DataUses, Found
from ff4workshop.services.events import Events
from ff4workshop.services.pictures.links import PictureLinks
from ff4workshop.services.texts import Texts

_LAST_ITEM = 0xFD
RULE_GROUP = "Item rules"


@dataclass(frozen=True)
class Row:
    ref: DataRef
    name: str
    group: str
    changed: bool


def watch_battles(events: Events, books: "DataBooks | None" = None) -> None:
    """From now on, monsters keep their attacks when their battles come to other maps."""

    def behaviours() -> Behaviours:
        return (books or DataBooks(events)).fights.behaviours

    session = events.maps.session
    session.watcher = AttackLists(session, BattlePlaces(events), behaviours).after


class DataBooks:
    """Everything the windows need, for one project."""

    def __init__(self, events: Events) -> None:
        self.events = events
        self.session = events.maps.session
        self.catalog = Catalog(self.session, events.labels)
        self.texts = Texts(events.maps)
        effects = Effects(self.catalog)
        self.items = Items(self.catalog, self.texts, effects)
        self.spells = Spells(self.catalog, self.items, effects)
        self.shops = Shops(self.catalog, self.items)
        self.magic = MagicLists(self.catalog)
        self.members = Members(self.catalog, self.magic)
        self.values = GameValues(self.catalog)
        self.fights = BattleBooks(events, self.catalog, self.items, effects)
        self._links = PictureLinks(events.maps)
        self._uses = DataUses(
            events, self.catalog, self.shops, self.members, self.magic, self.fights
        )  # fmt: skip
        if self.session.watcher is None:
            watch_battles(events, self)

    def picture(self, ref: DataRef) -> DataRef | None:
        """The page in the graphics window that shows how something looks."""
        return self._links.picture_of(ref)

    def animation(self, ref: DataRef) -> DataRef | None:
        """The page in the window for battle animations."""
        return animation_of(self.session, ref)

    # Lists

    def rows(self, kinds: tuple[str, ...]) -> list[Row]:
        """Everything of these kinds, in the order of the game."""
        lists: dict[str, Callable[[], list[Row]]] = {
            ITEM: self._item_rows, RULE: self._rule_rows, SPELL: self._spell_rows,
            ATTACK: self._attack_rows, COMMAND: self._command_rows, SHOP: self._shop_rows,
            MEMBER: self._member_rows,
        }  # fmt: skip
        return [
            row for kind in kinds for row in (
                self._fight_rows(kind) if kind in battle_books.KINDS
                else self._value_rows(kind) if kind in game_values.KINDS else lists[kind]()
            )
        ]  # fmt: skip

    def battle(self, ref: DataRef) -> int | None:
        """The battle that a page is about, to test it."""
        if ref.kind == BATTLE:
            return ref.index
        return self.fights.encounters.special(ref) if ref.kind in (AUTO, SOLO) else None

    def _fight_rows(self, kind: str) -> list[Row]:
        return [
            Row(ref, name, group, self.fights.is_changed(ref))
            for ref, name, group in self.fights.listed(kind)
        ]

    def _value_rows(self, kind: str) -> list[Row]:
        return [self._row(kind, *line) for line in self.values.listed(kind)]

    def _row(self, kind: str, index: int, name: str, group: str) -> Row:
        ref = DataRef(kind, index)
        return Row(ref, name, group, self.is_changed(ref))

    def _item_rows(self) -> list[Row]:
        catalog = self.catalog
        found = [i for i in range(_LAST_ITEM + 1) if i != NO_ARMOR]
        rows = [self._row(ITEM, i, catalog.item(i) if i else GROUPS[0], catalog.group(i))
                for i in found]  # fmt: skip
        return sorted(rows, key=lambda row: GROUPS.index(row.group))

    def _rule_rows(self) -> list[Row]:
        return [self._row(RULE, i, name, RULE_GROUP) for i, name in enumerate(rules.GROUPS)]

    def _spell_rows(self) -> list[Row]:
        names = ("White magic", "Black magic", "Call magic")
        return [
            self._row(SPELL, i, self.catalog.spell(i), names[self.magic.kind_of(i)])
            for i in range(1, SPELLS)
        ]

    def _attack_rows(self) -> list[Row]:
        """The attacks of called monsters are left out. The spell that calls them shows them."""
        weapons, name = self.session.entries("weaponArmorProperties"), self.catalog.spell
        rows = []
        for attack in range(FIRST_ATTACK, FIRST_CALLED):
            casting = [self.catalog.item(i) for i in range(1, WEAPONS) if weapons[i][3] == attack]
            text = f"{name(attack)}, cast by {', '.join(casting)}" if casting else name(attack)
            rows.append(self._row(ATTACK, attack, text, "Attacks of weapons"))
        others = range(LAST_CALLED + 1, LAST_UNNAMED + 1)
        return rows + [self._row(ATTACK, i, name(i), "Monsters' attacks") for i in others]

    def _command_rows(self) -> list[Row]:
        rows = []
        for index in range(NAMED_COMMANDS):
            name = self.catalog.command(index)
            name = f"Dummy {index}" if name == "Dummy" else name
            rows.append(self._row(COMMAND, index, name, "Commands"))
        return rows

    def _shop_rows(self) -> list[Row]:
        return [self._row(SHOP, i, self.shops.name(i), "Shops") for i in range(SHOPS)]

    def _member_rows(self) -> list[Row]:
        return [self._row(MEMBER, i, self.catalog.member(i), "Characters") for i in range(MEMBERS)]

    # One thing

    def sections(self, ref: DataRef) -> list[Section]:
        if ref.kind in battle_books.KINDS:
            return self.fights.sections(ref)
        if ref.kind in game_values.KINDS:
            return self.values.sections(ref)
        if ref.kind == ITEM:
            return self.items.sections(ref.index)
        if ref.kind == RULE:
            return self._rules(ref.index)
        if ref.kind == SHOP:
            return self.shops.sections(ref.index)
        if ref.kind == MEMBER:
            return self.members.sections(ref.index)
        return self.spells.sections(ref)

    def uses(self, ref: DataRef) -> Found:
        return self._uses.of(ref)

    @staticmethod
    def has_uses(ref: DataRef) -> bool:
        """Rules are not found anywhere."""
        return ref.kind not in (RULE, TERRAIN, SPEED)

    def records(self, ref: DataRef) -> Records:
        if ref.kind in game_values.KINDS:
            return self.values.records(ref)
        if ref.kind == ITEM:
            return self.items.records(ref.index)
        if ref.kind == RULE:
            places = [(rules.TABLE, i) for i, r in enumerate(rules.RULES) if r.group == ref.index]
            return Records(Forms(self.session, ref, "rules"), places)
        if ref.kind == SHOP:
            return self.shops.records(ref.index)
        if ref.kind == MEMBER:
            return self.members.records(ref.index)
        return self.spells.records(ref)

    def technical(self, ref: DataRef) -> list[tuple[str, str]]:
        if ref.kind in battle_books.KINDS:
            return self.fights.technical(ref)
        number = [] if not self.has_uses(ref) else [("Number", f"{ref.index} (${ref.index:02X})")]
        return number + self.records(ref).described()

    def is_changed(self, ref: DataRef) -> bool:
        if ref.kind in battle_books.KINDS:
            return self.fights.is_changed(ref)
        return self.records(ref).changed

    def restore(self, ref: DataRef) -> None:
        if ref.kind in battle_books.KINDS:
            self.fights.restore(ref)
        else:
            with self.session.step("Restore the original", ref):
                self.records(ref).restore()
                if self.is_changed(ref):
                    # Someone with the original spell lists again may find those changed too.
                    self.records(ref).restore()

    # New ones

    @staticmethod
    def can_add(kinds: tuple[str, ...]) -> bool:
        """Only monsters can be added to the game."""
        return MONSTER in kinds

    def why_not_add(self) -> str:
        return self.fights.new.why_not_add()

    def add(self, like: DataRef) -> DataRef:
        return DataRef(MONSTER, self.fights.new.add(like.index))

    def why_not_remove(self, ref: DataRef) -> str:
        return self.fights.new.why_not_remove(ref.index)

    def remove(self, ref: DataRef) -> None:
        self.fights.new.remove(ref.index)

    def why_not_restore(self, ref: DataRef) -> str:
        if not self.fights.is_original(ref):
            return "The original game does not have this one"
        return "" if self.is_changed(ref) else "Nothing on this page is changed"

    # Rules

    def _rules(self, group: int) -> list[Section]:
        forms = Forms(self.session, DataRef(RULE, group), "rule")
        entries = [
            self._rule(forms, place, rule)
            for place, rule in enumerate(rules.RULES)
            if rule.group == group
        ]
        return [Section(rules.GROUPS[group], tuple(entries), rules.GROUP_NOTES[group])]

    def _rule(self, forms: Forms, place: int, rule: rules.Rule) -> Entry:
        catalog = self.catalog
        name = catalog.item
        if rule.group == rules.COMMANDS:
            name = catalog.command
        elif rule.key == "black":
            name = catalog.spell
        choices = tuple((i, name(i)) for i in range(rule.least, rule.most + 1) if i != NO_ARMOR)

        def change(value: int) -> None:
            with forms.step(rule.key):
                catalog.rules.set(place, value)

        return Entry(rule.name, CHOICE, lambda: catalog.rules.at(place), change, choices,
                     tip=rule.tip)  # fmt: skip
