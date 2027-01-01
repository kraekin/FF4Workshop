"""Playing battle animations with the game's own code.

A battle is started in the simulator, as a test would start it in an emulator, and kept. For
each animation, the battle is put back as it was, told what happens, and asked to show it. So
the preview has everything that the program adds, such as called monsters and weapons.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace

from ff4workshop.errors import SimulationError
from ff4workshop.rom.address import to_offset
from ff4workshop.services.animations.screen import Camera, Shot
from ff4workshop.services.export import rom_size
from ff4workshop.services.testing import Options, Testing
from ff4workshop.simulator.cpu import Cpu
from ff4workshop.simulator.fast import FastCpu
from ff4workshop.simulator.instructions import M

_BATTLE = 0
_PARTY = 5
_SOUND = (0x048000, 0x048004, 0x13FF12)
_WAITING = 0x0385D9
"""The battle's main loop, when all of the battle is on the screen. (BattleMain)"""
_GRAPHICS = 0x028003
"""Shows something in a battle. Number 5 follows a list of what happened. (ExecBtlGfx)"""
_NEXT_SCREEN = 0x028521
"""Waits until the next screen has been drawn. (WaitVblank)"""
_DRAWN = 0x1811
"""The game sets this to 0 when a screen has been drawn."""
_BACK = 0x7FF0
"""The game never uses this address, so it tells that a routine is over."""
_PLACES = frozenset((_NEXT_SCREEN, _BACK))
_SHOW_FRAME, _SCRIPT_ENDS = 0x02F8A7, 0x02F8F0
"""In the routine that follows a script of steps. (ExecAnimScript)"""
_LOAD_FRAME = 0x02FD28
"""Makes sprites of the picture that the script has asked for. (LoadAnimFrame)"""
_CODE = {
    _LOAD_FRAME: "ADD0F2C907F00DC901",
    _NEXT_SCREEN: "AD1118D0FB", _SHOW_FRAME: "297F8D48F2", _SCRIPT_ENDS: "7B8D2EF48DC7EF",
}  # fmt: skip
"""What is there in the clean ROM."""
_SCRIPT_PLACE, _SCRIPT_BANK = 0xF27C, 0xF280
_HEAD = 2
"""The bytes of a script before its first step."""
_LOAD_POINTER = 0x02F6CA
"""Where the game reads the place of a script. The expanded ROM reads it from elsewhere."""
_HAPPENED, _ATTACKER, _TARGETS = 0x33C2, 0x34C2, 0x34C4
_LIST_SIZE = 256
_HANDS, _HAND_SIZE = 0x32DB, 4
_END, _FIGHT, _ITEM, _CALL = 0xFF, 0xC0, 0xC1, 0xC4
_MONSTERS = 0x80
_HITS, _FLAGS, _HIT = 8, 0x34C7, 0x80
"""How often a weapon hits. Arrows, stars and harps show each hit."""
_LOOKS, _COLOURS_OF = 0xF235, 0xF0A3
"""Whose picture and colours each of the party has."""
_COLOURS, _FIRST_MEMBER = 0xED50, 9
_MEMBER_SIZE, _ROW_SIZE = 0x800, 32
_NAMES, _NAME_SIZE = 0x1500, 6
_NAME_OF = (0, 1, 2, 3, 4, 5, 6, 7, 8, 0, 9, 2, 10, 11)
"""Which name belongs to each picture. Cecil and Rydia have two pictures."""
_LONGEST = 3000
"""Screens. The longest animation of the game takes about 600."""
_BETWEEN_LOOKS, _LONGEST_START = 5_000, 30_000_000
"""Instructions between two looks at whether it should stop, and for starting a battle."""
_FEW_STEPS = 400_000
"""Instructions between two screens. The game never needs more than 120,000."""

_KEPT = ("ram", "sram", "io", "vram", "colours", "sprites")
_REGISTERS = ("a", "x", "y", "d", "db", "s", "p", "e", "pb", "pc", "_since_nmi", "_line_done")

LIVE = frozenset((
    "attackGraphicsProperties", "attackAnimationScript", "moreAnimationScripts",
    "attackAnimationFrame", "moreAnimationFrames", "attackSoundEffect", "itemSpellAnimation",
    "weaponAnimationProperties", "attackGraphics", "attackTilemap", "attackPalette",
    "weaponPictures", "magicPictures", "weaponPictureKinds", "magicPictureKinds",
    "effectColourKinds", "weaponGraphics", "summonPalettes", "summonGraphicsMap",
    "summonGraphicsAddress",
))  # fmt: skip
"""Tables that a running battle reads when it shows something. After any other change, the
battle has to be started again."""
_SILENT = frozenset((
    "songScripts", "songSamples", "songNames", "soundEffectScripts", "soundEffectPointers",
    "weaponPictureNames", "magicPictureNames", "effectColourNames",
    "soundNames", "sampleNames", "brrSamples", "moreSamples", "moreSampleSettings",
))  # fmt: skip
"""Tables that nothing on the screen depends on: names, and the sound chip is left out."""
_ASKS, _EFFECT = 0x1E00, 2
"""Where the game says what the sound program should do, and the number for a sound effect.
The sound and its side come after it. (ExecSound_ext)"""


