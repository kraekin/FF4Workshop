"""Magnetic maps, in the game's own code."""

import pytest
from test_battles_game import Battle

from ff4workshop.project.session import Session
from ff4workshop.services.events import Events
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.story import load_points
from ff4workshop.services.testing import Options, Testing
from ff4workshop.simulator.cpu import Cpu

MAP_BYTE, SCENE = 0x0FDB, 0x1802
CHOOSE_SCENE = 0x8AA1
"""Takes the battle scene of the map, just before a random battle."""
READ_SCENE = 0x0380AD
SWITCH = 0x1280 + 225 // 8, 1 << 225 % 8
CAVE_MAGNES = {*range(140, 150), 161}
MAGNET, METAL = 0x80, 0x80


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
def test_metal_holds_whoever_wears_it(maps, magnetic, monkeypatch):
    testing = Testing(maps, Events(maps))
    point = next(p for p in load_points() if p.name == "Baron as a Paladin")
    begin = Cpu.__init__

    def with_magnet(cpu, rom):
        begin(cpu, rom)
        if magnetic:
            cpu.hooks[READ_SCENE] = lambda cpu: cpu.ram.__setitem__(SCENE, cpu.ram[SCENE] | MAGNET)

    monkeypatch.setattr(Cpu, "__init__", with_magnet)
    battle = Battle(testing.battle(Options(point=point), 0))
    gear = maps.session.entries("weaponArmorProperties")
    held = {}
    for slot in battle.there(0, 5):
        at = slot * 0x80
        worn = [battle.ram[0x2030 + at + i] for i in (0, 1, 2, 3, 5)]
        metal = any(gear[item][0] & METAL for item in worn if 0 < item < len(gear))
        held[metal] = bool(battle.ram[0x2005 + at] & MAGNET)
        assert held[metal] == (metal and magnetic)
    assert True in held
