"""The expanded ROM: every table moved, and the game's own code reading it in the simulator."""

import json
import random
from importlib import resources
from itertools import zip_longest

import pytest
from cpu import Cpu, I, M
from test_testing import MAIN_LOOP, boot, where

from ff4workshop.codecs.tilemap import unpack_field
from ff4workshop.errors import ExportError
from ff4workshop.model.entries import part_of
from ff4workshop.model.maps import Chest, Door, EventTrigger
from ff4workshop.patches import load_patch
from ff4workshop.project.document import Project
from ff4workshop.project.session import Session
from ff4workshop.rom.checksum import SIZE_2MB, SIZE_BYTE, has_valid_checksum
from ff4workshop.rom.space import (
    CUTSCENES,
    EXPANDED_POOLS,
    EXPANDED_SIZE,
    IN_CODE,
    MOVED,
    MOVED_TABLES,
    OWN_PICTURE,
    PICTURE_BANKS,
    SOUND_BASE,
    TEST_BANK,
    WAYS_BACK,
    pool_of,
)
from ff4workshop.services.bps import apply_patch
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom, export_patch, fits, room_for
from ff4workshop.services.extras import extra_bytes, extra_data
from ff4workshop.services.maps import Maps
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.story import load_points
from ff4workshop.services.test_sheet import build, load_sheets
from ff4workshop.services.testing import Options, Testing

_TEXT = resources.files("ff4workshop.data").joinpath("test_sheets.json").read_text("utf-8")
CHECKS = [
    check["id"]
    for sheet in json.loads(_TEXT)["sheets"]
    for check in sheet["checks"]
    if ["expand"] in check["start"].get("edit", ())
]


@pytest.fixture(scope="module")
def expanded(rom) -> Session:
    session = Session.new(rom, "Test")
    session.set_expanded(True)
    return session


@pytest.fixture(scope="module")
def built(expanded) -> bytes:
    return build_rom(expanded)


def old_areas(session: Session) -> list[range]:
    areas = []
    for pool in MOVED:
        areas.append(range(session.table(pool.tables[0]).offset, pool.end))
        for key in pool.tables:
            if pointers := session.table(key).pointers:
                areas.append(range(pointers.offset, pointers.offset + pointers.length))
    for table in map(session.table, MOVED_TABLES):
        areas.append(range(table.offset, table.end))
    return areas


class Watched(Cpu):
    """Notes every byte of the ROM that the code reads."""

    def __init__(self, rom: bytes) -> None:
        self.seen = bytearray(len(rom))
        super().__init__(rom)

    def read(self, address: int) -> int:
        if address & 0x8000 and address >> 16 not in (0x7E, 0x7F):
            self.seen[(address >> 16 & 0x7F) << 15 & len(self.rom) - 1 | address & 0x7FFF] = 1
        return super().read(address)

    def _run_of_bytes(self, bank: int, source: int, size: int) -> None:
        """Have copies go byte by byte, so that they are seen as well."""


def ready(rom: bytes, seen: bytearray | None = None) -> Watched:
    """A processor in the state the map code runs in: 8-bit A, 16-bit X and Y."""
    cpu = Watched(rom)
    cpu.seen = cpu.seen if seen is None else seen
    cpu.e, cpu.p = False, M | I
    cpu.db, cpu.d = 0, 0x0600
    return cpu


# The build


def test_the_file(rom, expanded, built):
    assert len(built) == EXPANDED_SIZE
    assert built[SIZE_BYTE] == SIZE_2MB
    assert has_valid_checksum(built)
    allowed = bytearray(len(rom.data))
    for area in old_areas(expanded):
        assert set(built[area.start : area.stop]) == {0xFF}
        allowed[area.start : area.stop] = bytes([1]) * len(area)
    for change in load_patch("expansion"):
        if change.offset < len(allowed):
            size = len(change.after)
            allowed[change.offset : change.offset + size] = bytes([1]) * size
    for places in IN_CODE.values():
        for offsets, size in ((places.addresses, 2), (places.banks, 1), (places.both, 3)):
            for offset in offsets:
                allowed[offset : offset + size] = bytes([1]) * size
    allowed[0x7FC0:0x7FE0] = bytes([1]) * 32
    # Songs have moved, and the instruments may use their old room.
    allowed[SOUND_BASE : SOUND_BASE + 15] = bytes([1]) * 15
    allowed[0x2498A:0x44000] = bytes([1]) * (0x44000 - 0x2498A)
    changed = [i for i, old in enumerate(rom.data) if built[i] != old and not allowed[i]]
    assert changed == []


