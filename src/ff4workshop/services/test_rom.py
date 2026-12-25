"""Building the temporary ROM that starts straight into a test.

The ROM is doubled to 2 MB, if it is not that size yet. The last bank holds a saved game and
a little code. The game's start-up skips the title and load menu, and calls that code
instead. It copies the saved game into memory, as loading a save does, and the game carries
on from there.
"""

from dataclasses import dataclass

from ff4workshop.errors import DataError, ExportError
from ff4workshop.model.maps import is_high
from ff4workshop.model.scripts import HALF
from ff4workshop.project.document import Project
from ff4workshop.project.session import Session
from ff4workshop.rom.address import to_cpu, to_offset
from ff4workshop.rom.checksum import CHECKSUM, SIZE_2MB, SIZE_BYTE, checksum_bytes
from ff4workshop.rom.space import EXPANDED_SIZE, TEST_BANK
from ff4workshop.services.export import build_rom
from ff4workshop.services.game_state import SIZE, GameState

_CODE = TEST_BANK << 16 | 0x8000
_STATE = TEST_BANK << 16 | 0x9000
_END = 0xFF
_BATTLE = 0xEC
_BATTLE_EVENT = 0x10
"""The opening scene. A test never needs it, so its place is used for a test battle."""

# What the patched places must hold in the clean ROM.
_TITLE = (0x00803D, bytes.fromhex("20FA85"))
_LOAD_MENU = (0x008040, bytes.fromhex("220C8001"))
_MAIN_LOOP = (0x0080B4, bytes.fromhex("2223CA15"))
_RUN_EVENT = (0x00DF63, bytes.fromhex("643E0A263E"))
_FAR_RETURN = (0x00FFBF, bytes.fromhex("6B"))
_NO_OPERATION = 0xEA
_LOADED = 0x7FB
"""Where a saved game says that it is one. The game only checks that it is not zero."""
_RUN_FIRST = 2


@dataclass(frozen=True)
class TestStart:
    __test__ = False  # Not a pytest class.

    state: GameState
    event: int | None = None
    """An event to run as soon as the map appears."""
    battle: int | None = None
    random_battles: bool = False


def _boot_code(state: GameState) -> bytes:
    """Load the saved game. Called in place of the title and load menu."""
    code = bytearray()
    code += bytes.fromhex("8B 0B")  # phb, phd
    code += bytes.fromhex("C2 20")  # 16-bit A
    code += b"\xa2" + (_STATE & 0xFFFF).to_bytes(2, "little")  # ldx #state
    code += bytes.fromhex("A0 00 10")  # ldy #$1000
    code += b"\xa9" + (SIZE - 1).to_bytes(2, "little")  # lda #size - 1
    code += bytes((0x54, 0x7E, _STATE >> 16))  # mvn
    code += bytes.fromhex("E2 20")  # 8-bit A
    code += bytes.fromhex("A9 00 48 AB")  # data bank 0
    code += bytes.fromhex("AE AE 16 8E 37 1A")  # button settings
    code += bytes.fromhex("AE B0 16 8E 39 1A")
    code += bytes.fromhex("AD B2 16 8D 3B 1A")
    code += bytes.fromhex("A2 E4 1B 8E 5F 1A")  # the menu has been set up
    code += bytes.fromhex("9C 3C 1A 9C 9A 1B 9C 8A 1B")
    code += bytes.fromhex("A2 D8 FF 8E A5 1B")
    code += bytes.fromhex("22 1C 80 01")  # jsl: use the button settings
    code += bytes.fromhex("A9 90 8D 00 1E")  # stereo or mono
    code += bytes.fromhex("AD B6 16 29 01 8D 01 1E")
    code += bytes.fromhex("22 04 80 04")  # jsl: send to the sound program
    for slot, who in enumerate(state.party):
        if who:
            code += bytes((0xA9, slot)) + bytes.fromhex("22 06 80 03")  # jsl: update equipment
    code += bytes.fromhex("A9 01 2B AB 6B")  # lda #1, pld, plb, rtl
    return bytes(code)


