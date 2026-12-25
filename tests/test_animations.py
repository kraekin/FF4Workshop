"""Scripts and pictures of battle animations: reading, sharing and changing them."""

from dataclasses import replace

import pytest

from ff4workshop.codecs.animation import (
    BLANK,
    FLASH,
    MOVE,
    PAINT,
    PAINT_OFF,
    SHOW,
    SIZES,
    SWAP,
    SWAP_OFF,
    Animation,
    Step,
    decode_picture,
    decode_script,
    encode_picture,
    encode_script,
    is_blank,
    mirrored,
    resized,
    step_places,
)
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import ATTACK, ITEM, LOOK, MONSTER, SPELL, SWING, USED, DataRef
from ff4workshop.services.animations import links
from ff4workshop.services.animations.book import AnimationBook
from ff4workshop.services.animations.library import LOOKS, PICTURES, SCRIPTS
from ff4workshop.services.animations.steps import KINDS, NEW_PICTURE
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.export import build_rom, fits
from ff4workshop.services.labels import Labels
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.book import PictureBook

FIRE, FIRE_SCRIPT, EMISSION = DataRef(LOOK, 29), 5, 162
WALL = DataRef(LOOK, 10)
DRAIN = DataRef(LOOK, 45)


@pytest.fixture
def book(session) -> AnimationBook:
    catalog = Catalog(session, Labels(session))
    return AnimationBook(catalog, PictureBook(Maps(session), catalog))


def shown(book: AnimationBook, script: int) -> list[tuple[int, ...]]:
    """What an animation looks like: every picture that it shows, in order."""
    animation = book.library.animation(script)
    return [
        book.library.picture(animation, step.a) for step in animation.steps if step.kind == SHOW
    ]


# The format


def test_steps_without_a_rom():
    data = bytes.fromhex("128B 007F 8835 883D 8808 9A9F E3FF")
    animation = decode_script(data)
    assert (animation.width, animation.height, animation.repeat) == (3, 3, 3)
    assert (animation.group, animation.speed, animation.place) == (3, 1, 0)
    assert not animation.mirrored
    assert animation.steps == (
        Step(SHOW, 384), Step(SHOW, 511), Step(FLASH, 1, 5, 0x10), Step(SWAP, 3, 5),
        Step(SWAP_OFF), Step(PAINT, 1, 2), Step(PAINT_OFF, spare=0x13), Step(MOVE, 6, 4),
    )  # fmt: skip
    assert encode_script(animation) == data
    assert step_places(data) == [2, 3, 4, 6, 8, 10, 11, 12]


def test_broken_scripts():
    for data in (b"\x00\x00", b"\x00\x00\x05", b"\x00\x00\x88", b"\x00\x00\xff\x01"):
        with pytest.raises(DataError):
            decode_script(data)
    with pytest.raises(DataError, match="same group"):
        encode_script(Animation(steps=(Step(SHOW, 128),)))
    with pytest.raises(DataError):
        encode_script(Animation(steps=(Step(MOVE, 0, 9),)))
    with pytest.raises(DataError):
        encode_script(Animation(steps=(Step(PAINT, 0, 0),)))
    with pytest.raises(DataError):
        encode_script(Animation(repeat=17))


def test_pictures_without_a_rom():
    blank = BLANK
    assert decode_picture(bytes((1, 0x82, 3, 0xFF)), 6) == (1, 2, 2, 2, blank, blank)
    for blocks in ((1, 2, 2, 2, blank, blank), (blank,) * 9, (5,), (0x45, 0x65, 0x65, blank)):
        assert decode_picture(encode_picture(blocks), len(blocks)) == blocks
    # A blank block that is flipped is still blank.
    assert encode_picture((1, blank | 0x20, blank)) == encode_picture((1, blank, blank))
    assert mirrored((1, 0x22, blank, 4), 2) == (2, 0x21, 0x24, blank)
    small = (1, 2, 3, 4)
    assert resized(resized(small, (2, 2), (4, 4)), (4, 4), (2, 2)) == small
    with pytest.raises(DataError):
        decode_picture(b"\x01\x02", 3)


