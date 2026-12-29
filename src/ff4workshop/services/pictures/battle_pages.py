"""The graphics of battles: monsters, the party, backgrounds, weapons and magic."""

from collections import defaultdict
from collections.abc import Sequence

from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    BACKDROP,
    BATTLER,
    MONSTER_PICTURE,
    PORTRAIT,
    SMALL_PICTURE,
    SUMMON_PICTURE,
    WEAPON_PICTURE,
    DataRef,
)
from ff4workshop.model.own_pictures import own_picture
from ff4workshop.model.pictures import Cell, Colours, Form, Picture, View
from ff4workshop.project.session import Session
from ff4workshop.rom.address import to_offset
from ff4workshop.rom.space import OWN_PICTURE
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.monster_numbers import monster_numbers
from ff4workshop.services.monster_pictures import MonsterPictures
from ff4workshop.services.pictures.pages import (
    IN_GAME,
    PIECES,
    WHOLE,
    Page,
    PageTools,
    arranged,
    coloured,
    from_tilemap,
    in_blocks,
    line_up,
    numbered,
    some_names,
)
from ff4workshop.services.pictures.store import OWN_START

PORTRAITS, PARTY, MONSTERS, BOSSES, CALLED, BACKDROPS, EFFECTS = (
    "Portraits", "Party in battle", "Monsters", "Bosses", "Called monsters",
    "Battle backgrounds", "Weapons, magic and signs",
)  # fmt: skip
_FIRST_CALLED = 0x4D
_FIRST_BANK, _BANK = 0x48000, 0x8000
_SUMMON_BANK = 0x0D0000
_SUMMON_TILES = 128
_ATTACK_ROWS, _ATTACK_WORDS = 32, 128
_ALL_MAGIC = 255
_HALF_PALETTES = 64
_SIGNS = 2
_SMALL = (("Small", 0, 4, 2), ("Toad", 4, 4, 2), ("Pig", 8, 16, 4), ("Egg", 24, 16, 4))
"""The first pieces of the monsters' graphics: name, first piece, number and columns."""


def _calls(session: Session) -> Sequence[bytes]:
    return session.entries("summonGraphicsAddress")