def test_nothing_overlaps_and_the_test_bank_is_free(built):
    places = [range(c.offset, c.offset + len(c.after)) for c in load_patch("expansion")]
    for pool in EXPANDED_POOLS:
        if pool.start is not None:
            places.append(range(pool.start, pool.end))
            places += [
                range(p.pointers.offset, p.pointers.offset + p.pointers.length)
                for p in pool.parts
                if p.pointers
            ]
    places.append(WAYS_BACK)
    for bank in PICTURE_BANKS:
        start = bank.bank * 0x8000 + bank.first - 0x8000
        places.append(range(start, start + bank.count * OWN_PICTURE))
        assert bank.first - 0x8000 + bank.count * OWN_PICTURE <= 0x8000
        assert set(built[places[-1].start : places[-1].stop]) == {0xFF}
    places.sort(key=lambda place: place.start)
    for first, second in zip(places, places[1:], strict=False):
        assert first.stop <= second.start
    assert places[-1].stop <= TEST_BANK * 0x8000
    assert set(built[TEST_BANK * 0x8000 :]) == {0xFF}


def test_cutscenes_only_take_what_is_empty(session):
    """Nothing reads the old places, as the tests with Watched show."""
    empty = old_areas(session)
    for place in CUTSCENES[1:]:
        assert place.start // 0x8000 == (place.stop - 1) // 0x8000
        assert any(area.start <= place.start and place.stop <= area.stop for area in empty)
    places = sorted(CUTSCENES, key=lambda place: place.start)
    for first, second in zip(places, places[1:], strict=False):
        assert first.stop <= second.start


def test_every_entry_is_in_exactly_one_pool(session):
    for pool in MOVED:
        for key in pool.tables:
            count = len(session.entries(key))
            if session.table(key).pointers is None:
                assert sum(key in new.tables for new in EXPANDED_POOLS) == 1
                continue
            covered = [
                index
                for new in EXPANDED_POOLS
                for part in new.parts
                if part.table == key
                for index in range(part.first, part.first + part.count)
            ]
            assert sorted(covered) == list(range(count))
            assert all(pool_of(True, key, index) for index in range(count))


def test_part_of_entries(session):
    entries = session.entries("mapDialog")
    low, high = part_of(entries, 0, 256), part_of(entries, 256, 128)
    assert [low[i] for i in range(256)] + [high[i] for i in range(128)] == [
        entries[i] for i in range(384)
    ]
    assert sum(map(len, low.blocks + high.blocks)) == sum(map(len, entries.blocks))


def test_refuses_code_that_is_not_the_original(session, monkeypatch):
    session.set_expanded(True)
    data = bytearray(session.rom.data)
    data[load_patch("expansion")[0].offset] ^= 1
    fake = type("Rom", (), {"data": bytes(data)})()
    monkeypatch.setattr(session, "rom", fake)
    with pytest.raises(ExportError, match="not what it should be"):
        build_rom(session)


# The project


def test_expanding_can_be_undone_and_is_saved(session, tmp_path):
    session.set_expanded(True)
    assert session.is_dirty and session.undo_name == "Expand the ROM"
    session.undo()
    assert not session.expanded and not session.is_dirty
    assert build_rom(session) == session.rom.data
    session.redo()
    assert session.expanded
    session.save(tmp_path / "big.ff4proj")
    assert not session.is_dirty
    assert Project.load(tmp_path / "big.ff4proj").expanded


