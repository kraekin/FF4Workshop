"""Inn prices, world backgrounds, speeds and what summon items teach."""

import pytest
from cpu import Cpu, M
from test_data import entry
from test_testing import MAIN_LOOP

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import INN, ITEM, SPEED, SPELL, TERRAIN, DataRef
from ff4workshop.model.maps import FIRST_WORLD_MAP
from ff4workshop.project.session import Session
from ff4workshop.services.data import summons
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps
from ff4workshop.services.step_text import inn_prices
from ff4workshop.services.story import load_points
from ff4workshop.services.testing import Options, Testing

FIRST_ITEM = DataRef(ITEM, 0xE7)
RIGHT = 0x100
FLOOR, FLOOR_DONE = 0x0095E1, 0x009624
"""Where every step on a damage floor takes HP. (DoFloorDmg)"""
PAGES = (DataRef(INN, 3), DataRef(TERRAIN, 0), DataRef(SPEED, 0), FIRST_ITEM)


@pytest.fixture
def session(rom) -> Session:
    return Session.new(rom, "Test")


@pytest.fixture
def books(session) -> DataBooks:
    return DataBooks(Events(Maps(session)))


def part(rom: bytes, start: int, end: int, ram: dict[int, int], a: int = 0) -> Cpu:
    """Run a part of a routine by itself."""
    cpu = Cpu(rom)
    cpu.e, cpu.p, cpu.a = False, M, a
    for at, value in ram.items():
        cpu.ram[at] = value
    cpu.pb, cpu.pc = start >> 16, start & 0xFFFF
    cpu.run(end, limit=1000)
    return cpu


@pytest.mark.parametrize("ref", PAGES)
def test_pages(books, session, ref):
    assert not books.is_changed(ref)
    for section in books.sections(ref):
        for one in section.entries:
            if one.choices:
                assert one.get() in dict(one.choices)
                for value, _ in one.choices:
                    one.set(value)
                    assert one.get() == value
    entries = books.sections(ref)[-1].entries
    entries[0].set(entries[0].choices[-1][0] if entries[0].choices else 1234)
    assert books.is_changed(ref) and books.technical(ref)
    assert build_rom(session) != bytes(session.rom.data)
    books.restore(ref)
    assert not session.changed_tables()


def test_inns(books, session):
    ref = DataRef(INN, 3)
    assert inn_prices(books.events.maps)[3] == "400 GP"
    uses = [use.text for found in books.uses(ref).values() for use in found]
    assert any("Toroia" in text for text in uses)
    for number in range(9):
        assert books.uses(DataRef(INN, number))
    entry(books, ref, "Price").set(12345)
    assert inn_prices(books.events.maps)[3] == "12,345 GP"
    cpu = part(build_rom(session), 0x00E9E9, 0x00E9FA, {}, a=3)
    assert int.from_bytes(cpu.ram[0x8F8:0x8FB], "little") == 12345


def test_world_backgrounds(books, session):
    page = DataRef(TERRAIN, 0)
    entry(books, page, "Forest").set(14)
    rom = build_rom(session)
    found = [part(rom, 0x008A23, 0x008A2E, {0xA2: 0xF8 | i}).ram[0x1802] for i in range(6)]
    assert found == [0, 10, 14, 9, 15, 5]


def test_summon_items(books, session):
    entry(books, FIRST_ITEM, "Teaches Rydia").set(0x3E)
    assert any(use.data == FIRST_ITEM for found in books.uses(DataRef(SPELL, 0x3E)).values()
               for use in found)  # fmt: skip
    rom = build_rom(session)
    for item, spell in ((0xE7, 0x3E), (0xE8, 0x32), (0xE9, 0x33), (0xEA, 0x34)):
        for data in (session.rom.data, rom):
            cpu = part(bytes(data), 0x01A88D, 0x01A897, {0x1B3B: item})
            assert cpu.ram[0x45] == (spell if data is rom else item - 0xB6)
            assert cpu.p & 0x10 and cpu.p & M
    with pytest.raises(DataError):
        summons.teach(session, 0xE7, 1)


class Walker(Cpu):
    held = 0

    def read(self, address: int) -> int:
        if address & 0xFFFF in (0x4218, 0x4219) and address >> 16 not in (0x7E, 0x7F):
            return self.held >> 8 if address & 1 else self.held & 0xFF
        return super().read(address)


def walked(rom: bytes, tiles: int = 3) -> tuple[list[int], int]:
    """Go to the right. The frames between the tiles, and the row at the end."""
    cpu = Walker(rom)
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    cpu.run(MAIN_LOOP, limit=20_000_000)
    cpu.held, times, start = RIGHT, [], cpu.ram[0x1706]
    for tile in range(1, tiles + 1):
        cpu.run(lambda cpu, x=start + tile: cpu.ram[0x1706] == x, limit=600_000)
        times.append(cpu.count // cpu.NMI_EVERY)
    return [b - a for a, b in zip(times, times[1:], strict=False)], cpu.ram[0x1707]


@pytest.mark.parametrize("steps", [1, 2])
@pytest.mark.parametrize("place", [(0, 10, 20), (FIRST_WORLD_MAP, 98, 160)])
def test_walking(books, place, steps):
    entry(books, DataRef(SPEED, 0), "On foot").set(steps)
    testing = Testing(books.events.maps, books.events)
    times, row = walked(testing.on_tile(Options(load_points()[-1]), *place))
    assert times == [16 // steps] * 2 and row == place[2]


def test_damage_floors(books, session):
    """HP that are lost at a step. Nobody falls below 1, and nothing happens if it is 0."""
    page = DataRef(SPEED, 0)
    hp = {0: (500, 0), 1: (120, 0), 2: (500, 0x40), 3: (0, 0)}
    for damage in (0, 50, 120, 300, 9999):
        entry(books, page, "HP lost at each step").set(damage)
        rom = build_rom(session)
        assert (rom[0x1607:0x160A] == session.rom.data[0x1607:0x160A]) == (damage == 50)
        cpu = Cpu(rom)
        cpu.e, cpu.p, cpu.d, cpu.a = False, M, 0x600, 0
        cpu.ram[0x6A2] = 1
        for slot, (now, floats) in hp.items():
            at = 0x1000 + slot * 0x40
            cpu.ram[at], cpu.ram[at + 4] = slot + 1, floats
            cpu.ram[at + 7 : at + 9] = now.to_bytes(2, "little")
        cpu.pb, cpu.pc = 0, FLOOR
        cpu.run(FLOOR_DONE, limit=5000)
        left = [cpu.ram[0x1007 + i * 0x40] | cpu.ram[0x1008 + i * 0x40] << 8 for i in hp]
        assert left == [max(500 - damage, 1), max(120 - damage, 1), 500, 0]
    books.restore(page)
    assert not session.is_dirty


def test_speeds_go_together(books, session):
    entry(books, DataRef(SPEED, 0), "Airships").set(2)
    tables = ("walkingSteps", "walkingMasks", "sceneMasks")
    now = [b"".join(session.entries(table)) for table in tables]
    assert now == [b"\x01\x02\x04\x02", b"\x0f\x07\x03\x07", b"\x0f\x07\x03\x07"]
