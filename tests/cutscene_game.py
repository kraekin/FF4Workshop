"""Plays cutscenes in the game's own code, and makes random ones to compare with the preview."""

import random

from cpu import Cpu

from ff4workshop.codecs.cutscene import pack_cutscene
from ff4workshop.model.cutscene import (
    ROOM,
    SCREENS,
    WHOLE,
    Actor,
    Angle,
    CameraKey,
    Cutscene,
    Effect,
    Key,
    Kind,
    Turn,
    Way,
)
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.kinds import object_kinds
from ff4workshop.services.cutscenes.zoom import most_zoom
from ff4workshop.services.event_editing import event_place

FIRST = 65
PLAYER, VARIABLES, OBJECTS = 0xA08300, 0x1B200, 0x1B000
CHOOSE = 0xC17F
"""Where the game chooses between a new cutscene and an original one."""
WAIT, STEP_DONE = 0x8F0F, 0xE0D3
"""Where the game waits for the next screen, and where a step of an event is over."""
TOWN = bytes.fromhex("FE01101400")
WORLDS = 4096, 4096, 1024


class Screen(Cpu):
    """Also remembers what the picture of the map is turned and moved by."""

    def __init__(self, rom: bytes) -> None:
        self.turned = {
            **dict.fromkeys(range(0x210D, 0x2113), 0),
            **dict.fromkeys(range(0x211B, 0x2121), 0),
        }
        self.latch = self.lines = 0
        self.sounds: list[bytes] = []
        super().__init__(rom)
        for sound in (0x048000, 0x048004):
            self.hooks[sound] = Screen._sound

    def _sound(self) -> None:
        self.sounds.append(bytes(self.ram[0x1E00:0x1E04]))
        self._rtl("-", 0)

    def _write_io(self, low: int, value: int) -> None:
        if low in self.turned:
            self.turned[low], self.latch = value << 8 | self.latch, value
        elif low == 0x420C and value:
            self.lines = value
        super()._write_io(low, value)

    def word(self, at: int) -> int:
        return int.from_bytes(self.ram[at : at + 2], "little", signed=True)

    @property
    def time(self) -> int:
        """Which moment of the cutscene the game has just prepared."""
        return self.word(VARIABLES + 0x14) - 1

    @property
    def is_over(self) -> bool:
        return bool(self.ram[VARIABLES + 0x19])


def with_scene(rom, scene: Cutscene, before: bytes = TOWN, after: bytes = b"") -> Session:
    """A project in which a new game plays a cutscene."""
    session = Session.new(rom, "Test")
    session.set_expanded(True)
    table, index = event_place(16)
    with session.step("Test"):
        session.separate(table, index)
        session.set_entry(table, index, before + bytes((0xFD, FIRST)) + after + b"\xff")
        session.set_entry("cutscenes", FIRST, pack_cutscene(scene))
    return session


def play(rom: bytes, start: int = PLAYER) -> Screen:
    """Begin a new game, and stop where the first cutscene begins."""
    cpu = Screen(rom)
    menu = int.from_bytes(rom[0x41:0x44], "little")

    def new_game(cpu) -> None:
        cpu.ram[0x17FB] = cpu.a = 0
        cpu._rtl("-", 0)

    cpu.hooks[menu] = new_game
    cpu.tap_a = True
    assert cpu.go(frozenset([start]), 80_000_000), cpu.where()
    cpu.tap_a = False
    cpu.sounds.clear()
    return cpu


def begin(rom: bytes, start: int = PLAYER) -> Screen:
    """Start a ROM that the editor made for a test, which begins by itself."""
    cpu = Screen(rom)
    assert cpu.go(frozenset([start]), 80_000_000), cpu.where()
    cpu.sounds.clear()
    return cpu


def moments(cpu: Screen):
    """Go through a cutscene, one screen at a time."""
    last = -1
    while True:
        cpu.step()
        assert cpu.go(frozenset([STEP_DONE, WAIT]), 4_000_000), cpu.where()
        if cpu.where().endswith(f"{STEP_DONE:04X}") or cpu.is_over:
            return
        ready = cpu.ram[0x6D3] == 1 or cpu.ram[VARIABLES + 0x16] == ROOM
        if ready and cpu.time != last and cpu.time >= 0:
            last = cpu.time
            yield last


def on_screen(ram, sprites: int = 128) -> list[tuple[int, int, int, int, int]]:
    """All parts of objects, the first one in front."""
    found = []
    for i in range(sprites):
        x, y, tile, look = ram[0x300 + i * 4 : 0x304 + i * 4]
        more = ram[0x500 + i // 4] >> (i % 4 * 2) & 3
        if y != 0xF0 and not (more & 1 and x == 240):
            x -= 256 * (more & 1)
            y -= 256 * (y >= 224)
            found.append((x, y, tile, look & 0xF1 | more & 2, look >> 1 & 7))
    return found


def random_scene(seed: int, longest: int = 220) -> Cutscene:
    """Objects, camera and effects that go anywhere. Every world and view gets its turn."""
    r = random.Random(seed)
    world, angle = seed % 3, Angle(seed // 3 % 3)
    size, length, most = WORLDS[world], r.randint(100, longest), most_zoom(angle)
    camera_ways = Way.STEADY, Way.SOFT

    def times(count: int) -> list[int]:
        return sorted(r.sample(range(1, length), count))

    x, y = r.randrange(size), r.randrange(size)
    camera = [CameraKey(0, x, y, r.randint(0, most), r.choice(camera_ways))]
    for time in times(r.randint(0, 4)):
        far_at_most = (time - camera[-1].time) * 4
        x += r.randint(-far_at_most, far_at_most)
        y += r.randint(-far_at_most, far_at_most)
        camera.append(CameraKey(time, x, y, r.randint(0, most), r.choice(camera_ways)))
    kinds = [kind for kind in object_kinds().values() if kind.colours in (4, 5, 6, 7, 33, 31)]
    actors = []
    for _ in range(r.randint(1, 14)):
        kind, on_ground = r.choice(kinds), r.random() < 0.4
        keys: list[Key] = []
        for time in (r.choice((0, r.randint(0, length - 1))), *times(r.randint(0, 4))):
            if keys and time <= keys[-1].time:
                continue
            place = (
                (x + r.randint(-200, 200), y + r.randint(-200, 200))
                if on_ground
                else (r.randint(-60, 300), r.randint(-60, 260))
            )
            keys.append(Key(time, *place, r.choice(list(Way)), r.choice(list(Turn))))
        until = r.choice((WHOLE, keys[0].time + r.randint(1, 200)))
        shadow = r.choice((0, 0, 4, 16))
        actors.append(Actor(kind.number, kind.colours, tuple(keys), until, on_ground, shadow))
    effects = [Effect(Kind.FADE_IN, 0, r.randint(0, 60))] if r.random() < 0.5 else []
    for time in times(3):
        kind = r.choice((Kind.FADE_OUT, Kind.FADE_IN, Kind.SHAKE, Kind.FLASH))
        effects.append(Effect(kind, time, r.randint(0, 60)))
    if seed % 2:
        blast = (r.randint(20, 230), r.randint(20, 200), r.randint(1, 8))
        looks = (r.randint(0, 3), r.randint(0, 3), r.randint(0, 1), 0)
        start = r.randint(0, length - SCREENS)
        effects.append(Effect(Kind.EXPLOSIONS, start, r.randint(20, 200), (*blast, *looks)))
    return Cutscene(
        length, tuple(camera), world, angle, tuple(actors), tuple(effects), map_song=bool(seed & 8)
    )
