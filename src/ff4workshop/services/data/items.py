"""What an item is, does and costs."""

from ff4workshop.model.data_refs import ITEM, DataRef
from ff4workshop.model.texts import TextRef
from ff4workshop.project.session import Session
from ff4workshop.services import records
from ff4workshop.services.data import summons
from ff4workshop.services.data.catalog import (
    ARMS,
    ARROWS,
    BARE,
    BODY,
    BOWS,
    FIRST_USABLE,
    HELMETS,
    LAST_USABLE,
    ONE_HAND,
    SHIELDS,
    TWO_HANDS,
    USABLE,
    Catalog,
)  # fmt: skip
from ff4workshop.services.data.effects import Effects
from ff4workshop.services.data.forms import (
    CHECK,
    CHOICE,
    FLAGS,
    PRICE,
    TEXT,
    Entry,
    Forms,
    Records,
    Section,
    Share,
    SharedSets,
    bits,
    names_in,
)  # fmt: skip
from ff4workshop.services.texts import Texts

_GEAR, _USABLE_TABLE = "weaponArmorProperties", "itemConsumable"
_WHO_MASK = 0x3FFF
_BOW, _ARROW, _HAND = 0x80, 0x40, 0xC0
_HAND_BYTE = 6
_STATS = ((0x10, "Strength"), (8, "Agility"), (4, "Vitality"), (2, "Wisdom"), (1, "Will"))
_AMOUNTS = (
    "+3", "+5", "+10", "+15", "+5, the others -5", "+10, the others -10", "+15, the others -15",
    "+5, the others -10",
)  # fmt: skip
_MENU_USES = {
    range(0xCE, 0xD1): "In the menu: gives back HP, 48 times the power below.",
    range(0xD1, 0xD3): "In the menu: gives back MP, 48 times the power below.",
    range(0xD3, 0xD4): "In the menu: gives back all HP and MP.",
    range(0xD4, 0xD5): "In the menu: brings a character back to life.",
    range(0xD5, 0xDD): "In the menu: cures one status.",
    range(0xDD, 0xDE): "In the menu: cures every status.",
    range(0xDE, 0xDF): "In the menu: calls monsters.",
    range(0xDF, 0xE0): "In the menu: raises maximum HP by 100.",
    range(0xE0, 0xE1): "In the menu: raises maximum HP by 50.",
    range(0xE1, 0xE2): "In the menu: raises maximum MP by 10.",
    range(0xE2, 0xE4): "In the menu: rests on a save point or a world map.",
    range(0xE4, 0xE5): "In the menu: shows a picture that the US game left out.",
    range(0xE5, 0xE6): "In the menu: leaves a cave.",
    range(0xE6, 0xE7): "In the menu: does what an unused item of the original game did.",
}
FIRST_DESCRIBED, LAST_DESCRIBED = 0xCE, 0xF8


def can_equip(session: Session, item: int) -> set[int]:
    """The characters who can, by the numbers of their pictures."""
    sets = session.entries("itemEquipability")
    bits = int.from_bytes(sets[session.entries(_GEAR)[item][_HAND_BYTE] & 0x1F], "little")
    return {who for who in range(14) if bits >> who & 1}


