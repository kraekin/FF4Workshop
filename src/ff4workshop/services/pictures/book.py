"""Every page of the graphics window: what changed, what shares its pieces, and changing it."""

from collections import Counter, defaultdict
from collections.abc import Iterable

from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    BACKDROP,
    LIGHTS,
    SPRITE_PICTURE,
    TILE_PICTURE,
    WEAPON_PICTURE,
    DataRef,
)
from ff4workshop.model.pictures import Colours, Picture
from ff4workshop.rom.graphics import FIRST_BACKDROP, FIRST_EFFECT, FIRST_SPRITE
from ff4workshop.services.data.books import Row
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import SOURCES as OWN_SOURCES
from ff4workshop.services.own_graphics import is_own_tileset
from ff4workshop.services.pictures.battle_pages import BattlePages
from ff4workshop.services.pictures.drawing import Drawing
from ff4workshop.services.pictures.effect_pages import SHEET
from ff4workshop.services.pictures.map_pages import MapPages
from ff4workshop.services.pictures.pages import Page, some_names
from ff4workshop.services.pictures.parts import Part, picture_of
from ff4workshop.services.pictures.screen_pages import ScreenPages
from ff4workshop.services.pictures.store import Store

_SOURCES = (
    "mapProperties", "mapTilesets", "mapAnimationSets", "worldTilesets",
    "worldPaletteAssignments", "npcProperties", "npcGraphicsProperties", "playerPaletteNumbers",
    "monsterProperties", "monsterOwnGraphics", "monsterName", "monsterGraphicsProperties",
    "monsterBossProperties", "attackNames",
    "monsterBossMap", "monsterSize", "spellNames", "itemNames", "summonGraphicsMap",
    "summonPalettes", "summonFrame", "summonPlaces", "summonPoses", "battleBackgroundProperties",
    "battleBackgroundLayoutUpper", "battleBackgroundLayoutLower", "battleBackgroundOtherPalettes",
    "attackGraphicsProperties", "attackTilemap", "weaponAnimationProperties", "splashTilemap",
    "prologueTilemap1", "prologueTilemap2", *OWN_SOURCES,
)  # fmt: skip
"""What says how pieces are put together. The pages are made again when any of it changes."""
_EFFECTS = (WEAPON_PICTURE, ATTACK_PICTURE)
_ONLY_TILES = {"mapTilesets", "worldTilesets", "worldPaletteAssignments"}
"""These change while someone draws, and most pages have nothing to do with them."""
_GRAIN = 8
"""Pieces begin at multiples of this many bytes."""
_COLOUR_MASK = 0x7FFF
_MOST_NAMES = 25


def _colour(image: bytes, colours: Colours, number: int) -> int:
    at = colours.places[number]
    at = colours.taken.get(number) if at is None else at
    if at is None:
        return colours.fixed.get(number, 0)
    return (image[at] | image[at + 1] << 8) & _COLOUR_MASK


