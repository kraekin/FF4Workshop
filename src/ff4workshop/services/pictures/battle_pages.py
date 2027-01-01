"""The graphics of battles: monsters, the party and backgrounds."""

from collections import defaultdict
from collections.abc import Sequence

from ff4workshop.model.data_refs import (
    BACKDROP,
    BATTLER,
    MONSTER_PICTURE,
    PORTRAIT,
    SUMMON_PICTURE,
    DataRef,
)
from ff4workshop.model.own_pictures import own_picture
from ff4workshop.model.pictures import Cell, Colours, Form, Picture, View
from ff4workshop.project.session import Session
from ff4workshop.rom.address import to_offset
from ff4workshop.rom.graphics import FIRST_BACKDROP
from ff4workshop.rom.space import OWN_PICTURE
from ff4workshop.services import own_backdrops as backdrops
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.monster_numbers import monster_numbers
from ff4workshop.services.monster_pictures import MonsterPictures
from ff4workshop.services.pictures.called_poses import called_poses
from ff4workshop.services.pictures.effect_pages import EffectPages
from ff4workshop.services.pictures.pages import (
    IN_GAME,
    PIECES,
    WHOLE,
    Page,
    PageTools,
    arranged,
    coloured,
    line_up,
    numbered,
)
from ff4workshop.services.pictures.store import OWN_START

PORTRAITS, PARTY, MONSTERS, BOSSES, CALLED, BACKDROPS = (
    "Portraits", "Party in battle", "Monsters", "Bosses", "Called monsters",
    "Battle backgrounds",
)  # fmt: skip
_FIRST_CALLED = 0x4D
_FIRST_BANK, _BANK = 0x48000, 0x8000
_SUMMON_BANK = 0x0D0000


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
            + self._backdrops() + EffectPages(self._catalog, self._titles).pages()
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
            count = (table.end - start) // form.size
            picture, poses = called_poses(self._session, i, start, count, form)
            several = poses > 1
            whole = View(IN_GAME if several else WHOLE, picture, several)
            palette = self._session.entries("summonPalettes")[i][0]
            result.append(
                Page(
                    DataRef(SUMMON_PICTURE, i), self._catalog.spell(_FIRST_CALLED + i), CALLED,
                    (whole, self._all_pieces(start, table.end, form, 8)),
                    tools.choices("monsterPalette", self._titles, 8, (palette,)), 8,
                    by_parts=several, poses=poses,
                )
            )  # fmt: skip
        return result

    def _called_start(self, index: int) -> int:
        return to_offset(_SUMMON_BANK | int.from_bytes(_calls(self._session)[index], "little"))

    # Backgrounds

    def _backdrops(self) -> list[Page]:
        tools, session, labels = self._tools, self._session, self._catalog.labels
        table, form, result = backdrops.COLOURS, Form.THREE_BITS, []
        colours = {i: labels.of(table, i) for i in range(backdrops.ORIGINAL_COLOURS)}
        for number in backdrops.own_backdrops(session):
            usual, other = backdrops.own_colours_of(number)
            colours[usual] = labels.backdrop(number)
            if session.entries(backdrops.OTHERS)[number][0]:
                colours[other] = f"{labels.backdrop(number)} (Alt.)"
        for i in (*range(FIRST_BACKDROP), *backdrops.own_backdrops(session)):
            graphics, own = tools.start(backdrops.PIECES, i), i >= FIRST_BACKDROP
            layout = backdrops.layout_of(session, i)
            cells = tuple(
                Cell(graphics + piece * form.size, value >> 7 << 1, value >> 6 & 1)
                for piece, value in layout
            )
            other = session.entries(backdrops.OTHERS)[i][0]
            usual = backdrops.own_colours_of(i)[0] if own else i
            first = (usual, other) if other else (usual,)
            # Only what the layout shows is of any use in an own one.
            last = max(piece for piece, _ in layout)
            count = last + 1 if own else tools.count(backdrops.PIECES, form, i)
            view = View(IN_GAME, Picture(form, 32, cells, 8), preview=True, drawable=True)
            pieces = coloured(line_up(graphics, count, form, row_size=8), [view])
            choices = tuple(
                Colours(colours[n], tools.places(table, n, 16), number=n)
                for n in dict.fromkeys((*first, *colours))
            )
            result.append(
                Page(
                    DataRef(BACKDROP, i), labels.backdrop(i), BACKDROPS,
                    (view, View(PIECES, pieces)), choices, 8, len(first),
                )
            )  # fmt: skip
        return result
