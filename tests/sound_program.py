"""The game's own sound program, running in the simulator."""

from spc700 import Spc700

from ff4workshop.codecs.song import SONG_START

_LOOP_END = 0x08EC


def load(rom: bytes, memory: bytes) -> Spc700:
    """Start the program with a memory that already has everything else."""
    ram = bytearray(memory)
    size = int.from_bytes(rom[0x20683:0x20685], "little")
    target = int.from_bytes(rom[0x20685:0x20687], "little")
    ram[target : target + size] = rom[0x20687 : 0x20687 + size]
    chip = Spc700(ram, target)
    chip.run_to(_LOOP_END)
    return chip


def play_song(chip: Spc700) -> None:
    """The first bytes again, and no instruments, as all of them are in the memory."""
    ram = chip.ram
    chip.send([
        (1, 0, ram[SONG_START], 0),
        (0, 0xFF, 0, 0),
        (3, 0, ram[0x1F00], ram[0x1F01]),
        (0, 0, ram[0xFF40], 0),
        (4, 0, ram[0xFF41], 0),
        (0, 0, 0, 0),
    ])  # fmt: skip


def play_effect(chip: Spc700, number: int, pan: int = 0x80) -> None:
    chip.send([(2, number, pan, 0), (0, number, pan, 0)])


def step(chip: Spc700) -> None:
    chip.run_to(_LOOP_END)
