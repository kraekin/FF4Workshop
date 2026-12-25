"""Battle animations, shown by the game's own code in the simulator."""

import json
from importlib import resources

import pytest

from ff4workshop.codecs.animation import BLANK, SHOW, SIZES, is_blank
from ff4workshop.errors import SimulationError
from ff4workshop.model.data_refs import LOOK, SWING, USED, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.animations.book import AnimationBook
from ff4workshop.services.animations.names import EFFECTS
from ff4workshop.services.animations.stage import Scene, Stage, script_start
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.testing import Testing

BLOCK_TILES = 0xB7CCB
"""Where the game has the graphics of each block. (DrawAnimFrameTile)"""


class Show:
    def __init__(self, session: Session) -> None:
        self.maps = maps = Maps(session)
        catalog = Catalog(session, maps.labels)
        self.book = AnimationBook(catalog, PictureBook(maps, catalog))
        self.stage = Stage(Testing(maps, Events(maps)))
        self.rom = session.rom.data

    def play(self, ref: DataRef, scene: Scene | None = None) -> list:
        rom, _ = self.stage.build()
        self.page = page = self.book.page(ref)
        self.start = script_start(rom, page.script) if page.script is not None else None
        return list(self.stage.play(rom, scene or page.scenes[0][1]))

    def steps(self, shots: list) -> list[tuple[int, object]]:
        """The steps that show pictures, each with its first screen."""
        places = self.book.library.step_places(self.page.script)
        result = []
        for shot in shots:
            if shot.step and shot.step[0] == self.start:
                step = places.index(shot.step[1])
                if not result or result[-1][0] != step:
                    result.append((step, shot))
        return result

    def blocks_on_screen(self, shot) -> set[tuple[int, int, int, int]]:
        """The large sprites with graphics of magic: place, tile and flips."""
        found = set()
        for i in range(128):
            x, y, tile, look = shot.sprites[i * 4 : i * 4 + 4]
            if shot.sprites[512 + i // 4] >> i % 4 * 2 & 2 and y < 0xE0 and look & 1:
                found.add((x, y, tile, look & 0xC0))
        return found


@pytest.fixture(scope="module")
def show(rom) -> Show:
    return Show(Session.new(rom, "Test"))


@pytest.mark.parametrize("at_monsters", [True, False])
@pytest.mark.parametrize("attack", [7, 10, 14, 19, 29, 39, 102, 110])
def test_pictures_look_as_in_the_editor(show, attack, at_monsters):
    """Flipped or not, the sprites on the screen are the blocks that the window shows."""
    ref = DataRef(LOOK, attack)
    shots = show.play(ref, Scene.attack(attack, at_monsters=at_monsters))
    animation = show.book.library.animation(show.page.script)
    found, matched = show.steps(shots), 0
    assert found and all(animation.steps[step].kind == SHOW for step, _ in found)
    for step, shot in found:
        number = animation.steps[step].a
        blocks = show.book.library.picture(animation, number, over_party=not at_monsters)
        wanted = set()
        for place, block in enumerate(blocks):
            if not is_blank(block):
                tile = show.rom[BLOCK_TILES + (block & BLANK)]
                flips = (block & 0x60) << 1
                wanted.add(
                    (place % animation.width * 16, place // animation.width * 16, tile, flips)
                )
        there = show.blocks_on_screen(shot)
        # Where on the screen it is does not matter, so try each place of the first block.
        x, y, tile, flips = min(wanted)
        for sx, sy, stile, sflips in there:
            if (stile, sflips) == (tile, flips):
                moved = {((a + sx - x) & 255, (b + sy - y) & 255, t, f) for a, b, t, f in wanted}
                if moved <= there:
                    matched += 1
                    break
    # The game takes the last picture away before the screen shows it. One of Weak's leaves
    # the screen.
    assert matched >= len(found) - (2 if attack == 39 else 1)


@pytest.mark.parametrize("at_monsters", [True, False])
def test_moving_goes_the_way_that_the_editor_says(rom, at_monsters):
    show = Show(Session.new(rom, "Test"))
    page = show.book.page(DataRef(LOOK, 7))
    steps = show.book.steps(page, over_party=not at_monsters)
    first = next(i for i, step in enumerate(steps.animation.steps) if step.kind == SHOW)
    steps.add(SHOW, first)
    before = _places(show, at_monsters)[first + 1]
    steps.add("move", first)
    entries = {entry.name: entry for entry in steps.entries(first + 1)}
    way = next(value for value, name in entries["Way"].choices if name == "Down and right")
    entries["Way"].set(way)
    entries["Distance"].set(8)
    after = _places(show, at_monsters)[first + 2]
    assert before and after == {((x + 8) & 255, y + 8) for x, y in before}


def _places(show, at_monsters) -> dict[int, set[tuple[int, int]]]:
    """Where the sprites are at each step."""
    shots = show.play(DataRef(LOOK, 7), Scene.attack(7, at_monsters=at_monsters))
    others = show.blocks_on_screen(shots[0])
    return {
        step: {(x, y) for x, y, *_ in show.blocks_on_screen(shot) - others}
        for step, shot in show.steps(shots)[:3]
    }


def test_steps_run_in_their_order(show):
    shots = show.play(DataRef(LOOK, 29))
    animation = show.book.library.animation(show.page.script)
    shown = [i for i, step in enumerate(animation.steps) if step.kind == SHOW]
    assert [step for step, _ in show.steps(shots)] == shown * animation.repeat


@pytest.mark.parametrize("part", range(6))
def test_every_effect_ends(rom, part):
    """What can be chosen as an effect works with an ordinary spell, from both sides."""
    show = Show(Session.new(rom, "Test"))
    ref = DataRef(LOOK, 29)
    for effect in list(EFFECTS)[part::6]:
        entry = next(e for e in show.book.page(ref).sections[0].entries if e.name == "Effect")
        entry.set(effect)
        for monster in (False, True):
            scene = Scene.attack(29, from_monster=monster, at_monsters=not monster)
            assert len(show.play(ref, scene)) > 20


def test_weapons_and_items(show):
    for ref in (DataRef(SWING, 0), DataRef(SWING, 0x30), DataRef(SWING, 0x51), DataRef(USED, 0xCE),
                DataRef(USED, 7), DataRef(LOOK, 78)):  # fmt: skip
        assert len(show.play(ref)) > 20


def test_edited_animation(rom):
    """An own copy in the 2 MB ROM, with a new picture, another size and more steps."""
    show = Show(Session.new(rom, "Test"))
    library, session, ref = show.book.library, show.stage.session, DataRef(LOOK, 29)
    shared = [r for r in show.book.refs() if show.book.is_shared(show.book.page(r))]
    for other in [r for r in shared if r != ref][:3]:
        library.own_copy(show.book.page(other).attack, other)
    copy = library.own_copy(29, ref)
    assert copy >= 79
    session.set_expanded(True)
    size = SIZES.index((4, 4))
    library.resize(copy, size, ref)
    steps = show.book.steps(show.book.page(ref))
    blocks = (3, 0x23, 0x43, 0x63) * 4
    library.add_picture(copy, 0, blocks, ref)
    steps.add("move", 0)
    number = library.animation(copy).steps[0].a
    assert library.picture(library.animation(copy), number) == blocks
    shots = show.play(ref)
    animation = library.animation(copy)
    shown = [i for i, step in enumerate(animation.steps) if step.kind == SHOW]
    found = show.steps(shots)
    assert [step for step, _ in found] == shown * animation.repeat
    tile = show.rom[BLOCK_TILES + 3]
    there = [sprite for sprite in show.blocks_on_screen(found[0][1]) if sprite[2] == tile]
    assert len(there) == 16 and {sprite[3] for sprite in there} == {0, 0x40, 0x80, 0xC0}


def test_stopping_and_a_broken_start(rom):
    show = Show(Session.new(rom, "Test"))
    rom_bytes, again = show.stage.build()
    assert again
    assert list(show.stage.play(rom_bytes, Scene.attack(29), lambda: True)) == []
    broken = bytearray(rom_bytes)
    broken[0x178A7] ^= 0xFF
    with pytest.raises(SimulationError, match="not what it should be"):
        list(Stage(show.stage._testing).play(bytes(broken), Scene.attack(29)))


_TEXT = resources.files("ff4workshop.data").joinpath("test_sheets.json").read_text("utf-8")
_SHOWN = {
    "fire": [Scene.attack(29)],
    "hearts": [Scene.attack(32)],
    "effect": [Scene.attack(35)],
    "sword": [Scene.weapon(25)],
    "potion": [Scene.item(207, at_monsters=False)],
    "large": [Scene.attack(29), Scene.attack(32), Scene.attack(35)],
}


@pytest.mark.parametrize("name", list(_SHOWN))
def test_ready_made_edits(rom, name):
    """Each one ends, and what it changes looks different from the original."""
    start = next(
        check["start"]
        for sheet in json.loads(_TEXT)["sheets"]
        for check in sheet["checks"]
        if check["id"] == f"m14/{name}"
    )
    session = Session.new(rom, "Test")
    maps = sample(session, start["edit"])
    stage, before = Stage(Testing(maps, Events(maps))), Show(session).stage
    assert not session.is_dirty and maps.session.is_dirty
    new, old = stage.build()[0], before.build()[0]
    for scene in _SHOWN[name]:
        shots, original = list(stage.play(new, scene)), list(before.play(old, scene))
        assert len(shots) > 20
        same = [(a.sprites, a.colours) for a in shots] == [(b.sprites, b.colours) for b in original]
        assert same == (scene == Scene.attack(32) and name == "large")


def test_a_battle_goes_on_starting(rom):
    """Choosing another animation meanwhile does not begin again."""
    show = Show(Session.new(rom, "Test"))
    stage, scene = show.stage, Scene.attack(29)
    data, _ = stage.build()
    looks = [0]

    def soon() -> bool:
        looks[0] += 1
        return looks[0] % 100 == 0

    assert list(stage.play(data, scene, soon)) == [] and stage._cpu is None
    count = stage._half.count
    assert count >= 400_000 and stage.build() == (data, True)
    assert list(stage.play(data, scene, soon)) == [] and stage._half.count > count + 400_000
    shots = list(stage.play(data, scene))
    assert shots == list(show.stage.play(data, scene)) and stage._half is None
    assert shots == show.play(DataRef(LOOK, 29), scene)
    other = Show(Session.new(rom, "Test"))
    assert shots == other.play(DataRef(LOOK, 29), scene)


def test_the_rom_is_built_again_after_an_edit(rom):
    show = Show(Session.new(rom, "Test"))
    session, stage = show.stage.session, show.stage
    data, _ = stage.build()
    assert stage.build()[0] is data
    looks = session.entries("attackGraphicsProperties")
    session.set_entry("attackGraphicsProperties", 28, bytes((25, *looks[28][1:])))
    assert stage.build()[0] != data
    session.undo()
    assert stage.build()[0] == data
