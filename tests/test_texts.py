"""Texts: codes, layout, changing, searching, and what the game's own code makes of them."""

from itertools import pairwise

import pytest
from cpu import Cpu, I, M

from ff4workshop.errors import DataError
from ff4workshop.model.texts import TextRef
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom, find_entry, fits, space_report
from ff4workshop.services.maps import Maps
from ff4workshop.services.story import StoryPoint
from ff4workshop.services.testing import Options, Testing
from ff4workshop.services.text_codes import page_break, pause
from ff4workshop.services.text_layout import COLUMNS, PAGE, ROWS
from ff4workshop.services.text_picture import TextPicture
from ff4workshop.services.text_search import Query, replace_all, replace_in
from ff4workshop.services.text_uses import TextUses
from ff4workshop.services.texts import KINDS, Texts, kind_of

BY_KEY = {kind.key: kind for kind in KINDS}
STORY, MAP, TITLE = (
    TextRef("eventDialog1", 54),
    TextRef("mapDialog", 0, 0),
    TextRef("mapTitle", 32),
)


@pytest.fixture
def texts(session) -> Texts:
    return Texts(Maps(session))


def ready(rom: bytes) -> Cpu:
    cpu = Cpu(rom)
    cpu.e, cpu.p = False, M | I
    cpu.db, cpu.d = 0, 0x0600
    return cpu


# Reading and writing


def test_every_text_can_be_written_back(texts):
    longer = []
    for kind in KINDS:
        for ref in texts.refs(kind):
            shown = texts.get(ref)
            raw = texts.encode(ref, shown)
            assert texts._read(ref.table, raw) == shown, ref
            if len(raw) > len(texts._raw(ref)):
                longer.append(ref)
    assert longer == []


def test_names_stand_for_numbers(texts):
    assert texts.get(MAP).startswith("{Cecil} of the Red Wing!")
    texts.set(TextRef("characterNames", 0), "Bob")
    assert texts.get(MAP).startswith("{Cecil} of the Red Wing!")
    assert bytes(texts.layout(MAP).pages[0].tiles[:4]) == bytes((0x43, 0x6A, 0x5D, 0xFF))


def test_a_change_keeps_everything_else(texts, session):
    before = [session.entries("mapDialog")[i] for i in range(384)]
    texts.set(TextRef("mapDialog", 0, 3), "A new text")
    now = session.entries("mapDialog")
    assert [i for i in range(384) if now[i] != before[i]] == [0]
    lines = [texts.get(TextRef("mapDialog", 0, line)) for line in range(5)]
    assert lines[3] == "A new text" and lines[4].startswith("The King is giving us")
    assert texts.is_changed(TextRef("mapDialog", 0, 3))
    assert not texts.is_changed(TextRef("mapDialog", 0, 4))
    texts.restore(TextRef("mapDialog", 0, 3))
    assert now is not session.entries("mapDialog") and not session.changed_tables()


def test_bytes_after_the_last_entry_stay(texts, session):
    ref = TextRef("eventDialog1", 511)
    data = session.entries(ref.table)[ref.index]
    old = texts._raw(ref)
    assert len(old) < len(data)
    texts.set(ref, "Hi")
    assert session.entries(ref.table)[ref.index][3:] == data[len(old) :]


def test_typing_is_one_undo_step(texts, session):
    old = texts.get(STORY)
    for text in ("a", "ab", "abc"):
        texts.set(STORY, text, typing=True)
    session.end_merge()
    texts.set(STORY, "abcd", typing=True)
    session.undo()
    assert texts.get(STORY) == "abc"
    assert session.undo() == STORY
    assert texts.get(STORY) == old and session.undo_name is None
    session.redo()
    assert texts.get(STORY) == "abc"
    texts.set(TextRef("eventDialog1", 55), "x", typing=True)
    texts.set(STORY, "y", typing=True)
    session.undo()
    assert texts.get(STORY) == "abc"


