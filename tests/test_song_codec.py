import pytest

from ff4workshop.codecs.effects import START, join_effects, moved, read_effect, split_effects
from ff4workshop.codecs.song import (
    AGAIN,
    LONGEST,
    PAN,
    VOLUME,
    Change,
    Channel,
    Note,
    Song,
    read_channel,
    read_song,
    size_of,
    write_channel,
    write_song,
)
from ff4workshop.codecs.song_packing import pieces, possible
from ff4workshop.errors import DataError
from ff4workshop.model.scripts import ENDLESS_SOUNDS


def scale(count: int, start: int = 0) -> tuple[Note, ...]:
    return tuple(Note(start + 24 * i, 24, 60 + i % 12) for i in range(count))


def trip(channel: Channel) -> bytes:
    data = write_channel(channel, 0x2010)
    assert read_channel(data, 0x2010, 0x2010) == channel
    return data


def test_every_original_song_packs_again(session):
    total = 0
    for number, data in enumerate(session.entries("songScripts")):
        if number == 53:
            continue  # It is long, and has a test of its own.
        song = read_song(data)
        packed = write_song(song)
        assert read_song(packed) == song, number
        total += len(packed)
    assert total < 0.9 * sum(len(data) for data in session.entries("songScripts"))


def test_the_longest_song_packs_again(session):
    song = read_song(session.entries("songScripts")[53])
    assert read_song(write_song(song)) == song


def test_repeats_are_written_once():
    assert len(trip(Channel(scale(12) * 1, (), 288))) < 20
    many = tuple(Note(24 * i, 24, 60 + i % 4) for i in range(400))
    assert len(trip(Channel(many, (), 9600))) < 16
    # The same start with two endings.
    first, second = scale(12), tuple(Note(24 * i, 24, 50 + i) for i in range(2))
    notes = (*first, second[0], *first, second[1])
    notes = tuple(Note(24 * i, 24, note.pitch) for i, note in enumerate(notes))
    assert len(trip(Channel(notes, (), 24 * len(notes)))) < 28


