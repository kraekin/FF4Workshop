"""Scenes of the test sheet, played with buttons in the game's own code."""

import pytest
from cpu import Cpu
from test_events_game import SWITCHES, new_person
from test_testing import MAIN_LOOP

from ff4workshop.model.scripts import ENDLESS_SOUNDS, SONGS
from ff4workshop.project.session import Session
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.test_sheet import build, load_sheets
from ff4workshop.services.testing import Testing

A, B, UP, LEFT = 0x80, 0x8000, 0x800, 0x200
BESIDE = (15, 26)
"""Right next to the new person."""


class Player(Cpu):
    """Walks to the new person, and talks to them again and again."""

    def __init__(self, rom: bytes, answers: list[int]) -> None:
        super().__init__(rom)
        self.answers = answers
        self.held = self.asked = self.asks = 0
        self.asking = False
        self.sounds: list[tuple[int, int]] = []
        self.lines: list[int] = []
        # stz $DC and lda $8C, sta $DB: the start and the end of a question.
        end = rom.find(bytes.fromhex("A58C85DBC6DC"))
        self.hooks[0x8000 + rom.rfind(bytes.fromhex("64DC20"), 0, end)] = Player._ask
        self.hooks[0x8000 + end] = Player._answered
        for sound in (0x048000, 0x048004):
            self.hooks[sound] = Player._sound

    def _ask(self) -> None:
        self.asking, self.asks = True, self.asks + 1

    def _answered(self) -> None:
        self.asking, self.asked = False, self.asked + 1

    def _sound(self) -> None:
        command, number = self.ram[0x1E00], self.ram[0x1E01]
        if command == 1:
            assert number < SONGS, "This music does not exist, and the game freezes"
        self.sounds.append((command, number))
        self._rtl("-", 0)

    def read(self, address: int) -> int:
        if address & 0xFFFF in (0x4218, 0x4219) and address >> 16 not in (0x7E, 0x7F):
            return self.held >> 8 if address & 1 else self.held & 0xFF
        return super().read(address)

    def play(self) -> bool:
        frame = self.count // self.NMI_EVERY
        tap, (x, y) = frame % 8 < 3, (self.ram[0x1706], self.ram[0x1707])
        if self.asking:
            self.held = self.answers[min(self.asked, len(self.answers) - 1)] if tap else 0
        elif (x, y) != BESIDE:
            self.held = UP if y > BESIDE[1] else LEFT
        else:
            self.held = LEFT if frame % 64 < 8 else A if tap else 0
        return False


def start(rom, name: str, answers: list[int]) -> Player:
    maps = Maps(Session.new(rom, "Test"))
    testing = Testing(maps, Events(maps))
    check = next(c for sheet in load_sheets(testing) for c in sheet.checks if c.id == name)
    player = Player(build(testing, check), answers)
    player.run(MAIN_LOOP)
    return player


@pytest.mark.parametrize("answer", [A, B])
def test_the_question_goes_on_after_both_answers(rom, answer):
    """The next question shows that the scene came to its end."""
    player = start(rom, "m10/answer", [answer])
    player.run(lambda cpu: cpu.play() or cpu.asks == 2, limit=12_000_000)
    assert new_person(player) == (14, 26)
    sounds = {number for command, number in player.sounds if command == 2}
    assert not sounds & ENDLESS_SOUNDS
    assert any(number == 0x37 for _, number in player.sounds) == (answer == A)


def test_no_means_that_they_ask_again(rom):
    player = start(rom, "m10/quest", [B, B, A])

    def helps(cpu) -> int:
        return cpu.ram[SWITCHES + (202 >> 3)] >> (202 & 7) & 1

    player.run(lambda cpu: cpu.play() or cpu.asks == 3, limit=12_000_000)
    assert not helps(player) and player.asked == 2
    player.run(lambda cpu: cpu.play() or helps(cpu), limit=6_000_000)
    asks = player.asks
    player.run(lambda cpu: cpu.play() or cpu.count > 8_000_000, limit=12_000_000)
    assert player.asks == asks