def test_icons(texts, session):
    ref = next(r for r in texts.refs(BY_KEY["spell"]) if texts.get(r) == "Cure1")
    assert texts.icon_choices(ref.table)[texts.icon(ref)]
    texts.set(ref, "Heal")
    icon = texts.icon(ref)
    texts.set_icon(ref, 0x3F)
    assert icon != 0x3F and (texts.icon(ref), texts.get(ref)) == (0x3F, "Heal")
    assert not texts.has_icon(TITLE)


@pytest.mark.parametrize(
    "ref, text, problem",
    [
        (TITLE, "A name that is much too long", "too long. There is room for 22"),
        (TITLE, "", "empty name"),
        (TITLE, "Two\nrows", "only one row"),
        (TITLE, "{wait:9}", "does not work in this kind of text"),
        (TextRef("battleDialog", 0), "{gp} is not known here", "does not work"),
        (TextRef("battleDialog", 0), "This is more than 24 letters", "4 letters too long"),
        (TextRef("monsterName", 0), "Ninechars", "1 letter too long"),
        (STORY, "{Cecl} is a typing mistake", "{Cecl} is not a known text code"),
        (STORY, 'A "quote"', "no character"),
        (STORY, "{wait:0}", "Use 1 or more"),
        (STORY, "{wait:256}", "255 or less"),
        (STORY, "\n\n\n".join(["a", "b"]) + "\n" + "x" * 24 + "{Cecil}", None),
        (STORY, "a\nb\nc\n" + "x" * 24 + "{Cecil}", "would break the game"),
    ],
)
def test_refuses_what_the_game_cannot_show(texts, session, ref, text, problem):
    if problem is None:
        texts.set(ref, text)
        return
    with pytest.raises(DataError, match=problem.replace("{", r"\{")):
        texts.set(ref, text)
    assert not session.changed_tables()


# Lines of a map


def test_adding_and_removing_a_line(texts, session):
    count = len([ref for ref in texts.refs(BY_KEY["map"]) if ref.index == 0])
    ref = texts.add_line(0)
    assert (ref.line, texts.original(ref)) == (count, None)
    assert texts.is_changed(ref)
    texts.remove_last_line(0)
    assert not session.changed_tables() and not texts.exists(ref)


@pytest.mark.parametrize("ending", ["{Edward}", "{Tellah}", "{song:3}", "{wait:4}"])
def test_the_game_finds_the_line_after_a_code_that_looks_like_another(texts, session, ending):
    """The game takes the zero after a 3 or 4 for a number, and would miss the end."""
    texts.set(MAP, f"Who is {ending}")
    session.set_expanded(True)
    cpu = ready(build_rom(session))
    set_names(cpu, texts)
    for line in range(1, 4):
        cpu.ram[0x1701] = cpu.ram[0x1702] = 0
        cpu.ram[0x6B2] = line
        cpu.call(0x00B17F)
        ref = TextRef("mapDialog", 0, line)
        assert decode(cpu, texts, ref) == [bytes(p.tiles) for p in texts.layout(ref).pages]


# The layout, against the game's own code


def decode(cpu: Cpu, texts: Texts, ref: TextRef) -> list[bytes]:
    """The pages the game makes, starting at the text it has found."""
    pages = []
    cpu.ram[0x6DE] = 0
    while cpu.ram[0x6DE] == 0:
        cpu.ram[0x8F4] = cpu.ram[0x8F5] = 0
        cpu.call(0x00B21F)
        pages.append(bytes(cpu.ram[0x774 : 0x774 + PAGE]))
        wait = cpu.ram[0x8F4] | cpu.ram[0x8F5] << 8
        page = texts.layout(ref).pages[len(pages) - 1]
        assert wait == (page.pause or 0), ref
        assert page.closes == (cpu.ram[0x6DE] == 2), ref
        assert len(pages) < 40
    return pages


def set_names(cpu: Cpu, texts: Texts) -> None:
    for index, name in enumerate(texts._names()):
        cpu.ram[0x1500 + index * 6 : 0x1506 + index * 6] = name.ljust(6, b"\xff")


