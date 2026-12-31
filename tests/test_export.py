import random
from dataclasses import replace

import pytest

from ff4workshop.errors import ExportError
from ff4workshop.model.entries import split
from ff4workshop.rom.space import POOLS
from ff4workshop.schema.tables import load_schema
from ff4workshop.services.bps import apply_patch, create_patch
from ff4workshop.services.export import build_rom, export_patch, pool_use
from ff4workshop.services.names import Names
from ff4workshop.services.verify import verify_all


@pytest.mark.parametrize("seed", range(20))
def test_patches_of_parts_that_moved(seed):
    rng = random.Random(seed)
    source = rng.randbytes(3000) + bytes(rng.randrange(400)) + rng.randbytes(1000)
    target = bytearray()
    for _ in range(rng.randrange(12)):
        start = rng.randrange(len(source))
        part = source[start : start + rng.choice((1, 3, 11, 12, 40, 900))]
        target += rng.choice((part, rng.randbytes(rng.randrange(1, 30)), b"\xff" * len(part)))
    for old in (source, source[:5], b""):
        assert apply_patch(old, create_patch(old, bytes(target))) == target


def test_a_patch_does_not_hold_what_has_only_moved():
    source = random.Random(1).randbytes(5000)
    target = source[:1000] + b"\xff" * 9000 + b"new" + source[1003:4999]
    patch = create_patch(source, target)
    assert apply_patch(source, patch) == target
    assert len(patch) < 60 and b"new" in patch


def test_patches():
    generator = random.Random(4)
    source = generator.randbytes(1000)
    target = bytearray(source + b"more")
    target[0] ^= 1
    target[500:510] = bytes(10)
    patch = create_patch(source, bytes(target))
    assert apply_patch(source, patch) == target
    assert apply_patch(source, create_patch(source, source)) == source
    with pytest.raises(ExportError, match="different ROM"):
        apply_patch(source[1:], patch)
    with pytest.raises(ExportError, match="damaged"):
        apply_patch(source, patch[:-1] + b"\x00")


def test_every_table_rebuilds_and_every_entry_re_encodes(rom):
    reports = verify_all(load_schema(), rom.data)
    assert len(reports) == 215
    assert [report.table.key for report in reports if not report.rebuilt] == []
    assert [(report.table.key, report.problems) for report in reports if report.problems] == []
    assert sum(report.codec != "none" for report in reports) == 143
    # Only maps and dialogue were packed differently by the original tools.
    different = {report.table.key for report in reports if report.equivalent}
    different.remove("menuLabels")  # Between the labels are bytes that are not text.
    assert different == {"mapLayouts1", "mapLayouts2", "mapDialog", "eventDialog1", "eventDialog2"}


def test_unedited_project_exports_an_identical_rom(session, rom):
    assert build_rom(session) == rom.data


def test_space_after_each_pool_is_unused(session, rom):
    for pool in POOLS:
        end = session.table(pool.tables[-1]).end
        assert set(rom.data[end : pool.end]) <= {0xFF}, pool.name
        for first, second in zip(pool.tables, pool.tables[1:], strict=False):
            gap = rom.data[session.table(first).end : session.table(second).offset]
            if second == "songScripts":
                gap = gap[session.table(second).pointers.length :]
            # One value after the last monster script belongs to no script.
            assert gap.replace(b"\x7d", b"\xff").count(0xFF) == len(gap), pool.name


def test_longer_entry_moves_the_ones_after_it(session, rom):
    names = Names(session)
    names.set("eventDialog1", 3, names.get("eventDialog1", 3) + " And more.")
    built = build_rom(session)
    table = session.table("eventDialog1")
    grown = sum(map(len, session.entries("eventDialog1").blocks))
    assert grown > table.length
    assert split(built, replace(table, length=grown))[511] == session.original("eventDialog1")[511]
    assert built[table.offset : table.end] != rom.data[table.offset : table.end]
    assert built[0x88000:] == rom.data[0x88000:]


def test_growth_can_push_the_next_table(session, rom):
    layouts = session.entries("mapLayouts1")
    session.set_entry("mapLayouts1", 0, layouts[0] + bytes(100))
    build_rom(session)
    session.set_entry("mapLayouts1", 0, layouts[0] + bytes(400))
    with pytest.raises(ExportError, match="41 bytes too many"):
        build_rom(session)


def test_smaller_data_leaves_filler(session):
    session.set_entry("eventScript", 1, b"\xff")
    pool = next(pool for pool in POOLS if pool.tables == ("eventScript",))
    use = pool_use(session, pool)
    assert set(build_rom(session)[pool.end - use.free : pool.end]) == {0xFF}


def test_table_without_room_cannot_grow(session):
    script = session.entries("autoBattleScript")[0]
    session.set_entry("autoBattleScript", 0, bytes(8) + script)
    with pytest.raises(ExportError, match="too many"):
        build_rom(session)


def test_patch_file_builds_the_same_rom(session, rom, tmp_path):
    Names(session).set("itemNames", 1, "Spoon")
    export_patch(session, tmp_path / "out.bps")
    patch = (tmp_path / "out.bps").read_bytes()
    assert apply_patch(rom.data, patch) == build_rom(session)
    assert len(patch) < 100
