"""The window for battle animations, used the way a person does."""

import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_data_ui import opened, window  # noqa: F401

from ff4workshop.codecs.animation import SHOW, SPEEDS, mirrored
from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import ATTACK_PICTURE, ITEM, LOOK, SPELL, SWING, USED, DataRef
from ff4workshop.ui.listening import listener

FIRE, ICE = DataRef(LOOK, 29), DataRef(LOOK, 32)
LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton


def shown(window, ref):  # noqa: F811
    window.animations.open(ref)
    return window.animations.window


def wait(app, ready, seconds=60):
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, "took too long"
        app.processEvents()
        time.sleep(0.01)


def recorded(app, animations):
    """All of it, without playing it."""
    player = animations.player
    player.go(0)
    wait(app, lambda: player.whole and not player.recording)
    return player


def steps_of(animations):
    return animations._book.library.animation(animations.page.script).steps


def place_of(canvas, index):
    return canvas.rect_of(index).center()


@pytest.mark.parametrize("part", range(4))
def test_every_page_opens(window, part):  # noqa: F811
    animations = shown(window, FIRE)
    for ref in animations._book.refs()[part::4]:
        animations.show_one(ref)
        assert animations.ref == ref
        has_steps = animations.page.script is not None
        assert animations.steps.isVisible() == animations.blocks.isVisible() == has_steps
        assert animations.own.isVisible() == has_steps
        assert animations.steps.list.count() == len(steps_of(animations) if has_steps else ())\
            or not has_steps  # fmt: skip
    assert not window.session.is_dirty


def test_playing(app, window):  # noqa: F811
    animations = shown(window, FIRE)
    player = animations.player
    wait(app, lambda: player.shots and not player.recording)
    assert len(player.shots) == 1 and not player.playing and player.play.text() == "Play"
    player.play.click()
    wait(app, lambda: player.at > 2)
    assert len(player.shots) > 50 and player.playing and player.play.text() == "Pause"
    # Pressing the key needs the focus, which other windows may have during the tests.
    next(a for a in animations.actions() if a.shortcut().toString() == "Space").trigger()
    assert not player.playing
    at = player.at
    player.next.click()
    assert player.at == min(at + 1, len(player.shots) - 1)
    player.slider.setValue(5)
    assert player.at == 5 and not player.playing
    # A step shows its place in the animation, and is marked in the list.
    step = [i for i, one in enumerate(steps_of(animations)) if one.kind == SHOW][2]
    animations.steps.list.setCurrentRow(step)
    assert player.step_of(player.shots[player.at]) == step
    count = len(player.shots)
    player.cast.click()
    wait(app, lambda: not player.recording and len(player.shots) == 1)
    assert not player.playing and len(recorded(app, animations).shots) > count
    animations.close()
    assert not player._timer.isActive()


def test_one_stroke_is_one_step(app, window):  # noqa: F811
    animations = shown(window, FIRE)
    recorded(app, animations)
    session, editor = window.session, animations.blocks
    canvas, before = editor.canvas, editor.canvas.blocks
    editor.choose(9)
    editor.flips[0x20].setChecked(True)
    QTest.mousePress(canvas, LEFT, pos=place_of(canvas, 0))
    QTest.mouseMove(canvas, place_of(canvas, 1))
    QTest.mouseMove(canvas, place_of(canvas, 2))
    assert not session.is_dirty
    QTest.mouseRelease(canvas, LEFT, pos=place_of(canvas, 2))
    assert editor.canvas.blocks == (0x29, 0x29, 0x29, *before[3:])
    assert animations._book.is_changed(FIRE) and animations.restore.isEnabled()
    old = animations.player.shots
    wait(app, lambda: animations.player.shots is not old)
    recorded(app, animations)
    animations.show_one(ICE)
    window.undo.trigger()
    assert animations.ref == FIRE and editor.canvas.blocks == before
    assert not session.is_dirty
    window.redo.trigger()
    animations.restore.click()
    assert editor.canvas.blocks == before and not animations.restore.isEnabled()