def simulate(rom: bytes, texts: Texts, refs) -> None:
    cpu = ready(rom)
    cpu.hooks[0x048004] = lambda c: None
    set_names(cpu, texts)
    potion = next(r.index for r in texts.refs(BY_KEY["item"]) if texts.get(r) == "Cure1")
    cpu.ram[0x8FB] = potion
    for ref in refs:
        routine = {"eventDialog2": 0xB1FA}.get(ref.table, 0xB1C8 if ref.index < 256 else 0xB1E1)
        cpu.ram[0x6B2] = ref.index & 0xFF
        cpu.call(routine)
        assert decode(cpu, texts, ref) == [bytes(p.tiles) for p in texts.layout(ref).pages], ref


def test_layout_matches_the_game(texts, session, rom):
    """Every story text without an item or amount in it."""
    refs = [
        ref
        for ref in texts.refs(BY_KEY["event"])
        if not any(code in texts.get(ref) for code in ("{item}", "{gp}", "{song:"))
    ]
    assert len(refs) > 650
    simulate(rom.data, texts, refs)


def test_edited_text_never_steps_over_a_page(texts, session):
    """Letter pairs that cross the end of a page are stored as single letters."""
    crossing = "a\nb\nc\n" + "x" * 25 + "thenthe rest"
    texts.set(STORY, crossing)
    texts.set(TextRef("eventDialog1", 55), "then" * 60 + "{close}")
    texts.set(TextRef("eventDialog1", 56), "x" * PAGE + "{wait:9}{close}")
    texts.set(TextRef("eventDialog1", 57), "x" * PAGE)
    simulate(build_rom(session), texts, [TextRef("eventDialog1", n) for n in (54, 55, 56, 57)])
    codec = texts.codec("eventDialog1")
    pair = codec.encode("xthx")
    assert len(pair) == 4 and codec.split_pair(pair, 1) == pair[:1] + codec.encode("t")[:-1] + (
        codec.encode("h")[:-1] + pair[2:]
    )


def test_names_of_every_length_are_safe(texts):
    ref = STORY
    raw = texts.encode(ref, "a\nb\nc\n{Cecil} " + "th" * 8 + "\nd")
    from ff4workshop.services.text_layout import lay_out

    for size in range(1, 7):
        names = [bytes([0x42]) * size] * 14
        assert lay_out(texts.codec(ref.table), raw, names).overflow is None


def test_split_words_and_pages(texts):
    layout = texts.layout(STORY, "x" * 30 + "\nshort{wait:30}\n{line}{line}Next{close}")
    first, second = layout.pages
    assert first.split == (0,) and first.pause == 240 and not first.closes
    assert second.closes and layout.rows_used == 2
    assert not any(
        page.split for ref in texts.refs(BY_KEY["event"]) for page in texts.layout(ref).pages
    )


# Codes


def test_wrapping(texts):
    codes = texts.codes
    assert codes.wrap("Short\nrows") == "Short\nrows"
    long = "Kain:This is a sentence that does not fit in one row at all.\nRosa:Me too!"
    wrapped = codes.wrap(long)
    rows = wrapped.split("\n")
    assert rows[-1] == "Rosa:Me too!" and all(codes.width(row) <= COLUMNS for row in rows)
    assert all(row.startswith(" ") for row in rows[1:-1])
    assert " ".join(wrapped.split()) == " ".join(long.split())
    joined = codes.wrap("One two three four five six\nseven eight\nnine")
    assert joined == "One two three four five\nsix seven eight\nnine"
    assert codes.wrap("{line}{line}" + "abc " * 8).startswith("{line}{line}abc abc")
    assert codes.wrap("x" * 60).split("\n") == ["x" * 26, "x" * 26, "x" * 8]
    for ref in texts.refs(BY_KEY["event"]):
        text = texts.get(ref)
        assert codes.plain(codes.wrap(text)) == codes.plain(text)


def test_page_break(texts):
    letters = texts.layout(STORY, "next").pages[0].tiles.rstrip(b"\xff")
    for rows in range(1, ROWS + 1):
        text = "\n".join("abcd"[:rows]) + page_break(rows) + "next"
        pages = texts.layout(STORY, text).pages
        assert len(pages) == 2, rows
        assert pages[1].tiles.rstrip(b"\xff") == letters, rows
    assert pause(1) == "{wait:8}" and pause(100) == "{wait:255}"