def _grains(pictures: Iterable[Picture]) -> set[int]:
    return {
        grain
        for picture in pictures
        for at, form in picture.pieces().items()
        for grain in range(at // _GRAIN, (at + form.size - 1) // _GRAIN + 1)
    }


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
        self.maps, self.session = maps, maps.session
        self.store = Store(self.session)
        self._makers = MapPages(maps), BattlePages(catalog), ScreenPages(self.session)
        self._made_from: tuple = ()
        self._pages: dict[DataRef, Page] = {}
        self._made: list[list[Page]] = []
        """The pages of each maker."""
        self._pieces: dict[DataRef, frozenset[int]] = {}
        self._places: dict[DataRef, frozenset[int]] = {}
        self._users: dict[int, list[DataRef]] = {}
        self._colour_users: dict[int, list[DataRef]] = {}

    # Pages

    @property
    def pages(self) -> dict[DataRef, Page]:
        source = tuple(map(self.session.entries, _SOURCES))
        new = {
            key for key, now, before in zip(_SOURCES, source, self._made_from, strict=False)
            if now is not before
        }  # fmt: skip
        if new or not self._pages:
            if self._pages and new <= _ONLY_TILES:
                self._made[0] = self._makers[0].pages()
            else:
                self._made = [maker.pages() for maker in self._makers]
            self._pages = {page.ref: page for pages in self._made for page in pages}
            self._made_from = source
            self._index()
        return self._pages

    def _index(self) -> None:
        """Note which bytes each page shows."""
        users, colour_users = defaultdict(list), defaultdict(list)
        for ref, page in self._pages.items():
            pieces = _grains(view.picture for view in page.views)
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
                ref.kind == TILE_PICTURE and is_own_tileset(ref.index) or
                ref.kind == SPRITE_PICTURE and ref.index >= FIRST_SPRITE or
                ref.kind == BACKDROP and ref.index >= FIRST_BACKDROP or
                ref.kind in _EFFECTS and FIRST_EFFECT <= ref.index != SHEET or
                not (self._pieces[ref].isdisjoint(grains) and self._places[ref].isdisjoint(words)))
            for ref, page in pages.items()
        ]  # fmt: skip

    def groups(self) -> list[str]:
        return list(dict.fromkeys(page.group for page in self.pages.values()))

    # Sharing

    def also_shown(self, ref: DataRef, picture: Picture | None = None) -> list[str]:
        """Other pages with some of the same pieces, or only those of one picture on the page."""
        self.pages  # noqa: B018 - makes the index
        grains = _grains([picture]) if picture else self._pieces[ref]
        return self._names(ref, (self._users[grain] for grain in grains))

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
            if page.ref in others and not (page.ref.index == SHEET and page.ref.kind in _EFFECTS):
                same = page.name == own.name
                if same and page.group == own.group:
                    continue  # Such as the three attacks of Asura.
                names[f"{page.name} ({page.group.lower()})" if same else page.name] = None
        return list(names)

    def sharing(self, ref: DataRef, picture: Picture | None = None) -> str:
        """What else changes when drawing on a page."""
        names = self.also_shown(ref, picture)
        return f"Drawing here also changes: {some_names(names, _MOST_NAMES)}." if names else ""

    # Colours

    @staticmethod
    def first_colour(page: Page, colours: Colours) -> int:
        """A colour to begin with: one that can be drawn with, and changed."""
        size = page.row_size
        cells = page.views[page.start].picture.cells if page.views else ()
        rows = Counter(sorted(cell.row for cell in cells if cell))
        for row, _ in rows.most_common():
            for number in range(row * size + 1, (row + 1) * size):
                if colours.places[number] is not None:
                    return number
        return 0

    def colour(self, colours: Colours, number: int) -> int:
        """A colour as the console has it."""
        return _colour(self.store.image, colours, number)

    def colour_values(self, colours: Colours) -> list[int]:
        return self.many_values([colours])[0]

    def many_values(self, sets: Iterable[Colours]) -> list[list[int]]:
        """The values of several sets of colours."""
        image = self.store.image  # Asking for it once saves most of the time.
        return [[_colour(image, one, i) for i in range(len(one.places))] for one in sets]

    def set_colours(
        self, page: Page, colours: Colours, new: dict[int, int], merge=None,
        name: str = "Change colours",
    ) -> None:  # fmt: skip
        """Change colours by their numbers. The unused bit of each stays as it is."""
        changes = {}
        for number, value in new.items():
            at = colours.places[number]
            if at is not None and value != self.colour(colours, number):
                whole = value | self.store.colour(at) & ~_COLOUR_MASK
                changes[at] = whole.to_bytes(2, "little")
        self._write(name, page.ref, changes, merge)

    # Pieces

    def drawing(self, page: Page, view: int, part: Part | None = None) -> Drawing:
        """All of a page, or only a pose or tile of it."""
        picture = page.views[view].picture
        return Drawing(self.store, picture_of(picture, part) if part else picture)

    def save(self, page: Page, drawing: Drawing, name: str = "Draw", merge=None) -> None:
        self._write(name, page.ref, drawing.changes(), merge)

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

    def is_part_changed(self, picture: Picture) -> bool:
        store = self.store
        return any(
            store.read(at, form.size) != store.original(at, form.size)
            for at, form in picture.pieces().items()
        )

    def is_picture_changed(self, ref: DataRef) -> bool:
        self.pages  # noqa: B018
        grains = {at // _GRAIN for at in self.store.changed_places()}
        return not self._pieces[ref].isdisjoint(grains)

    def are_colours_changed(self, colours: Colours) -> bool:
        store = self.store
        return any(
            at is not None and store.read(at, 2) != store.original(at, 2) for at in colours.places
        )

    def restore_picture(self, page: Page, only: Picture | None = None) -> None:
        """With only, just one part of the page."""
        store, changes = self.store, {}
        for picture in (only,) if only else [view.picture for view in page.views]:
            for at, form in picture.pieces().items():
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