def test_patch_file_builds_the_same_rom(rom, built, expanded, tmp_path):
    export_patch(expanded, tmp_path / "big.bps")
    patch = (tmp_path / "big.bps").read_bytes()
    assert apply_patch(rom.data, patch) == built
    # People share it, so the game must not be in it: only where its parts are now.
    pieces = {rom.data[at : at + 24] for at in range(len(rom.data) - 23)}
    found = [patch[at : at + 24] for at in range(len(patch) - 23) if patch[at : at + 24] in pieces]
    assert not [piece for piece in found if len(set(piece)) > 4]


def test_a_layout_that_needs_the_expanded_rom(session):
    layouts = session.entries("mapLayouts1")
    session.set_entry("mapLayouts1", 0, layouts[0] + bytes(800))
    assert not fits(session)
    assert fits(session, expanded=True)
    with pytest.raises(ExportError, match="original ROM size"):
        build_rom(session)
    session.set_expanded(True)
    build_rom(session)
    assert room_for(session, "mapLayouts1").free > 10_000


# The game's own code, on the original and the moved tables


def test_code_reads_every_layout(session, rom, built):
    cpu = ready(built)
    for index in range(384):
        second = index >= 256
        entry = session.entries("mapLayouts2" if second else "mapLayouts1")[index % 256]
        if not entry:
            continue
        cpu.ram[0x1701] = second
        cpu.a = index % 256
        cpu.call(0x00FC32)
        shown = b"".join(bytes(cpu.ram[at : at + 32]) for at in range(0x15C71, 0x17C71, 256))
        assert shown == bytes(unpack_field(entry)), index
        assert cpu.db == 0
    assert_not_old(cpu.seen, session)


def assert_not_old(seen: bytearray, session: Session, reused: bytes = b"") -> None:
    """The game may read what the editor has put into the free places since."""
    old = bytearray(a and not b for a, b in zip_longest(seen, reused, fillvalue=0))
    for area in old_areas(session):
        assert not any(old[area.start : area.stop]), hex(area.start)


def reused_by_extras(session: Session) -> bytearray:
    """The places that hold the code and data for the new steps, if a project uses them."""
    reused = bytearray(EXPANDED_SIZE)
    if extra_bytes(session):
        parts = [(change.offset, change.after) for change in load_patch("extras")]
        for offset, data in parts + [part[:2] for part in extra_data(session)]:
            reused[offset : offset + len(data)] = b"\1" * len(data)
    return reused


def read_text(cpu: Cpu, limit: int) -> bytes:
    """Read text a byte at a time, as the window code does."""
    text = bytearray()
    for _ in range(limit):
        cpu.call(0x00B2BE)
        text.append(cpu.a & 0xFF)
        at = cpu.ram[0x772] | cpu.ram[0x773] << 8
        cpu.ram[0x772], cpu.ram[0x773] = at + 1 & 0xFF, at + 1 >> 8
    return bytes(text)


@pytest.mark.parametrize(
    "routine, table, first",
    [
        (0xB1C8, "eventDialog1", 0),
        (0xB1E1, "eventDialog1", 256),
        (0xB1FA, "eventDialog2", 0),
    ],
)
def test_code_reads_event_dialogue(session, built, routine, table, first):
    cpu = ready(built)
    for index in range(256):
        cpu.ram[0x6B2] = index
        cpu.call(routine)
        entry = session.entries(table)[first + index]
        assert read_text(cpu, len(entry)) == entry, index
    assert_not_old(cpu.seen, session)


def test_code_finds_every_map_message(session, rom, built):
    old, new = ready(rom.data), ready(built)
    ends = [
        sum(len(entry) for entry in part_of(session.entries("mapDialog"), 0, count).blocks)
        for count in (256, 384)
    ]
    for index in range(384):
        entry = session.entries("mapDialog")[index]
        messages = min(entry.count(0), 24)
        for message in range(messages):
            texts = []
            for cpu in (old, new):
                cpu.ram[0x1701], cpu.ram[0x1702] = index >> 8, index & 0xFF
                cpu.ram[0x6B2] = message
                cpu.a = 0
                cpu.call(0x00B17F)
                if cpu is old:
                    left = ends[index >= 256] - (cpu.ram[0x772] | cpu.ram[0x773] << 8)
                texts.append(read_text(cpu, min(12, left)))
            assert texts[0] == texts[1], (index, message)
    assert_not_old(new.seen, session)


