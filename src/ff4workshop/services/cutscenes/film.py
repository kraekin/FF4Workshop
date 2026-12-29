"""Playing the cutscenes that are programs with the game's own code.

A test ROM is started in the simulator, which goes on until the cutscene begins. From there
every screen is kept. So the preview shows exactly what the changed program does.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from ff4workshop.errors import SimulationError
from ff4workshop.services.animations.screen import HEIGHT, Camera, Shot, by_line
from ff4workshop.services.animations.turned import Turned
from ff4workshop.services.cutscenes.showing import Showing
from ff4workshop.simulator.console import signed
from ff4workshop.simulator.fast import FastCpu

_PROGRAMS = 0x4195
"""Where the ROM has the addresses of the cutscenes, two bytes for each."""
_STEP_DONE = 0xE0D3
"""Where a step of an event is over."""
_SOUND = 0x048000, 0x048004
_ORDER = 0x1E00
_SONG = 1
_SCREEN = 0xFFEA
_SCROLL, _MATRIX = range(0x210D, 0x2113), range(0x211B, 0x2121)
_BETWEEN_LOOKS, _LONGEST_START = 5_000, 40_000_000
"""Instructions between two looks at whether it should stop, and until the cutscene begins."""
_LONGEST = 30_000
"""Screens. The credits have about 11,000."""
_READING = 300
"""Screens that it goes on when it waits for a button, or when nothing more happens."""


@dataclass(frozen=True)
class Heard:
    """An order for the sound program: its four bytes, and at which screen it came."""

    screen: int
    order: bytes


class FilmCpu(FastCpu):
    """Also remembers what the hardware forgets, and says when a screen is over."""

    NMI_EVERY = 10_700
    """Instructions in one screen, counted for the end credits. Only they need several screens for
    a step, so only their speed depends on it. The engine notes say how it was counted."""

    def __init__(self, rom: bytes) -> None:
        self.turned = dict.fromkeys((*_SCROLL, *_MATRIX), 0)
        self._half = 0
        self.parts: list[tuple[int, tuple[int, ...]]] = []
        """The first line of each part of the screen that is scrolled by itself, and to where."""
        self.screen_over: Callable[[], None] | None = None
        super().__init__(rom)

    def _write_io(self, low: int, value: int) -> None:
        if low in self.turned:
            self.turned[low], self._half = value << 8 | self._half, value
        super()._write_io(low, value)

    def _interrupt(self, vector: int) -> None:
        if vector == _SCREEN:
            self.parts.clear()
        else:
            # Texts only scroll in their window, so the game moves the layer when that begins.
            line = min(self.io[0x4209] | (self.io[0x420A] & 1) << 8, HEIGHT)
            self.parts.append((line, self.scrolled()))
        super()._interrupt(vector)

    def scrolled(self) -> tuple[int, ...]:
        return tuple([self.turned[at] & 0x3FF for at in _SCROLL])

    def step(self) -> None:
        if self.screen_over and self._since_nmi + 1 >= self.NMI_EVERY:
            self.screen_over()
        super().step()


class Film:
    """What a cutscene shows. The shots come one after another while it is recorded."""

    def __init__(self) -> None:
        self.shots: list[Shot] = []
        self.sounds: list[Heard] = []
        self.done = False

    @property
    def length(self) -> int:
        return len(self.shots)


def record(film: Film, rom: bytes, number: int, showing: Showing, stop: Callable[[], bool]) -> None:
    """Play a cutscene from beginning to end. For one that takes a moment, show what it left."""
    cpu = _begin(rom, number, showing, stop)
    if cpu is None:
        return
    camera, ended = _FilmCamera(), [_LONGEST]

    def heard(cpu: FilmCpu) -> None:
        order = bytes(cpu.ram[_ORDER : _ORDER + 4])
        film.sounds.append(Heard(len(film.shots), order))
        if showing.ends_with_song and order[0] == _SONG:
            ended[0] = len(film.shots) + _READING
        _skip(cpu)

    cpu.hooks.update(dict.fromkeys(_SOUND, heard))
    if not showing.is_moment:
        cpu.screen_over = lambda: film.shots.append(camera.take(cpu))
    places = frozenset((_STEP_DONE,))
    while len(film.shots) < ended[0]:
        if cpu.go(places, _BETWEEN_LOOKS):
            break
        if stop():
            return
        if showing.waits_for_button and len(film.shots) >= _READING:
            cpu.tap_a = True
    else:
        if ended[0] == _LONGEST:
            raise SimulationError("It does not end")
    if showing.is_moment:
        # Only the picture after it counts.
        end = cpu.count + showing.is_moment * cpu.NMI_EVERY
        while cpu.count < end:
            cpu.go(frozenset(), _BETWEEN_LOOKS)
            if stop():
                return
        film.shots.append(camera.take(cpu))
    film.done = True


def _begin(rom: bytes, number: int, showing: Showing, stop: Callable[[], bool]) -> FilmCpu | None:
    cpu = FilmCpu(rom)
    cpu.hooks.update(dict.fromkeys(_SOUND, _skip))
    start = frozenset((int.from_bytes(rom[(at := _PROGRAMS + number * 2) : at + 2], "little"),))
    while not cpu.go(start, _BETWEEN_LOOKS):
        if stop():
            return None
        if cpu.count > _LONGEST_START:
            raise SimulationError("The cutscene does not begin")
    for at, value in showing.memory:
        cpu.ram[at] = value
    return cpu


def _skip(cpu: FilmCpu) -> None:
    """Do nothing in a routine that another bank called."""
    cpu.pc = cpu.pull(2) + 1 & 0xFFFF
    cpu.pb = cpu.pull()


class _FilmCamera(Camera):
    """Rooms, worlds and space use the hardware in more ways than battles do."""

    def __init__(self) -> None:
        super().__init__()
        self._known: dict[bytes, bytes] = {}
        """Shots share what stays the same, because there are thousands of them."""

    def take(self, cpu: FilmCpu, step: tuple[int, int] | None = None) -> Shot:
        shot = super().take(cpu, step)
        now, running, io = cpu.turned, cpu.io[0x420C], cpu.io
        window = bytes(io[0x2126:0x2128]) * HEIGHT
        matrix = b"".join((now[at] & 0xFFFF).to_bytes(2, "little") for at in _MATRIX[:4]) * HEIGHT
        turned = io[0x2105] & 7 == 7
        for channel in range(8):
            target = 0x2100 + io[0x4301 + channel * 16]
            if not running >> channel & 1:
                continue
            if target == 0x2126:
                window = by_line(cpu, channel, 2)
            elif target in _MATRIX[:4] and turned:
                size = 4 if io[0x4300 + channel * 16] & 7 == 3 else 2
                matrix = _with_lines(matrix, by_line(cpu, channel, size), size,
                                     (target - _MATRIX[0]) * 2)  # fmt: skip
        places = _scroll_by_line((*cpu.parts, (HEIGHT, cpu.scrolled())))
        ground = None
        if turned:
            middle, scrolled = (
                (signed(now[at] & 0x1FFF, 13), signed(now[at + 1] & 0x1FFF, 13))
                for at in (0x211F, 0x210D)
            )
            ground = Turned(self._same(matrix), middle, scrolled, io[0x211A] >> 6)
        return replace(
            shot, scroll=tuple(map(self._same, places)), turned=ground,
            window=self._same(window), mixing=self._same(bytes(HEIGHT)),
            colours=self._same(shot.colours), sprites=self._same(shot.sprites),
        )  # fmt: skip

    def _same(self, data: bytes) -> bytes:
        return self._known.setdefault(data, data)


def _scroll_by_line(parts: tuple[tuple[int, tuple[int, ...]], ...]) -> list[bytes]:
    """Where the three layers are on every line. Each part ends at a line."""
    result, top = [b"", b"", b""], 0
    for end, places in parts:
        for layer in range(3):
            line = b"".join(at.to_bytes(2, "little") for at in places[layer * 2 : layer * 2 + 2])
            result[layer] += line * (end - top)
        top = max(top, end)
    return result


def _with_lines(matrix: bytes, lines: bytes, size: int, at: int) -> bytes:
    """Put what changes on every line between what stays."""
    result = bytearray(matrix)
    for byte in range(size):
        result[at + byte :: 8] = lines[byte::size]
    return bytes(result)
