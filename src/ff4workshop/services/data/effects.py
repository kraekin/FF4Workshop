"""What a spell, an attack or a used item does. They have the same kind of record."""

from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.forms import (
    CHECK,
    FLAGS,
    Entry,
    Forms,
    Section,
    Share,
    SharedSets,
    bits,
    condition_bits,
    names_in,
)  # fmt: skip

_SETS = "attackElementStatus"
_USERS = (
    ("weaponArmorProperties", 4),
    ("itemConsumable", 4),
    ("attackProperties", 4),
)
_STRONG = 0x80
_ELEMENTS = 7
_NAMED = 14
"""The last two conditions are the steps of slowly turning to stone. They share a name."""
_CURES = 11
"""The effect that takes away the conditions which are not chosen. (MagicEffect_0b)"""
TARGETS = (
    "Nobody", "One ally", "All allies", "One target or a whole side, first the allies",
    "One enemy", "One target", "All enemies", "One target or a whole side, first the enemies",
)  # fmt: skip


class Effects:
    def __init__(self, catalog: Catalog) -> None:
        self._session = catalog.session
        # The first record means nothing, and most things use it.
        self._sets = SharedSets(self._session, _SETS, self._set_numbers, fixed=1)
        tables = self._session.schema.tables
        self._elements = bits(names_in(tables["element"].labels, _ELEMENTS))
        names = [catalog.labels.of("statusName", i) for i in range(_NAMED)]
        self.conditions = condition_bits([*names, "Stone, second step", "Stone, first step"])
        self._effects = tuple(
            sorted((int(i), name) for i, name in tables["magicEffect"].labels["string"].items())
        )

    def _set_numbers(self) -> list[int]:
        result = []
        for table, byte in _USERS:
            entries = self._session.entries(table)
            result += [entries[i][byte] & 0x7F for i in range(len(entries))]
        return result

    def sections(
        self, forms: Forms, table: str, index: int, title: str, note: str = "", *,
        magic: bool = False, called: int | None = None,
    ) -> list[Section]:  # fmt: skip
        """Everything but the name. Only magic costs MP, and only magic can hit several times.

        A monster that is called has a second record, which decides who can be chosen.
        """
        effect = forms.read(table, index, "effect")
        effects = self._effects
        if effect not in dict(effects):
            effects = (*effects, (effect, f"Effect {effect}"))
        main = [
            forms.choice("Effect", table, index, "effect", effects),
            forms.number("Power", table, index, "power"),
            forms.number("Hit chance", table, index, "hit", most=100, suffix="%",
                         tip="Half of the wisdom or will is added to it"),
        ]  # fmt: skip
        if called is None:
            main += self.choosing(forms, table, index)
        if magic and called is None:
            main.insert(1, forms.number("MP", table, index, "mpCost"))
        more = [
            forms.check("Never hits bosses", table, index, "boss"),
            forms.check("The target looks hurt", table, index, "damage"),
            forms.check("Goes through Wall", table, index, "noReflect"),
        ]  # fmt: skip
        if magic:
            more.insert(1, forms.check(
                "Hits only once", table, index, "splitDamage",
                tip="Otherwise it hits more often with more wisdom or will"))  # fmt: skip
        cures = effect == _CURES
        return [
            Section(title, (*main, *more), note),
            *self.element_sections(
                forms, table, index, "element", "Element", "Leaves" if cures else "Can cause",
                note="This effect cures every condition that is not chosen here." if cures else "",
            ),
        ]  # fmt: skip

    @staticmethod
    def choosing(forms: Forms, table: str, index: int) -> list[Entry]:
        return [
            forms.choice("Target", table, index, "target", tuple(enumerate(TARGETS))),
            forms.number("Time to cast", table, index, "castingTime",
                         tip="0 is at once. The time depends on the character's speed too"),
        ]  # fmt: skip

    def share(self, table: str, key: str) -> Share:
        return Share(self._sets, table, key)

    def element_sections(
        self, forms: Forms, table: str, index: int, key: str, elements: str, conditions: str, *,
        strong: str = "", note: str = "",
    ) -> list[Section]:  # fmt: skip
        """Elements and conditions. Things that need the same ones share a record."""

        def value() -> bytes:
            return self._sets.value(forms.read(table, index, key))

        def change(name: str, data: bytes) -> None:
            with forms.step(name):
                number = self._sets.choose(forms.read(table, index, key), data)
                forms.write(table, index, key, number)

        def make_strong(on: bool) -> None:
            first = value()[0] & ~_STRONG | (_STRONG if on else 0)
            change("strong", bytes((first,)) + value()[1:])

        entries = [
            Entry(elements, FLAGS, lambda: value()[0] & ~_STRONG,
                  lambda v: change("element", bytes((value()[0] & _STRONG | v,)) + value()[1:]),
                  self._elements),
        ]  # fmt: skip
        if strong:
            entries.append(
                Entry(strong, CHECK, lambda: int(bool(value()[0] & _STRONG)), make_strong,
                      tip="Otherwise the damage is only halved")
            )  # fmt: skip
        entries.append(
            Entry(conditions, FLAGS, lambda: int.from_bytes(value()[1:], "little"),
                  lambda v: change("conditions", value()[:1] + v.to_bytes(2, "little")),
                  self.conditions)
        )  # fmt: skip
        return [Section("Elements and conditions", tuple(entries), note)]
