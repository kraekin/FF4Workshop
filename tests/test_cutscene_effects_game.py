"""What else a cutscene can do, in the game's own code: music, layers, buttons, and the party."""

import pytest
from cutscene_game import WAIT, Screen, moments, on_screen, play, with_scene
from drawn_screen import HEIGHT, WIDTH, drawn

from ff4workshop.model.cutscene import (
    GREEN,
    RED,
    ROOM,
    Actor,
    Angle,
    CameraKey,
    Cutscene,
    Effect,
    End,
    Key,
    Kind,
    Start,
    Turn,
    Way,
)
from ff4workshop.services.cutscenes.kinds import PARTY
from ff4workshop.services.cutscenes.motion import layer_at
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.export import build_rom

LENGTH, VILLAGE, STAND = 60, 1, 0
WALKS, LIES = 31, 35
HIDDEN = 0x16


def in_village(*effects: Effect, length: int = LENGTH) -> Cutscene:
    camera = (CameraKey(0, 8 * 16, 16 * 16),)
    return Cutscene(
        length, camera, ROOM, room=VILLAGE, start=Start.HERE, end=End.STAY, effects=effects
    )


def start(rom, scene: Cutscene) -> Screen:
    return play(bytes(build_rom(with_scene(rom, scene))))


def test_the_music_gets_quiet_and_loud_again(rom):
    scene = in_village(Effect(Kind.VOLUME, 5, 0, (0,)), Effect(Kind.VOLUME, 30, 0, (1,)))
    cpu, heard = start(rom, scene), {}
    for time in moments(cpu):
        for sound in cpu.sounds:
            heard[sound[0]] = time
        cpu.sounds.clear()
    assert heard == {0x87: 5, 0x89: 30}


def test_layer_2_moves_away_from_layer_1(rom):
    scene = in_village(Effect(Kind.LAYER, 10, 40, (0, 0, -64, 100, 1)))
    cpu, seen = start(rom, scene), 0
    for time in moments(cpu):
        view = layer_at(scene, time)
        if view is None:
            continue
        cpu.go(frozenset(), cpu.NMI_EVERY)
        moved = [cpu.turned[r] - cpu.turned[r + 2] for r in (0x210D, 0x210E)]
        assert [(one + 512) % 1024 - 512 for one in moved] in (
            [view.right, view.down],
            # The console may already have the next screen.
            [layer_at(scene, time + 1).right, layer_at(scene, time + 1).down],
        ), time
        assert cpu.io[0x212C] == HIDDEN or time == 10
        seen += 1
    assert seen > 20


def test_everything_waits_for_a_button(rom):
    ship = Actor(1, 4, (Key(0, 0, 40), Key(LENGTH - 1, 118, 40)))
    scene = Cutscene(
        LENGTH, (CameraKey(0, 1600, 1600),), actors=(ship,), effects=(Effect(Kind.BUTTON, 20),)
    )
    cpu = start(rom, scene)
    for time in moments(cpu):
        if time == 19:
            break
    for _ in range(30):
        cpu.step()
        assert cpu.go(frozenset([WAIT]), 4_000_000)
        assert cpu.time in (19, 20)
    before = on_screen(cpu.ram)
    for _ in range(5):
        cpu.step()
        assert cpu.go(frozenset([WAIT]), 4_000_000) and on_screen(cpu.ram) == before
    cpu.tap_a = True
    assert list(moments(cpu))[-1] >= LENGTH - 2


class Watched(Screen):
    """Remembers what the game does to the colour of the map."""

    def _write_io(self, low: int, value: int) -> None:
        if low == 0x2132:
            self.__dict__.setdefault("tints", []).append(value)
        super()._write_io(low, value)


def test_a_colour_that_changes_never_goes_away_for_a_moment(rom, monkeypatch):
    """Even a few lines without it can be seen. The game draws while it does all this."""
    monkeypatch.setattr("cutscene_game.Screen", Watched)
    cpu = start(rom, in_village(Effect(Kind.TINT, 5, 50, (RED | GREEN, 4, 28, 0))))
    cpu.tints = []
    for time in moments(cpu):
        if time == 50:
            break
    strengths = [value & 31 for value in cpu.tints if value & (RED | GREEN)]
    assert len(set(strengths)) > 10 and strengths == sorted(strengths)
    # Before each one, the last colour is taken out, which has none in any case.
    assert set(cpu.tints) - {value for value in cpu.tints if value & 31} <= {0x80}


def other_pixels(cpu, frame) -> int:
    game, other = drawn(cpu), 0
    for y in range(HEIGHT - 1):
        shown = [frame.colours[i] for i in frame.pixels[y * WIDTH : (y + 1) * WIDTH]]
        for a, b in zip(game[y + 1], shown, strict=True):
            other += max(abs(p - q) for p, q in zip(a, b, strict=True)) > 9
    return other


@pytest.mark.parametrize("angle", Angle)
def test_the_party_walks_in_every_view(rom, angle):
    """Its colours are those of Cecil, who is alone when a game begins."""
    x, y = 44 * 16, 40 * 16
    walk = Actor(
        WALKS, PARTY, (Key(0, x, y), Key(30, x + 30, y), Key(50, x + 30, y - 20)), on_ground=True
    )
    lies = Actor(LIES, PARTY, (Key(0, 60, 60, Way.WAIT, Turn.DOWN),))
    scene = Cutscene(
        LENGTH, (CameraKey(0, x, y, 0), CameraKey(50, x, y, 14)), 1, angle, actors=(walk, lies)
    )
    session = with_scene(rom, scene)
    pictures, cpu = CutscenePictures(session), play(bytes(build_rom(session)))
    for time in moments(cpu):
        if time in (20, 45, 56):
            count = cpu.ram[0x67A]
            while cpu.ram[0x67A] == count:
                cpu.go(frozenset(), 400)
            assert other_pixels(cpu, pictures.draw(scene, time)) < 60, time
