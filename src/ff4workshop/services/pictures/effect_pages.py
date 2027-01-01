"""The graphics of weapons, hits and magic, and the small signs of battles."""

from collections import defaultdict
from collections.abc import Iterable

from ff4workshop.model.data_refs import ATTACK_PICTURE, SMALL_PICTURE, WEAPON_PICTURE, DataRef
from ff4workshop.model.pictures import Colours, Form, Picture, View
from ff4workshop.rom.graphics import FIRST_EFFECT, MAGIC_SIZE, WEAPON_SIZE
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.own_effects import (
    EFFECT_COLOURS,
    LOOKS,
    MAGIC,
    PALETTE,
    SWINGS,
    WEAPON,
    effect_like,
    effect_name,
    own_effects,
    shows_both,
    weapon_start,
)
from ff4workshop.services.pictures.pages import (
    PIECES,
    WHOLE,
    Page,
    PageTools,
    from_tilemap,
    in_blocks,
    line_up,
    numbered,
    some_names,
)

EFFECTS = "Weapons, magic and signs"
SHEET = 255
"""The pages with all pieces of weapons, and of magic. The others have the picture's number."""
_BLADES = 0x60
"""How many items can hit."""
_LAST_NAMED = 175
_ATTACK_ROWS, _ATTACK_WORDS = 32, 128
_ORIGINAL_COLOURS = 64
_SIGNS = 2
_SMALL = (("Small", 0, 4, 2), ("Toad", 4, 4, 2), ("Pig", 8, 16, 4), ("Egg", 24, 16, 4))
"""The first pieces of the monsters' graphics: name, first piece, number and columns."""
_FORM = Form.THREE_BITS
Users = dict[int, dict[int, list[str]]]
"""For each picture the colours that it is shown in, and the names of what shows them."""