@dataclass(frozen=True)
class Scene:
    """Something that happens in a battle."""

    script: bytes
    """What to show: a command, an attack, or both."""
    from_monster: bool = False
    at_monsters: bool = True
    everyone: bool = False
    hands: tuple[int, int] | None = None
    """The items in the right and in the left hand."""
    who: int | None = None
    """Who of the characters does it, by the number of their picture."""

    @classmethod
    def attack(cls, number: int, *, casting: int | None = None, **more) -> "Scene":
        return cls(bytes((number,) if casting is None else (casting, number)), **more)

    @classmethod
    def item(cls, item: int, **more) -> "Scene":
        return cls(bytes((_ITEM, item)), **more)

    @classmethod
    def weapon(cls, right: int, left: int = 0, who: int | None = None) -> "Scene":
        return cls(bytes((_FIGHT,)), hands=(right, left), who=who)


class Stage:
    def __init__(self, testing: Testing, kind: type[Cpu] = FastCpu) -> None:
        self._testing, self._kind = testing, kind
        self.session = testing.session
        self._cpu: Cpu | None = None
        self._half: Cpu | None = None
        """A battle that had to stop before it had started. It goes on from there."""
        self._kept: dict = {}
        self._made_for: dict = {}
        self._rom = b""
        self._people: tuple = ()
        self._rom_of: dict = {}
        """What was edited in the project when the ROM was built."""

    # Getting ready

    def build(self) -> tuple[bytes, bool]:
        """The ROM as it is now, and whether the battle has to be started again.

        Nothing else may change the project meanwhile. The rest can run beside the window.
        """
        session = self.session
        self._people = session.entries("characterGraphics"), session.entries("characterPalette")
        edited = {key: session.entries(key) for key in session.changed_tables()}
        edited["size"] = rom_size(session)
        now = {key: one for key, one in edited.items() if key not in LIVE | _SILENT}
        again = self._cpu is None or now != self._made_for
        if again:
            if now != self._made_for:
                self._half = None
            self._cpu = None
            self._made_for = now
        if self._rom and edited == self._rom_of:
            return self._rom, again
        # Getting to a point takes a while, so only look until the party is full.
        points = reversed(self._testing.story.points)
        full = next(p for p in points if len(self._testing.party_at(p)) == _PARTY)
        self._rom = self._testing.battle(Options(full, strong_party=True), _BATTLE)
        self._rom_of = edited
        return self._rom, again

    def _start(self, rom: bytes, stop: Callable[[], bool]) -> bool:
        cpu, self._half = self._half, None
        if cpu is None:
            cpu = self._kind(rom)
            cpu.hooks.update(dict.fromkeys(_SOUND, _skip))
        else:
            cpu.change_rom(rom)
        for address, code in _CODE.items():
            if bytes(cpu.read(address + i) for i in range(len(code) // 2)) != bytes.fromhex(code):
                raise SimulationError("The game's code for animations is not what it should be")
        while not cpu.go(frozenset((_WAITING,)), _BETWEEN_LOOKS):
            if stop():
                self._half = cpu
                return False
            if cpu.count > _LONGEST_START:
                raise SimulationError("The battle does not start")
        self._kept = {name: bytes(getattr(cpu, name)) for name in _KEPT}
        self._kept |= {name: getattr(cpu, name) for name in _REGISTERS}
        self._kept["fixed_colour"] = list(cpu.fixed_colour)
        self._cpu = cpu
        return True

    def _put_back(self, rom: bytes) -> Cpu:
        cpu = self._cpu
        for name in _KEPT:
            getattr(cpu, name)[:] = self._kept[name]
        for name in _REGISTERS:
            setattr(cpu, name, self._kept[name])
        cpu.fixed_colour = list(self._kept["fixed_colour"])
        cpu.changed_video.update(range(32))
        cpu.change_rom(rom)
        return cpu

    # Playing

    def play(
        self, rom: bytes, scene: Scene, stop: Callable[[], bool] = lambda: False
    ) -> Iterator[Shot]:
        """Every screen of the animation, one after another."""
        if self._cpu is None and not self._start(rom, stop):
            return
        cpu = self._put_back(rom)
        self._tell(cpu, scene)
        camera, wanted, shown = Camera(), [None], [None]
        sounds: list[tuple[int, int]] = []

        def hear(cpu: Cpu) -> None:
            if cpu.ram[_ASKS] == _EFFECT:
                sounds.append((cpu.ram[_ASKS + 1], cpu.ram[_ASKS + 2]))
            _skip(cpu)

        for address in _SOUND:
            cpu.hooks[address] = hear

        def note(cpu: Cpu) -> None:
            ram = cpu.ram
            place = (ram[_SCRIPT_BANK] & 0x7F) << 15
            at = ram[_SCRIPT_PLACE] | ram[_SCRIPT_PLACE + 1] << 8
            wanted[0] = (place | at & 0x7FFF) - _HEAD, (cpu.y & 0xFF) + _HEAD

        cpu.hooks[_SHOW_FRAME] = note
        cpu.hooks[_LOAD_FRAME] = lambda cpu: shown.__setitem__(0, wanted[0])
        cpu.hooks[_SCRIPT_ENDS] = lambda cpu: shown.__setitem__(0, None)
        cpu.push(0)
        cpu.push(_BACK - 1, 2)
        cpu.pb, cpu.pc = _GRAPHICS >> 16, _GRAPHICS & 0xFFFF
        before = None
        for _ in range(_LONGEST):
            if not _finish(cpu, stop) or stop():
                return
            shot = camera.take(cpu, before)
            yield replace(shot, sounds=tuple(sounds)) if sounds else shot
            sounds.clear()
            # What the program prepares now is on the next screen.
            before = shown[0]
            cpu.finish_screen()
            cpu.step()
        raise SimulationError("The animation does not end")

    def _tell(self, cpu: Cpu, scene: Scene) -> None:
        """Put what happens where the battle keeps it for its graphics."""
        ram = cpu.ram
        script = scene.script + bytes((_END,))
        ram[_HAPPENED : _HAPPENED + _LIST_SIZE] = script.ljust(_LIST_SIZE, b"\xff")
        ram[_ATTACKER : _ATTACKER + 0x12] = bytes(0x12)
        monsters = [i for i in range(8) if ram[0x29A5 + i] != 0xFF]
        there = monsters if scene.at_monsters else range(_PARTY)
        chosen = there if scene.everyone else list(there)[:1]
        who = monsters[0] if scene.from_monster else self._member(cpu, scene.who)
        ram[_ATTACKER] = _MONSTERS if scene.from_monster else 0
        ram[_ATTACKER + 1] = who
        ram[_TARGETS] = _MONSTERS if scene.at_monsters else 0
        ram[_TARGETS + 1] = sum(0x80 >> i for i in chosen)
        ram[0x34C8] = 1
        if scene.hands:
            ram[_FLAGS], ram[_FLAGS + 1] = _HIT, _HITS
            for hand, item in enumerate(scene.hands):
                ram[_HANDS + who * _HAND_SIZE * 2 + hand * _HAND_SIZE] = item
        cpu.a, cpu.x, cpu.y, cpu.d, cpu.db = 5, 0, 0, 0, 0x7E
        cpu.p = M

    def _member(self, cpu: Cpu, wanted: int | None) -> int:
        """Who of the party does it. Someone who is not there takes the place of the first."""
        ram, first = cpu.ram, _first_ready(cpu.ram)
        there = [i for i in range(first, _PARTY) if ram[0x29C5 + i] != 0xFF]
        if wanted is None:
            return first
        if here := [i for i in there if ram[_LOOKS + i] == wanted]:
            return here[0]
        pictures, colours = self._people
        _rename(cpu, _NAME_OF[ram[_LOOKS + first]], _NAME_OF[wanted])
        ram[_LOOKS + first] = ram[_COLOURS_OF + first] = wanted
        at = first * _MEMBER_SIZE
        cpu.vram[at : at + _MEMBER_SIZE] = pictures[wanted]
        row = (_FIRST_MEMBER + first) * _ROW_SIZE
        for place, start in (ram, _COLOURS), (cpu.colours, 0):
            place[start + row : start + row + _ROW_SIZE] = colours[wanted]
        return first


def _rename(cpu: Cpu, old: int, new: int) -> None:
    """Write another name in the window. It is there as tiles, each with a byte for its look."""
    before, after = (bytes(cpu.ram[_NAMES + who * _NAME_SIZE :][:_NAME_SIZE]) for who in (old, new))
    tiles = re.compile(b".".join(re.escape(bytes((tile,))) for tile in before), re.DOTALL)
    for memory in (cpu.ram, cpu.vram):
        for found in list(tiles.finditer(bytes(memory))):
            memory[found.start() : found.end() : 2] = after


def _finish(cpu: Cpu, stop: Callable[[], bool]) -> bool:
    """Run until the next screen is ready. False if the animation is over instead."""
    end = cpu.count + _FEW_STEPS
    while cpu.count < end:
        if not cpu.go(_PLACES, _BETWEEN_LOOKS):
            if stop():
                return False
        elif cpu.pc == _BACK:
            return False
        elif cpu.ram[_DRAWN]:
            return True
        else:
            cpu.step()
    raise SimulationError(f"The animation does not go on, at {cpu.where()}")


def script_start(rom: bytes, script: int) -> int:
    """Where a script is in a ROM, to know it again in the shots."""
    table = int.from_bytes(rom[(at := to_offset(_LOAD_POINTER) + 1) : at + 3], "little")
    at = to_offset(table) + script * 2
    return to_offset(table & 0xFF0000 | rom[at] | rom[at + 1] << 8)


def _first_ready(ram: bytearray) -> int:
    return next(i for i in range(_PARTY) if ram[0x29C5 + i] != 0xFF)


def _skip(cpu: Cpu) -> None:
    """Do nothing in a routine that another bank called."""
    cpu.pc = cpu.pull(2) + 1 & 0xFFFF
    cpu.pb = cpu.pull()
