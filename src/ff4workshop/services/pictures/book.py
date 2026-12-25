"""Every page of the graphics window: what changed, what shares its pieces, and changing it."""

from collections import defaultdict
from collections.abc import Iterable

from ff4workshop.model.data_refs import LIGHTS, DataRef
from ff4workshop.model.pictures import Colours
from ff4workshop.services.data.books import Row
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.battle_pages import BattlePages
from ff4workshop.services.pictures.drawing import Drawing
from ff4workshop.services.pictures.map_pages import MapPages
from ff4workshop.services.pictures.pages import Page, some_names
from ff4workshop.services.pictures.screen_pages import ScreenPages
from ff4workshop.services.pictures.store import Store

_SOURCES = (
    "mapProperties", "mapTilesets", "mapAnimationSets", "worldTilesets",
    "worldPaletteAssignments", "npcProperties", "npcGraphicsProperties", "playerPaletteNumbers",
    "monsterProperties", "monsterOwnGraphics", "monsterName", "monsterGraphicsProperties",
    "monsterBossProperties", "attackNames",
    "monsterBossMap", "monsterSize", "spellNames", "itemNames", "summonGraphicsMap",
    "summonPalettes", "battleBackgroundProperties", "battleBackgroundLayoutUpper",
    "battleBackgroundLayoutLower", "battleBackgroundOtherPalettes", "attackGraphicsProperties",
    "attackTilemap", "weaponAnimationProperties", "splashTilemap", "prologueTilemap1",
    "prologueTilemap2",
)  # fmt: skip
"""What says how pieces are put together. The pages are made again when any of it changes."""
_GRAIN = 8
"""Pieces begin at multiples of this many bytes."""
_COLOUR_MASK = 0x7FFF


