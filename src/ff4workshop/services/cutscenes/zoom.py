"""How the camera of a cutscene looks at a world map.

The further away, the more the map lies on its back, as from an airship. For each line of the
screen, the game has a table with how large the map is there. (InitZoomHDMA, UpdateZoomHDMA)

The game itself has 16 levels, which jump when the camera goes away slowly. The player of cutscenes
has 16 steps in each level. It works out a table for two lines at a time, and does half of it on
each screen, so there is a new one on every second screen at most.
"""

from bisect import bisect_left
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property, lru_cache

from ff4workshop.rom.image import RomImage

LINES = 224
MIDDLE_X, MIDDLE_Y = 120, 119
"""The place on the screen that the map is turned and made smaller around."""
_FIRST_LINE = 1
"""The console never shows the first line of a background. Objects are where one expects them."""
CAMERA = 112
"""The tile in the middle of the screen begins this far from the left and from the top."""
NEAR_LEVELS, FAR_LEVELS = 16, 32
MAP_MIDDLE = 120 - CAMERA
"""And how far below the camera's place that is on the map."""
_TABLES = {False: 0xA73CE, True: 0xA74AE}
"""Where the ROM has the sizes, for an airship and for the Lunar Whale."""
STEPS = 16
"""How many steps there are from one level of the game to the next."""
MOST_FINE = NEAR_LEVELS * STEPS
"""How far away the camera can be, in these steps. It is the same for both views."""
_FULL = 0x100
"""A map that is as large as on foot."""
SPRITE_SIZE = 16


def most_zoom(far: bool) -> int:
    return FAR_LEVELS if far else NEAR_LEVELS


def fine(far: bool, zoom: int) -> int:
    """The steps of a zoom as the user sees it. The Lunar Whale counts to 32."""
    return zoom * MOST_FINE // most_zoom(far)


def as_the_game_can(wanted: Iterable[int]) -> Iterator[int]:
    """The step that is on each screen. The game shows a new one a screen after it is wanted."""
    shown = coming = None
    half_done = False
    for step in wanted:
        if shown is None:
            shown = coming = step
        elif half_done:
            shown, half_done = coming, False
        elif step != coming:
            coming, half_done = step, True
        yield shown


@dataclass(frozen=True, eq=False)
class View:
    """The view at one level."""

    sizes: tuple[int, ...]
    """For each line, how many places of the map are next to each other, in 1/256."""

    @cached_property
    def rows(self) -> tuple[int, ...]:
        """For each line, the row of the map, counted from the middle of the view."""
        return tuple(size * (line - MIDDLE_Y) >> 8 for line, size in enumerate(self.sizes))

    def to_screen(self, x: int, y: int) -> tuple[int, int]:
        """Where a place of the map is, counted from the middle of the view."""
        line = bisect_left(self.rows, y)
        if y < self.rows[0]:
            line = round((y - self.rows[0]) * _FULL / self.sizes[0])
        elif y > self.rows[-1]:
            line = LINES - 1 + round((y - self.rows[-1]) * _FULL / self.sizes[-1])
        size = self.sizes[min(max(line, 0), LINES - 1)]
        return round(x * _FULL / size) + MIDDLE_X, line

    def to_map(self, x: int, line: int) -> tuple[int, int]:
        """The place of the map at a place on the screen, counted from the middle of the view."""
        size = self.sizes[min(max(line, 0), LINES - 1)]
        return round(size * (x - MIDDLE_X) / _FULL), round(size * (line - MIDDLE_Y) / _FULL)


class Zoom:
    def __init__(self, rom: RomImage) -> None:
        self._rom = rom
        self._views: dict[tuple[bool, int], View] = {}

    def _slants(self, far: bool) -> bytes:
        """For each line from the first one, how much smaller the map gets there."""
        return self._rom.data[_TABLES[far] : _TABLES[far] + LINES]

    def view(self, far: bool, step: int) -> View:
        found = self._views.get((far, step))
        if found is None:
            sizes = []
            for line in range(_FIRST_LINE, _FIRST_LINE + LINES):
                # Two lines share a size. The last one is below the screen.
                slant = self._slants(far)[min(line, LINES - 1) & ~1]
                sizes.append((slant * step * 4 >> 8) + _FULL)
            found = self._views[far, step] = View(tuple(sizes))
        return found

    @cached_property
    def tables(self) -> bytes:
        """What the player needs for both views, for every second line, as words: the slant times
        256, and the sizes at 0, 4, 8, 12 and 16 levels. Two of these are next to each other."""
        result = b""
        for far in (False, True):
            slants = self._slants(far)[::2]
            words = [[slant << 8 for slant in slants]]
            words += [[_FULL + slant * quarter for slant in slants] for quarter in range(5)]
            for one, other in zip(words[::2], words[1::2], strict=True):
                for pair in zip(one, other, strict=True):
                    result += b"".join(word.to_bytes(2, "little") for word in pair)
        return result


@lru_cache(2)
def zoom_of(rom: RomImage) -> Zoom:
    return Zoom(rom)
