"""The ready-made edits for items, magic and characters, in the game's own code."""

import pytest
from test_data import grow
from test_events_game import scene
from test_testing import boot

from ff4workshop.project.session import Session
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.test_sheet import build, load_sheets
from ff4workshop.services.testing import Testing

CECIL = 0x1000
SPECIAL_EFFECTS = {"m11/prophecy": 0x13FFF7, "m11/credits": 0x13FFFD}


@pytest.fixture(scope="module")
def testing(rom) -> Testing:
    maps = Maps(Session.new(rom, "Test"))
    return Testing(maps, Events(maps))


def check_of(testing, name):
    return next(c for sheet in load_sheets(testing) for c in sheet.checks if c.id == name)


def test_member_starts_with_the_new_values(testing):
    ram = boot(build(testing, check_of(testing, "m11/member"))).ram
    hp, most = (ram[CECIL + at] | ram[CECIL + at + 1] << 8 for at in (7, 9))
    assert (hp, most) == (777, 777)
    gear = bytes(ram[CECIL + 0x30 : CECIL + 0x37])
    assert gear[0] == 0 and 24 in gear and 99 in gear
    assert bytes(ram[0x1560:0x1562]) == bytes((14, 17))


def test_member_grows_as_written(testing):
    edits = check_of(testing, "m11/growth").start["edit"]
    session = sample(testing.session, edits).session
    ram = grow(session, 1, 10, 10).ram
    assert ram[CECIL + 2] == 11
    assert [ram[CECIL + 0x0F + i] for i in range(5)] == [19, 16, 17, 12, 9]
    assert 19 in ram[0x1560:0x1578]


@pytest.mark.parametrize("name", SPECIAL_EFFECTS)
def test_the_scrolling_texts_are_shown(rom, monkeypatch, name):
    """The scene gets to the text. The simulator has no screen, so the text itself is skipped."""
    from cpu import Cpu

    shown = []
    start = Cpu.__init__

    def init(self, data):
        start(self, data)
        self.hooks[SPECIAL_EFFECTS[name]] = lambda cpu: (shown.append(name), cpu._rtl("-", 0))

    monkeypatch.setattr(Cpu, "__init__", init)
    cpu = scene(rom, name)
    assert shown == [name]
    if name == "m11/prophecy":
        assert (cpu.ram[0x1702], cpu.ram[0x1706], cpu.ram[0x1707]) == (0, 16, 27)