class Items:
    def __init__(self, catalog: Catalog, texts: Texts, effects: Effects) -> None:
        self._session = catalog.session
        self._catalog = catalog
        self._texts = texts
        self._effects = effects
        self._who = SharedSets(self._session, "itemEquipability", self._who_numbers)
        names = self._session.schema.tables["characterGraphics"].labels
        self._people = bits(names_in(names, 14))

    def sections(self, index: int) -> list[Section]:
        forms = Forms(self._session, DataRef(ITEM, index), "item")
        group = self._catalog.group(index)
        result = [self._general(forms, index, group)]
        if group in (BARE, ONE_HAND, TWO_HANDS, BOWS, ARROWS):
            result += self._weapon(forms, index, group)
        elif group in (SHIELDS, HELMETS, BODY, ARMS):
            result += self._armor(forms, index)
        elif group == USABLE:
            note = "The party can never use this item in the original game."
            note = self._menu_use(index) or (note if self._is_dummy(index) else "")
            result += self._effects.sections(
                forms, _USABLE_TABLE, index - FIRST_USABLE, "In a battle", note
            )
        else:
            if index in summons.ITEMS:
                result.append(self._teaches(forms, index))
            else:
                result[0] = self._with_note(result[0], self._menu_use(index))
        return result

    def _teaches(self, forms: Forms, index: int) -> Section:
        def change(spell: int) -> None:
            with forms.step("teaches"):
                summons.teach(self._session, index, spell)

        spells = tuple((i, self._catalog.spell(i)) for i in summons.CALLS)
        entry = Entry("Teaches Rydia", CHOICE, lambda: summons.taught(self._session, index),
                      change, spells)  # fmt: skip
        return Section(
            "In the menu",
            (entry,),
            "The item is used up. Its name stays the same when you choose another spell.",
        )

    def _is_dummy(self, index: int) -> bool:
        return self._catalog.labels.item(index) == "Dummy"

    @staticmethod
    def _menu_use(index: int) -> str:
        return next((text for items, text in _MENU_USES.items() if index in items), "")

    @staticmethod
    def _with_note(section: Section, note: str) -> Section:
        return Section(section.title, section.entries, note)

    # Name and price

    def _general(self, forms: Forms, index: int, group: str) -> Section:
        if group == BARE:
            note = "What a character without a weapon fights with."
            return Section("General", (), note)
        ref = TextRef("itemNames", index)
        entries = [
            self.name(ref, forms),
            self.icon(ref, forms),
            Entry("Price", PRICE, lambda: self.price(index),
                  lambda value: self.set_price(forms, index, value), suffix=" GP",
                  tip="Tens up to 1,270, then thousands up to 127,000. It sells for half"),
        ]  # fmt: skip
        if FIRST_DESCRIBED <= index <= LAST_DESCRIBED:
            entries.append(self._description(forms, index))
        return Section("General", tuple(entries))

    def name(self, ref: TextRef, forms: Forms) -> Entry:
        def change(text: str) -> None:
            with forms.step("name"):
                self._texts.set(ref, text)

        return Entry("Name", TEXT, lambda: self._texts.get(ref), change)

    def icon(self, ref: TextRef, forms: Forms) -> Entry:
        def change(tile: int) -> None:
            with forms.step("icon"):
                self._texts.set_icon(ref, tile)

        choices = tuple(self._texts.icon_choices(ref.table).items())
        return Entry("Icon", CHOICE, lambda: self._texts.icon(ref), change, choices)

    def price(self, index: int) -> int:
        value = self._session.entries("itemProperties")[index][0]
        return (value & 0x7F) * (1000 if value & 0x80 else 10)

    def set_price(self, forms: Forms, index: int, amount: int) -> None:
        amount = records.nearest_gp(amount)
        if amount == self.price(index):
            return  # Some amounts can be stored in two ways.
        byte = amount // 10 if amount <= 1270 else 0x80 | amount // 1000
        with forms.step("price"):
            self._session.set_entry("itemProperties", index, bytes((byte,)))

    def _description(self, forms: Forms, index: int) -> Entry:
        place = index - FIRST_DESCRIBED
        table = "itemDescriptionIndex"
        count = len(self._session.entries("itemDescription"))
        texts = (self._texts.get(TextRef("itemDescription", i)) for i in range(count))
        choices = tuple((i, text or "(empty)") for i, text in enumerate(texts))
        shown = index < self._catalog.rules["no_description"]
        tip = "Shown in the menu. Change the words in the window for dialogue and text"
        if not shown:
            tip = "The game does not show it. The item rules, at the end of this list, decide that"
        return forms.choice("Description", table, place, "value", choices, tip=tip)

    # Gear

    def _weapon(self, forms: Forms, index: int, group: str) -> list[Section]:
        def field(make, name, key, **more):
            return make(name, _GEAR, index, key, **more)

        fight = [
            field(forms.number, "Attack", "attack"),
            field(forms.number, "Hit chance", "attackPct", most=99, suffix="%",
                  tip="A quarter of the level is added to it"),
        ]  # fmt: skip
        if group == BARE:
            return [Section("Weapon", tuple(fight))]
        stands = Entry(
            "Works as",
            CHOICE,
            lambda: self._session.entries(_GEAR)[index][_HAND_BYTE] & _HAND,
            lambda value: self._set_hand(forms, index, value),
            ((0, "A weapon"), (_BOW, "A bow"), (_ARROW, "Arrows")),
            tip="Must match the kind of item. The item rules, at the end of this list, decide that",
        )
        fight += [
            stands,
            field(forms.check, "Made of metal", "metallic",
                  tip="Magnetism holds whoever wears metal"),
            self._weapon_flag(forms, index, 0x20, "Full strength from the back row"),
            self._weapon_flag(forms, index, 0x40, "Can be thrown"),
        ]  # fmt: skip
        creatures = bits(names_in(self._session.schema.tables["creatureType"].labels, 8))
        fight.append(field(forms.flags, "Four times as strong against", "creatureType",
                           choices=creatures))  # fmt: skip
        spells = self._catalog.spells("Nothing", attacks=True)
        cast = (
            field(forms.choice, "Casts", "spellCast", choices=spells),
            forms.number("Power", "weaponSpellPower", index, "value",
                         tip="How many times the spell hits"),
        )  # fmt: skip
        note = "What happens when a character uses it as an item in a battle."
        result = [Section("Weapon", tuple(fight))]
        result += self._effects.element_sections(
            forms, _GEAR, index, "elementStatus", "Element of the attack", "Can cause"
        )
        result.append(Section("Used as an item", cast, note))
        return [*result, self._stats(forms, index), self._equip(forms, index)]

    def _weapon_flag(self, forms: Forms, index: int, bit: int, name: str) -> Entry:
        """The flags share a byte with some that have no known meaning."""

        def change(on: bool) -> None:
            data = self._session.entries(_GEAR)[index]
            first = data[0] | bit if on else data[0] & ~bit
            with forms.step(name):
                self._session.set_entry(_GEAR, index, bytes((first,)) + data[1:])

        return Entry(
            name, CHECK, lambda: int(bool(self._session.entries(_GEAR)[index][0] & bit)), change
        )

    def _set_hand(self, forms: Forms, index: int, value: int) -> None:
        data = self._session.entries(_GEAR)[index]
        byte = data[_HAND_BYTE] & ~_HAND | value
        with forms.step("hand"):
            data = data[:_HAND_BYTE] + bytes((byte,)) + data[_HAND_BYTE + 1 :]
            self._session.set_entry(_GEAR, index, data)

    def _armor(self, forms: Forms, index: int) -> list[Section]:
        def number(name, key, **more):
            return forms.number(name, _GEAR, index, key, **more)

        creatures = bits(names_in(self._session.schema.tables["creatureType"].labels, 8))
        entries = (
            number("Defense", "attack"),
            number("Evade", "attackPct", suffix="%"),
            number("Magic defense", "magicDefense"),
            number("Magic evade", "magicDefensePct", suffix="%"),
            forms.check("Made of metal", _GEAR, index, "metallic",
                        tip="Magnetism holds whoever wears metal"),
            forms.flags("Half damage from", _GEAR, index, "creatureType", creatures),
        )  # fmt: skip
        return [
            Section("Armor", entries),
            *self._effects.element_sections(
                forms, _GEAR, index, "elementStatus", "Protects from elements", "Protects from",
                strong="Protects fully",
            ),
            self._stats(forms, index),
            self._equip(forms, index),
        ]  # fmt: skip

    def _stats(self, forms: Forms, index: int) -> Section:
        amounts = tuple(enumerate(_AMOUNTS))
        return Section("Whoever wears it", (
            forms.flags("Changes", _GEAR, index, "stats", _STATS),
            forms.choice("By", _GEAR, index, "statMod", amounts),
        ))  # fmt: skip

    # Who can wear it

    def _who_numbers(self) -> list[int]:
        entries = self._session.entries(_GEAR)
        return [entries[i][_HAND_BYTE] & 0x1F for i in range(len(entries))]

    def _equip(self, forms: Forms, index: int) -> Section:
        def number() -> int:
            return forms.read(_GEAR, index, "equipability")

        def get() -> int:
            return int.from_bytes(self._who.value(number()), "little") & _WHO_MASK

        def change(value: int) -> None:
            old = int.from_bytes(self._who.value(number()), "little")
            wanted = (old & ~_WHO_MASK | value).to_bytes(2, "little")
            with forms.step("who"):
                forms.write(_GEAR, index, "equipability", self._who.choose(number(), wanted))

        entry = Entry("Characters", FLAGS, get, change, self._people)
        return Section("Who can equip it", (entry,))

    def records(self, index: int) -> Records:
        forms = Forms(self._session, DataRef(ITEM, index), "item")
        places = [("itemNames", index), ("itemProperties", index)]
        if FIRST_DESCRIBED <= index <= LAST_DESCRIBED:
            places.append(("itemDescriptionIndex", index - FIRST_DESCRIBED))
        if index < len(self._session.entries(_GEAR)):
            places.append((_GEAR, index))
        if index < len(self._session.entries("weaponSpellPower")):
            places.append(("weaponSpellPower", index))
        if index in summons.ITEMS:
            places.append((summons.TABLE, index - summons.ITEMS.start))
        if FIRST_USABLE <= index <= LAST_USABLE:
            places.append((_USABLE_TABLE, index - FIRST_USABLE))
        shares = (
            Share(self._who, _GEAR, "equipability"),
            self._effects.share(_GEAR, "elementStatus"),
            self._effects.share(_USABLE_TABLE, "element"),
        )
        return Records(forms, places, shares)