def test_pictures_turn_with_the_scene(window):  # noqa: F811
    """Over the party the game mirrors them, and drawing there does the right thing."""
    animations = shown(window, ICE)
    player, canvas = animations.player, animations.blocks.canvas
    width = animations._book.library.animation(animations.page.script).width
    before = canvas.blocks
    player.scene.setCurrentIndex(player.scene.findText("party", Qt.MatchFlag.MatchEndsWith))
    player.scene.activated.emit(player.scene.currentIndex())
    assert player.over_party and canvas.blocks == mirrored(before, width) != before
    animations.blocks.choose(5)
    QTest.mouseClick(canvas, LEFT, pos=place_of(canvas, 0))
    assert canvas.blocks[0] == 5 and player.over_party
    player.scene.setCurrentIndex(0)
    player.scene.activated.emit(0)
    assert canvas.blocks[width - 1] == 0x25


def test_picking_a_block(window):  # noqa: F811
    animations = shown(window, FIRE)
    editor = animations.blocks
    at = next(i for i, block in enumerate(editor.canvas.blocks) if block & 31 != 31)
    block = editor.canvas.blocks[at]
    QTest.mouseClick(editor.canvas, RIGHT, pos=place_of(editor.canvas, at))
    assert editor.canvas.brush == block
    assert editor.flips[0x20].isChecked() == bool(block & 0x20)
    assert not window.session.is_dirty


def test_steps(window):  # noqa: F811
    animations = shown(window, ICE)
    animations.own.click()
    assert not animations.own.isEnabled()
    table, count = animations.steps, animations.steps.list.count()
    table.list.setCurrentRow(count - 1)
    for action in table.menu.actions():
        action.trigger()
    kinds = len(table.menu.actions())
    assert table.list.count() == count + kinds and table.at == count + kinds - 1
    table.up.click()
    assert table.at == count + kinds - 2
    table.down.click()
    first = next(i for i, step in enumerate(steps_of(animations)) if step.kind == SHOW)
    table.list.setCurrentRow(first)
    assert table.copy.isEnabled()
    table.copy.click()
    steps = steps_of(animations)
    assert table.at == first + 1 and steps[first].a != steps[first + 1].a
    table.remove.click()
    while table.list.count():
        table.remove.click()
    assert animations._picture is None and not table.remove.isEnabled()
    while window.session.is_dirty:
        window.undo.trigger()
    assert table.list.count() == count


def test_links_in_both_directions(window):  # noqa: F811
    for ref, page in (
        (DataRef(SPELL, 29), FIRE),
        (DataRef(ITEM, 25), DataRef(SWING, 25)),
        (DataRef(ITEM, 207), DataRef(USED, 207)),
    ):
        data = opened(window, ref)
        assert data.animation.isVisible()
        data.animation.click()
        animations = window.animations.window
        assert animations.ref == page
        window.data.show_one(DataRef(ref.kind, 1))
        animations.home.click()
        assert data.ref == ref
    animations.show_one(FIRE)
    animations.graphics.click()
    graphics = window.pictures.window
    assert graphics.ref.kind == ATTACK_PICTURE


def test_a_change_elsewhere_is_shown(window):  # noqa: F811
    animations = shown(window, FIRE)
    session, before = window.session, animations.blocks._sheet
    looks = session.entries("attackGraphicsProperties")
    session.set_entry("attackGraphicsProperties", 28, bytes((25, *looks[28][1:])))
    animations.refresh()
    assert animations.blocks._sheet != before