def test_everything_in_the_game(session, book):
    """Each script and picture can be read, and written again."""
    scripts, pictures = session.entries(SCRIPTS), session.entries(PICTURES)
    seen = {}
    for number in range(len(scripts)):
        animation = decode_script(scripts[number])
        assert encode_script(animation) == scripts[number]
        for picture in animation.pictures():
            size = animation.width, animation.height
            assert seen.setdefault(picture, size) == size
    assert len(seen) == 330
    for picture, (width, height) in seen.items():
        blocks = decode_picture(pictures[picture], width * height)
        written = encode_picture(blocks)
        assert len(written) <= len(pictures[picture])
        again = decode_picture(written, width * height)
        assert again == tuple(BLANK if is_blank(block) else block for block in blocks)


# Changing


def test_drawing_leaves_other_animations_alone(book):
    """Two scripts that show the same picture. One of them changes it."""
    library = book.library
    used = library._picture_users()
    picture, users = next((n, sorted(u)) for n, u in used.items() if len(u) > 1)
    first, second = users[:2]
    before = shown(book, second)
    was = shown(book, first)
    animation = library.animation(first)
    blocks = library.picture(animation, picture)
    new = (3, *blocks[1:])
    library.draw(first, picture, new, "Draw", FIRE)
    assert shown(book, second) == before
    assert shown(book, first) == [new if one == blocks else one for one in was]
    book.session.undo()
    assert shown(book, first) == was and not book.session.is_dirty


def test_drawing_on_a_picture_of_its_own(book):
    library = book.library
    animation = library.animation(FIRE_SCRIPT)
    number = animation.pictures()[0]
    before = library.picture(animation, number)
    new = (0x2B, *before[1:])
    library.draw(FIRE_SCRIPT, number, before, "Draw", FIRE)
    assert not book.session.is_dirty
    library.draw(FIRE_SCRIPT, number, new, "Draw", FIRE)
    assert library.picture(library.animation(FIRE_SCRIPT), number) == new
    assert book.session.changed_tables() == {PICTURES} or list(book.session.changed_tables()) == [
        PICTURES
    ]
    assert book.is_changed(FIRE) and book.is_changed(DataRef(LOOK, EMISSION))


def test_own_copy(book):
    library, other = book.library, DataRef(LOOK, EMISSION)
    assert library.script_of(EMISSION) == library.script_of(29) == FIRE_SCRIPT
    page = book.page(FIRE)
    assert book.is_shared(page) and book.shared_with(5, 29) == [book.name(other)]
    copy = library.own_copy(29, FIRE)
    page = book.page(FIRE)
    assert page.script == copy != FIRE_SCRIPT and not book.is_shared(page)
    assert shown(book, copy) == shown(book, FIRE_SCRIPT)
    steps = book.steps(page)
    steps.remove(0)
    library.draw(copy, library.animation(copy).pictures()[0], (4,) * 9, "Draw", FIRE)
    assert shown(book, copy)[0] == (4,) * 9 != shown(book, FIRE_SCRIPT)[0]
    assert not book.is_changed(other)
    book.restore(FIRE)
    assert book.page(FIRE).script == FIRE_SCRIPT and not book.is_changed(FIRE)
    assert build_rom(book.session) == bytes(book.session.rom.data)


def test_many_copies_need_the_large_rom(session, book):
    """The original ROM has three animations that nothing uses. After those it has to grow."""
    attacks = [r.index for r in book.refs() if r.kind == LOOK and book.is_shared(book.page(r))]
    for attack in attacks[:3]:
        assert book.library.own_copy(attack, FIRE) < 79
    assert fits(session)
    fourth = book.library.own_copy(attacks[3], FIRE)
    assert fourth == 79 and not fits(session) and fits(session, expanded=True)
    session.set_expanded(True)
    before = shown(book, fourth)
    # New pictures come after the original ones when those are full.
    book.library.add_picture(fourth, 1, (7,) * len(before[0]), FIRE)
    after = shown(book, fourth)
    assert (7,) * len(before[0]) in after and len(after) == len(before) + 1
    assert len(build_rom(session)) == 0x200000


