"""Copying, inserting and removing a part of a song in all channels, and copying whole songs."""

from itertools import islice

import pytest
from test_music import book  # noqa: F401

from ff4workshop.codecs import song as codes
from ff4workshop.codecs.song import (
    AGAIN,
    Change,
    Channel,
    Note,
    Song,
    read_song,
    write_song,
)
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import SONG, SOUND, DataRef
from ff4workshop.services.sound import measures
from ff4workshop.services.sound.hearing import note_piece
from ff4workshop.services.sound.player import Machine
from ff4workshop.services.sound.settings import FOR_ALL, finished, group_of, settings_at
from ff4workshop.services.sound.tune import Tune

MEASURE = 192
THEME = DataRef(SONG, 13)


def heard(channel, start, end):
    """Every note in a part as it is heard, with the settings that it is played with."""
    if channel is None:
        return []
    result, now = [], {}
    place = next((i for i, c in enumerate(channel.changes) if c.code == AGAIN), None)
    after = [] if place is None else channel.changes[place + 1 :]
    size = 0 if place is None else channel.length - channel.again
    rounds = range(1, end // size + 2) if size else ()
    events = [(c.at, 0, i, c) for i, c in enumerate(channel.changes) if c.code != AGAIN]
    events += [(n.at, 1, 0, n) for n in channel.notes]
    for shift in (size * i for i in rounds):
        events += [(c.at + shift, 0, i + shift, c) for i, c in enumerate(after)]
        events += [(n.at + shift, 1, 0, n) for n in channel.notes if n.at >= channel.again]
    for at, kind, _, one in sorted(events, key=lambda event: event[:3]):
        if at >= end:
            break
        if kind == 0:
            now[group_of(one.code)] = finished(one).values
        elif at >= start:
            own = tuple(sorted(x for x in now.items() if x[0] not in FOR_ALL))
            result.append((at - start, min(one.length, end - at), one.pitch, own))
    return result


def all_heard(channels, start, end):
    return [heard(channel, start, end) for channel in channels]


def plain(channel):
    return [notes[:3] for notes in channel]


@pytest.fixture
def theme(session):
    return Tune(session, THEME)


def test_empty_measures(theme):
    old, at = theme.channels, 4 * MEASURE
    whole, again = measures.frame_of(old)
    theme.write(measures.insert(old, at, 2 * MEASURE), "Insert")
    new = theme.channels
    assert measures.frame_of(new)[0] == whole + 2 * MEASURE
    assert not any(all_heard(new, at, at + 2 * MEASURE))
    assert all_heard(new, at + 2 * MEASURE, whole + 2 * MEASURE) == all_heard(old, at, whole)
    for before, after in zip(old, new, strict=True):
        assert plain(heard(after, 0, at)) == plain(heard(before, 0, at))
    # Taking them out again gives the same song.
    theme.write(measures.remove(new, at, at + 2 * MEASURE), "Remove")
    assert measures.frame_of(theme.channels) == (whole, again)
    assert all_heard(theme.channels, 0, whole) == all_heard(old, 0, whole)


def test_empty_measures_at_the_start(theme):
    """What a song sets at its start stays there, so that it is not at the wrong tempo."""
    old = theme.channels
    theme.write(measures.insert(old, 0, MEASURE), "Insert")
    for before, after in zip(old, theme.channels, strict=True):
        if before:
            first = [c.code for c in before.changes if c.at == 0 and c.code != AGAIN]
            assert [c.code for c in after.changes if c.at == 0 and c.code != AGAIN] == first
            assert after.notes[0].at == before.notes[0].at + MEASURE


@pytest.mark.parametrize("song", [2, 13, 21, 38, 46])
def test_channels_written_out_sound_the_same(session, song):
    old = Tune(session, DataRef(SONG, song)).channels
    length, again = measures.frame_of(old)
    new = [measures.written_out(channel, length, again) for channel in old]
    end = 2 * length + 50
    assert all_heard(new, 0, end) == all_heard(old, 0, end)


def test_removing_keeps_what_was_set(session):
    """What follows has the volume that was set in the part that is gone."""
    one = Channel(
        (Note(0, 48, 30), Note(96, 48, 31), Note(192, 48, 32)),
        (Change(0, codes.VOLUME, bytes((0, 0, 90))), Change(96, codes.VOLUME, bytes((9, 0, 50)))),
        240,
    )
    new = measures.remove((one,), 96, 192)[0]
    assert new.length == 144 and new.notes == (Note(0, 48, 30), Note(96, 48, 32))
    assert settings_at(new, 96)[codes.VOLUME].values == bytes((0, 0, 50))


def test_the_repeat_cannot_go(theme):
    length, again = measures.frame_of(theme.channels)
    with pytest.raises(DataError, match="Leave some"):
        measures.remove(theme.channels, 0, length)
    with pytest.raises(DataError, match="Leave some"):
        measures.remove(theme.channels, max(again, 1), length)


def test_only_the_notes(theme):
    old = theme.channels
    new = measures.clear(old, MEASURE * 2, MEASURE * 4)
    assert not any(all_heard(new, MEASURE * 2, MEASURE * 4))
    for before, after in zip(old, new, strict=True):
        if before:
            assert settings_at(after, 0) == settings_at(before, 0)
            # A channel without notes there is as it was.
            if not heard(before, MEASURE * 2, MEASURE * 4) and after == before:
                assert after is before


@pytest.mark.parametrize("move", [False, True])
def test_a_copied_part(book, theme, move):  # noqa: F811
    old, size = theme.channels, 2 * MEASURE
    whole, _ = measures.frame_of(old)
    part = measures.copy(theme, book.instruments, 4 * MEASURE, 4 * MEASURE + size)
    at = 8 * MEASURE
    measures.paste(theme, book.instruments, part, at, move=move)
    new = theme.channels
    assert measures.frame_of(new)[0] == whole + size * move
    for before, after in zip(old, new, strict=True):
        source = heard(before, 4 * MEASURE, 4 * MEASURE + size)
        assert plain(heard(after, at, at + size)) == plain(source)
        for one, other in zip(heard(after, at, at + size), source, strict=True):
            assert dict(one[3]).items() >= dict(other[3]).items()
        assert plain(heard(after, 0, at)) == plain(heard(before, 0, at))
        end = at if move else at + size
        rest = heard(before, end, whole)
        assert plain(heard(after, at + size, at + size + whole - end)) == plain(rest)
    theme.session.undo()
    assert theme.channels == old


def test_a_part_at_the_end_makes_the_song_longer(book, theme):  # noqa: F811
    whole, again = measures.frame_of(theme.channels)
    part = measures.copy(theme, book.instruments, 0, MEASURE)
    measures.paste(theme, book.instruments, part, whole, move=False)
    assert measures.frame_of(theme.channels) == (whole + MEASURE, again)


def test_a_part_of_another_song(book, session, theme):  # noqa: F811
    """It takes its instruments along."""
    other = Tune(session, DataRef(SONG, 56))
    part = measures.copy(theme, book.instruments, 4 * MEASURE, 6 * MEASURE)
    measures.paste(other, book.instruments, part, 0, move=False)
    here, there = book.instruments.slots(13), book.instruments.slots(56)
    for old, new in zip(theme.channels, other.channels, strict=True):
        source = heard(old, 4 * MEASURE, 6 * MEASURE)
        result = heard(new, 0, 2 * MEASURE)
        assert plain(source) == plain(result)
        for one, two in zip(source, result, strict=True):
            codes_of = [dict(x[3])[codes.INSTRUMENT][0] - 64 for x in (one, two)]
            assert here[codes_of[0]] == there[codes_of[1]]
    # A song without a tempo would stand still.
    assert any(c and codes.TEMPO in settings_at(c, 0) for c in other.channels)
    session.undo()
    assert not any(other.channels)


def test_a_part_with_an_instrument_that_is_gone(book, session, theme):  # noqa: F811
    instruments = book.instruments
    session.set_expanded(True)
    number = instruments.add(instruments.sample(4), "Mine")
    instruments.put_slots(theme, [number, *instruments.slots(13)[1:]], "Change")
    part = measures.copy(theme, instruments, 0, 4 * MEASURE)
    session.undo()
    session.undo()
    other = Tune(session, DataRef(SONG, 56))
    with pytest.raises(DataError, match="not in the project"):
        measures.paste(other, instruments, part, 0, move=False)
    assert not any(other.channels)


def test_songs_and_sounds_do_not_mix(book, session, theme):  # noqa: F811
    part = measures.copy(theme, book.instruments, 0, MEASURE)
    with pytest.raises(DataError, match="cannot be mixed"):
        measures.paste(Tune(session, DataRef(SOUND, 20)), book.instruments, part, 0, move=False)


def test_copying_a_song(book, session):  # noqa: F811
    assert book.is_free(56) and not book.is_free(13)
    book.copy_song(13, 56)
    old, new = (Tune(session, DataRef(SONG, i)) for i in (13, 56))
    assert new.channels == old.channels and not book.is_free(56)
    assert book.instruments.slots(56) == book.instruments.slots(13)
    assert book.name(new.ref) == f"{book.name(old.ref)} (copy)"
    others = [Tune(session, DataRef(SONG, i)).channels for i in range(57, 62)]
    assert not any(map(any, others))
    session.undo()
    assert not session.is_dirty and book.is_free(56)


def test_free_songs_in_the_list(book):  # noqa: F811
    free = [row.ref.index for row in book.rows() if row.name.endswith(", free")]
    assert free == [56, 57, 58, 59, 60, 61]


def test_a_removed_channel_leaves_the_tempo(theme):
    first = next(i for i, c in enumerate(theme.channels) if c and codes.TEMPO in settings_at(c, 0))
    tempo = settings_at(theme.channels[first], 0)[codes.TEMPO]
    left = theme.without(first)
    assert left[first] is None
    assert any(c and settings_at(c, 0).get(codes.TEMPO) == tempo for c in left)


def test_one_edit_keeps_the_other_channels(session):
    """Their bytes are copied. Packing the ending again took seconds."""
    old = session.entries("songScripts")[53]
    song = read_song(old)
    channels = list(song.channels)
    place = next(i for i, c in enumerate(channels) if c and len(c.notes) > 5)
    channel = channels[place]
    channels[place] = Channel(channel.notes[1:], channel.changes, channel.length)
    new = write_song(Song(tuple(channels)), old)
    assert read_song(new).channels == tuple(channels)
    # What did not change is as it was in the game, and not packed in another way.
    assert old[-40:-20] in new
    assert read_song(write_song(song, old)) == song


@pytest.mark.parametrize("ref", [THEME, DataRef(SOUND, 20), DataRef(SOUND, 3)])
def test_a_single_note_can_be_heard(session, ref):
    tune = Tune(session, ref)
    channel = next(c for c in tune.channels if c and c.notes)
    piece = note_piece(tune, channel, channel.notes[0].at, channel.notes[0].pitch)
    steps = islice(Machine(piece).steps(), 200)
    assert max(max(map(abs, left)) for _, left, _ in steps) > 1000


def test_a_note_has_the_instrument_of_its_time(session, theme):
    channel = Channel(
        (Note(0, 48, 40), Note(96, 48, 40)),
        (Change(0, codes.INSTRUMENT, b"\x40"), Change(96, codes.INSTRUMENT, b"\x41")),
        192,
    )
    first, second = (note_piece(theme, channel, at, 40).memory for at in (0, 96))
    assert first != second
    channel = Channel(channel.notes, channel.changes[1:], 192)
    assert note_piece(theme, channel, 0, 40).memory == second
