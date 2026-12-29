"""The original cutscenes, as the editor has them, against the game's own programs for them."""

import original_game
import pytest
from cutscene_game import STEP_DONE, WAIT, play
from original_game import PROGRAMS, by_the_editor, by_the_game, other_pictures, unlike

from ff4workshop.model.cutscene import Angle
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.motion import camera_at
from ff4workshop.services.cutscenes.originals import original
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.cutscenes.zoom import MOST_FINE, zoom_of

pytestmark = pytest.mark.filterwarnings("error")
NUMBERS = 2, 6, 17, 20, 21, 37, 38, 41, 44, 59
"""Short ones without explosions, which are at random places."""
_LOOK = 0xCF
"""All but the layer. Objects are in front of everything, on each kind of map in its own way."""


@pytest.mark.parametrize("number", NUMBERS)
def test_an_original_looks_as_in_the_game(rom, number):
    scene = original(number)
    game, mine = by_the_game(rom, number), by_the_editor(rom, number)
    assert len(mine) == scene.length and abs(len(game) - len(mine)) <= 1
    _check_preview(rom, scene, mine)
    # The game calculates places in circles more roughly.
    near = 5 if scene.is_room else 2
    best = min(
        (_differences(game[late:], mine, near) for late in range(4)), key=lambda found: found[0]
    )
    share, other, dark, camera = best
    assert share < 0.03 and other < 0.05 and dark <= 2 and camera <= 1


def test_the_view_from_above_is_as_far_away_as_in_the_game(rom):
    """The game sets the size directly for this one, so it has no list for the lines."""
    scene, zoom = original(51), zoom_of(rom)
    data = original_game._rom(rom, 51, mine=False)
    at = PROGRAMS + 51 * 2
    cpu = play(data, int.from_bytes(data[at : at + 2], "little"))
    cpu.tap_a = True
    sizes: list[int] = []
    while True:
        cpu.step()
        assert cpu.go(frozenset([STEP_DONE, WAIT, original_game._WAIT_SHORT]), 4_000_000)
        if cpu.where().endswith(f"{original_game._LAST:04X}"):
            break
        size = cpu.turned[0x211B]
        assert size == cpu.turned[0x211E] or not sizes
        if not sizes or size != sizes[-1]:
            sizes.append(size)
    # The first one is from before it began.
    farthest = max(sizes)
    assert farthest == zoom.view(Angle.ABOVE, MOST_FINE).sizes[0] == 0x3C0
    for time, size in enumerate(sizes[1:85], 1):
        mine = zoom.view(Angle.ABOVE, camera_at(scene, time).fine).sizes[0]
        # Up to two screens later, as a step of the editor takes two. The game adds 8 on each.
        assert 0 <= size - mine <= 24, time


def _check_preview(rom, scene, mine: list) -> None:
    pictures = CutscenePictures(Session.new(rom, "Test"))
    for time, shot in enumerate(mine):
        wanted = [(p.x, p.y, p.tile, p.look & _LOOK, p.row) for p in pictures.parts(scene, time)]
        found = [(x, y, tile, look & _LOOK, row) for x, y, tile, look, row in shot.pieces]
        assert found == wanted, time


def _differences(game: list, mine: list, near: int) -> tuple[float, float, int, int]:
    """The share of parts at another place or of another picture, and screens unlike in the rest."""
    pairs = list(zip(game, mine, strict=False))
    parts = sum(len(one.parts) for one, _ in pairs)
    share = sum(unlike(one, two, near) for one, two in pairs) / max(parts, 1)
    other = other_pictures(*zip(*pairs, strict=True)) / max(parts, 1)
    dark = sum(abs(one.light - two.light) > 1 for one, two in pairs)
    first = pairs[0]
    # The original can count from another corner of the map.
    moved = [
        (one.scroll[i] - first[0].scroll[i]) - (two.scroll[i] - first[1].scroll[i])
        for one, two in pairs for i in (0, 1)
    ]  # fmt: skip
    return share, other, dark, sum(abs((way + 512) % 1024 - 512) > 2 for way in moved)