# Searching


@pytest.mark.parametrize("start", ["Kain:", " ", "  ", "", "Kain: Hey "])
@pytest.mark.parametrize("gap", [20, 26, 27, 30, 255])
def test_a_long_gap_can_be_wrapped(texts, start, gap):
    text = f"{start}{{spaces:{gap}}}Hey, what is this about then?\nNext"
    rows = texts.codes.wrap(text)
    assert "".join(rows.split()) == "".join(text.split())
    assert all(texts.codes.width(row) <= COLUMNS or "{spaces" in row for row in rows.split("\n"))


def test_search():
    text = "The Dark\nKnight, {Cecil}! dark knights"
    assert Query("dark knight").finds(text) and not Query("DARK Knight", True).finds(text)
    assert replace_in(text, Query("dark knight"), "Hero") == ("The Hero, {Cecil}! Heros", 2)
    assert replace_in(text, Query("dark knight", whole_words=True), "Hero")[1] == 1
    assert Query("cecil").finds(text) and replace_in(text, Query("Cecil"), "Bob") == (text, 0)
    assert replace_in(text, Query("{Cecil}"), "{Kain}") == (text.replace("Cecil", "Kain"), 1)
    assert not Query("").finds(text)


def test_replace_all(texts, session):
    refs = [ref for kind in KINDS for ref in texts.refs(kind)]
    result = replace_all(texts, refs, Query("Baron", True, True), "Kingdom Of Baron")
    assert len(result.changed) > 40 and result.count >= len(result.changed)
    assert result.failed and all("too long" in why for _, why in result.failed)
    for ref in result.changed:
        if kind_of(ref).width is None:
            assert not any(page.split for page in texts.layout(ref).pages), texts.get(ref)
    session.undo()
    assert not session.changed_tables() and session.undo_name is None


def test_replacing_in_what_is_not_saved_yet(texts, session):
    right, wrong = TextRef("eventDialog1", 54), TextRef("eventDialog1", 55)
    drafts = {right: "The {Ced} of Baron", wrong: "{Ced} left Baron, {Nobody}"}
    result = replace_all(texts, list(drafts), Query("{Ced}"), "{Cecil}", drafts)
    assert texts.get(right) == "The {Cecil} of Baron" and result.changed == [right]
    assert result.drafts == {wrong: "{Cecil} left Baron, {Nobody}"} and result.count == 2
    assert texts.get(wrong) == texts.original(wrong) and not result.failed


# Uses


def test_uses(texts, session):
    uses = TextUses(Events(texts.maps))
    assert "Baron" in uses.of(MAP)[0].text and uses.of(MAP)[0].place[0] == 0
    assert [use.text for use in uses.of(TITLE)] == ["Baron"]
    assert [use.text for use in uses.of(TextRef("battleDialog", 0))] == ["D.Mist"]
    assert [use.text for use in uses.of(TextRef("battleDialog", 156))] == ["Zeromus"]
    unused = [ref for ref in texts.refs(BY_KEY["battle"]) if not uses.of(ref)]
    assert {texts.get(ref) for ref in unused} == {"!"}
    assert "Life" in [use.text for use in uses.of(TextRef("itemDescription", 4))]
    assert uses.of(TextRef("eventDialog1", 26))


# Export


def test_names_of_maps_need_room(texts, session):
    texts.set(TITLE, "A Longer Name")
    assert not fits(session) and texts.room(TITLE).free < 0
    session.set_expanded(True)
    assert fits(session)
    built = build_rom(session)
    cpu = ready(built)
    for index in range(len(session.entries("mapTitle"))):
        name = texts.get(TextRef("mapTitle", index))
        cpu.ram[0x6C5] = cpu.ram[0x6D1] = 0
        cpu.ram[0xFE6] = index
        cpu.call(0x00B618)
        shown = bytes(cpu.ram[0x774:0x78A])
        raw = texts.codec("mapTitle").encode(name)[:-1]
        assert shown.strip(b"\xff") == raw.strip(b"\xff"), index
        assert abs(shown.index(raw) - (22 - len(raw) - shown.index(raw))) <= 1