def test_code_places_the_same_characters(rom, session, built):
    seen = [bytearray(EXPANDED_SIZE), bytearray(EXPANDED_SIZE)]
    for index in range(384):
        results = []
        for data in (rom.data, built):
            cpu = ready(data, seen[data is built])
            cpu.ram[0x1701], cpu.ram[0x0FDE] = index >> 8, index & 0xFF
            cpu.ram[0x12E0:0x1300] = b"\xff" * 32
            cpu.call(0x00BE89)
            results.append((bytes(cpu.ram[0x8F0:0xA00]), cpu.count))
        assert results[0] == results[1], index
    assert_not_old(seen[True], session)


def note_events(cpu) -> list[int]:
    """Write down the events that run, instead of running them."""
    events = []

    def note(event):
        events.append(event)
        cpu._rts("-", 0)

    cpu.hooks[0x00DF63] = lambda cpu: note(cpu.a & 0xFF)
    # The 2 MB ROM comes in here, with twice the number in $3D.
    cpu.hooks[0x00DF6A] = lambda cpu: note((cpu.ram[0x63D] | cpu.ram[0x63E] << 8) // 2)
    return events


def test_code_picks_the_same_npc_scripts(rom, session, built):
    """Run every character's script choice with random story switches, up to the event."""
    chosen = random.Random(1)
    seen = [bytearray(EXPANDED_SIZE), bytearray(EXPANDED_SIZE)]
    # The original code cannot run these either: the last number has no next pointer, and
    # looking for the end of a script that is only an end byte goes wrong.
    scripts = session.entries("npcScript")
    for index in range(511):
        if scripts[index] == b"\xff":
            continue
        switches = chosen.randbytes(64)
        results = []
        for data in (rom.data, built):
            cpu = ready(data, seen[data is built])
            cpu.ram[0x1701] = index >> 8
            cpu.ram[0x1280:0x12C0] = switches
            events = note_events(cpu)
            cpu.a = index & 0xFF
            cpu.call(0x00F03F)
            results.append((events, bytes(cpu.ram[0xA49:0xA6B])))
        assert results[0] == results[1], index
    assert_not_old(seen[True], session)


def test_code_loads_every_event(rom, session, built):
    """Reading a script runs it too, so stop at the first command."""
    seen = [bytearray(EXPANDED_SIZE), bytearray(EXPANDED_SIZE)]
    for index in range(len(session.entries("eventScript"))):
        if session.entries("eventScript")[index][:1] == b"\xff":
            continue
        buffers = []
        for data in (rom.data, built):
            cpu = ready(data, seen[data is built])
            cpu.a = index
            cpu.s = 0x2FF
            cpu.push(0x7FEF, 2)
            cpu.pb, cpu.pc = 0, 0xDF63
            cpu.run(lambda cpu: cpu.pc in (0xE007, 0x7FF0) and cpu.pb == 0)
            buffers.append((cpu.pc, bytes(cpu.ram[0x9D3:0xA16])))
        assert buffers[0] == buffers[1], index
    assert_not_old(seen[True], session)


# Whole starts


@pytest.mark.parametrize("place", [(0, 10, 20), (44, 8, 9), (265, 8, 8)])
def test_starting_on_a_map(expanded, session, place):
    memories = []
    for project in (session, expanded):
        maps = Maps(project)
        testing = Testing(maps, Events(maps))
        rom = testing.on_tile(Options(load_points()[-1]), *place)
        assert len(rom) == EXPANDED_SIZE
        cpu = boot(rom)
        cpu.step()
        cpu.run(MAIN_LOOP)
        assert where(cpu) == place
        memories.append(bytes(cpu.ram[0x15C71:0x17C71]) + bytes(cpu.ram[0x8F0:0xA00]))
    assert memories[0] == memories[1]


# Doors, events and chests, one at a time


def test_code_follows_every_door_and_event(rom, session, built):
    """Step on each record. A door gives a place to go to, an event gives its script."""
    maps = Maps(session)
    seen = [bytearray(EXPANDED_SIZE), bytearray(EXPANDED_SIZE)]
    done = 0
    for number in range(maps.count):
        for item in maps.get(number).objects:
            if not isinstance(item, Door | EventTrigger):
                continue
            results = []
            for data in (rom.data, built):
                cpu = ready(data, seen[data is built])
                scripts = []
                cpu.hooks[0x00EFA5] = lambda cpu, scripts=scripts: scripts.append(cpu.a & 0xFF)
                for routine in (0xEFA5, 0x9021, 0x8B2B):
                    old = cpu.hooks.get(routine)
                    cpu.hooks[routine] = lambda cpu, old=old: (old and old(cpu), cpu._rts("-", 0))
                cpu.ram[0x6A2] = 0x80
                cpu.ram[0x1701], cpu.ram[0x1702] = number >> 8, number & 0xFF
                cpu.ram[0x1706], cpu.ram[0x1707] = item.x, item.y
                cpu.call(0x009A17)
                results.append((scripts, bytes(cpu.ram[0x1700:0x1740])))
            assert results[0] == results[1], (number, item)
            done += 1
    assert done > 500
    assert_not_old(seen[True], session)


def test_code_finds_every_chest(rom, session, built):
    maps = Maps(session)
    seen = [bytearray(EXPANDED_SIZE), bytearray(EXPANDED_SIZE)]
    done = 0
    for number in range(maps.count):
        chests = [item for item in maps.get(number).objects if isinstance(item, Chest)]
        for item in chests:
            results = []
            for data in (rom.data, built):
                cpu = ready(data, seen[data is built])
                cpu.hooks[0x008B7B] = lambda cpu: cpu._rts("-", 0)  # The sound
                cpu.ram[0x1701], cpu.ram[0x1702] = number >> 8, number & 0xFF
                cpu.ram[0x0711] = len(chests)
                cpu.ram[0x60C], cpu.ram[0x60E] = item.x, item.y
                cpu.s = 0x2FD
                cpu.pb, cpu.pc = 0, 0x96B5
                cpu.run(0x009742, limit=5_000)
                results.append(bytes(cpu.ram[0x608:0x60A]) + bytes(cpu.ram[0x8FC:0x8FD]))
            assert results[0] == results[1], (number, item)
            done += 1
    assert done > 300
    assert_not_old(seen[True], session)


def test_code_reads_every_battle_line(session, built):
    cpu = ready(built)
    for index, text in enumerate(session.entries("battleDialog")[i] for i in range(186)):
        cpu.db, cpu.d, cpu.p = 0x7E, 0, M | I
        cpu.pb, cpu.pc, cpu.a = 2, 0xC903, index
        cpu.run(0x02C927, limit=5_000)
        assert bytes(cpu.ram[0x74FD : 0x74FD + min(len(text), 128)]) == text[:128], index
    assert_not_old(cpu.seen, session)


# The test sheet


@pytest.fixture(scope="module")
def testing(rom) -> Testing:
    maps = Maps(Session.new(rom, "Test"))
    return Testing(maps, Events(maps))


@pytest.mark.parametrize("name", CHECKS)
def test_sheet_checks_never_read_the_old_places(testing, name):
    check = next(c for sheet in load_sheets(testing) for c in sheet.checks if c.id == name)
    cpu = Watched(build(testing, check))
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    cpu.tap_a = True
    cpu.run(lambda cpu: cpu.count > 1_500_000 or cpu.pb << 16 | cpu.pc == 0x038000)
    session = sample(testing.session, check.start["edit"]).session
    assert_not_old(cpu.seen, testing.session, reused_by_extras(session))
