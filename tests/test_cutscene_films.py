"""The cutscenes that are programs, played by the game's own code with changed settings."""

from functools import lru_cache

import pytest
from drawn_screen import HEIGHT, WIDTH, drawn

from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes import film as films
from ff4workshop.services.cutscenes import setting_list as those
from ff4workshop.services.cutscenes.film import Film, FilmCpu, record
from ff4workshop.services.cutscenes.setting_list import SETTINGS, place, values_of
from ff4workshop.services.cutscenes.showing import PICTURES, showing, song_before
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.test_sheet import build, load_sheets
from ff4workshop.services.testing import Options, Testing

PROGRAMS = sorted({*PICTURES, 10, 11, 29, 46, 60, *(n for one in SETTINGS for n in one.scenes)})
QUICK = sorted(PICTURES - {those.PROLOGUE, those.PLANETS_1, those.PLANETS_2, those.CREDITS})


def session_with(rom, **settings) -> Session:
    session = Session.new(rom, "Test")
    for key, value in settings.items():
        values_of(session)[key] = value
    return session


def test_rom(session: Session, number: int) -> bytes:
    maps = Maps(session)
    tests = Testing(maps, Events(maps))
    return tests.cutscene(Options(tests.story.points[-1]), number)


test_rom.__test__ = False


@pytest.fixture(scope="module")
def play(rom):
    @lru_cache(4)
    def played(number: int, **settings) -> Film:
        session, film = session_with(rom, **settings), Film()
        record(film, test_rom(session, number), number, showing(session, number), lambda: False)
        assert film.done
        return film

    return played


def begin(rom, number: int, **settings) -> FilmCpu:
    session = session_with(rom, **settings)
    return films._begin(
        test_rom(session, number), number, showing(session, number), lambda: False
    )  # fmt: skip


def differ(one: Film, other: Film) -> bool:
    return any(
        (a.video, a.sprites, a.scroll, a.turned and a.turned.matrix) !=
        (b.video, b.sprites, b.scroll, b.turned and b.turned.matrix)
        for a, b in zip(one.shots, other.shots, strict=False)
    )  # fmt: skip


def test_all_are_known():
    assert len(PROGRAMS) == 25


@pytest.mark.parametrize("number", PROGRAMS)
def test_each_begins_in_a_test(rom, number):
    assert begin(rom, number) is not None


@pytest.mark.parametrize("number", QUICK)
def test_quick_ones_have_a_film(play, number):
    film = play(number)
    parked = number in (those.SHIP, those.NEAR_BARON, those.NEAR_CASTLE)
    assert film.length > (0 if parked else showing(None, number).look_at)
    assert any(shot.brightness == 15 for shot in film.shots)


def test_lengths_of_the_original(play):
    assert abs(play(those.PROPHECY).length - 1790) < 10
    assert abs(play(those.WHALE_TO_MOON).length - 915) < 10


@pytest.mark.parametrize(
    ("number", "key", "value", "less"),
    (
        (those.PROPHECY, "prophecy_lines", 5, 8 * 128),
        (those.PROPHECY, "prophecy_speed", 8, 13 * 96),
        (those.PROPHECY, "prophecy_in", 0, 48),
        (those.WHALE_TO_MOON, "flight_away", 92, 100),
        (those.WHALE_TO_MOON, "flight_near", 124, 100),
    ),
)
def test_length_changes(play, number, key, value, less):
    assert abs(play(number).length - play(number, **{key: value}).length - less) <= 3


@pytest.mark.parametrize(
    ("number", "key", "value"),
    (
        (those.TELESCOPE, "moon_x", 20), (those.TELESCOPE, "telescope_stars", 9),
        (those.WHALE_TO_GIANT, "earth_y", 20), (those.WHALE_TO_GIANT, "giant_place", place(90, 90)),
        (those.WHALE_TO_MOON, "moon_place", place(30, 30)), (those.TENT, "tent_x", 90),
        (those.SHIP, "ship_place", place(200, 90)),
        (those.NEAR_BARON, "baron_place", place(9, 9, 1)),
        (those.NEAR_CASTLE, "castle_place", place(90, 90, 0)), (those.WALLS_1, "walls_1_x", 16),
        (those.WALLS_2, "walls_2_y", 16), (those.WALLS_3, "walls_3_x", 16),
        (those.PROPHECY, "prophecy_text", 0xD0),
    ),
)  # fmt: skip
def test_picture_changes(play, number, key, value):
    assert differ(play(number), play(number, **{key: value}))


