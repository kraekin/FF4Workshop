"""The camera, looks and bubbles of new steps, run with the game's own code."""

import pytest
from field_screen import Room
from test_events_game import ROOM, RUN_EVENT, editor, make_editor, put, run_now, switch, the

from ff4workshop.model.maps import EventTrigger, Npc
from ff4workshop.services.story import load_points
from ff4workshop.services.testing import Options, Testing
from ff4workshop.services.weather import MARKS, mark_pixels

__all__ = ["editor"]
NAMING, SOUNDS = 0x018018, (0x048000, 0x048004)
LEFT_PART, BUBBLE_PART = 92, 0
ANIMATED = slice(0x2400, 0x2600)
RECORDS, RECORD, PIECES = 0x8FF, 15, 0x8400
"""The characters on the map, and where the pictures of the first one are, in bytes."""


def begin(editor, data: str) -> Room:
    """The screen where an event begins."""
    put(editor, the(editor, EventTrigger), data)
    testing = Testing(editor.maps, editor.events)
    script = editor.events.script_of(the(editor, EventTrigger))
    options = Options(load_points()[16])
    cpu = Room(testing.script(options, ROOM, script, script.clauses[0], run=True))
    assert cpu.go(frozenset([RUN_EVENT, RUN_EVENT + 7]), 20_000_000), cpu.where()
    return cpu


def screens(cpu, most=400):
    """Go on until the event is over."""
    for _ in range(most):
        cpu.next_screen()
        if switch(cpu, 200):
            return
        yield cpu
    raise AssertionError("The event does not end")


def scroll(cpu) -> tuple[int, int]:
    """From the corner of the map. Rooms are 1024 pixels wide, and the middle is the party."""
    right, down = ((cpu.turned[low] + 512 & 1023) - 512 for low in (0x210D, 0x210E))
    return right, down


def test_the_camera_goes_to_a_tile_and_comes_back(editor):
    cpu = begin(editor, "E9 01 FC 07 0C 0A 01 E9 02 FC 08 02 E9 01 F2 C8 FF")
    places, party = [], []
    for now in screens(cpu):
        right, down = scroll(now)
        x, y, _, _ = now.sprites[LEFT_PART * 4 : LEFT_PART * 4 + 4]
        if y < 0xF0:
            party.append(((x + right) & 255, (y + down) & 255))
        if party:
            places.append((right, down))
    start = places[0]
    assert len(set(party)) == 1, "the party stays where it is on the map"
    far = max(places)
    assert (far[0] - start[0], far[1] - start[1]) == ((12 - 3) * 16, (10 - 4) * 16)
    assert places[-1] == start
    steps = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(places, places[1:], strict=False)]
    assert max(abs(x) + abs(y) for x, y in steps) <= 4, "it does not jump"
    assert (cpu.ram[0x1706], cpu.ram[0x1707]) == (3, 4)


def test_the_map_is_whole_after_the_camera_moved(editor):
    """What the camera leaves on the screen is what the game draws by itself."""
    moved = begin(editor, "FC 07 14 10 02 FC 08 02 E9 01 F2 C8 FF")
    still = begin(make_editor(editor.session.rom), "E9 01 F2 C8 FF")
    for cpu in (moved, still):
        for _ in screens(cpu):
            pass
    assert moved.vram[:0x2000] == still.vram[:0x2000]
    moved.vram[ANIMATED] = still.vram[ANIMATED]
    assert moved.draw() == still.draw()


def test_the_party_walks_on_while_the_camera_is_away(editor):
    """The game goes on from where the party is seen, not from where the camera is."""
    put(editor, the(editor, EventTrigger), "FC 07 08 04 02 F2 C8 FF")
    cpu = run_now(editor)
    assert switch(cpu, 200) and (cpu.ram[0x1706], cpu.ram[0x1707]) == (3, 4)


@pytest.mark.parametrize("sprite", [2, 0x10, 0x20, 0x2E, 0x33, 0x48])
def test_somebody_looks_different(editor, sprite):
    """Like the game shows it if the character has that sprite from the start."""
    number = the(editor, Npc).number
    own = make_editor(editor.session.rom)
    entry = bytearray(own.session.entries("npcGraphicsProperties")[number])
    entry[0] = sprite
    own.session.set_entry("npcGraphicsProperties", number, bytes(entry))
    wanted, changed, kept = (
        begin(own, "E9 01 F2 C8 FF"),
        begin(editor, f"FC 09 00 {sprite:02X} 05 E9 01 F2 C8 FF"),
        begin(make_editor(editor.session.rom), f"FC 09 00 {sprite:02X} 05 D9 E9 01 F2 C8 FF"),
    )
    kept.hooks[NAMING] = lambda cpu: cpu._rtl("-", 0)
    for cpu in (wanted, changed, kept):
        for _ in screens(cpu):
            pass
    size = 0x200 if sprite < 0x46 else 0x100
    picture = bytes(wanted.vram[PIECES : PIECES + size])
    assert any(picture)
    assert changed.vram[PIECES : PIECES + size] == picture
    assert kept.vram[PIECES : PIECES + size] == picture, "also after a menu"
    kind, palette = RECORDS + 2, RECORDS + 14
    assert changed.ram[kind] & 3 == wanted.ram[kind] & 3
    assert changed.ram[palette] == 5


def _area(cpu, left, top) -> list:
    return [row[left : left + 16] for row in cpu.draw()[top : top + 16]]


@pytest.mark.parametrize("which", range(len(MARKS)))
def test_a_bubble_is_above_the_head(editor, which):
    cpu = begin(editor, f"E9 01 FC 0A 0C {which:02X} 03 E9 01 F2 C8 FF")
    shown, before, after = 0, None, None
    for now in screens(cpu):
        left, top, _, _ = now.sprites[LEFT_PART * 4 : LEFT_PART * 4 + 4]
        if top >= 0xF0:
            continue
        top -= 17
        if now.sprites[BUBBLE_PART * 4 + 1] < 0xF0:
            shown += 1
            assert now.sprites[BUBBLE_PART * 4] == left
            if shown == 10:
                assert now.sprites[BUBBLE_PART * 4 + 1] == top
                after = _area(now, left, top)
        elif before is None:
            before = _area(now, left, top)
    assert 22 <= shown <= 26
    colours = {}
    for old, new, wanted in zip(before, after, mark_pixels(which), strict=True):
        for a, b, pixel in zip(old, new, wanted, strict=True):
            assert colours.setdefault(pixel, b) == b if pixel else a == b
    assert len(set(colours.values())) == len(colours) >= 2


def _place(cpu) -> tuple[bytes, bytes]:
    """The map, the party's tile, and the list of the places to go back to."""
    return bytes(cpu.ram[0x1700:0x1708]), bytes(cpu.ram[0x172C:0x1780])


@pytest.mark.parametrize(
    "leave",
    ["FD 0A", "FD 0B", "D3", "FD 0B FE 1B 05 05 00", "FE 1B 05 05 00", "FE 00 10 1B 00 FD 0A"],
)
def test_leaving_a_room_while_the_camera_is_away(editor, leave):
    """The party ends up where it would without the camera, and so do later ways back."""
    ends = []
    for camera in ("FC 07 0C 0A 03", ""):
        cpu = begin(make_editor(editor.session.rom), f"{camera} {leave} E9 01 F2 C8 FF")
        for _ in screens(cpu, 1500):
            pass
        cpu.next_screen(100)
        ends.append(_place(cpu))
    assert ends[0] == ends[1]