def _used_places(page: Page) -> set[int]:
    """The colours that the game shows a page in. Rows that no piece uses do not count."""
    size = page.row_size
    rows = {cell.row for view in page.views for cell in view.picture.cells if cell}
    return {
        at
        for colours in page.colours[: page.used]
        for number, at in enumerate(colours.places)
        if at is not None and (number // size in rows or not page.views)
    }


class PictureBook:
    def __init__(self, maps: Maps, catalog: Catalog) -> None:
        self.session = maps.session
        self.store = Store(self.session)
        self._makers = MapPages(maps), BattlePages(catalog), ScreenPages(self.session)
        self._made_from: tuple = ()
        self._pages: dict[DataRef, Page] = {}
        self._pieces: dict[DataRef, frozenset[int]] = {}
        self._places: dict[DataRef, frozenset[int]] = {}
        self._users: dict[int, list[DataRef]] = {}
        self._colour_users: dict[int, list[DataRef]] = {}

    # Pages

    @property
    def pages(self) -> dict[DataRef, Page]:
        source = tuple(map(self.session.entries, _SOURCES))
        if not self._pages or any(a is not b for a, b in zip(source, self._made_from, strict=True)):
            found = [page for maker in self._makers for page in maker.pages()]
            self._pages = {page.ref: page for page in found}
            self._made_from = source
            self._index()
        return self._pages

    def _index(self) -> None:
        """Note which bytes each page shows."""
        users, colour_users = defaultdict(list), defaultdict(list)
        for ref, page in self._pages.items():
            pieces: set[int] = set()
            for view in page.views:
                for at, form in view.picture.pieces().items():
                    pieces.update(range(at // _GRAIN, (at + form.size - 1) // _GRAIN + 1))
            places = _used_places(page)
            self._pieces[ref], self._places[ref] = frozenset(pieces), frozenset(places)
            for grain in pieces:
                users[grain].append(ref)
            for place in places:
                colour_users[place].append(ref)
        self._users, self._colour_users = users, colour_users

    def rows(self) -> list[Row]:
        pages = self.pages
        changed = self.store.changed_places()
        grains = {at // _GRAIN for at in changed}
        words = {at & ~1 for at in changed} | {at - 1 | 1 for at in changed}
        return [
            Row(ref, page.name, page.group,
                not (self._pieces[ref].isdisjoint(grains) and self._places[ref].isdisjoint(words)))
            for ref, page in pages.items()
        ]  # fmt: skip

    def groups(self) -> list[str]:
        return list(dict.fromkeys(page.group for page in self.pages.values()))

    # Sharing

    def also_shown(self, ref: DataRef) -> list[str]:
        """Other pages with some of the same pieces."""
        self.pages  # noqa: B018 - makes the index
        return self._names(ref, (self._users[grain] for grain in self._pieces[ref]))

    def also_coloured(self, ref: DataRef, colours: Colours, numbers: Iterable[int]) -> list[str]:
        """Other pages that the game shows in any of these colours."""
        self.pages  # noqa: B018
        places = (colours.places[number] for number in numbers)
        return self._names(ref, (self._colour_users.get(at, ()) for at in places))

    def _names(self, ref: DataRef, found: Iterable[Iterable[DataRef]]) -> list[str]:
        others = {other for users in found for other in users if other != ref}
        own = self._pages[ref]
        names = {}
        for page in self._pages.values():
            if page.ref in others:
                same = page.name == own.name
                if same and page.group == own.group:
                    continue  # Such as the three attacks of Asura.
                names[f"{page.name} ({page.group.lower()})" if same else page.name] = None
        return list(names)

    def sharing(self, ref: DataRef) -> str:
        """What else changes when drawing on a page."""
        names = self.also_shown(ref)
        return f"Drawing here also changes: {some_names(names)}." if names else ""

    # Colours

    @staticmethod
    def first_colour(page: Page, colours: Colours) -> int:
        """A colour to begin with: one that can be drawn with, and changed."""
        size = page.row_size
        rows = sorted({c.row for view in page.views[:1] for c in view.picture.cells if c})
        for row in rows:
            for number in range(row * size + 1, (row + 1) * size):
                if colours.places[number] is not None:
                    return number
        return 0

    def colour(self, colours: Colours, number: int) -> int:
        """A colour as the console has it."""
        at = colours.places[number]
        at = colours.taken.get(number) if at is None else at
        return colours.fixed.get(number, 0) if at is None else self.store.colour(at) & _COLOUR_MASK

    def colour_values(self, colours: Colours) -> list[int]:
        return [self.colour(colours, number) for number in range(len(colours.places))]

    def set_colours(self, page: Page, colours: Colours, new: dict[int, int], merge=None) -> None:
        """Change colours by their numbers. The unused bit of each stays as it is."""
        changes = {}
        for number, value in new.items():
            at = colours.places[number]
            if at is not None and value != self.colour(colours, number):
                whole = value | self.store.colour(at) & ~_COLOUR_MASK
                changes[at] = whole.to_bytes(2, "little")
        self._write("Change colours", page.ref, changes, merge)

    # Pieces

    def drawing(self, page: Page, view: int) -> Drawing:
        return Drawing(self.store, page.views[view].picture)

    def save(self, page: Page, drawing: Drawing, name: str = "Draw") -> None:
        self._write(name, page.ref, drawing.changes())

    def _write(self, name: str, ref: DataRef, changes: dict[int, bytes], merge=None) -> None:
        if changes:
            with self.session.step(name, ref, merge):
                self.store.write(changes)

    def save_all(
        self, page: Page, drawing: Drawing, colours: Colours, new: dict[int, int], name: str
    ) -> None:
        """Store a picture and its colours as one step."""
        with self.session.step(name, page.ref):
            self.save(page, drawing)
            self.set_colours(page, colours, new)

    # Back to the original

    def is_picture_changed(self, ref: DataRef) -> bool:
        self.pages  # noqa: B018
        grains = {at // _GRAIN for at in self.store.changed_places()}
        return not self._pieces[ref].isdisjoint(grains)

    def are_colours_changed(self, colours: Colours) -> bool:
        store = self.store
        return any(
            at is not None and store.read(at, 2) != store.original(at, 2) for at in colours.places
        )

    def restore_picture(self, page: Page) -> None:
        store, changes = self.store, {}
        for view in page.views:
            for at, form in view.picture.pieces().items():
                old = store.original(at, form.size)
                if store.is_stored(at, form.size) and old != store.read(at, form.size):
                    changes[at] = old
        self._write("Restore a picture", page.ref, changes)

    def restore_colours(self, page: Page, colours: Colours) -> None:
        old = {at: self.store.original(at, 2) for at in colours.places if at is not None}
        changes = {at: data for at, data in old.items() if data != self.store.read(at, 2)}
        self._write("Restore colours", page.ref, changes)

    @staticmethod
    def has_picture(page: Page) -> bool:
        return page.ref.kind != LIGHTS