class EffectPages:
    def __init__(self, catalog: Catalog, monster_colours: list[str]) -> None:
        self._catalog, self._session = catalog, catalog.session
        self._tools = PageTools(self._session)
        self._monster_colours = monster_colours

    def pages(self) -> list[Page]:
        session = self._session
        weapons, magic = self._weapon_users(), self._magic_users()
        by_colour: dict[int, list[str]] = defaultdict(list)
        for users in (weapons, magic):
            for palettes in users.values():
                for palette, names in palettes.items():
                    by_colour[palette].extend(names)
        self._titles = dict(enumerate(numbered(by_colour, _ORIGINAL_COLOURS)))
        for number in own_effects(session, EFFECT_COLOURS):
            self._titles[number] = effect_name(session, EFFECT_COLOURS, number)
        blades = list(dict.fromkeys(p for palettes in weapons.values() for p in palettes))
        return self._weapons(weapons, blades) + self._signs() + self._magic(magic, blades)

    def _weapon_users(self) -> Users:
        """Also the pictures that the original game has for a weapon, if none has them now."""
        users: Users = defaultdict(lambda: defaultdict(list))
        records, before = self._session.entries(SWINGS), self._session.original(SWINGS)
        for item in range(_BLADES):
            users[before[item][1]]  # noqa: B018 - makes an entry
            palette, picture = records[item][:2]
            if records[item] != bytes(4):
                name = self._catalog.item(item) if item else "Bare hands"
                users[picture][palette].append(name)
            else:
                users[picture]  # noqa: B018
        return users

    def _magic_users(self) -> Users:
        users: Users = defaultdict(lambda: defaultdict(list))
        for i, (palette, picture, *_) in enumerate(self._session.entries(LOOKS), 1):
            name = self._catalog.spell(i) if i <= _LAST_NAMED else ""
            known = name and not name.startswith("Dummy")
            users[picture][palette].extend([name] if known else [])
        return users

    def _colours(self, first: Iterable[int]) -> tuple[Colours, ...]:
        """All sets of colours, with the most likely ones first."""
        order = [number for number in dict.fromkeys((*first, *self._titles))
                 if number in self._titles]  # fmt: skip
        places = self._tools.places
        return tuple(Colours(self._titles[i], places(PALETTE, i, 8), number=i) for i in order)

    def _page(self, kind: str, number: int, name: str, view: View, first: list[int],
              used: int) -> Page:  # fmt: skip
        return Page(
            DataRef(kind, number), name, EFFECTS, (view,), self._colours(first), 8, used,
            sheet=True,
        )  # fmt: skip

    def _own_page(self, kind: str, what: str, number: int, view: View, users: Users) -> Page:
        """One that nothing uses yet begins in the colours of the original one it is like."""
        mine, like = list(users.get(number, ())), effect_like(self._session, what, number)
        name = effect_name(self._session, what, number)
        return self._page(kind, number, name, view, mine or [*users.get(like, ())], len(mine))

    def _weapons(self, users: Users, blades: list[int]) -> list[Page]:
        tools, session = self._tools, self._session
        start, count = tools.start("weaponGraphics"), tools.count("weaponGraphics", _FORM)
        result = [
            Page(
                DataRef(WEAPON_PICTURE, SHEET), "All weapons and hits", EFFECTS,
                (View("In blocks", in_blocks(start, count, _FORM, row_size=8)),
                 View(PIECES, line_up(start, count, _FORM, row_size=8))),
                self._colours(blades), 8, 0, sheet=True,
            )
        ]  # fmt: skip

        def view(number: int) -> View:
            # The second half of the others is the next weapon.
            blocks = 2 if number >= FIRST_EFFECT or shows_both(session, number) else 1
            first, pieces = weapon_start(session, number), WEAPON_SIZE // _FORM.size // 2
            return View(WHOLE, in_blocks(first, pieces * blocks, _FORM, blocks, row_size=8))

        for number, palettes in sorted(users.items()):
            if number < FIRST_EFFECT:
                names = some_names(name for found in palettes.values() for name in found)
                text = names or effect_name(session, WEAPON, number)
                result.append(self._page(
                    WEAPON_PICTURE, number, text, view(number), [*palettes], len(palettes)
                ))  # fmt: skip
        result += [self._own_page(WEAPON_PICTURE, WEAPON, number, view(number), users)
                   for number in own_effects(session, WEAPON)]  # fmt: skip
        return result

    def _magic(self, users: Users, blades: list[int]) -> list[Page]:
        tools, session = self._tools, self._session
        start, count = tools.start("attackGraphics"), tools.count("attackGraphics", _FORM)
        pieces = View(PIECES, line_up(start, count, _FORM, row_size=8))
        result = [self._page(ATTACK_PICTURE, SHEET, "All pieces of magic", pieces, blades, 0)]
        data = session.entries("attackTilemap")[0]
        for number, palettes in sorted(users.items()):
            if number >= FIRST_EFFECT:
                continue
            at = number * _ATTACK_ROWS * 2
            picture = from_tilemap(data[at : at + _ATTACK_WORDS * 2], start, _FORM, 16, 8)
            picture = Picture(_FORM, 16, tuple(c._replace(row=0) for c in picture.cells), 8)
            names = some_names(name for found in palettes.values() for name in found)
            result.append(self._page(
                ATTACK_PICTURE, number, names or f"Magic {number}", View(WHOLE, picture),
                [*palettes], len(palettes),
            ))  # fmt: skip
        for number in own_effects(session, MAGIC):
            first = tools.start("magicPictures", number - FIRST_EFFECT)
            view = View(WHOLE, line_up(first, MAGIC_SIZE // _FORM.size, _FORM, row_size=8))
            result.append(self._own_page(ATTACK_PICTURE, MAGIC, number, view, users))
        return result

    def _signs(self) -> list[Page]:
        tools = self._tools
        found = [
            ("Hand, numbers and status signs",
             line_up(tools.start("miscBattleGfx"), tools.count("miscBattleGfx", _FORM), _FORM,
                     row_size=8), (_SIGNS, 3)),
            ("Shadows of flying monsters",
             line_up(tools.start("monsterShadowGfx"), 8, _FORM, row_size=8), (_SIGNS, 3)),
        ]  # fmt: skip
        first = tools.start("monsterGraphics1")
        for name, piece, count, columns in _SMALL:
            at = first + piece * _FORM.size
            found.append((name, line_up(at, count, _FORM, columns, row_size=8), ()))
        return [
            Page(
                DataRef(SMALL_PICTURE, i), name, EFFECTS, (View(WHOLE, picture),),
                self._colours(own)
                if own
                else tools.choices("monsterPalette", self._monster_colours, 8), 8, len(own),
                sheet=bool(own),
            )
            for i, (name, picture, own) in enumerate(found)
        ]  # fmt: skip
