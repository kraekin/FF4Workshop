"""New cutscenes, played in the game's own code and compared with the preview."""

from dataclasses import replace

import pytest
from cutscene_game import (
    CHOOSE,
    FIRST,
    OBJECTS,
    STEP_DONE,
    VARIABLES,
    WORLDS,
    begin,
    moments,
    play,
    random_scene,
    with_scene,
)
from drawn_screen import HEIGHT, WIDTH, drawn

from ff4workshop.codecs.cutscene import pack_cutscene
from ff4workshop.model.cutscene import Actor, CameraKey, Cutscene, Effect, Key, Kind, Way
from ff4workshop.project.session import Session
from ff4workshop.rom.space import CUTSCENES
from ff4workshop.services.cutscenes import exporting
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.compiling import build_cutscenes
from ff4workshop.services.cutscenes.explosions import blasts
from ff4workshop.services.cutscenes.motion import (
    brightness_at,
    camera_at,
    explosions_at,
    place_at,
    shakes_at,
)
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.cutscenes.zoom import LINES, STEPS, zoom_of
from ff4workshop.services.event_editing import event_place
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.test_sheet import build, load_sheets
from ff4workshop.services.testing import Options, Testing

WORLD = bytes.fromhex("FEFB669B64")
CONTROL = frozenset([0x80AF])


def sizes_shown(cpu) -> tuple[int, ...]:
    """How large the map is on each line, from the list that the game gives to the console."""
    level, far = cpu.ram[0x6AD] - 16, cpu.ram[0x1704] == 6
    start = 0x12200 + (level & 0xFE) * 256 if far else 0x10000 + level * 512
    return tuple(cpu.word(start + line * 2) for line in range(1, LINES))


@pytest.mark.parametrize("seed", range(12))
def test_everything_is_where_the_preview_shows_it(rom, seed):
    scene, zoom = random_scene(seed), zoom_of(rom)
    cpu = play(bytes(build_rom(with_scene(rom, scene))))
    size, seen = WORLDS[scene.world], []
    for time in moments(cpu):
        view = camera_at(scene, time)
        across, down = cpu.word(VARIABLES + 4), cpu.word(VARIABLES + 7)
        assert ((across - view.x) % size, (down - view.y) % size) == (0, 0), time
        assert cpu.ram[VARIABLES + 13] == view.fine // STEPS, time
        assert sizes_shown(cpu) == zoom.view(scene.far, view.fine).sizes[:-1], time
        for index, actor in enumerate(scene.actors):
            at, place = OBJECTS + index * 16, place_at(zoom, scene, actor, time)
            found = (cpu.word(at + 1), cpu.word(at + 4)) if cpu.word(at + 10) else None
            assert found == (place and (place.x, place.y)), (time, index)
        assert cpu.ram[0x680] == brightness_at(scene, time), time
        assert bool(cpu.ram[0x6E3]) == shakes_at(scene, time), time
        seen.append(time)
    # The last one or two screens can already belong to what comes after.
    assert seen == list(range(len(seen))) and len(seen) >= scene.length - 2


@pytest.mark.parametrize("bank", range(1, len(CUTSCENES)))
def test_every_bank_can_have_cutscenes(rom, monkeypatch, bank):
    """With every kind of command, some of which leave the bank for a moment."""
    head = len(build_cutscenes(zoom_of(rom), {}, CUTSCENES)[0][1])
    places = range(CUTSCENES[0].start, CUTSCENES[0].start + head), CUTSCENES[bank]
    monkeypatch.setattr(exporting, "CUTSCENES", places)
    scene = random_scene(bank * 2 + 1, longest=130)
    more = (
        Effect(Kind.SONG, 0, 0, (24,)), Effect(Kind.SOUND, 30, 0, (47,)),
        Effect(Kind.FLASH, 40, 20), Effect(Kind.FADE_SONG, 60),
    )  # fmt: skip
    scene = replace(scene, effects=(*scene.effects, *more), map_song=True)
    cpu, count = play(bytes(build_rom(with_scene(rom, scene)))), 0
    for time in moments(cpu):
        view = camera_at(scene, time)
        size = WORLDS[scene.world]
        assert (cpu.word(VARIABLES + 4) - view.x) % size == 0, time
        assert cpu.ram[0x680] == brightness_at(scene, time), time
        count += 1
    assert count >= scene.length - 2
    assert {(1, 24), (2, 47)} <= {(sound[0], sound[1]) for sound in cpu.sounds}
    cpu.step()
    assert cpu.go(CONTROL, 40_000_000), cpu.where()