def test_a_full_group_moves(session, book):
    """A script can only show pictures from one group of 128."""
    library, copy = book.library, book.library.own_copy(29, FIRE)
    before = shown(book, copy)
    group = library.animation(copy).group
    count = 0
    while library.animation(copy).group == group:
        count += 1
        library.add_picture(copy, 0, (count % 30,) * 9, FIRE)
        assert count < 128
    after = shown(book, copy)
    assert after[count:] == before
    assert after[:count] == [(i % 30,) * 9 for i in range(count, 0, -1)]
    assert shown(book, FIRE_SCRIPT) == before
    session.undo()
    assert shown(book, copy) == after[1:]


@pytest.mark.parametrize("size", [0, 2, 4, 6, 15])
def test_other_sizes(book, size):
    """A new size keeps the middle of each picture, and only changes this animation."""
    library = book.library
    others = {i: shown(book, i) for i in range(79) if i != FIRE_SCRIPT}
    old = library.animation(FIRE_SCRIPT)
    before, was = shown(book, FIRE_SCRIPT), (old.width, old.height)
    library.resize(FIRE_SCRIPT, size, FIRE)
    now = library.animation(FIRE_SCRIPT)
    assert (now.width, now.height) == SIZES[size]
    assert shown(book, FIRE_SCRIPT) == [resized(one, was, SIZES[size]) for one in before]
    assert all(shown(book, i) == pictures for i, pictures in others.items())
    book.session.undo()
    assert shown(book, FIRE_SCRIPT) == before and not book.session.is_dirty


def test_a_shared_picture_gets_another_size(book):
    library = book.library
    used = library._picture_users()
    script, other = next(sorted(users)[:2] for users in used.values() if len(users) > 1)
    before, own = shown(book, other), shown(book, script)
    old = library.animation(script)
    library.resize(script, 5, FIRE)
    assert shown(book, other) == before
    assert shown(book, script) == [resized(one, (old.width, old.height), SIZES[5]) for one in own]
    library.restore(script, FIRE)
    assert not library.is_changed(script) and shown(book, script) == own
    assert shown(book, other) == before


def test_restoring_keeps_what_others_show(book):
    """A script that took over an original picture keeps it when that picture goes back."""
    library = book.library
    first = library.animation(FIRE_SCRIPT).pictures()[0]
    library.draw(FIRE_SCRIPT, first, (9,) * 9, "Draw", FIRE)
    copy = library.own_copy(29, FIRE)
    library.restore(FIRE_SCRIPT, FIRE)
    assert shown(book, copy)[0] == (9,) * 9
    assert not library.is_changed(FIRE_SCRIPT)


def attack_named(book, name: str) -> DataRef:
    return next(r for r in book.refs() if r.kind == LOOK and book.name(r) == name)


def test_empty_scripts_do_not_share_their_data(session, book):
    """Four scripts are the same bytes in the game. A copy went into one, and all four changed."""
    assert session.entries(SCRIPTS).users(66) == (43, 66, 68, 78)
    library, others = book.library, (43, 68, 78)
    before = [library.animation(script) for script in others]
    attacks = [r for r in book.refs() if r.kind == LOOK and book.is_shared(book.page(r))]
    for ref in attacks[:3]:
        library.own_copy(ref.index, ref)
    assert [library.animation(script) for script in others] == before
    for ref in attacks[:3]:
        book.restore(ref)
    assert not session.changed_tables(), "they share their data again"
    meteo = attack_named(book, "Meteo")
    page = book.page(meteo)
    told = book.shared_with(page.script, meteo.index)
    was = {r: shown(book, book.page(r).script) for r in book.refs()
           if r.kind == LOOK and book.page(r).script is not None}  # fmt: skip
    book.steps(page).add(NEW_PICTURE, None)
    changed = [r for r in was if shown(book, book.page(r).script) != was[r]]
    assert meteo in changed and {book.name(r) for r in changed} <= {"Meteo", *told}