@pytest.mark.parametrize(
    ("number", "key", "first", "last"),
    (
        (those.TELESCOPE, "telescope_stars", 60, 250),
        (those.WHALE_TO_MOON, "flight_stars", 460, 500),
    ),
)
def test_fewer_stars_twinkle_as_before(play, number, key, first, last):
    """Each star that is left is seen on the same screens as in the original."""

    def stars(count: int) -> list[list[bytes]]:
        shots = play(number, **{key: count}).shots[first:last]
        return [[shot.sprites[i : i + 4] for i in range(16, 512, 4)] for shot in shots]

    original = stars(124)
    for count in (62, 20, 1):
        seen, hidden, shown = set(), set(), 0
        for before, after in zip(original, stars(count), strict=True):
            for star, now in zip(before, after, strict=True):
                if now[1] == 0xF0:
                    hidden.add(star)
                else:
                    assert now == star
                    seen.add(star)
                    shown += 1
        # A few of the list are at the same place.
        assert len(seen & hidden) <= 2
        assert abs(shown / len(original) - count) < max(count / 10, 1)


def test_enterprise_is_in_the_chosen_world(rom):
    for number, key in ((those.NEAR_BARON, "baron_place"), (those.NEAR_CASTLE, "castle_place")):
        for world in (0, 1):
            cpu = begin(rom, number, **{key: place(70, 80, world)})
            assert cpu.go(frozenset((films._STEP_DONE,)), 100_000)
            assert list(cpu.ram[0x171C:0x1720]) == [1, 70, 80, world]


def test_flight_from_the_moon_goes_to_the_earth(rom, monkeypatch):
    """The settings of the Earth count for the way back."""
    shots = []
    for y in (0x70, 20):
        cpu = begin(rom, those.WHALE_FLIES, earth_y=y)
        cpu.ram[0x1725:0x1728] = bytes((19, 39, 2))
        cpu.ram[0x1701] = 2
        cpu.go(frozenset(), cpu.NMI_EVERY * 450)
        shots.append(bytes(cpu.sprites))
    assert shots[0] != shots[1]


def test_music_changes(rom):
    for number, key, before, after in (
        (those.QUIETER, "quieter", 0x87, 0x85), (those.LOUDER, "louder", 0x89, 0x87),
    ):  # fmt: skip
        for settings, order in (({}, before), ({key: after}, after)):
            cpu, heard = begin(rom, number, **settings), []

            def hear(cpu, heard=heard):
                heard.append(cpu.ram[films._ORDER])
                films._skip(cpu)

            cpu.hooks.update(dict.fromkeys(films._SOUND, hear))
            assert cpu.go(frozenset((films._STEP_DONE,)), 200_000)
            assert order in heard


def test_party_before_the_last_battle(rom):
    def party(**settings) -> dict[int, tuple[int, bool]]:
        """HP and whether it lies on the ground, by the number of the character."""
        cpu = begin(rom, those.LAST_BATTLE, **settings)
        assert cpu.go(frozenset((films._STEP_DONE,)), 200_000)
        slots = (cpu.ram[0x1000 + i * 64 : 0x1040 + i * 64] for i in range(5))
        return {
            slot[0] & 31: (slot[7] | slot[8] << 8, bool(slot[3] & 0x80))
            for slot in slots if slot[0]
        }  # fmt: skip

    original = party()
    assert original.pop(11) == (1, False)
    assert original and set(original.values()) == {(0, True)}
    other = next(iter(original))
    changed = party(survivor=other, survivor_hp=77, others_hp=33)
    assert changed.pop(other) == (77, False)
    assert set(changed.values()) == {(33, False)}


