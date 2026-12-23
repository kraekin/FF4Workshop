"""What each shop sells."""

from ff4workshop.model.data_refs import SHOP, DataRef
from ff4workshop.services.data.catalog import NO_ITEM, Catalog
from ff4workshop.services.data.forms import CHOICE, Entry, Forms, Records, Section
from ff4workshop.services.data.items import Items

SHOPS, _PLACES = 32, 8
_TYPES = ((0, "Weapons"), (1, "Armor"), (2, "Items"))


class Shops:
    def __init__(self, catalog: Catalog, items: Items) -> None:
        self._session = catalog.session
        self._catalog = catalog
        self._items = items

    def name(self, index: int) -> str:
        return self._catalog.labels.of("shopProperties", index)

    def goods(self, index: int) -> list[int]:
        """What is for sale. The list ends at the first empty place."""
        data = self._session.entries("shopProperties")[index]
        return list(data[: data.index(NO_ITEM)] if NO_ITEM in data else data)

    def sections(self, index: int) -> list[Section]:
        forms = Forms(self._session, DataRef(SHOP, index), "shop")
        kind = forms.choice("Sign", "shopTypes", index, "type", _TYPES,
                            tip="The word at the top. The shop can sell anything")  # fmt: skip
        goods, entries = self.goods(index), []
        first, *items = self._catalog.items("Nothing", NO_ITEM)
        choices = (first, *((i, f"{name}, {self._items.price(i):,} GP") for i, name in items))
        for place in range(min(len(goods) + 1, _PLACES)):
            entries.append(
                Entry(f"{place + 1}", CHOICE, lambda p=place: self._get(index, p),
                      lambda value, p=place: self._set(forms, index, p, value), choices)
            )  # fmt: skip
        note = "The price belongs to the item, and is the same in every shop."
        return [Section("General", (kind,)), Section("For sale", tuple(entries), note)]

    def _get(self, index: int, place: int) -> int:
        goods = self.goods(index)
        return goods[place] if place < len(goods) else NO_ITEM

    def _set(self, forms: Forms, index: int, place: int, item: int) -> None:
        """Without gaps, because the game stops at the first one."""
        goods = self.goods(index)
        goods[place : place + 1] = [item]
        goods = [item for item in goods if item != NO_ITEM]
        with forms.step(f"goods {place}"):
            data = bytes(goods).ljust(_PLACES, bytes((NO_ITEM,)))
            self._session.set_entry("shopProperties", index, data)

    def records(self, index: int) -> Records:
        forms = Forms(self._session, DataRef(SHOP, index), "shop")
        return Records(forms, [("shopProperties", index), ("shopTypes", index)])