def test_a_part_that_goes_up_each_time():
    notes = tuple(Note(24 * i, 24, 24 + 12 * (i // 4) + i % 4) for i in range(20))
    assert len(trip(Channel(notes, (), 480))) < 16


def test_long_notes_and_rests():
    notes = (Note(0, 7, 60), Note(20, 1000, 61), Note(1020, 192, 61))
    trip(Channel(notes, (), 1300))
    # The change is in the middle of a note.
    trip(Channel(notes, (Change(500, VOLUME, bytes(3)),), 1300))


def test_lengths_that_cannot_be_written():
    assert [length for length in range(1, 400) if not possible(length)] == [1, 2, 5]
    assert all(sum(pieces(length)) == length for length in range(6, 1000))
    with pytest.raises(DataError, match="only 2"):
        write_channel(Channel((Note(0, 2, 60),), (), 2), 0x2010)


def test_where_a_channel_repeats():
    channel = Channel(scale(8), (Change(96, AGAIN),), 192)
    assert channel.again == 96
    trip(channel)
    with pytest.raises(DataError, match="too short"):
        write_channel(Channel(scale(2), (Change(48, AGAIN),), 48), 0x2010)


def test_a_repeat_is_where_the_script_goes_back_to():
    # The first note has another octave the second time, so what comes after it is repeated.
    script = bytes((0xDA, 5, 5, 0xDA, 6, 5, 0xE1, 20, 0xF4, 0x12, 0x20))
    channel = read_channel(script, 0x2010, 0x2010)
    assert channel.again == 48 and [note.pitch for note in channel.notes] == [60, 72, 85, 84]


def test_a_repeat_stays_where_it_was_put():
    """Even if it could be earlier, because what is before it sounds like its end."""
    notes = tuple(Note(48 * i, 48, 60 + i % 2) for i in range(6))
    for at in (0, 48, 96, 144, 192):
        channel = Channel(notes, (Change(at, AGAIN),), 288)
        assert read_channel(write_channel(channel, 0x2010), 0x2010, 0x2010) == channel


def test_a_repeat_before_a_long_note():
    """The first note is written in pieces, and the second time another note comes before it."""
    for length in (120, 312, 500, 1000):
        notes = (Note(0, 48, 50), Note(48, length, 60), Note(48 + length, 96, 62))
        for again in (0, 48):
            trip(Channel(notes, (Change(again, AGAIN),), length + 144))
        middle = Change(48 + 96, VOLUME, bytes((0, 0, 9)))
        trip(Channel(notes, (Change(48, AGAIN), middle), length + 144))


def test_a_repeat_in_the_middle_of_a_note():
    held = Note(48, 96, 60)
    trip(Channel((Note(0, 48, 62), held), (Change(96, AGAIN),), 144))
    trip(Channel((Note(0, 48, 62), held), (Change(96, AGAIN), Change(96, PAN, bytes(3))), 144))
    # The last note goes on in the repeated part, so that it is the same note.
    script = bytes((0xDA, 5, 5, 0xC3 + 5, 10, 5, 0xF4, 0x13, 0x20))
    channel = read_channel(script, 0x2010, 0x2010)
    assert channel == Channel((Note(0, 96, 60), Note(96, 48, 60)), (Change(0, AGAIN),), 144) or (
        read_channel(write_channel(channel, 0x2010), 0x2010, 0x2010) == channel
    )


def test_commands_in_a_long_note_are_not_a_part_of_their_own():
    """The game would let the note go too early at the end of such a part."""
    loud, side = Change(96, VOLUME, bytes((0, 0, 9))), Change(96, PAN, bytes((0, 0, 9)))
    data = trip(Channel((Note(0, 192, 60),), (loud,) * 6 + (side,) * 6, 192))
    assert 0xE0 not in data
    data = trip(Channel((Note(0, 96, 60),), (loud,) * 6 + (side,) * 6, 192))
    assert 0xE0 in data


def test_the_longest_channel():
    assert trip(Channel((Note(0, 48, 60),), (), LONGEST))
    assert trip(Channel((Note(0, 48, 60),), (Change(0, AGAIN),), LONGEST))
    late = Change(LONGEST - 192, AGAIN)
    assert trip(Channel((Note(LONGEST - 48, 48, 60),), (late,), LONGEST))
    long = Channel((Note(0, 48, 60),), (), LONGEST + 48)
    with pytest.raises(DataError, match="800,000 ticks"):
        write_song(Song((long, *(None,) * 7)))
    with pytest.raises(DataError, match="800,000 ticks"):
        join_effects([b""], [long])


def test_too_long_a_song():
    notes = tuple(Note(24 * i, 24, 30 + pow(3, i, 7919) % 60) for i in range(2500))
    with pytest.raises(DataError, match="room for 4,096"):
        write_song(Song((Channel(notes, (), 60000), *(None,) * 7)))


@pytest.mark.parametrize(
    ("script", "message"),
    [
        (b"\x05\xf4\x00\x30", "leaves its place"),
        (b"\x05\xf0", "without a start"),
        (b"\xe0\x01" * 5 + b"\x05\xf1", "Too many"),
        (b"\xe1\xf4\x10\x20", "without a note"),
    ],
)
def test_broken_scripts(script, message):
    with pytest.raises(DataError, match=message):
        read_channel(script, 0x2010, 0x2010)


# Sound effects


def effects(session) -> tuple[bytes, list[bytes], list[bytes]]:
    scripts = session.entries("soundEffectScripts")[0]
    pointers = list(session.entries("soundEffectPointers"))
    return scripts, pointers, split_effects(scripts, pointers)


def test_every_sound_effect(session):
    scripts, pointers, parts = effects(session)
    assert join_effects(parts, parts) == (scripts, pointers)
    at, endless = START, set()
    for index, part in enumerate(parts):
        if channel := read_effect(part, at):
            packed = write_channel(channel, at)
            assert read_channel(packed, at, at) == channel
            if channel.again is not None:
                endless.add(index // 2)
            # Only whole commands, so that the jumps in it can be found.
            place = 0
            while place < len(part):
                place += 1 + size_of(part[place])
            assert place == len(part)
        at += len(part)
    assert endless == ENDLESS_SOUNDS


def test_scripts_can_move(session):
    scripts, pointers, parts = effects(session)
    changed = list(parts)
    changed[3] = read_effect(parts[3], int.from_bytes(pointers[3], "little")) or Channel()
    changed[2] = Channel(scale(3), (), 72)
    new_scripts, new_pointers = join_effects(parts, changed)
    after = split_effects(new_scripts, new_pointers)
    for index in range(256):
        old = read_effect(parts[index], int.from_bytes(pointers[index], "little"))
        new = read_effect(after[index], int.from_bytes(new_pointers[index], "little"))
        assert new == (changed[2] if index == 2 else old)
    assert moved(moved(parts[-1], 0xC000, 0xB300), 0xB300, 0xC000) == parts[-1]


def test_too_many_effects(session):
    _, _, parts = effects(session)
    notes = tuple(Note(24 * i, 24, 30 + pow(3, i, 7919) % 60) for i in range(400))
    with pytest.raises(DataError, match="room for 6,000"):
        join_effects(parts, [Channel(notes, (), 9600), *parts[1:]])