def _event_code(event: int) -> bytes:
    """Run an event once, from the main loop, the way a trigger does."""
    body = bytearray()
    body += bytes.fromhex("A9 01 8F FB 17 00")  # lda #1, sta $17FB: done
    body += bytes.fromhex("85 B1 64 AB")  # an event is running, nobody is walking
    body += bytes.fromhex("85 D5")  # sta $D5: the party can move, or its first step gets lost
    if event < HALF:
        start = bytes((0xA9, event))  # lda #event
        start += b"\x5c" + _RUN_EVENT[0].to_bytes(3, "little")  # jml
    else:
        # Skip the part that works out the place in the list of pointers from one byte.
        low, high = (event * 2).to_bytes(2, "little")
        start = bytes((0xA9, low, 0x85, 0x3D, 0xA9, high, 0x85, 0x3E))  # lda, sta $3D, $3E
        start += b"\x5c" + (_RUN_EVENT[0] + 7).to_bytes(3, "little")  # jml
    # Event code returns within bank 0, so send it to a far return there.
    body += bytes.fromhex("4B")  # phk
    body += bytes((0x62, len(start) + 2, 0))  # per: come back to after the jump
    body += b"\xf4" + ((_FAR_RETURN[0] & 0xFFFF) - 1).to_bytes(2, "little")  # pea
    body += start
    body += bytes.fromhex("64 B1")  # stz $B1
    code = bytearray(b"\x22" + _MAIN_LOOP[1][1:])  # jsl: what was here before
    code += bytes.fromhex("AF FB 17 00 C9") + bytes([_RUN_FIRST])  # lda $17FB, cmp #2
    code += bytes((0xD0, len(body)))  # bne done
    return bytes(code + body) + b"\x6b"  # rtl


def build_test_rom(session: Session, start: TestStart) -> bytes:
    event = start.event
    if start.battle is not None:
        session, event = _with_battle(session, start), _BATTLE_EVENT
    rom = bytearray(build_rom(session))
    for address, expected in (_TITLE, _LOAD_MENU, _MAIN_LOOP, _RUN_EVENT, _FAR_RETURN):
        at = to_offset(address)
        if rom[at : at + len(expected)] != expected:
            raise ExportError(f"The start-up code at ${address:06X} is not what it should be")
    if not start.random_battles:
        for key in ("mapBattleProbability", "worldBattleProbability"):
            table = session.table(key)
            rom[table.offset : table.end] = bytes(table.end - table.offset)
    state = bytearray(start.state.data)
    boot = _boot_code(start.state)
    rom += bytes([_END]) * (EXPANDED_SIZE - len(rom))
    _put(rom, _CODE, boot)
    _put(rom, _TITLE[0], bytes([_NO_OPERATION] * 3))
    _put(rom, _LOAD_MENU[0], b"\x22" + _CODE.to_bytes(3, "little"))
    state[_LOADED] = 1 if event is None else _RUN_FIRST
    if event is not None:
        hook = _CODE + len(boot)
        _put(rom, hook, _event_code(event))
        _put(rom, _MAIN_LOOP[0], b"\x22" + hook.to_bytes(3, "little"))
    _put(rom, _STATE, bytes(state))
    rom[SIZE_BYTE] = SIZE_2MB
    rom[CHECKSUM : CHECKSUM + 4] = checksum_bytes(rom)
    return bytes(rom)


def _with_battle(session: Session, start: TestStart) -> Session:
    """A copy of the project where a single battle replaces the opening scene."""
    high = is_high(start.state.map or 0)
    if high != (start.battle >= 256):
        raise DataError("Battles 256 and up only work on underground and moon maps")
    copy = copy_of(session)
    replace_event(copy, _BATTLE_EVENT, bytes((_BATTLE, start.battle & 0xFF, _END)))
    return copy


def copy_of(session: Session) -> Session:
    """The same edits in a session that is only for a test."""
    path = session.rom.path or session.project.rom_path
    return Session(session.rom, Project("Test", path, session.edits(), expanded=session.expanded))


def replace_event(session: Session, event: int, data: bytes) -> None:
    session.separate("eventScript", event)
    session.set_entry("eventScript", event, data)


def _put(rom: bytearray, address: int, data: bytes) -> None:
    at = to_offset(address)
    assert to_cpu(at) & 0x7FFFFF == address & 0x7FFFFF
    rom[at : at + len(data)] = data
