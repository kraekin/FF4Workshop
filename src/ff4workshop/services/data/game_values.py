"""Small lists in the program that have a page of their own: inns, world battles, speeds."""

from ff4workshop.model.data_refs import INN, SPEED, TERRAIN, DataRef
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.forms import CHOICE, Choices, Entry, Forms, Records, Section
from ff4workshop.services.world_rules import BACKGROUNDS

KINDS = (INN, TERRAIN, SPEED)
_PRICES, _BACKDROPS = "innPrices", "worldBattleBackgrounds"
_DAMAGE = "floorDamage"
_STEPS, _MASKS, _SCENE_MASKS = "walkingSteps", "walkingMasks", "sceneMasks"
_INNS = (
    "Inns of Baron, Kaipo, Mist and Agart", "Inn of Fabul", "Inn of Mysidia", "Inn of Toroia",
    "Inn of Silvera", "Inn of the Castle of Dwarves", "Inn of Cave Eblana", "Inn of Tomra",
    "Inn of the Town of Monsters",
)  # fmt: skip
_USUAL_BACKDROPS = 16
"""The last one is only for the final battle. Maps cannot have it either."""
_WALK, _FAST, _BLACK, _SHIPS = range(4)
_SPEEDS = (
    (_WALK, "On foot", (1, 2), "Also the slow steps in scenes"),
    (_FAST, "Chocobo and hovercraft", (1, 2),
     "Also the ship and the fast steps in scenes, which is why they cannot go faster"),
    (_BLACK, "Black chocobo", (1, 2, 4, 8), "Only on the world maps"),
    (_SHIPS, "Airships", (1, 2, 4, 8), "The Enterprise, the Falcon and the Lunar Whale"),
)  # fmt: skip
_NAMES = {1: "Slow", 2: "Twice as fast", 4: "4 times as fast", 8: "8 times as fast"}
_TILE = 16


class GameValues:
    def __init__(self, catalog: Catalog) -> None:
        self._session = catalog.session
        self._catalog = catalog

    def listed(self, kind: str) -> list[tuple[int, str, str]]:
        """The number, name and group of each page."""
        if kind == INN:
            return [(i, name, "Inns") for i, name in enumerate(_INNS)]
        if kind == TERRAIN:
            return [(0, "Backgrounds on the world maps", "World maps")]
        return [(0, "Walking and vehicles", "Speed")]

    def price(self, inn: int) -> int:
        return int.from_bytes(self._session.entries(_PRICES)[inn], "little")

    def sections(self, ref: DataRef) -> list[Section]:
        forms = Forms(self._session, ref, "values")
        if ref.kind == INN:
            price = forms.number("Price", _PRICES, ref.index, "price", suffix=" GP")
            return [Section("A night", (price,))]
        if ref.kind == TERRAIN:
            labels = self._catalog.labels
            names = tuple(
                (i, labels.of("battleBackgroundProperties", i)) for i in range(_USUAL_BACKDROPS)
            )
            entries = [
                forms.choice(name, _BACKDROPS, i, "background", names)
                for i, name in enumerate(BACKGROUNDS)
            ]
            note = (
                "Where a battle takes place. Each tile of a world map has one of these six, "
                "which can be changed with the tile."
            )
            return [Section("Battles on tiles of this kind", tuple(entries), note)]
        note = "Slow is how the party walks in the original game."
        damage = forms.number("HP lost at each step", _DAMAGE, 0, "damage", most=9999,
                              tip="0 for floors that do nothing")  # fmt: skip
        hurt = "Nobody falls below 1 HP, and those who float are not hurt."
        return [
            Section("Speed", tuple(self._speed(forms, *line) for line in _SPEEDS), note),
            Section("Damage floors", (damage,), hurt),
        ]

    def _speed(
        self, forms: Forms, number: int, name: str, steps: tuple[int, ...], tip: str
    ) -> Entry:
        choices: Choices = tuple((step, _NAMES[step]) for step in steps)

        def change(step: int) -> None:
            with forms.step(name):
                self._session.set_entry(_STEPS, number, bytes((step,)))
                # A step is over when the place on the tile is 0 again.
                for table in (_MASKS, _SCENE_MASKS):
                    self._session.set_entry(table, number, bytes((_TILE // step - 1,)))

        return Entry(
            name, CHOICE, lambda: self._session.entries(_STEPS)[number][0], change, choices, tip=tip
        )

    def records(self, ref: DataRef) -> Records:
        forms = Forms(self._session, ref, "values")
        if ref.kind == INN:
            places = [(_PRICES, ref.index)]
        elif ref.kind == TERRAIN:
            places = [(_BACKDROPS, i) for i in range(len(BACKGROUNDS))]
        else:
            places = [(table, i) for table in (_STEPS, _MASKS, _SCENE_MASKS) for i in range(4)]
            places.append((_DAMAGE, 0))
        return Records(forms, places)
