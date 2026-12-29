"""How a monster looks: whose picture it has, its colours, and a picture of its own.

The game has one record for each monster: the kind and size of its picture, the number of its
colours, and where the picture is. Several monsters can have the same picture in different
colours. Bosses and characters take their size, and bosses their colours, from other tables.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable

from ff4workshop.codecs.graphics import pack_tiles, tile_size, unpack_tiles
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import MONSTER, DataRef
from ff4workshop.model.own_pictures import COUNT, own_picture, picture_place
from ff4workshop.model.own_pictures import TABLE as OWN
from ff4workshop.rom.space import OWN_PICTURE
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.formation import Formations
from ff4workshop.services.data.forms import CHOICE, Entry, Forms, Section
from ff4workshop.services.monster_numbers import FIRST_NEW, is_new, monster_numbers
from ff4workshop.services.monster_pictures import MonsterPictures
from ff4workshop.services.pictures.pages import some_names

TABLE = "monsterGraphicsProperties"
_BOSSES, _COLOURS, _SIZES = "monsterBossProperties", "monsterPalette", "monsterSize"
_KIND, _PALETTE, _LOW, _HIGH = range(4)
_BOSS, _CHARACTER, _NUMBER, _FEW = 0x80, 0x40, 0x3F, 0x80
_BOSS_PALETTE = 2
_USUAL_SIZES = 10
_OWN = -1
_FIRST_CALLED = 0x4D
_PIXELS = 64
_BLANK_TILE = bytes(_PIXELS)
_NOTE = (
    "To draw on this monster without changing others, choose its own picture under Looks like. "
    "That needs the expanded 2 MB ROM. Edit graphics below opens the picture."
)
_FULL_PICTURES = "The game has room for {} pictures of their own, and all are in use"
_FULL_COLOURS = "All colours are in use. Choose those of another monster"


class MonsterLooks:
    def __init__(
        self,
        catalog: Catalog,
        formations: Formations,
        battles_of: Callable[[int], Iterable[int]],
        shown: Callable[[], set[int]],
        shown_first: Callable[[], set[int]],
    ) -> None:
        self._session = catalog.session
        self._catalog = catalog
        self._formations = formations
        self._pictures: MonsterPictures = formations.pictures
        self._battles_of = battles_of
        self._shown = shown
        """The pictures of bosses that scripts let a monster change into."""
        self._shown_first = shown_first
        """The same in the original game."""

    def record(self, monster: int, *, original: bool = False) -> bytes:
        source = self._session.original if original else self._session.entries
        return source(TABLE)[monster]

    def _set(self, monster: int, record: bytes) -> None:
        if record != self.record(monster):
            self._session.set_entry(TABLE, monster, record)

    # The page

    def section(self, monster: int) -> Section:
        forms = Forms(self._session, DataRef(MONSTER, monster), "monster")
        entries = [self._like(forms, monster), self._colours(forms, monster)]
        if own_picture(self.record(monster)) is not None:
            entries += [self._size(forms, monster), self._depth(forms, monster)]
        note = _NOTE
        if (lender := self._pictures.lender(monster)) is not None:
            other = self._catalog.monster(lender)
            note = (
                f"At first it has the picture of {other}, so {other} has to be in the battle too. "
                f"{note}"
            )
        return Section(
            "Picture", tuple(entries), note, shape="picture", data=self._pictures.get(monster)
        )

    def _like(self, forms: Forms, monster: int) -> Entry:
        def now() -> int:
            return next(iter(self._with_picture(monster)), _OWN)

        def change(other: int) -> None:
            if other == now():
                return
            with forms.step("looks like"):
                if other == _OWN:
                    self.give_own_picture(monster)
                else:
                    self.look_like(monster, other)

        names = ((_OWN, "Its own picture"),
                 *(pair for pair in self._catalog.monsters() if pair[0] != monster))  # fmt: skip
        return Entry("Looks like", CHOICE, now, change, names,
                     tip="It takes the picture and the colours of the other monster")  # fmt: skip

    def _with_picture(self, monster: int) -> list[int]:
        """The other monsters with the same picture."""
        mine = _picture_of(self.record(monster))
        return [
            i for i in monster_numbers(self._session)
            if i != monster and _picture_of(self.record(i)) == mine
        ]  # fmt: skip

    # Whose picture

    def look_like(self, monster: int, other: int) -> None:
        self._change(monster, self.record(other))

    def _change(self, monster: int, record: bytes, boss: int | None = None) -> None:
        """Give a monster another record, and arrange its battles for the new size.

        Boss is the number of a boss's picture that gets its original values back.
        """
        before, colours = self.record(monster), self._palettes_of(monster)
        if record == before and boss is None:
            return
        size = self._formations.size_of(monster)
        battles = self._formations.untouched(self._battles_of(monster))
        if boss is not None:
            self._put_boss_back(boss, monster)
        self._set(monster, record)
        if self._formations.size_of(monster) != size:
            self._formations.refit(battles)
        self._tidy(before, colours)

    def _put_boss_back(self, boss: int, monster: int) -> None:
        """Give a boss's picture its original values. Others that look like it stay as they are."""
        session, others = self._session, self._boss_users().get(boss, [])
        others = [other for other in others if other not in (monster, None)]
        if others:
            free = self._free_boss()
            session.set_entry(_BOSSES, free, session.entries(_BOSSES)[boss])
            for other in others:
                record = self.record(other)
                self._set(other, bytes((record[_KIND] & ~_NUMBER | free, *record[1:])))
        session.set_entry(_BOSSES, boss, session.original(_BOSSES)[boss])

    def _free_boss(self) -> int:
        """A number for the picture of a boss, if possible one the original game does not use."""
        used, entries = self._boss_users(), self._session.original(TABLE)
        first = {entries[i][_KIND] & _NUMBER for i in range(FIRST_NEW) if entries[i][_KIND] & _BOSS}
        # A script that gets its original back shows these again, so they are never given away.
        used = used.keys() | self._shown_first()
        free = [i for i in range(len(self._session.entries(_BOSSES))) if i not in used]
        if not free:
            raise DataError("There is no room for another boss with other colours")
        return min(free, key=lambda i: (i in first, i))

    def _tidy(self, record: bytes, colours: Iterable[int]) -> None:
        """Take back what a monster had for itself."""
        session = self._session
        records = [self.record(i) for i in monster_numbers(session)]
        slot = own_picture(record)
        if slot is not None and slot not in map(own_picture, records):
            session.set_entry(OWN, slot, b"")
        if record[_KIND] & _BOSS and (number := record[_KIND] & _NUMBER) not in self._boss_users():
            home = session.original(_BOSSES)[number]
            if session.entries(_BOSSES)[number] != home:
                session.set_entry(_BOSSES, number, home)
        used, first = self._palette_users(), self._palette_users(original=True)
        for palette in colours:
            before = session.original(_COLOURS)[palette]
            # Those that the original game uses may have been changed on purpose.
            free = palette not in used and palette not in first
            if free and session.entries(_COLOURS)[palette] != before:
                session.set_entry(_COLOURS, palette, before)

    def give_own_picture(self, monster: int) -> None:
        """Copy a monster's picture to a place that only this one has."""
        record = self.record(monster)
        if not self._with_picture(monster):
            return
        if record[_KIND] & (_BOSS | _CHARACTER):
            raise DataError(
                "Only the usual monsters can have a picture of their own. The pieces of bosses "
                "and of characters are arranged in another way"
            )
        used = {own_picture(self.record(i)) for i in monster_numbers(self._session)}
        slot = next((i for i in range(COUNT) if i not in used), None)
        if slot is None:
            raise DataError(_FULL_PICTURES.format(COUNT))
        self._session.set_entry(OWN, slot, self._pictures.tiles(monster).ljust(OWN_PICTURE, b"\0"))
        place = picture_place(slot)
        high = place.high | record[_HIGH] & _FEW
        self._set(monster, bytes((record[_KIND], record[_PALETTE], place.low, high)))

    # Its own picture

    def _size(self, forms: Forms, monster: int) -> Entry:
        sizes = self._session.entries(_SIZES)
        choices = tuple((i, f"{sizes[i][0] * 8} x {sizes[i][1] * 8}") for i in range(_USUAL_SIZES))

        def change(number: int) -> None:
            with forms.step("size"):
                self.resize(monster, number)

        return Entry(
            "Size", CHOICE, lambda: self.record(monster)[_KIND] & _NUMBER, change, choices,
            tip="In pixels. More room is added at the right and at the bottom",
        )  # fmt: skip

    def resize(self, monster: int, number: int) -> None:
        record, sizes = self.record(monster), self._session.entries(_SIZES)
        columns, rows = sizes[record[_KIND] & _NUMBER]
        tiles = self._unpacked(monster)
        old = {(i % columns, i // columns): tiles[i] for i in range(columns * rows)}
        columns, rows = sizes[number]
        new = [old.get((x, y), _BLANK_TILE) for y in range(rows) for x in range(columns)]
        self._store(record, new)
        self._change(monster, bytes((record[_KIND] & ~_NUMBER | number, *record[1:])))

    def _depth(self, forms: Forms, monster: int) -> Entry:
        def now() -> int:
            return 3 if self.record(monster)[_HIGH] & _FEW else 4

        def change(depth: int) -> None:
            with forms.step("depth"):
                self.set_depth(monster, depth)

        return Entry("Colours in the picture", CHOICE, now, change, ((3, "7"), (4, "15")),
                     tip="With 15, the next colours in the list are the second half")  # fmt: skip

    def set_depth(self, monster: int, depth: int) -> None:
        record, tiles = self.record(monster), self._unpacked(monster)
        if depth == 3 and max(map(max, tiles)) > 7:
            raise DataError("The picture uses more than 7 colours. Draw over the others first")
        high = record[_HIGH] & ~_FEW | (_FEW if depth == 3 else 0)
        new = bytes((*record[:_HIGH], high))
        self._store(new, tiles)
        self._change(monster, new)

    def _unpacked(self, monster: int) -> list[bytes]:
        """The pieces of a picture, with one byte for each pixel."""
        depth = 3 if self.record(monster)[_HIGH] & _FEW else 4
        pixels = unpack_tiles(self._pictures.tiles(monster), depth)
        return [pixels[i : i + _PIXELS] for i in range(0, len(pixels), _PIXELS)]

    def _store(self, record: bytes, tiles: list[bytes]) -> None:
        depth = 3 if record[_HIGH] & _FEW else 4
        data = pack_tiles(b"".join(tiles), depth)
        assert len(data) == len(tiles) * tile_size(depth)
        self._session.set_entry(OWN, own_picture(record), data.ljust(OWN_PICTURE, b"\0"))

    # Colours

    def _colours(self, forms: Forms, monster: int) -> Entry:
        def change(number: int) -> None:
            with forms.step("colours"):
                if number == _OWN:
                    self.give_own_colours(monster)
                else:
                    self.set_palette(monster, number)

        if self.record(monster)[_KIND] & _CHARACTER:
            labels, count = self._catalog.labels, len(self._session.entries("characterPalette"))
            choices = tuple((i, labels.of("characterPalette", i)) for i in range(count))
        else:
            users = self._palette_users()
            names = ((i, f"Colours {i}: {some_names(users[i]) if i in users else 'free'}")
                     for i in range(len(self._session.entries(_COLOURS))))  # fmt: skip
            choices = ((_OWN, "Its own, beginning with a copy of these"), *names)
        return Entry("Colours", CHOICE, lambda: self.palette(monster), change, choices,
                     tip="Edit graphics below can change them")  # fmt: skip

    def palette(self, monster: int) -> int:
        record = self.record(monster)
        if record[_KIND] & _BOSS:
            return self._session.entries(_BOSSES)[record[_KIND] & _NUMBER][_BOSS_PALETTE]
        return record[_PALETTE]

    def _palettes_of(self, monster: int) -> range:
        """The numbers of a monster's colours. With 15 colours there are two."""
        if (record := self.record(monster))[_KIND] & _CHARACTER:
            return range(0)
        first = self.palette(monster)
        last = first + (1 if record[_HIGH] & _FEW else 2)
        return range(first, min(last, len(self._session.entries(_COLOURS))))

    def set_palette(self, monster: int, number: int) -> None:
        record = self.record(monster)
        if not record[_KIND] & _BOSS:
            self._change(monster, bytes((record[_KIND], number, *record[_LOW:])))
            return
        before, bosses = self._palettes_of(monster), self._boss_users()
        boss = record[_KIND] & _NUMBER
        entry = bytearray(self._session.entries(_BOSSES)[boss])
        if entry[_BOSS_PALETTE] == number:
            return
        entry[_BOSS_PALETTE] = number
        if bosses[boss] != [monster]:
            # Others look like this too, and they keep their colours.
            boss = self._free_boss()
        self._session.set_entry(_BOSSES, boss, bytes(entry))
        self._set(monster, bytes((record[_KIND] & ~_NUMBER | boss, *record[1:])))
        self._tidy(record, before)

    def give_own_colours(self, monster: int) -> None:
        """Copy a monster's colours to a place that nothing else has."""
        now, users = self._palettes_of(monster), self._palette_users()
        if all(len(users[i]) == 1 for i in now):
            return
        count, first = len(self._session.entries(_COLOURS)), self._palette_users(original=True)
        places = [range(i, i + len(now)) for i in range(count - len(now) + 1)]
        free = [place for place in places if not any(i in users for i in place)]
        if not free:
            raise DataError(_FULL_COLOURS)
        # A monster that gets its original colours back should find them as they were.
        free = min(free, key=lambda place: (any(i in first for i in place), place.start)).start
        for place, palette in enumerate(now):
            data = self._session.entries(_COLOURS)[palette]
            self._session.set_entry(_COLOURS, free + place, data)
        self.set_palette(monster, free)

    def _boss_users(self) -> dict[int, list[int | None]]:
        """The monsters with each picture of a boss. None is a monster that changes into it."""
        found: dict[int, list[int | None]] = defaultdict(list)
        for monster in monster_numbers(self._session):
            if (kind := self.record(monster)[_KIND]) & _BOSS:
                found[kind & _NUMBER].append(monster)
        for number in self._shown():
            found[number].append(None)
        return dict(found)

    def _palette_users(self, *, original: bool = False) -> dict[int, list[str]]:
        """What has each of the colours, by name."""
        source = self._session.original if original else self._session.entries
        found: dict[int, list[str]] = defaultdict(list)
        few: dict[int, bool] = {}
        for monster in monster_numbers(self._session):
            if original and is_new(monster):
                continue
            kind, palette, _, high = source(TABLE)[monster]
            if kind & _CHARACTER:
                continue
            if kind & _BOSS:
                palette = source(_BOSSES)[kind & _NUMBER][_BOSS_PALETTE]
                few[kind & _NUMBER] = bool(high & _FEW)
            found[palette].append(self._catalog.monster(monster))
            if not high & _FEW:
                found[palette + 1].append(f"{self._catalog.monster(monster)}, second half")
        for number, entry in enumerate(source(_BOSSES)):
            if number not in few:
                for palette in (entry[_BOSS_PALETTE], entry[_BOSS_PALETTE] + 1):
                    found[palette].append(f"boss picture {number}")
        for number, (palette, *_) in enumerate(source("summonPalettes")):
            found[palette].append(self._catalog.spell(_FIRST_CALLED + number))
        return dict(found)

    # The original game

    def is_changed(self, monster: int) -> bool:
        now, before = self.record(monster), self.record(monster, original=True)
        if now != before:
            return True
        boss, session = now[_KIND] & _NUMBER, self._session
        return bool(now[_KIND] & _BOSS) and (
            session.entries(_BOSSES)[boss] != session.original(_BOSSES)[boss]
        )

    def restore(self, monster: int) -> None:
        before, boss, session = self.record(monster, original=True), None, self._session
        if before[_KIND] & _BOSS:
            number = before[_KIND] & _NUMBER
            if session.entries(_BOSSES)[number] != session.original(_BOSSES)[number]:
                boss = number
        self._change(monster, before, boss)

    def remove(self, monster: int) -> None:
        """Take back what belongs to a monster that is gone."""
        before, colours = self.record(monster), self._palettes_of(monster)
        self._set(monster, self.record(monster, original=True))
        self._tidy(before, colours)


def _picture_of(record: bytes) -> bytes:
    """What stands for the picture, without the colours."""
    return bytes((record[_KIND], *record[_LOW:]))