@pytest.mark.parametrize("smaller", [False, True])
def test_restoring_after_another_took_the_pictures(session, book, smaller):
    """Restoring gives copies to the others. None goes where an original picture belongs."""
    library = book.library
    fatal, count = attack_named(book, "Fatal"), attack_named(book, "Count")
    script = book.page(count).script
    before, pictures = shown(book, script), library.animation(script).pictures()

    def remove(ref: DataRef, numbers: tuple[int, ...]) -> None:
        steps = book.steps(book.page(ref))
        for at in range(len(steps.animation.steps) - 1, -1, -1):
            if steps.animation.steps[at].kind == SHOW and steps.animation.steps[at].a in numbers:
                steps.remove(at)

    if not smaller:
        blocks = library.picture(library.animation(script), pictures[1])
        library.draw(script, pictures[1], (9,) * len(blocks), "Draw", fatal)
    own = library.own_copy(fatal.index, fatal)
    remove(fatal, pictures[:1])
    remove(count, pictures if smaller else pictures[:1])
    if smaller:
        library.resize(own, 0, fatal)
    other = shown(book, own)
    book.restore(count)
    assert shown(book, script) == before and not book.is_changed(count)
    assert shown(book, own) == other
    book.restore(fatal)
    assert not session.changed_tables()


def test_too_many_steps(session, book):
    """The game counts the bytes of the steps in one byte."""
    steps = book.steps(book.page(FIRE))
    size = len(session.entries(SCRIPTS)[FIRE_SCRIPT]) - 3
    for _ in range(255 - size):
        steps.add(PAINT_OFF, None)
    assert len(session.entries(SCRIPTS)[FIRE_SCRIPT]) == 258
    for kind in (SHOW, FLASH, NEW_PICTURE):
        with pytest.raises(DataError, match="too many steps"):
            steps.add(kind, None)
    assert len(session.entries(SCRIPTS)[FIRE_SCRIPT]) == 258


def test_restoring_leaves_no_copies(session, book):
    refs = [r for r in book.refs() if r.kind == LOOK and book.is_shared(book.page(r))][:4]
    for ref in refs:
        book.library.own_copy(ref.index, ref)
        steps = book.steps(book.page(ref))
        steps.remove(steps.add(NEW_PICTURE, None))
        page = book.page(ref)
        effect = next(e for s in page.sections for e in s.entries if e.name == "Effect")
        effect.set(6)
        assert book.page(ref).script is None and book.is_changed(ref)
    for ref in refs:
        book.restore(ref)
        assert not book.is_changed(ref)
    assert not session.changed_tables() and fits(session)


def test_restoring_the_casting_stays_out_of_it(session, book):
    """The casting has no attack of its own, but it is shown."""
    library = book.library
    ref = next(r for r in book.refs() if r.kind == LOOK and library.script_of(r.index) not in
               (None, 0) and book.page(r).script is not None)  # fmt: skip
    library.change(0, replace(library.animation(0), repeat=3), "Change", ref)
    look = bytearray(library.look(ref.index))
    look[2] = 0
    session.set_entry(LOOKS, ref.index - 1, bytes(look))
    book.restore(ref)
    assert library.animation(0).repeat == 3


def test_the_animation_of_a_used_item(session, book):
    """Its page shows the attack, so changes to that are its changes too."""
    ref = next(r for r in book.refs() if r.kind == USED and book.page(r).script is not None)
    page = book.page(ref)
    book.steps(page).remove(0)
    assert book.is_changed(ref) and book.is_changed(DataRef(LOOK, page.attack))
    assert next(row for row in book.rows() if row.ref == ref).changed
    book.restore(ref)
    assert not book.is_changed(ref) and not session.changed_tables()


# Steps


def test_step_texts(book):
    lines = [line.text for line in book.steps(book.page(FIRE)).lines()]
    assert lines[:3] == ["Colour the target with colours 40, flickering fast", "Picture 1",
                         "Picture 2"]  # fmt: skip
    for ref in book.refs():
        page = book.page(ref)
        if page.script is not None:
            steps = book.steps(page)
            for at, line in enumerate(steps.lines()):
                assert line.text
                for entry in steps.entries(at):
                    assert entry.shape == "number" or entry.get() in dict(entry.choices)


def test_directions_are_those_on_the_screen(book):
    """Over the party, most animations are flipped. Then right in the ROM is left on the screen."""
    library, page = book.library, book.page(WALL)
    over_monster, over_party = book.steps(page), book.steps(page, over_party=True)
    at = over_party.add(MOVE, 0)
    way = next(entry for entry in over_party.entries(at) if entry.name == "Way")
    way.set(next(value for value, name in way.choices if name == "Left"))
    animation = library.animation(page.script)
    assert animation.mirrored and animation.steps[at].a == 4
    assert over_party.lines()[at].text == "Move 4 pixels left"
    assert over_monster.lines()[at].text == "Move 4 pixels right"
    library.change(page.script, replace(animation, mirrored=False), "", WALL)
    assert over_party.lines()[at].text == "Move 4 pixels right"


