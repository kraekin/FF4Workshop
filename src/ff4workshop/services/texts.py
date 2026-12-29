"""Every text of the game: reading, changing and checking it."""

import re
from dataclasses import dataclass

from ff4workshop.codecs.text import TextCodec
from ff4workshop.errors import DataError
from ff4workshop.model.texts import TextRef
from ff4workshop.services.export import PoolUse, room_for
from ff4workshop.services.maps import Maps
from ff4workshop.services.monster_numbers import monster_numbers
from ff4workshop.services.plain_texts import (
    LOGO_LETTER,
    MenuLabels,
    check_rows,
    show_spaces,
    store_spaces,
)
from ff4workshop.services.text_codes import TOKEN, TextCodes
from ff4workshop.services.text_layout import (
    COLUMNS,
    SPACE,
    Layout,
    lay_out,
    make_safe,
    name_steps_over,
)
from ff4workshop.services.verify import split_strings

MAP_LINES = "mapDialog"
_MOST_LINES = 255
_ENDS_WITH_NUMBER = (3, 4)
"""When the game looks for a line, it takes a zero after one of these for a number."""
_ZERO_BREAKS = ("{wait:0}", "{spaces:0}")
_BYTES = re.compile(r"\{x[0-9A-Fa-f]{2}\}")
_BATTLE_CODES = ("{amount}", "{amount2}", "{who}", "{found}", "{learned}", "{status}")
_ITEM, _GP = "Potion", "1000"


@dataclass(frozen=True)
class TextKind:
    key: str
    name: str
    tables: tuple[str, ...]
    width: int | None = None
    """The most letters in the only row. None means a window with several pages."""
    note: str = ""
    scrolls: bool = False
    """True for a long text that scrolls over the screen, without a window."""

    @property
    def pages(self) -> bool:
        """True for dialogue, which has a window with several pages."""
        return self.width is None

    @property
    def one_row(self) -> bool:
        return not self.pages and not self.scrolls

    @property
    def one(self) -> str:
        return "Class" if self.name == "Classes" else self.name.removesuffix("s")


KINDS = (
    TextKind("map", "Map dialogue", (MAP_LINES,), note="What characters say on each map"),
    TextKind("event", "Event dialogue", ("eventDialog1", "eventDialog2"),
             note="What is said during story scenes"),
    TextKind("title", "Map names", ("mapTitle",), 22,
             "The names that appear when the party enters a map. Several maps can share one."),
    TextKind("battle", "Battle dialogue", ("battleDialog",), 24, "What monsters say in battles"),
    TextKind("message", "Battle messages", ("battleMessage",), 24),
    TextKind("item", "Items", ("itemNames",), 8),
    TextKind("description", "Item descriptions", ("itemDescription",), 19,
             "Shown in the menu. Several items can share one."),
    TextKind("spell", "Spells", ("spellNames",), 5),
    TextKind("monster", "Monsters", ("monsterName",), 8),
    TextKind("attack", "Monster attacks", ("attackNames",), 8),
    TextKind("command", "Battle commands", ("battleCommandNames",), 5),
    TextKind("character", "Characters", ("characterNames",), 6,
             "The names in a new game. Saved games keep theirs."),
    TextKind("class", "Classes", ("className",), 7),
    TextKind("status", "Status effects", ("statusName",), 8),
    TextKind("menu", "Menu labels", ("magicKinds", "menuLabels"), 22,
             "The words in the menus. Each has a fixed place, so none can get longer."),
    TextKind("prophecy", "The prophecy", ("prophecyText",), 23,
             "Scrolls through space during the story. Each empty row is part of it.", True),
    TextKind("credits", "The credits", ("creditsText",), 32,
             "Scroll at the end of the game. {xD8} is the A of the company's name.", True),
)  # fmt: skip
_MENU_TABLES = next(kind.tables for kind in KINDS if kind.key == "menu")
_KIND_OF = {table: kind for kind in KINDS for table in kind.tables}


def kind_of(ref: TextRef) -> TextKind:
    return _KIND_OF[ref.table]


