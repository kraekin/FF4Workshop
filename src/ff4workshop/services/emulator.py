"""Starting the user's own emulator with a test ROM."""

import subprocess
from pathlib import Path

from ff4workshop.errors import WorkshopError
from ff4workshop.project.files import write_atomic

TEST_ROM_NAME = "FF4Workshop test.sfc"


class EmulatorError(WorkshopError):
    """The emulator is missing or cannot be started."""


def launch(emulator: Path, folder: Path, rom: bytes) -> Path:
    """Write the test ROM and open it. Its own name keeps it away from real saves."""
    if not emulator.is_file():
        raise EmulatorError(f"{emulator} does not exist. Choose the emulator again.")
    target = folder / TEST_ROM_NAME
    try:
        write_atomic(target, rom)
        subprocess.Popen(
            [str(emulator), str(target)],
            cwd=emulator.parent,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as error:
        reason = error.strerror or error
        raise EmulatorError(f"The test could not be started: {reason}") from error
    return target
