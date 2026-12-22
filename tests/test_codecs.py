import random

import pytest

from ff4workshop.codecs import graphics, tilemap
from ff4workshop.codecs.monster import pack_monster, unpack_monster
from ff4workshop.codecs.record import fields
from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.codecs.text import TextCodec
from ff4workshop.errors import DataError
from ff4workshop.schema.tables import load_schema

RANDOM = random.Random(4)


def test_map_runs():
    assert tilemap.pack(b"\x05") == b"\x05"
    assert tilemap.pack(b"\x05\x05") == b"\x85\x01"
    assert tilemap.pack(b"\x05" * 257) == b"\x85\xff\x05"
    tiles = bytes(RANDOM.choice((1, 1, 1, 2, 3)) for _ in range(tilemap.FIELD_SIZE))
    assert tilemap.unpack_field(tilemap.pack(tiles)) == tiles


def test_field_layout_ignores_extra_tiles_and_refuses_short_ones():
    assert len(tilemap.unpack_field(b"\x81\xff" * 5)) == tilemap.FIELD_SIZE
    with pytest.raises(DataError):
        tilemap.unpack_field(b"\x81\xff")
    with pytest.raises(DataError, match="middle of a run"):
        tilemap.unpack(b"\x81")
    with pytest.raises(DataError, match="does not exist"):
        tilemap.pack(b"\x80")


def test_world_row_groups():
    row = b"\x10\x73\x74\x75" + b"\x7f" * 3 + b"\x05" * 2
    packed = tilemap.pack_world_row(row, grouped=True)
    assert packed == b"\x10\x7f\x7f\x7f\x85\x01\xff"
    assert tilemap.unpack_world_row(packed, grouped=True) == row
    alone = tilemap.pack_world_row(b"\x10\x01\x01\x01", grouped=True)
    assert alone == b"\x90\x00\x81\x02\xff"
    assert tilemap.unpack_world_row(alone, grouped=True) == b"\x10\x01\x01\x01"
    plain = tilemap.pack_world_row(b"\x10\x10\x01")
    assert tilemap.unpack_world_row(plain) == b"\x10\x10\x01"


@pytest.mark.parametrize("depth", [2, 3, 4])
def test_tiles(depth):
    data = RANDOM.randbytes(depth * 8 * 5)
    pixels = graphics.unpack_tiles(data, depth)
    assert len(pixels) == 5 * 64 and max(pixels) < 1 << depth
    assert graphics.pack_tiles(pixels, depth) == data


def test_tile_bit_order():
    # Plane 0 of the first row holds only the leftmost pixel.
    assert graphics.unpack_tiles(b"\x80" + bytes(23), 3)[:8] == b"\x01" + bytes(7)
    with pytest.raises(DataError, match="does not fit"):
        graphics.pack_tiles(b"\x08" * 64, 3)


def test_colours():
    assert graphics.to_rgb(0x7FFF) == (255, 255, 255)
    assert graphics.to_rgb(0x001F) == (255, 0, 0)
    for colour in range(0x8000):
        assert graphics.from_rgb(*graphics.to_rgb(colour)) == colour
    assert (
        graphics.pack_palette(graphics.unpack_palette(b"\xff\xff\x34\x12")) == b"\xff\xff\x34\x12"
    )


def test_world_graphics():
    data = RANDOM.randbytes(32)
    assert graphics.pack_linear4(graphics.unpack_linear4(data)) == data


def test_fixed_text_is_padded():
    codec = TextCodec(load_schema(), "fixedLength")
    data = codec.encode("Cecil", 6)
    assert len(data) == 6 and data[-1] == 0xFF
    assert codec.decode(data) == "Cecil"
    with pytest.raises(DataError, match="2 characters too long"):
        codec.encode("Paladins", 6)


def test_dialogue_codes():
    codec = TextCodec(load_schema(), "dialog")
    text = "{char00}: Wait{wait:20}\n{x0B}the end{song:3}"
    data = codec.encode(text)
    assert data[-1] == 0
    assert codec.decode(data) == text
    assert codec.length(data + b"\x01\x02") == len(data)


@pytest.mark.parametrize("text", ["{nonsense}", "{wait:999}", "{end}", "é", "{nonsense:1}", "{"])
def test_bad_text_is_refused(text):
    with pytest.raises(DataError):
        TextCodec(load_schema(), "dialog").encode(text)


def test_text_uses_the_shortest_encoding():
    codec = TextCodec(load_schema(), "dialog")
    pairs = [text for text in codec._plain if len(text) == 2]
    assert len(codec.encode(pairs[0] + pairs[1])) == 3


def test_event_script():
    codec = ScriptCodec(load_schema(), "event")
    data = bytes([0x01, 0xE2, 0x00, 0x05, 0xFE, 1, 2, 3, 4, 0xEB, 2, 3, 0xFF])
    commands = codec.decode(data)
    assert [command.key for command in commands][1:] == ["spell", "map", "repeat", "end"]
    assert codec.encode(commands) == data
    with pytest.raises(DataError, match="ends inside"):
        codec.decode(b"\xfe\x01")


def test_monster_record():
    packed = bytes(range(1, 10)) + bytes([0x90, 1, 2, 3, 9])
    record = unpack_monster(packed)
    assert record[10:13] == bytes([1, 2, 3]) and record[17] == 9
    assert pack_monster(record) == packed
    # A value in a group that was left out adds the group.
    changed = bytearray(record)
    changed[19] = 7
    assert pack_monster(bytes(changed)) == packed[:9] + bytes([0x94, 1, 2, 3, 9, 7])
    # Unused bytes after the record are kept.
    assert pack_monster(unpack_monster(packed + b"\x55")) == packed + b"\x55"


def test_record_fields_keep_other_bits():
    layout = {
        "type": "assembly",
        "assembly": {
            "low": {"type": "property", "name": "Low", "begin": 0, "mask": 0x0F},
            "wide": {"type": "property", "name": "Wide", "begin": 1, "mask": 0x01FF},
        },
    }
    found = fields(layout)
    data = bytes([0xA5, 0xFF, 0xFF])
    assert found["low"].read(data) == 5 and found["low"].highest == 15
    assert found["low"].write(data, 2) == bytes([0xA2, 0xFF, 0xFF])
    assert found["wide"].write(data, 0) == bytes([0xA5, 0x00, 0xFE])
    with pytest.raises(DataError, match="0 to 15"):
        found["low"].write(data, 16)