@pytest.mark.parametrize("key", ["message", "description", "status", "battle"])
def test_small_tables_can_grow(texts, session, key):
    refs = texts.refs(BY_KEY[key])
    ref = next(ref for ref in refs if len(texts.get(ref)) < 3)
    texts.set(ref, "Longer")
    built = build_rom(session)
    table = session.table(ref.table)
    if table.pointers:
        starts = [find_entry(session, built, ref.table, r.index) for r in refs]
        found = [built[at : at + 40] for at in starts]
    else:
        found = built[table.offset :].split(b"\0")
    codec = texts.codec(ref.table)
    for r, data in zip(refs, found, strict=False):
        raw = texts._raw(r)
        assert (data + b"\0")[: len(raw)] == raw, r
    assert codec.decode(texts._raw(ref)) == "Longer"


def test_every_text_table_has_room_or_a_fixed_size(texts):
    pools = {use.name for use in space_report(texts.session)}
    for kind in KINDS:
        room = texts.room(texts.refs(kind)[0])
        assert room is None or room.name in pools


# Pictures and tests


def test_pictures(texts, session):
    picture = TextPicture(session)
    pixels, width, height = picture.dialogue(texts.layout(MAP).pages[0])
    assert (width, height, len(pixels)) == (240, 80, 240 * 80)
    assert max(pixels) <= 3 and len(picture.colours) == 4
    pixels, width, height = picture.row(texts.row_tiles(TITLE), 22)
    assert (width, height) == (192, 32) and len(pixels) == width * height
    assert len(texts.row_tiles(TextRef("battleMessage", 29))) == len("Found Potion.")


def test_showing_a_text_in_the_game(texts, session):
    events = Events(texts.maps)
    testing = Testing(texts.maps, events)
    point = testing.story.points[0]
    assert isinstance(point, StoryPoint)
    texts.set(MAP, "Changed")
    before = session.edits()
    for ref in (MAP, STORY, TextRef("eventDialog1", 300), TextRef("eventDialog2", 5)):
        assert len(testing.text(Options(point), ref, 0)) == 0x200000
    assert session.edits() == before
    with pytest.raises(DataError):
        testing.text(Options(point), TITLE, 0)
    assert all(a <= b for a, b in pairwise(texts.refs(BY_KEY["event"])))


# Menu labels, the prophecy and the credits


def test_menu_labels(texts):
    refs = texts.refs(BY_KEY["menu"])
    assert len(refs) == 111
    for ref in refs:
        now = texts.get(ref)
        assert texts.encode(ref, now) == texts._raw(ref)
        assert texts.width(ref) == len(texts.session.entries(ref.table)[ref.index])
    ref = next(ref for ref in refs if texts.get(ref).strip() == "Magic")
    texts.set(ref, "Spell")
    assert texts.get(ref) == "Spell"
    with pytest.raises(DataError, match="room for"):
        texts.set(ref, "Much too long for this")
    build_rom(texts.session)


@pytest.mark.parametrize("key", ["prophecy", "credits"])
def test_texts_that_scroll(texts, key):
    ref = texts.refs(BY_KEY[key])[0]
    text = texts.get(ref)
    assert texts.encode(ref, text) == texts._raw(ref)
    assert "{spaces" not in text
    with pytest.raises(DataError, match="rows"):
        texts.set(ref, text + "\nOne more")
    rows = text.split("\n")
    with pytest.raises(DataError, match="room for"):
        texts.set(ref, "\n".join(["x" * 33, *rows[1:]]))
    longest = max(range(len(rows)), key=lambda i: len(rows[i]))
    rows[longest] = "    Hi"
    texts.set(ref, "\n".join(rows))
    assert texts.get(ref).split("\n")[longest] == "    Hi"
    assert len(texts.scroll_tiles(ref)) == len(rows)
    build_rom(texts.session)
