"""Magnetic maps, in the game's own code."""

import pytest
from test_battles_game import _SKIPPED, BATTLE_MAIN, NOBODY, Battle
from test_data_game import check_of

from ff4workshop.project.session import Session
from ff4workshop.services.events import Events
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.story import load_points
from ff4workshop.services.test_sheet import build
from ff4workshop.services.testing import Options, Testing
from ff4workshop.simulator.cpu import Cpu
from ff4workshop.simulator.fast import FastCpu

MAP_BYTE, SCENE = 0x0FDB, 0x1802
CHOOSE_SCENE = 0x8AA1
"""Takes the battle scene of the map, just before a random battle."""
READ_SCENE, MAIN_LOOP = 0x0380AD, 0x0080AF
SWITCH = 0x1280 + 225 // 8, 1 << 225 % 8
CAVE_MAGNES = {*range(140, 150), 161}
MAGNET, METAL = 0x80, 0x80
BATTLE_LOST = 0x03A054
"""Where the game decides that nobody is left who can fight. (CheckBattleEnd)"""
ALL_METAL, SOME_METAL = "Mist Cave", "Toroia and the Dark Elf"


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


def is_magnetic(maps, number):
    return maps.map_fields["magnetic"].read(maps.get(number).properties)


def test_only_cave_magnes_is_magnetic(maps):
    assert {n for n in range(maps.count) if maps.is_used(n) and is_magnetic(maps, n)} == CAVE_MAGNES


@pytest.mark.parametrize("dark_elf_lives", [True, False])
@pytest.mark.parametrize("magnetic", [True, False])
def test_the_scene_of_a_random_battle(maps, magnetic, dark_elf_lives):
    MapEditor(maps).set_property(13, "magnetic", int(magnetic))
    cpu = Cpu(maps.session.rom.data)
    cpu.e, cpu.p, cpu.d = False, 0x20, 0x600
    cpu.ram[MAP_BYTE] = maps.get(13).properties[0]
    if dark_elf_lives:
        cpu.ram[SWITCH[0]] |= SWITCH[1]
    cpu.call(CHOOSE_SCENE)
    assert bool(cpu.ram[SCENE] & MAGNET) == (magnetic and dark_elf_lives)


@pytest.mark.parametrize("magnetic", [True, False])
@pytest.mark.parametrize("point", [ALL_METAL, SOME_METAL])
def test_metal_holds_whoever_wears_it(maps, magnetic, point, monkeypatch):
    testing = Testing(maps, Events(maps))
    begin = Cpu.__init__

    def with_magnet(cpu, rom):
        begin(cpu, rom)
        if magnetic:
            cpu.hooks[READ_SCENE] = lambda cpu: cpu.ram.__setitem__(SCENE, cpu.ram[SCENE] | MAGNET)

    monkeypatch.setattr(Cpu, "__init__", with_magnet)
    where = next(p for p in load_points() if p.name == point)
    battle = Battle(testing.battle(Options(point=where), 0))
    gear = maps.session.entries("weaponArmorProperties")
    held = {}
    for slot in battle.there(0, 5):
        at = slot * 0x80
        worn = [battle.ram[0x2030 + at + i] for i in (0, 1, 2, 3, 5)]
        metal = any(gear[item][0] & METAL for item in worn if 0 < item < len(gear))
        held[metal] = bool(battle.ram[0x2005 + at] & MAGNET)
        assert held[metal] == (metal and magnetic)
    assert set(held) == ({True} if point == ALL_METAL else {True, False})
    lost = battle.cpu.go(frozenset([BATTLE_LOST]), 600_000)
    assert lost == (magnetic and point == ALL_METAL)


class Walker(FastCpu):
    held = 0

    def read(self, address: int) -> int:
        if address & 0xFFFF in (0x4218, 0x4219) and address >> 16 not in (0x7E, 0x7F):
            return self.held >> 8 if address & 1 else self.held & 0xFF
        return super().read(address)


def test_the_check_in_the_game(maps):
    """Walk to and fro in the cave of the test sheet until a battle starts by itself."""
    testing = Testing(maps, Events(maps))
    cpu = Walker(build(testing, check_of(testing, "empty/magnet")))
    for skipped in _SKIPPED:
        cpu.hooks[skipped] = lambda cpu: cpu._rtl("-", 0)
    assert cpu.go(frozenset([MAIN_LOOP]), 20_000_000)
    for turn in range(80):
        cpu.held = (0x0100, 0x0200)[turn % 2]
        if cpu.go(frozenset([READ_SCENE]), 400_000):
            break
    assert cpu.ram[SCENE] & MAGNET
    assert cpu.go(frozenset([Battle._find(cpu.rom, BATTLE_MAIN)]), 20_000_000)
    held = {
        cpu.ram[0x2000 + slot * 0x80] & 0x1F: bool(cpu.ram[0x2005 + slot * 0x80] & MAGNET)
        for slot in range(5)
        if cpu.ram[0x3540 + slot] != NOBODY
    }
    assert sorted(held.values()) == [False, False, True, True]