def _on_screen(ram) -> list[tuple[int, int, int, int, int]]:
    found = []
    for i in range(128):
        x, y, tile, look = ram[0x300 + i * 4 : 0x304 + i * 4]
        more = ram[0x500 + i // 4] >> (i % 4 * 2) & 3
        if y != 0xF0 and not (more & 1 and x == 240):
            x -= 256 * (more & 1)
            y -= 256 * (y >= 224)
            found.append((x, y, tile, look & 0xF1 | more & 2, look >> 1 & 7))
    return found


@pytest.mark.parametrize("seed", [20, 22, 24, 26, 25, 29])
def test_the_same_pieces_are_on_the_screen(rom, seed):
    """Everything but the places of explosions, which the game chooses at random."""
    scene = random_scene(seed, longest=140)
    session = with_scene(rom, scene)
    pictures, count = CutscenePictures(session), 0
    cpu = play(bytes(build_rom(session)))
    for time in moments(cpu):
        found = _on_screen(cpu.ram)
        wanted = [(p.x, p.y, p.tile, p.look, p.row) for p in pictures.parts(scene, time)]
        effect = explosions_at(scene, time)
        fire = sum(len(parts) for _, _, parts in blasts(effect, time)) if effect else 0
        if fire:
            rest = len(wanted) - fire
            found, wanted = found[len(found) - rest :], wanted[fire:]
        assert found == wanted, time
        count += 1
    assert count >= scene.length - 2


@pytest.mark.parametrize("seed", [2, 4, 9])
def test_the_picture_is_the_same(rom, seed):
    scene = replace(random_scene(seed, longest=140), effects=())
    session = with_scene(rom, scene)
    pictures, cpu = CutscenePictures(session), play(bytes(build_rom(session)))
    for time in moments(cpu):
        if time not in (3, 70):
            continue
        # The console shows what was prepared after its next pause.
        count = cpu.ram[0x67A]
        while cpu.ram[0x67A] == count:
            cpu.go(frozenset(), 400)
        game, frame = drawn(cpu), pictures.draw(scene, time)
        other = 0
        for y in range(HEIGHT - 1):
            shown = [frame.colours[i] for i in frame.pixels[y * WIDTH : (y + 1) * WIDTH]]
            for a, b in zip(game[y + 1], shown, strict=True):
                other += max(abs(p - q) for p, q in zip(a, b, strict=True)) > 9
        # The game changes its water in small parts, which the preview does all at once.
        assert other < (60 if scene.world else 3000), time
        if time == 70:
            return


def _after(testing, number: int, cutscene: int | None) -> tuple:
    """How a map looks a second after a cutscene, or without one."""
    options = Options(next(p for p in testing.story.points if p.name == "Baron as a Paladin"))
    if cutscene:
        cpu = begin(testing.cutscene(options, cutscene, number))
    else:
        cpu = begin(testing._with_event(options, number, b""), 0x80AF)
        cpu.step()
    assert cpu.go(CONTROL, 40_000_000), cpu.where()
    for _ in range(60):
        cpu.go(frozenset(), cpu.NMI_EVERY)
    return cpu.ram[0x1700:0x1708], cpu.ram[0x680], bytes(cpu.colours[256:]), drawn(cpu)


@pytest.mark.parametrize(
    "number, place, world", [(0, (16, 27), 0), (2, (15, 28), 1), (1, (10, 9), 2)]
)
def test_a_map_looks_as_before(rom, monkeypatch, number, place, world):
    """With its people, who have colours that the game only loads when it opens a map."""
    maps = Maps(Session.new(rom, "Test"))
    maps.session.set_expanded(True)
    book = CutsceneBook(Events(maps))
    cutscene = book.new(replace(random_scene(world), length=60))
    monkeypatch.setattr(Testing, "_somewhere_to_stand", lambda self, game_map: place)
    testing = Testing(maps, book.events)
    before, after = _after(testing, number, None), _after(testing, number, cutscene)
    assert after[:3] == before[:3]
    # Water moves, and people may have turned.
    pairs = zip(after[3], before[3], strict=True)
    assert sum(a != b for one, two in pairs for a, b in zip(one, two, strict=True)) < 1500


@pytest.mark.parametrize("world", range(3))
def test_a_world_map_looks_as_before(rom, world):
    session = with_scene(rom, replace(random_scene(world), length=60), WORLD)
    after = play(bytes(build_rom(session)))
    session.set_entry(*event_place(16), WORLD + b"\xff")
    before = play(bytes(build_rom(session)), STEP_DONE)
    for cpu in (before, after):
        cpu.step()
        assert cpu.go(CONTROL, 40_000_000), cpu.where()
        for _ in range(40):
            cpu.go(frozenset(), cpu.NMI_EVERY)
    assert after.ram[0x1700:0x1708] == before.ram[0x1700:0x1708]
    assert after.ram[0x680] == before.ram[0x680] == 15
    assert after.colours == before.colours
    # Only the water moves.
    assert sum(a != b for a, b in zip(after.vram, before.vram, strict=True)) < 100


def test_sounds_and_music(rom):
    effects = (
        Effect(Kind.SONG, 0, 0, (24,)), Effect(Kind.SOUND, 20, 0, (47,)),
        Effect(Kind.FADE_SONG, 40),
    )  # fmt: skip
    scene = Cutscene(60, (CameraKey(0, 1632, 2528),), effects=effects)
    cpu = play(bytes(build_rom(with_scene(rom, scene))))
    heard, before = [], 0
    for time in moments(cpu):
        heard += [(time, sound[:2]) for sound in cpu.sounds[before:]]
        before = len(cpu.sounds)
    kinds = [(sound[0], sound[1]) for _, sound in heard]
    assert (1, 24) in kinds and (2, 47) in kinds
    # The way back starts the music of the town again.
    cpu.step()
    assert cpu.go(CONTROL, 40_000_000)
    assert 1 in [sound[0] for sound in cpu.sounds[before:]]


def test_a_number_without_a_cutscene_does_nothing(rom):
    session = with_scene(rom, Cutscene(60, (CameraKey(0, 0, 0),)))
    session.set_entry("cutscenes", FIRST, b"")
    session.set_entry("cutscenes", FIRST + 1, pack_cutscene(random_scene(1)))
    cpu = play(bytes(build_rom(session)), CHOOSE)
    before, count = bytes(cpu.ram[0x1700:0x1708]), cpu.count
    assert cpu.go(frozenset([STEP_DONE]), 10_000)
    assert cpu.count - count < 10_000 and cpu.ram[0x1700:0x1708] == before


@pytest.mark.parametrize("name", ["arrival", "ambush", "tanks", "giant", "fleet", "world", "moon"])
def test_the_sheet_plays_and_comes_back(rom, name):
    maps = Maps(Session.new(rom, "Test"))
    testing = Testing(maps, Events(maps))
    checks = {c.id: c for sheet in load_sheets(testing) for c in sheet.checks}
    start = checks[f"m19/{name}"].start
    made = testing.with_maps(sample(testing.session, start["edit"]))
    # Only the end is new here. What happens before has its own tests.
    book = CutsceneBook(made._events)
    book.put(FIRST, replace(book.scene(FIRST), length=90), "Shorter")
    options = Options(testing.story.points[0])
    number = 2 if name == "moon" else 0
    cpu = begin(made.cutscene(options, FIRST, number))
    assert cpu.go(CONTROL, 60_000_000), cpu.where()
    assert (cpu.ram[0x1700], cpu.ram[0x1702]) == (3, number)
    for _ in range(40):
        cpu.go(frozenset(), cpu.NMI_EVERY)
    assert cpu.ram[0x680] == 15


def test_the_town_is_bright_after_an_original_cutscene(rom):
    """The check of the test sheet, from the end of the scene on. It fades out by itself."""
    maps = Maps(Session.new(rom, "Test"))
    testing = Testing(maps, Events(maps))
    checks = {c.id: c for sheet in load_sheets(testing) for c in sheet.checks}
    cpu = begin(bytes(build(testing, checks["m19/original"])), CHOOSE)
    assert cpu.a & 0xFF == 0
    cpu.step()
    while not cpu.go(frozenset([STEP_DONE]), 400_000):
        # The scene counts down here how long it flies.
        cpu.ram[0x689:0x68B] = bytes((min(cpu.ram[0x689], 1), 0))
    assert cpu.ram[0x680] == 0
    assert cpu.go(CONTROL, 60_000_000), cpu.where()
    assert cpu.ram[0x1700] == 3
    for _ in range(40):
        cpu.go(frozenset(), cpu.NMI_EVERY)
    assert cpu.ram[0x680] == 15


@pytest.mark.parametrize("far", [False, True])
def test_a_slow_zoom_has_no_jumps(rom, far):
    """The screen hardly changes from one moment to the next, and points can also jump."""
    most = 32 if far else 16
    keys = (
        CameraKey(0, 1600, 1600, 0, Way.SOFT),
        CameraKey(200, 1700, 1600, most, Way.WAIT),
        CameraKey(220, 1700, 1600, 3),
        CameraKey(230, 1700, 1600, 3),
        CameraKey(231, 1700, 1600, most),
    )
    cpu, zoom = play(bytes(build_rom(with_scene(rom, Cutscene(240, keys, far=far))))), zoom_of(rom)
    before = None
    # As much as the first line changes from one level of the game to the next.
    jump = zoom.view(far, STEPS).sizes[0] - zoom.view(far, 0).sizes[0]
    for time in moments(cpu):
        sizes, view = sizes_shown(cpu), camera_at(Cutscene(240, keys, far=far), time)
        assert sizes == zoom.view(far, view.fine).sizes[:-1], time
        if before and time < 200:
            assert all(
                0 <= now - old <= jump // 3 for old, now in zip(before, sizes, strict=True)
            ), time
        before = sizes
    assert zoom.view(far, 256).sizes[:-1] == before


def test_the_player_is_only_in_the_expanded_rom(rom, session):
    original = bytes(build_rom(session))
    assert original[0x417F:0x4184] == bytes(rom.data[0x417F:0x4184])
    session.set_expanded(True)
    large = bytes(build_rom(session))
    assert large[0x417F:0x4184] == bytes(rom.data[0x417F:0x4184])


def test_one_object_more_than_fits_is_refused(rom):
    from ff4workshop.errors import ExportError

    actors = tuple(Actor(1, 4, (Key(0, i * 5, 50),)) for i in range(33))
    with pytest.raises(ExportError):
        build_rom(with_scene(rom, Cutscene(60, (CameraKey(0, 0, 0),), actors=actors)))
