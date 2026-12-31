import pytest

from ff4workshop.errors import DataError, ExportError, RomError
from ff4workshop.rom.address import to_cpu, to_offset
from ff4workshop.rom.checksum import CHECKSUM, checksum_bytes, has_valid_checksum
from ff4workshop.rom.image import ROM_SIZE, RomImage


def test_addresses():
    assert to_offset(0x008000) == 0
    assert to_offset(0x159C84) == 0xA9C84
    assert to_offset(0x959C84) == 0xA9C84
    for offset in (0, 0x7FFF, 0x8000, 0xFFFFF, 0x1FFFFF, 0x2FFFFF):
        assert to_offset(to_cpu(offset)) == offset


@pytest.mark.parametrize("address", [0x7E0000, 0x001000, -1, 0x1000000, 0x608000])
def test_addresses_outside_the_rom(address):
    with pytest.raises(DataError):
        to_offset(address)


def test_checksum_does_not_depend_on_the_old_one():
    data = bytearray(range(256)) * 0x100
    first = checksum_bytes(data)
    data[CHECKSUM : CHECKSUM + 4] = first
    assert has_valid_checksum(data)
    assert checksum_bytes(data) == first


def test_the_checksum_of_three_megabytes_counts_the_last_one_twice():
    data = bytearray(0x300000)
    data[0x1FFFFF], data[0x2FFFFF] = 1, 4
    assert int.from_bytes(checksum_bytes(data)[2:], "little") == 1 + 2 * 4 + 0x1FE
    with pytest.raises(ExportError):
        checksum_bytes(bytes(0x380000 - 0x8000))


def test_wrong_files_are_refused(tmp_path):
    with pytest.raises(RomError, match="Could not read"):
        RomImage.load(tmp_path / "missing.sfc")
    (tmp_path / "small.sfc").write_bytes(b"no")
    with pytest.raises(RomError, match="bytes"):
        RomImage.load(tmp_path / "small.sfc")
    with pytest.raises(RomError, match="not a clean copy"):
        RomImage.from_bytes(bytes(ROM_SIZE))


def test_copier_header_is_removed(rom):
    assert RomImage.from_bytes(bytes(0x200) + rom.data).data == rom.data


def test_changed_rom_is_refused(rom):
    with pytest.raises(RomError):
        RomImage.from_bytes(rom.data[:-1] + b"\x00")
