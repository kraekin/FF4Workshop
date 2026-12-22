from pathlib import Path

import pytest

from ff4workshop.errors import RomError
from ff4workshop.project.session import Session
from ff4workshop.rom.image import RomImage

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="session")
def rom() -> RomImage:
    """The clean ROM from the project root. Tests that need it are skipped without it."""
    for path in sorted(ROOT.glob("*.s[fm]c")):
        try:
            return RomImage.load(path)
        except RomError:
            continue
    pytest.skip("The US 1.1 ROM is not in the project root")


@pytest.fixture
def session(rom: RomImage) -> Session:
    return Session.new(rom, "Test")
