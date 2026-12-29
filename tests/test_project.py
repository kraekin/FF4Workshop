import json

import pytest

from ff4workshop.errors import DataError, ExportError, ProjectError
from ff4workshop.project.session import Session
from ff4workshop.services.export import build_rom, export_patch, export_rom
from ff4workshop.services.names import Names


@pytest.fixture
def rod(session) -> int:
    names = Names(session)
    count = len(session.entries("itemNames"))
    return next(i for i in range(count) if names.get("itemNames", i) == "FlameRod")


def test_undo_and_redo(session, rod):
    names = Names(session)
    assert not session.is_dirty and session.undo_name is None
    with session.step("Rename item"):
        names.set("itemNames", rod, "Spoon")
        names.set("itemNames", rod, "Fork")
    assert session.is_dirty and session.undo_name == "Rename item"
    session.undo()
    assert names.get("itemNames", rod) == "FlameRod"
    assert not session.is_dirty and session.redo_name == "Rename item"
    session.redo()
    assert names.get("itemNames", rod) == "Fork"


def test_failed_step_changes_nothing(session, rod):
    names = Names(session)
    with pytest.raises(DataError):
        with session.step("Two names"):
            names.set("itemNames", rod, "Spoon")
            names.set("itemNames", rod, "A name that is far too long")
    assert names.get("itemNames", rod) == "FlameRod"
    assert session.undo_name is None and not session.is_dirty


def test_step_without_changes_is_not_kept(session, rod):
    Names(session).set("itemNames", rod, "FlameRod")
    assert session.undo_name is None


def test_renamed_item_survives_save_reload_and_export(session, rom, rod, tmp_path):
    Names(session).set("itemNames", rod, "Spoon")
    icon = session.original("itemNames")[rod][:1]
    project = tmp_path / "test.ff4proj"
    session.save(project)
    assert not session.is_dirty

    again = Session.open(project)
    assert Names(again).get("itemNames", rod) == "Spoon"
    assert again.entries("itemNames")[rod][:1] == icon
    assert again.edits() == session.edits()

    export_rom(again, tmp_path / "out.sfc")
    built = (tmp_path / "out.sfc").read_bytes()
    table = again.table("itemNames")
    changed = {i for i, (a, b) in enumerate(zip(rom.data, built, strict=True)) if a != b}
    start = table.offset + rod * table.item_length
    header = set(range(0x7FDC, 0x7FE0))
    assert changed - header <= set(range(start, start + table.item_length))
    assert changed - header


def test_project_file_holds_no_rom_data(session, rod, tmp_path):
    Names(session).set("itemNames", rod, "Spoon")
    path = tmp_path / "test.ff4proj"
    session.save(path)
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["edits"] == {
        "itemNames": {"own": [], "data": {str(rod): session.entries("itemNames")[rod].hex()}}
    }
    session.save()
    assert (tmp_path / "test.ff4proj.bak").exists()


def test_separated_entries_are_saved(session, tmp_path):
    entries = session.entries("npcProperties")
    index = next(i for i in range(len(entries)) if len(entries.users(i)) > 1)
    other = next(i for i in entries.users(index) if i != index)
    with session.step("Give the map its own NPCs"):
        session.separate("npcProperties", index)
        session.set_entry("npcProperties", index, b"\x01\x02\x03\x04\x00")
    session.save(tmp_path / "test.ff4proj")
    again = Session.open(tmp_path / "test.ff4proj").entries("npcProperties")
    assert again == session.entries("npcProperties")
    assert again[index] == b"\x01\x02\x03\x04\x00" and again[other] == entries[other]
    build_rom(session)


@pytest.mark.parametrize(
    "change",
    [
        {"format": 99},
        {"rom": {"path": "x", "sha1": "0"}},
        {"edits": {"itemNames": {"data": {"0": "zz"}}}},
        {"edits": {"itemNames": {"own": ["0"]}}},
        {"edits": {"itemNames": {"other": 1}}},
        {"edits": []},
        {"notes": None, "edits": None},
    ],
)
def test_damaged_projects_are_refused(session, tmp_path, change):
    path = tmp_path / "test.ff4proj"
    session.save(path)
    document = json.loads(path.read_text(encoding="utf-8")) | change
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ProjectError):
        Session.open(path)


@pytest.mark.parametrize("edits", [{"noTable": {"data": {}}}, {"itemNames": {"data": {"999": ""}}}])
def test_edits_to_missing_data_are_refused(session, tmp_path, edits):
    session.project.edits = edits
    session.project.save(tmp_path / "test.ff4proj")
    with pytest.raises((ProjectError, DataError)):
        Session.open(tmp_path / "test.ff4proj")


def test_source_rom_cannot_be_overwritten(session, rod):
    Names(session).set("itemNames", rod, "Spoon")
    for export in (export_rom, export_patch):
        with pytest.raises(ExportError, match="another file name"):
            export(session, session.rom.path)


def test_a_copy_has_the_same_and_goes_its_own_way(rom):
    session = Session.new(rom, "Test")
    session.set_entry("eventScript", 5, b"\x01\xff")
    session.set_expanded(True)
    copy = session.copy()
    assert copy.is_like(session) and session.is_like(copy)
    assert copy.edits() == session.edits() and copy.expanded
    session.set_entry("eventScript", 5, b"\x02\xff")
    assert not copy.is_like(session) and copy.entries("eventScript")[5] == b"\x01\xff"
    session.undo()
    assert copy.is_like(session)
    copy.set_entry("eventScript", 6, b"\x03\xff")
    assert session.entries("eventScript")[6] != b"\x03\xff" and not session.is_like(copy)
    assert not Session.new(rom, "Other").is_like(copy)
