"""Reading battery save files, so that a real playthrough can be a starting point."""

from dataclasses import dataclass
from pathlib import Path

from ff4workshop.errors import DataError
from ff4workshop.project.files import write_atomic
from ff4workshop.project.session import Session
from ff4workshop.services.game_state import SIZE, GameState

SLOTS = 4
_CHECKSUM = 0x7FC
_MARKER = 0x7FE
_MARKER_VALUE = 0x1BE4
_SUFFIX = ".ff4save"


@dataclass(frozen=True)
class SavedGame:
    name: str
    data: bytes


def checksum(slot: bytes) -> int:
    """The game adds up 2,042 overlapping words."""
    total = carry = 0
    for at in range(0x7FA):
        total += (slot[at] | slot[at + 1] << 8) + carry
        carry, total = total >> 16, total & 0xFFFF
    return total


def read_saves(path: Path | str) -> list[SavedGame]:
    """Return the slots that hold a valid saved game."""
    source = Path(path)
    try:
        data = source.read_bytes()
    except OSError as error:
        raise DataError(f"Could not read {source}: {error.strerror or error}") from error
    if len(data) < SIZE * SLOTS:
        raise DataError(f"{source.name} is too small to be a save from this game")
    found = []
    for index in range(SLOTS):
        slot = data[index * SIZE : (index + 1) * SIZE]
        marker = int.from_bytes(slot[_MARKER : _MARKER + 2], "little")
        stored = int.from_bytes(slot[_CHECKSUM : _CHECKSUM + 2], "little")
        if marker == _MARKER_VALUE and stored == checksum(slot):
            found.append(SavedGame(f"Slot {index + 1}", slot))
    if not found:
        raise DataError(f"{source.name} has no valid saved game in it")
    return found


def state_from(session: Session, save: SavedGame) -> GameState:
    return GameState(session, save.data)


class SaveLibrary:
    """Imported saves, kept as one small file each."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def all(self) -> list[SavedGame]:
        found = []
        for path in sorted(self._folder.glob(f"*{_SUFFIX}"), key=lambda path: path.name.lower()):
            data = path.read_bytes()
            if len(data) == SIZE:
                found.append(SavedGame(path.stem, data))
        return found

    def add(self, name: str, save: SavedGame) -> SavedGame:
        """Keep a save. A name already in use gets a number."""
        clean = "".join(c for c in name if c.isalnum() or c in " -_()").strip() or "Save"
        free, number = clean, 2
        while self._path(free).exists():
            free, number = f"{clean} {number}", number + 1
        write_atomic(self._path(free), save.data)
        return SavedGame(free, save.data)

    def remove(self, save: SavedGame) -> None:
        self._path(save.name).unlink(missing_ok=True)

    def _path(self, name: str) -> Path:
        return self._folder / f"{name}{_SUFFIX}"
