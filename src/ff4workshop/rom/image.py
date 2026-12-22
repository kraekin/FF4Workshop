"""Loading and identifying the source ROM. The source file is only ever read."""

import hashlib
import zlib
from dataclasses import dataclass
from pathlib import Path

from ff4workshop.errors import RomError

ROM_SIZE = 0x100000
COPIER_HEADER_SIZE = 0x200
SUPPORTED_SHA1 = "41a74eb369a7a91815529ef99ab1b20e2bdf3e26"

# CRC32 values listed by the disassembly, used only for clearer messages.
OTHER_VERSIONS = {
    0x65D0A825: "the US 1.0 version",
    0x21027C5D: "the Japanese 1.0 version",
    0xCAA15E97: "the Japanese 1.1 version",
}


@dataclass(frozen=True)
class RomImage:
    """The clean US 1.1 ROM, without a copier header."""

    data: bytes
    path: Path | None = None

    @classmethod
    def load(cls, path: Path | str) -> "RomImage":
        source = Path(path)
        try:
            size = source.stat().st_size
            if size not in (ROM_SIZE, ROM_SIZE + COPIER_HEADER_SIZE):
                raise RomError(
                    f"{source.name} is {size:,} bytes. The clean US 1.1 ROM is {ROM_SIZE:,} bytes."
                )
            raw = source.read_bytes()
        except OSError as error:
            raise RomError(f"Could not read {source}: {error.strerror or error}") from error
        return cls.from_bytes(raw, source.resolve())

    @classmethod
    def from_bytes(cls, raw: bytes, path: Path | None = None) -> "RomImage":
        data = raw[COPIER_HEADER_SIZE:] if len(raw) == ROM_SIZE + COPIER_HEADER_SIZE else raw
        if hashlib.sha1(data).hexdigest() != SUPPORTED_SHA1:
            other = OTHER_VERSIONS.get(zlib.crc32(data))
            if other:
                raise RomError(f"This is {other}. FF4Workshop needs the US 1.1 version.")
            raise RomError(
                "This is not a clean copy of the US 1.1 version. "
                "It may be a different version or already modified."
            )
        return cls(bytes(data), path)
