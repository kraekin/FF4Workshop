import pytest

from ff4workshop.errors import DataError
from ff4workshop.model.entries import OUTSIDE, join, split
from ff4workshop.schema.tables import Pointers, Table


def table(**changes) -> Table:
    values = {"key": "t", "name": "Test", "kind": "array", "offset": 8, "length": 6, "count": 4}
    return Table(**(values | changes))


def pointers(count: int = 4) -> Pointers:
    return Pointers(offset=0, count=count, size=2, base=8, cpu=False)


def rom(targets: list[int], data: bytes) -> bytes:
    return b"".join(t.to_bytes(2, "little") for t in targets) + data


def test_shared_entries():
    source = rom([0, 2, 2, 5], b"aabbbc")
    shared = table(pointers=pointers())
    entries = split(source, shared)
    assert [entries[i] for i in range(4)] == [b"aa", b"bbb", b"bbb", b"c"]
    assert entries.users(1) == (1, 2)
    assert join(shared, entries) == (b"aabbbc", source[:8])

    both = entries.with_data(1, b"X")
    assert both[2] == b"X"
    one = entries.separated(1).with_data(1, b"X")
    assert (one[1], one[2]) == (b"X", b"bbb")
    assert entries.separated(0) is entries


def test_sequential_entries_can_be_empty():
    source = rom([0, 2, 2, 5], b"aabbbc")
    ordered = table(pointers=pointers(), sequential=True)
    entries = split(source, ordered)
    assert [entries[i] for i in range(4)] == [b"aa", b"", b"bbb", b"c"]
    data, moved = join(ordered, entries.with_data(1, b"zz"))
    assert data == b"aazzbbbc"
    assert moved == rom([0, 2, 4, 7], b"")


def test_pointer_outside_the_table():
    source = rom([0, 2, 90, 5], b"aabbbc")
    with pytest.raises(DataError, match="outside"):
        split(source, table(pointers=pointers()))
    allowed = table(pointers=pointers(), outside=True)
    entries = split(source, allowed)
    assert entries.refs[2] == OUTSIDE and entries[2] == b""
    assert join(allowed, entries) == (b"aabbbc", source[:8])
    with pytest.raises(DataError):
        entries.with_data(2, b"x")
    # It can get data of its own, after that of the others.
    own = entries.separated(2).with_data(2, b"x")
    assert own[2] == b"x" and not own.outside
    data, places = join(allowed, own)
    assert data == b"aabbbcx" and places[:4] == source[:4] and places[4] == 6


def test_fixed_and_terminated_entries():
    source = bytes(8) + b"ab\0c\0\0"
    fixed = table(item_length=2, count=3)
    with pytest.raises(DataError, match="must stay 2 bytes"):
        join(fixed, split(source, fixed).with_data(0, b"abc"))
    ended = table(terminator=0, count=3)
    entries = split(source, ended)
    assert entries.blocks == (b"ab\0", b"c\0", b"\0")
    with pytest.raises(DataError, match="expected 9"):
        split(source, table(terminator=0, count=9))


def test_pointer_range_is_checked():
    far = table(pointers=pointers(), offset=0x20000)
    with pytest.raises(DataError, match="too far"):
        join(far, split(rom([0, 2, 2, 5], b"aabbbc"), table(pointers=pointers())))