class BattlePages:
    def __init__(self, catalog: Catalog) -> None:
        self._catalog, self._session = catalog, catalog.session
        self._tools = PageTools(self._session)
        self._monsters = MonsterPictures(self._session)

    def pages(self) -> list[Page]:
        return (
            self._portraits() + self._party() + self._all_monsters() + self._called()
            + self._backdrops() + self._effects()
        )  # fmt: skip

    def _names(self, table: str) -> list[str]:
        """The names that the entries of a table have."""
        count = len(self._session.entries(table))
        return [self._catalog.labels.of(table, i) for i in range(count)]

    # The party

    def _portraits(self) -> list[Page]:
        tools, form = self._tools, Form.THREE_BITS
        names = self._names("portraitGraphics")
        colours = [names[i] if i < 14 else f"Colours {i}" for i in range(16)]
        return [
            Page(
                DataRef(PORTRAIT, i), name, PORTRAITS,
                (View(WHOLE, line_up(tools.start("portraitGraphics", i), 16, form, 4,
                                       row_size=8)),),
                tools.choices("portraitPalette", colours, 8, (i,) if i < 14 else ()), 8,
                int(i < 14),
            )
            for i, name in enumerate(names)
        ]  # fmt: skip

    def _party(self) -> list[Page]:
        tools, form, result = self._tools, Form.FOUR_BITS, []
        names, colours = self._names("characterGraphics"), self._names("characterPalette")
        sheets = self._session.table("characterGraphics").layout["spriteSheet"]
        for i, name in enumerate(names):
            start = tools.start("characterGraphics", i)
            count = tools.count("characterGraphics", form, i)
            sheet = sheets[i >= 15]
            views = (
                View(IN_GAME, arranged(start, sheet["tilemap"], count, form, sheet["width"]), True),
                View(PIECES, line_up(start, count, form)),
            )
            own = next((p for p, title in enumerate(colours) if title == name), 0)
            choices = tools.choices("characterPalette", colours, 16, (own,))
            result.append(Page(DataRef(BATTLER, i), name, PARTY, views, choices, by_parts=True))
        return result

    # Monsters

    def _all_monsters(self) -> list[Page]:
        records = self._session.entries("monsterGraphicsProperties")
        count = len(self._session.entries("monsterPalette"))
        users: dict[int, list[str]] = defaultdict(list)
        ways = []
        for i in monster_numbers(self._session):
            palette, looks = records[i][1], self._monsters.looks(i)
            if looks.boss is not None:
                palette = self._session.entries("monsterBossProperties")[looks.boss][2]
            ways.append((i, palette, looks, self._form(i)))
            if looks.character is None:
                users[palette].append(self._catalog.monster(i))
        self._titles = numbered(users, count)
        self._starts = sorted(
            {self._place(i)[0] for i, _, looks, _ in ways if looks.character is None}
            | {self._called_start(i) for i in range(len(_calls(self._session)))}
        )
        return [self._monster(*way) for way in ways]

    def _form(self, monster: int) -> Form:
        high = self._session.entries("monsterGraphicsProperties")[monster][3]
        return Form.THREE_BITS if high & 0x80 else Form.FOUR_BITS

    def _place(self, monster: int) -> tuple[int, int]:
        """Where a monster's graphics begin, and the end of the table they are in."""
        record = self._session.entries("monsterGraphicsProperties")[monster]
        if (own := own_picture(record)) is not None:
            return OWN_START + own * OWN_PICTURE, OWN_START + (own + 1) * OWN_PICTURE
        _, _, low, high = record
        bank = high >> 4 & 7
        start = _FIRST_BANK + bank * _BANK + (low | (high & 15) << 8) * 8
        return start, self._session.table(f"monsterGraphics{bank + 1}").end

    def _all_pieces(self, start: int, end: int, form: Form, row_size: int) -> View:
        """Bosses have pieces for other poses after those of the first one."""
        after = next((at for at in self._starts if at > start), end)
        count = (min(after, end) - start) // form.size
        return View(PIECES, line_up(start, count, form, row_size=row_size))

    def _monster(self, index: int, palette: int, looks, form: Form) -> Page:
        name, ref = self._catalog.monster(index), DataRef(MONSTER_PICTURE, index)
        if looks.character is not None:
            start = self._tools.start("characterGraphics", looks.character)
            picture = line_up(start, looks.columns * looks.rows, Form.FOUR_BITS, looks.columns)
            choices = self._tools.choices(
                "characterPalette", self._names("characterPalette"), 16, (palette,)
            )
            return Page(ref, name, BOSSES, (View(WHOLE, picture),), choices)
        start, end = self._place(index)
        # The first form of MomBomb is drawn with the pieces of the Bomb.
        source = self._monsters.source(index)
        shown, first = self._form(source), self._place(source)[0]
        count, size = looks.columns * looks.rows, max(form.colours, shown.colours)
        order = range(count) if looks.boss is None else self._monsters.boss_tiles(looks.boss, count)
        cells = tuple(None if i is None else Cell(first + i * shown.size) for i in order)
        picture = Picture(shown, looks.columns, cells, size)
        group = MONSTERS if looks.boss is None else BOSSES
        # EvilWall is put together from the same pieces again and again.
        preview = len(picture.pieces()) * 2 < sum(cell is not None for cell in cells)
        views = [View(IN_GAME if preview else WHOLE, picture, preview)]
        if looks.boss is not None:
            views.append(self._all_pieces(start, end, form, size))
        return Page(ref, name, group, tuple(views), self._monster_colours(palette, size), size)

    def _monster_colours(self, palette: int, size: int) -> tuple[Colours, ...]:
        """With 16 colours, the palette that follows is the second half."""
        table, last = "monsterPalette", len(self._titles) - 1
        found = []
        for i in dict.fromkeys((palette, *range(last + 1))):
            places: tuple[int | None, ...] = self._tools.places(table, i, 8)
            if size == 16:
                places += self._tools.places(table, i + 1, 8) if i < last else (None,) * 8
            found.append(Colours(self._titles[i], places, number=i))
        return tuple(found)

    def _called(self) -> list[Page]:
        tools, form, result = self._tools, Form.THREE_BITS, []
        table = self._session.table("monsterGraphics5")
        for i in range(len(_calls(self._session))):
            start = self._called_start(i)
            order: list[int | None] = [None] * _SUMMON_TILES
            piece = 0
            for value in self._session.entries("summonGraphicsMap")[i]:
                if value == 0xFF:
                    break
                if value < 0x80:
                    order[value], piece = piece, piece + 1
            count = (table.end - start) // form.size
            picture = arranged(start, order, count, form, 16, 8)
            palette = self._session.entries("summonPalettes")[i][0]
            result.append(
                Page(
                    DataRef(SUMMON_PICTURE, i), self._catalog.spell(_FIRST_CALLED + i), CALLED,
                    (View(WHOLE, picture), self._all_pieces(start, table.end, form, 8)),
                    tools.choices("monsterPalette", self._titles, 8, (palette,)), 8,
                )
            )  # fmt: skip
        return result

    def _called_start(self, index: int) -> int:
        return to_offset(_SUMMON_BANK | int.from_bytes(_calls(self._session)[index], "little"))

    # Backgrounds

    def _backdrops(self) -> list[Page]:
        tools, form, entries = self._tools, Form.THREE_BITS, self._session.entries
        names, colours = self._names("battleBackgroundProperties"), self._names(
            "battleBackgroundPalette"
        )  # fmt: skip
        graphics = self._session.table("battleBackgroundGraphics").offset
        result = []
        for i, name in enumerate(names):
            top, middle, bottom, first = entries("battleBackgroundProperties")[i]
            uppers, lower = (
                entries("battleBackgroundLayoutUpper"),
                entries("battleBackgroundLayoutLower")[bottom],
            )
            # The bottom's two rows are repeated wherever nothing else is.
            data = uppers[top] + (uppers[middle] if middle else b"")
            values = [(value, 0) for value in data]
            values += [(value, first) for value in lower * 5][len(data) - 256 :]
            cells = tuple(
                Cell(graphics + ((value & 0x3F) + add) * form.size, value >> 7 << 1, value >> 6 & 1)
                for value, add in values
            )
            other = entries("battleBackgroundOtherPalettes")[i][0]
            own = (i, other) if other else (i,)
            count = len(entries("battleBackgroundGraphics")[i]) // form.size
            view = View(IN_GAME, Picture(form, 32, cells, 8), True)
            pieces = coloured(line_up(graphics, count, form, row_size=8), [view])
            result.append(
                Page(
                    DataRef(BACKDROP, i), name, BACKDROPS, (view, View(PIECES, pieces)),
                    tools.choices("battleBackgroundPalette", colours, 16, own), 8, len(own),
                )
            )  # fmt: skip
            graphics += len(entries("battleBackgroundGraphics")[i])
        return result

    # Weapons and magic

    def _effects(self) -> list[Page]:
        tools, form, catalog = self._tools, Form.THREE_BITS, self._catalog
        attacks = self._session.entries("attackGraphicsProperties")
        weapons = self._session.entries("weaponAnimationProperties")
        users: dict[int, list[str]] = defaultdict(list)
        by_picture: dict[int, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
        for item in range(1, len(weapons)):
            if weapons[item] != bytes(4) and item < 0x60:
                users[weapons[item][0] % _HALF_PALETTES].append(catalog.item(item))
        used = list(users)
        for i, record in enumerate(attacks):
            name = catalog.spell(i + 1) if i + 1 <= 175 else ""
            palette, picture = record[0] % _HALF_PALETTES, record[1]
            if name and not name.startswith("Dummy"):
                users[palette].append(name)
                by_picture[picture][palette].append(name)
            else:
                by_picture[picture][palette].extend(())
        titles = numbered(users, _HALF_PALETTES)
        start = tools.start("weaponGraphics")
        count = tools.count("weaponGraphics", form)
        result = [
            Page(
                DataRef(WEAPON_PICTURE, 0), "Weapons and hits", EFFECTS,
                (View("In blocks", in_blocks(start, count, form, row_size=8)),
                 View(PIECES, line_up(start, count, form, row_size=8))),
                tools.choices("attackPalette", titles, 8, used), 8, len(used),
            )
        ]  # fmt: skip
        result += self._signs(titles)
        count = tools.count("attackGraphics", form)
        result.append(
            Page(
                DataRef(ATTACK_PICTURE, _ALL_MAGIC), "All pieces of magic", EFFECTS,
                (View(PIECES, line_up(tools.start("attackGraphics"), count, form, row_size=8)),),
                tools.choices("attackPalette", titles, 8, used), 8, 0,
            )
        )  # fmt: skip
        start, data = tools.start("attackGraphics"), self._session.entries("attackTilemap")[0]
        for number, palettes in sorted(by_picture.items()):
            at = number * _ATTACK_ROWS * 2
            words = data[at : at + _ATTACK_WORDS * 2]
            picture = from_tilemap(words, start, form, 16, 8)
            picture = Picture(form, 16, tuple(cell._replace(row=0) for cell in picture.cells), 8)
            names = [name for found in palettes.values() for name in found]
            result.append(
                Page(
                    DataRef(ATTACK_PICTURE, number), some_names(names) or f"Magic {number}",
                    EFFECTS, (View(WHOLE, picture),),
                    tools.choices("attackPalette", titles, 8, palettes), 8, len(palettes),
                )
            )  # fmt: skip
        return result

    def _signs(self, titles: list[str]) -> list[Page]:
        tools, form = self._tools, Form.THREE_BITS
        found = [
            ("Hand, numbers and conditions",
             line_up(tools.start("miscBattleGfx"), tools.count("miscBattleGfx", form), form,
                     row_size=8), (_SIGNS, 3)),
            ("Shadows of flying monsters",
             line_up(tools.start("monsterShadowGfx"), 8, form, row_size=8), (_SIGNS, 3)),
        ]  # fmt: skip
        first = tools.start("monsterGraphics1")
        for name, piece, count, columns in _SMALL:
            at = first + piece * form.size
            found.append((name, line_up(at, count, form, columns, row_size=8), ()))
        return [
            Page(
                DataRef(SMALL_PICTURE, i), name, EFFECTS, (View(WHOLE, picture),),
                tools.choices("attackPalette", titles, 8, own)
                if own
                else tools.choices("monsterPalette", self._titles, 8), 8, len(own),
            )
            for i, (name, picture, own) in enumerate(found)
        ]  # fmt: skip