def test_an_error_is_told(window, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(
        "ff4workshop.ui.animation_window.QMessageBox.exec",
        lambda box: told.append(box.informativeText()),
    )
    animations = shown(window, FIRE)

    def work():
        raise WorkshopError("There is no room")

    animations._do(work)
    assert told == ["There is no room."] and animations.ref == FIRE


def broken(player, monkeypatch, after):
    """Let recordings fail after some screens."""
    real = player._stage.play

    def play(*args):
        for number, shot in enumerate(real(*args)):
            if number == after:
                raise WorkshopError("The animation does not end")
            yield shot

    monkeypatch.setattr(player._stage, "play", play)


def test_playing_on_after_a_pause(app, window):  # noqa: F811
    player = recorded(app, shown(window, FIRE))
    player.play.click()
    wait(app, lambda: player.at > 5, 5)
    player.play.click()
    assert not player._timer.isActive()
    at = player.at
    player.play.click()
    wait(app, lambda: player.at not in (at, at + 1), 5)


def test_nothing_plays_when_nothing_is_found(app, window):  # noqa: F811
    animations = shown(window, FIRE)
    player = recorded(app, animations)
    animations.list.search.setText("no such animation")
    assert animations.ref is None and not player._timer.isActive()
    player.set_playing(True)
    assert not player.playing
    animations.list.search.clear()
    wait(app, lambda: player.shots and not player.recording)
    assert player.at == 0 and not player.playing


def test_a_failure_stays_on_the_screen(app, window, monkeypatch):  # noqa: F811
    animations = shown(window, FIRE)
    player = recorded(app, animations)
    broken(player, monkeypatch, 60)
    animations.show_one(ICE)
    player.play.click()
    wait(app, lambda: "does not end" in player.view.text)
    wait(app, lambda: not player.recording)
    for _ in range(20):
        app.processEvents()
        time.sleep(0.005)
    assert "does not end" in player.view.text and not player.shots
    # It is not kept, but others can still be shown.
    monkeypatch.undo()
    animations.show_one(FIRE)
    assert len(recorded(app, animations).shots) > 60 and not player.view.text


def test_an_animation_is_recorded_once(app, window):  # noqa: F811
    animations = shown(window, FIRE)
    player = recorded(app, animations)
    first = player.shots
    animations.show_one(ICE)
    wait(app, lambda: player.shots is not first)
    recorded(app, animations)
    animations.show_one(FIRE)
    wait(app, lambda: player.shots is first, 5)
    assert not player.recording and player.at == 0 and not player.playing
    # An edit makes it look different, so it is recorded again.
    with window.session.step("Edit", None):
        looks = window.session.entries("attackGraphicsProperties")
        window.session.set_entry("attackGraphicsProperties", 28, bytes((25, *looks[28][1:])))
    animations.refresh()
    wait(app, lambda: player.shots is not first)
    assert recorded(app, animations).shots != first


def test_choosing_one_never_plays_it(app, window, monkeypatch):  # noqa: F811
    """Going through the list only shows the first screen of each, and makes no sound."""
    asked = []
    monkeypatch.setattr(listener(), "play", lambda *args: asked.append(args))
    animations = shown(window, FIRE)
    player = animations.player
    for ref in (ICE, DataRef(SWING, 1), DataRef(SWING, 77), FIRE):
        animations.list.show_one(ref)
        wait(app, lambda: player.shots and not player.recording)
        assert len(player.shots) == 1 and not player.playing and not player.view.image.isNull()
    # Also not after one that was playing.
    player.play.click()
    wait(app, lambda: player.at > 2)
    assert len(asked) == 1
    animations.list.show_one(ICE)
    wait(app, lambda: player.shots and not player.recording)
    assert len(player.shots) == 1 and player.at == 0 and not player.playing and len(asked) == 1


def test_it_plays_once_or_again_and_again(app, window):  # noqa: F811
    player = recorded(app, shown(window, DataRef(SWING, 1)))
    last = len(player.shots) - 1
    player.repeat.setChecked(False)
    player.play.click()
    wait(app, lambda: not player.playing, 10)
    assert player.at == last and player.play.text() == "Play"
    player.play.click()  # From the start again.
    assert player.playing and player.at < last
    player.repeat.setChecked(True)
    player.go(last - 3)
    player.play.click()
    wait(app, lambda: player.at < last - 3, 10)
    assert player.playing
    player.set_playing(False)
    player.repeat.setChecked(False)


def test_an_edit_keeps_it_still_or_playing(app, window):  # noqa: F811
    animations = shown(window, FIRE)
    player = animations.player
    wait(app, lambda: player.shots and not player.recording)

    def edit(value):
        with window.session.step("Edit", None):
            looks = window.session.entries("attackGraphicsProperties")
            window.session.set_entry("attackGraphicsProperties", 28, bytes((value, *looks[28][1:])))
        old = player.shots
        animations.refresh()
        wait(app, lambda: player.shots is not old and not player.recording)

    edit(25)
    assert len(player.shots) == 1 and not player.playing
    player.go(40)
    wait(app, lambda: player.whole)
    assert player.at == 40
    edit(26)
    assert player.whole and player.at == 40 and not player.playing


def test_the_picture_of_a_step_after_drawing(app, window):  # noqa: F811
    """Drawing on a shared picture gives it a new number, and the field has to know."""
    animations = shown(window, ICE)
    library = animations._book.library
    users = library._picture_users()
    ref = next(
        r for r in animations._book.refs() if r.kind == LOOK and animations._book.page(r).script
        and 2 < len(library.animation(animations._book.page(r).script).pictures()) <= 12
        and len(users[library.animation(animations._book.page(r).script).pictures()[0]]) > 1
    )  # fmt: skip
    animations.show_one(ref)
    row = next(i for i, step in enumerate(steps_of(animations)) if step.kind == SHOW)
    animations.steps.list.setCurrentRow(row)
    canvas = animations.blocks.canvas
    drawn = (5 if canvas.blocks[0] != 5 else 6, *canvas.blocks[1:])
    canvas.drawn.emit(drawn)
    field = animations.steps.form.field("Picture")
    assert field.currentData() == steps_of(animations)[row].a
    assert field.currentText() == animations.steps.list.currentItem().text()
    field.activated.emit(field.currentIndex())
    assert canvas.blocks == drawn


def test_the_picture_field_follows_the_animation(window):  # noqa: F811
    """Also between two animations with the same number of pictures."""
    animations = shown(window, ICE)
    book, known = animations._book, {}
    for ref in book.refs():
        if ref.kind == LOOK and (script := book.page(ref).script) is not None:
            pictures = book.library.animation(script).pictures()
            if 1 < len(pictures) <= 12:
                known.setdefault(len(pictures), {}).setdefault(pictures, ref)
    pair = next(list(same.values())[:2] for same in known.values() if len(same) > 1)
    for ref in pair:
        animations.show_one(ref)
        row = next(i for i, step in enumerate(steps_of(animations)) if step.kind == SHOW)
        animations.steps.list.setCurrentRow(row)
        field = animations.steps.form.field("Picture")
        assert field.currentData() == steps_of(animations)[row].a
        wanted = sorted(book.library.animation(animations.page.script).pictures())[1]
        field.setCurrentIndex(1)
        field.activated.emit(1)
        assert steps_of(animations)[row].a == wanted


def test_playing_after_a_step_that_is_never_seen(app, window):  # noqa: F811
    animations = shown(window, ICE)
    player = recorded(app, animations)
    player.go_to_step(10_000)
    assert not player.playing
    player.set_playing(True)
    player.at, player.shots = 0, player.shots
    wait(app, lambda: player.at > 0, 5)
    player.set_playing(False)


def test_only_blocks_without_pixels_are_blank(window):  # noqa: F811
    """These graphics have 24 blocks. The last of them is a real one, and 31 is the empty one."""
    animations = shown(window, DataRef(LOOK, 70))
    images = animations.blocks._images

    def pixels(block):
        image = images[block]
        return sum(image.pixelColor(x, y).alpha() > 0 for x in range(16) for y in range(16))

    assert animations.blocks._sheet.height() == 48
    assert pixels(23) and not pixels(31)
    animations.show_one(FIRE)
    images = animations.blocks._images
    assert not pixels(31)


def test_the_hint_about_the_last_picture(window):  # noqa: F811
    """The game only takes it away in time when each picture is there for one screen."""
    animations = shown(window, FIRE)
    library, hints = animations._book.library, {}
    for ref in animations._book.refs():
        if ref.kind != LOOK:
            continue
        animations.show_one(ref)
        if animations.page.script is None:
            continue
        animation = library.animation(animations.page.script)
        pictures = [i for i, step in enumerate(animation.steps) if step.kind == SHOW]
        if pictures:
            animations.steps.list.setCurrentRow(pictures[-1])
            hint = "last picture is never seen" in animations.blocks.hint.text()
            hints.setdefault((SPEEDS[animation.speed], animation.repeat), set()).add(hint)
    assert hints.pop((1, 1)) == {True}
    assert len(hints) > 3 and set().union(*hints.values()) == {False}
