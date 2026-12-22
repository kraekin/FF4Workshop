"""The drawing tools' choice of tiles, with made-up maps."""

import pytest

from ff4workshop.errors import DataError
from ff4workshop.services import painting
from ff4workshop.services.painting import Pattern
from ff4workshop.services.stamps import StampLibrary

EMPTY = bytes(1024)


def test_patterns_repeat_from_the_starting_tile():
    pattern = Pattern(2, 2, ((None, bytes((1, 2, 3, 4))),))
    cells = painting.block(5, 5, 4, 3)
    tiles = painting.paint({0: EMPTY, 1: EMPTY}, pattern, 0, cells, (5, 5))
    rows = [tiles[0][y * 32 + 5 : y * 32 + 9] for y in range(5, 8)]
    assert rows == [bytes((1, 2, 1, 2)), bytes((3, 4, 3, 4)), bytes((1, 2, 1, 2))]
    assert tiles[1] == EMPTY and sum(map(bool, tiles[0])) == 12


def test_two_layers_are_painted_together():
    pattern = Pattern(1, 1, ((0, b"\x05"), (1, b"\x06")))
    tiles = painting.paint({0: EMPTY, 1: EMPTY}, pattern, 0, {40}, (8, 1))
    assert (tiles[0][40], tiles[1][40]) == (5, 6)
    # A map without layer 2 only gets the first.
    assert painting.paint({0: EMPTY}, pattern, 0, {40}, (8, 1)).keys() == {0}


def test_blocks_stay_on_the_map():
    assert painting.block(-2, -2, 3, 3) == {0}
    assert painting.block(31, 31, 5, 5) == {1023}
    assert painting.between((-9, 3), (40, 1)) == (0, 1, 32, 3)


def test_fast_strokes_have_no_gaps():
    points = list(painting.line((2, 3), (9, 7)))
    assert points[0] == (2, 3) and points[-1] == (9, 7)
    for a, b in zip(points, points[1:], strict=False):
        assert max(abs(a[0] - b[0]), abs(a[1] - b[1])) == 1


def test_dragging_a_block_lays_it_side_by_side():
    pattern = Pattern(3, 2, ((None, bytes(6)),))
    assert painting.snap((12, 10), (10, 10), pattern) == (10, 10)
    assert painting.snap((13, 12), (10, 10), pattern) == (13, 12)
    assert painting.snap((9, 9), (10, 10), pattern) == (7, 8)


def test_filling_stops_at_other_tiles_and_edges():
    tiles = bytearray(EMPTY)
    for y in range(32):
        tiles[y * 32 + 10] = 1
    left = painting.same_area(bytes(tiles), 0, 0)
    assert len(left) == 320
    assert len(painting.same_area(bytes(tiles), 0, 0, everywhere=True)) == 1024 - 32
    assert len(painting.same_area(bytes(tiles), 10, 5)) == 32


def test_copying_one_or_both_layers():
    layers = {0: bytes(i % 128 for i in range(1024)), 1: bytes([7]) * 1024}
    one = painting.copy(layers, (1, 1, 2, 2), 0, both=False)
    assert one.layers == ((None, bytes((33, 34, 65, 66))),)
    both = painting.copy(layers, (1, 1, 2, 2), 0, both=True)
    assert both.layers == ((0, bytes((33, 34, 65, 66))), (1, bytes([7]) * 4))
    assert both.targets(0) == {0, 1} and one.targets(1) == {1}


def test_damaged_patterns_are_refused():
    for size, tiles in (((2, 2), bytes(3)), ((1, 1), b"\x80"), ((257, 1), bytes(257))):
        with pytest.raises(DataError):
            Pattern(*size, ((None, tiles),))


def test_stamps_are_kept(tmp_path):
    library = StampLibrary(tmp_path / "stamps.json")
    assert library.all() == []
    pattern = Pattern(2, 1, ((0, b"\x01\x02"), (1, b"\x03\x04")))
    stamp = library.add("House", 4, pattern)
    library.add("Tree", 5, Pattern.single(9))
    again = StampLibrary(tmp_path / "stamps.json")
    assert again.for_tileset(4) == [stamp]
    again.rename(stamp, "Inn")
    assert [item.name for item in again.all()] == ["Inn", "Tree"]
    again.remove(again.all()[0])
    assert [item.name for item in again.all()] == ["Tree"]
    (tmp_path / "stamps.json").write_text("[1]")
    with pytest.raises(DataError):
        again.all()