def test_drawing_over_the_party(book):
    library, script = book.library, book.page(WALL).script
    number = library.animation(script).pictures()[0]
    new = tuple(range(library.animation(script).width * library.animation(script).height))
    library.draw(script, number, new, "Draw", WALL, over_party=True)
    animation = library.animation(script)
    number = animation.pictures()[0]
    assert library.picture(animation, number, over_party=True) == new
    assert library.picture(animation, number) == mirrored(new, animation.width)


def test_changing_steps(session, book):
    steps = book.steps(book.page(FIRE))
    count = len(steps.lines())
    for kind, _ in KINDS:
        at = steps.add(kind, 2)
        assert at == 3 and len(steps.lines()) == count + 1
        for entry in steps.entries(at):
            for value in (entry.least, entry.most) if entry.shape == "number" else [
                value for value, _ in entry.choices
            ]:  # fmt: skip
                entry.set(value)
                assert entry.get() == value or kind == PAINT
        session.end_merge()
        steps.remove(at)
    assert len(steps.lines()) == count
    text = steps.lines()[1].text
    assert steps.move(1, 1) == 2 and steps.lines()[2].text == text
    at = steps.copy_picture(1)
    animation = book.library.animation(FIRE_SCRIPT)
    one, two = animation.steps[1].a, animation.steps[at].a
    assert one != two
    assert book.library.picture(animation, one) == book.library.picture(animation, two)
    steps.add(NEW_PICTURE, None)
    assert set(shown(book, FIRE_SCRIPT)[-1]) == {BLANK}
    while session.is_dirty:
        session.undo()
    assert len(steps.lines()) == count


# The window's pages


def test_pages(session, book):
    refs = book.refs()
    assert len(refs) == len({row.ref for row in book.rows()})
    for ref in refs:
        page = book.page(ref)
        assert page.scenes and page.sections and page.name
        for section in page.sections:
            for entry in section.entries:
                assert entry.get() in dict(entry.choices), (page.name, entry.name)
        assert not book.is_changed(ref) and book.technical(ref)
    assert book.page(DRAIN).script is None and book.page(FIRE).script == FIRE_SCRIPT


def test_values_of_a_page(session, book):
    for ref, name in ((FIRE, "Colours"), (FIRE, "Sound"), (DataRef(SWING, 0x30), "Movement"),
                      (DataRef(USED, 0xCE), "Looks like")):  # fmt: skip
        entries = [entry for section in book.page(ref).sections for entry in section.entries]
        entry = next(entry for entry in entries if entry.name == name)
        old, new = entry.get(), next(v for v, _ in entry.choices if v != entry.get())
        entry.set(new)
        assert entry.get() == new and book.is_changed(ref)
        book.restore(ref)
        assert entry.get() == old and not book.is_changed(ref)


def test_links(session):
    of = lambda kind, index: links.animation_of(session, DataRef(kind, index))  # noqa: E731
    assert of(SPELL, 29) == FIRE
    assert of(SPELL, 49) == DataRef(LOOK, 77) and of(SPELL, 63) == DataRef(LOOK, 93)
    assert of(ATTACK, 163) == DataRef(LOOK, 163)
    assert of(ITEM, 0x30) == DataRef(SWING, 0x30) and of(ITEM, 0xCE) == DataRef(USED, 0xCE)
    assert of(ITEM, 0x61) is None and of(MONSTER, 3) is None and of(SPELL, 0) is None
    assert links.home_of(DataRef(LOOK, 77)) == DataRef(SPELL, 49)
    assert links.home_of(DataRef(LOOK, 91)) == DataRef(SPELL, 62)
    assert links.home_of(DataRef(SWING, 0)) is None
    look = session.entries(LOOKS)[28]
    assert links.graphics_of(session, FIRE, 29)[1] == look[0]
    assert links.look_with(session, look[1]).kind == LOOK