def test_short_credits(play):
    """They play up to The End, and its music starts."""
    film = play(those.CREDITS, credits_length=60, end_wait=10, song_wait=20, space_in=0)
    assert [heard.order[:2] for heard in film.sounds] == [bytes((1, 0x15))]
    assert film.length == film.sounds[0].screen + films._READING


def test_second_planets_have_the_earth(play):
    film = play(those.PLANETS_2, planets_2_length=100)
    shot = film.shots[-300]
    earth = shot.video[(shot.port(0x2101) & 7) * 8]
    assert sum(map(bool, earth[: 28 * 32])) > 300


def test_music_before(rom):
    events = Events(Maps(Session.new(rom, "Test")))
    assert song_before(events, those.PROLOGUE) == 1
    assert song_before(events, those.PLANETS_1) == 0x35
    assert song_before(events, those.CREDITS) == 0x37


@pytest.mark.parametrize(
    "name",
    ("prologue", "prophecy", "telescope", "planets", "leaves", "credits", "flight", "stars", "tent",
     "enterprise", "party"),
)  # fmt: skip
def test_the_sheet_changes_the_scene_and_comes_back(rom, play, name):
    maps = Maps(Session.new(rom, "Test"))
    testing = Testing(maps, Events(maps))
    check = next(
        c for sheet in load_sheets(testing) for c in sheet.checks if c.id == f"m19c/{name}"
    )
    number, how = check.start["cutscene"], showing(maps.session, check.start["cutscene"])
    made, film = build(testing, check), Film()
    record(film, made, number, how, lambda: False)
    assert film.done and (name in ("credits", "party") or differ(film, play(number)))
    if name == "credits":
        return
    cpu = films._begin(made, number, how, lambda: False)
    cpu.tap_a = how.waits_for_button
    assert any(cpu.go(frozenset((films._STEP_DONE,)), 100_000) for _ in range(900))
    cpu.go(frozenset(), cpu.NMI_EVERY * 400)
    assert cpu.io[0x2100] == 15


# The picture


def the_same(cpu: FilmCpu, app) -> float:
    """Which part of the pixels is the same as on the simulated console."""
    from ff4workshop.ui.shot_picture import ShotPicture

    image, rows = ShotPicture().draw(films._FilmCamera().take(cpu)), drawn(cpu)
    good = total = 0
    for y in range(0, HEIGHT - 1, 3):
        for x in range(8, WIDTH, 3):
            colour = image.pixelColor(x, y)
            wanted, total = rows[y + 1][x], total + 1
            near = zip((colour.red(), colour.green(), colour.blue()), wanted, strict=True)
            good += all(abs(a - b) < 10 for a, b in near)
    return good / total


class Drawn(FilmCpu):
    """Tells the plain drawing of the tests what it asks for."""

    @property
    def lines(self) -> int:
        return self.io[0x420C]


@pytest.mark.parametrize(
    ("number", "screens", "settings", "least"),
    (
        (those.CREDITS, 900, {}, 0.995), (those.WHALE_TO_MOON, 100, {}, 0.995),
        # The plain drawing takes what changes on every line one line too late.
        (those.WHALE_TO_MOON, 760, {}, 0.8), (those.PROLOGUE, 60, {"prologue_in": 0}, 0.995),
    ),
)  # fmt: skip
def test_drawn_like_the_console(rom, app, monkeypatch, number, screens, settings, least):
    monkeypatch.setattr(films, "FilmCpu", Drawn)
    cpu = begin(rom, number, **settings)
    cpu.go(frozenset(), cpu.NMI_EVERY * screens - cpu._since_nmi - 200)
    assert cpu.io[0x2100] & 15 == 15
    assert the_same(cpu, app) > least


def test_text_moves_below_the_edge_of_its_window(play):
    """The prologue moves its words in the middle of the screen."""
    rom_film = play(those.PROLOGUE, prologue_scroll=1, prologue_in=0)
    lines = rom_film.shots[250].scroll[2]
    assert len({lines[i : i + 4] for i in range(0, len(lines), 4)}) == 3