class Texts:
    def __init__(self, maps: Maps) -> None:
        self.maps = maps
        self.session = maps.session
        self.codes = TextCodes(self.session)
        self._codecs: dict[str, TextCodec] = {}
        self._shown: dict[tuple[str, bytes], str] = {}
        self._labels = MenuLabels(self.session, _MENU_TABLES)

    # Finding

    def refs(self, kind: TextKind) -> list[TextRef]:
        result = []
        for table in kind.tables:
            if table in _MENU_TABLES:
                result += [TextRef(table, index) for index in self._labels.indexes(table)]
                continue
            entries = self.session.entries(table)
            # The last lines belong to a map number that does not exist.
            numbers = range(self.maps.count if table == MAP_LINES else len(entries))
            if table == "monsterName":
                numbers = monster_numbers(self.session)
            for index in numbers:
                if table == MAP_LINES:
                    lines = split_strings(self.codec(table), entries[index])
                    result += [TextRef(table, index, line) for line in range(len(lines))]
                else:
                    result.append(TextRef(table, index))
        return result

    def codec(self, table: str) -> TextCodec:
        layout = self._text_layout(table)
        name = layout["encoding"]
        if name not in self._codecs:
            self._codecs[name] = TextCodec(self.session.schema, name)
        return self._codecs[name]

    def _text_layout(self, table: str) -> dict:
        layout = self.session.table(table).layout
        parts = layout.get("assembly", {})
        if layout["type"] == "array":
            return parts
        if layout["type"] == "assembly":
            return next(part for part in parts.values() if part["type"] == "text")
        return layout

    def number(self, ref: TextRef) -> int:
        """The place in the list of its kind, counted from 1."""
        if ref.line is not None:
            return ref.line + 1
        tables = kind_of(ref).tables
        before = tables[: tables.index(ref.table)]
        return ref.index + 1 + sum(len(self.session.entries(table)) for table in before)

    def title(self, ref: TextRef) -> str:
        if ref.line is not None:
            return f"{self.maps.name(ref.index)}, line {ref.line + 1}"
        if ref.table in _MENU_TABLES:
            menu, number = self._labels.places[ref.table, ref.index]
            return f"{menu}, label {number}"
        if kind_of(ref).scrolls:
            return kind_of(ref).name
        return f"{kind_of(ref).one} {self.number(ref)}"

    # Reading

    def get(self, ref: TextRef) -> str:
        """The text with codes the way the editor shows them."""
        return self._read(ref.table, self._raw(ref))

    def original(self, ref: TextRef) -> str | None:
        """The text before any edit, or None for a line that was added."""
        raw = self._raw(ref, original=True)
        return None if raw is None else self._read(ref.table, raw)

    def exists(self, ref: TextRef) -> bool:
        return ref.line is None or self._raw(ref) is not None

    def is_changed(self, ref: TextRef) -> bool:
        now, before = self.session.entries(ref.table), self.session.original(ref.table)
        if now is before or now[ref.index] == before[ref.index]:
            return False
        return self._raw(ref) != self._raw(ref, original=True)

    def _read(self, table: str, raw: bytes) -> str:
        key = self.codec(table).encoding, raw
        if key not in self._shown:
            text = self.codec(table).decode(raw)
            self._shown[key] = self._shown_text(table, text)
        return self._shown[key]

    def _shown_text(self, table: str, text: str) -> str:
        return show_spaces(text) if _KIND_OF[table].scrolls else self.codes.shown(text)

    def width(self, ref: TextRef) -> int:
        """How many letters fit in a row."""
        if ref.table in _MENU_TABLES:
            return self._labels.width(ref.table, ref.index)
        return kind_of(ref).width or COLUMNS

    def _raw(self, ref: TextRef, *, original: bool = False) -> bytes | None:
        """The stored bytes of the text, without what comes before or after it."""
        entries = (self.session.original if original else self.session.entries)(ref.table)
        data = entries[ref.index]
        if ref.line is None:
            data = data[self._begin(ref.table) :]
            codec = self.codec(ref.table)
            return data if codec.fixed else data[: codec.length(data)]
        lines = self._lines(data)
        return lines[ref.line] if ref.line < len(lines) else None

    def _lines(self, data: bytes) -> list[bytes]:
        codec, result, at = self.codec(MAP_LINES), [], 0
        while at < len(data):
            size = codec.length(data[at:])
            result.append(data[at : at + size])
            at += size
        return result

    def _begin(self, table: str) -> int:
        return self._text_layout(table).get("begin", 0)

    # Icons of items and spells

    def has_icon(self, ref: TextRef) -> bool:
        return self._begin(ref.table) == 1

    def icon(self, ref: TextRef) -> int:
        """The tile in front of a name."""
        return self.session.entries(ref.table)[ref.index][0]

    def icon_choices(self, table: str) -> dict[int, str]:
        parts = self.session.table(table).layout["assembly"].values()
        symbol = next(part for part in parts if part["type"] == "property")
        return {int(value): name for value, name in symbol["stringTable"]["string"].items()}

    def set_icon(self, ref: TextRef, tile: int) -> None:
        data = self.session.entries(ref.table)[ref.index]
        with self.session.step("Change icon", ref):
            self.session.set_entry(ref.table, ref.index, bytes((tile,)) + data[1:])

    # Changing

    def set(self, ref: TextRef, text: str, *, typing: bool = False) -> None:
        """Change a text. While typing, changes to the same text are one undo step."""
        raw = self.encode(ref, text)
        data = self.session.entries(ref.table)[ref.index]
        if ref.line is None:
            begin, old = self._begin(ref.table), self._raw(ref)
            # The last entries are followed by bytes that belong to nothing. They stay.
            data = data[:begin] + raw + data[begin + len(old) :]
        else:
            lines = self._lines(data)
            data = b"".join((*lines[: ref.line], raw, *lines[ref.line + 1 :]))
        with self.session.step("Change text", ref, merge=ref if typing else None):
            self.session.set_entry(ref.table, ref.index, data)

    def encode(self, ref: TextRef, text: str) -> bytes:
        """Turn shown text into bytes that are safe for the game, or say what is wrong."""
        raw, codec = self._encode(ref, text), self.codec(ref.table)
        if codec.terminated and not codec.ends(raw):
            wrong = next((code for code in _BYTES.findall(text) if not codec.is_letter(code)), "")
            raise DataError(
                f"{wrong or 'A code'} does not work here. It would end the text too early, or "
                "take what follows as its number"
            )
        return raw

    def _encode(self, ref: TextRef, text: str) -> bytes:
        kind, codec = kind_of(ref), self.codec(ref.table)
        for code in _ZERO_BREAKS:
            if code in text:
                raise DataError(f"{code} does not work in the game. Use 1 or more")
        stored = self.codes.stored(text)
        if kind.scrolls:
            check_rows(text, self.original(ref), kind.width)
            return codec.encode(store_spaces(stored))
        if kind.one_row:
            self._check_row(ref, text)
            size = len(self.session.entries(ref.table)[ref.index]) if codec.fixed else None
            return codec.encode(stored, size and size - self._begin(ref.table))
        names = self._names()
        raw = make_safe(codec, codec.encode(stored), names)
        if name_steps_over(codec, raw, names):
            raise DataError(
                "The last row of a page is too long. With a name that can have 6 letters, it "
                "would break the game. Break the row earlier"
            )
        if ref.line is not None and raw[-2:-1] and raw[-2] in _ENDS_WITH_NUMBER:
            raw = raw[:-1] + bytes((SPACE, 0))
        return raw

    def _check_codes(self, kind: TextKind, text: str) -> None:
        in_battle = kind.key in ("battle", "message")
        for token in TOKEN.findall(text):
            icon = token[1:-1] in self.codes.icons
            name = self.codes.stored(token) != token
            if not (
                icon or token.startswith("{x") or in_battle and (name or token in _BATTLE_CODES)
            ):
                raise DataError(f"{token} does not work in this kind of text")

    def is_code(self, ref: TextRef, code: str) -> bool:
        """Whether this kind of text can have this code."""
        try:
            if kind_of(ref).scrolls:
                return code == LOGO_LETTER
            if kind_of(ref).one_row:
                self._check_codes(kind_of(ref), code)
            self.codec(ref.table).encode(self.codes.stored(code))
        except DataError:
            return False
        return code not in _ZERO_BREAKS

    def _check_row(self, ref: TextRef, text: str) -> None:
        kind, width = kind_of(ref), self.width(ref)
        if "\n" in text:
            raise DataError("This text has only one row")
        self._check_codes(kind, text)
        extra = self.codes.width(text, list(map(len, self._names()))) - width
        if extra > 0:
            letters = "1 letter" if extra == 1 else f"{extra} letters"
            raise DataError(f"{letters} too long. There is room for {width}")
        if kind.key == "title" and not text:
            raise DataError(
                "The game cannot show an empty name. Use the map's properties to hide it"
            )

    def restore(self, ref: TextRef) -> None:
        """Put the original text back, byte for byte."""
        raw = self._raw(ref, original=True)
        if raw is None:
            raise DataError("This line is not in the original game")
        with self.session.step("Restore text", ref):
            data = self.session.entries(ref.table)[ref.index]
            if ref.line is None:
                data = self.session.original(ref.table)[ref.index]
            else:
                lines = self._lines(data)
                data = b"".join((*lines[: ref.line], raw, *lines[ref.line + 1 :]))
            self.session.set_entry(ref.table, ref.index, data)

    # Lines of a map

    def add_line(self, number: int, text: str = "New line") -> TextRef:
        data = self.session.entries(MAP_LINES)[number]
        lines = self._lines(data)
        if len(lines) >= _MOST_LINES:
            raise DataError(f"A map can have {_MOST_LINES} lines at most")
        ref = TextRef(MAP_LINES, number, len(lines))
        with self.session.step("Add a line", ref):
            self.session.set_entry(MAP_LINES, number, data + self.encode(ref, text))
        return ref

    def remove_last_line(self, number: int) -> None:
        """Only the last one can go. The game finds the others by counting."""
        lines = self._lines(self.session.entries(MAP_LINES)[number])
        if len(lines) < 2:
            raise DataError("A map needs at least one line")
        ref = TextRef(MAP_LINES, number, len(lines) - 2)
        with self.session.step("Delete a line", ref):
            self.session.set_entry(MAP_LINES, number, b"".join(lines[:-1]))

    # Looking at it

    def _names(self) -> list[bytes]:
        names = self.session.entries("characterNames")
        return [names[index].split(b"\xff")[0] for index in range(len(names))]

    def layout(self, ref: TextRef, text: str | None = None) -> Layout:
        """The pages of a dialogue, as the game would show them."""
        codec = self.codec(ref.table)
        raw = self._raw(ref) if text is None else self.encode(ref, text)
        return lay_out(codec, raw, self._names(), codec.encode(_ITEM)[:-1], codec.encode(_GP)[:-1])

    def row_tiles(self, ref: TextRef) -> bytes:
        """The letters of a text with one row, with examples for what a battle fills in."""
        codec = self.codec(ref.table)
        examples = {"{amount}": "100", "{amount2}": "200", "{who}": self.codes.names[0],
                    "{found}": _ITEM, "{learned}": "Cure1", "{status}": "Poison"}  # fmt: skip
        text = TOKEN.sub(lambda m: examples.get(m.group(), m.group()), self.get(ref))
        numbers = {f"{{{name}}}": i for i, name in enumerate(self.codes.names)}
        result = bytes((self.icon(ref),)) if self.has_icon(ref) else b""
        at = 0
        for match in TOKEN.finditer(text):
            result += self._letters(codec, text[at : match.start()])
            at = match.end()
            if match.group() in numbers:
                result += self._names()[numbers[match.group()]]
            else:
                result += self._letters(codec, match.group())
        result += self._letters(codec, text[at:])
        if kind_of(ref).key == "title":
            # The game puts it in the middle.
            result = bytes([SPACE]) * ((kind_of(ref).width - len(result)) // 2) + result
        return result

    def scroll_tiles(self, ref: TextRef) -> list[bytes]:
        """The letters of each row of the prophecy or the credits."""
        codec = self.codec(ref.table)
        return [self._letters(codec, row) for row in self.get(ref).split("\n")]

    @staticmethod
    def _letters(codec: TextCodec, text: str) -> bytes:
        raw = codec.encode(text)
        return raw[:-1] if codec.terminated else raw

    def room(self, ref: TextRef) -> PoolUse | None:
        """The room this text shares with others, or None if its size is fixed."""
        if self.codec(ref.table).fixed:
            return None
        return room_for(self.session, ref.table, ref.index)
