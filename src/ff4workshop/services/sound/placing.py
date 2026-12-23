"""What the export has to change so that the game finds songs and instruments.

The game reads five distances at $04:C000: where the lists of songs and instruments are, which
instruments a song uses, and where they repeat and how they are tuned. The music that is in the
program's code is changed here too.
"""

from dataclasses import dataclass

from ff4workshop.project.session import Session
from ff4workshop.rom.space import (
    MORE_SAMPLES,
    SAMPLE_COUNT,
    SAMPLE_LOOPS,
    SAMPLE_POINTERS,
    SAMPLE_TUNING,
    SONG_COUNT,
    SOUND_BASE,
    pool_of,
)

_SONGS_AT, _SAMPLES_AT, _LOOPS_AT, _TUNING_AT = 0, 3, 9, 12
"""Places of the distances. The one at 6 is for the instruments of a song, which never move."""
FIXED = "fixedSongs"


@dataclass(frozen=True)
class FixedSong:
    name: str
    offset: int
    song: int
    """What the original game plays."""
    tip: str = ""


FIXED_SONGS = (
    FixedSong("Title screen", 0x00609, 21),
    FixedSong("Loading a saved game", 0x095FF, 21),
    FixedSong("After the ending", 0x9F011, 21),
    FixedSong("Winning a battle", 0x18739, 8),
    FixedSong("Learning a called monster from an item", 0x7C605, 41),
    FixedSong("Fat Chocobo", 0x0CCB3, 48, "Also when he is called with a whistle or carrots"),
    FixedSong("Boarding the Big Whale", 0x020CE, 14),
    FixedSong("Scene: Damcyan is attacked", 0x0538B, 62),
    FixedSong("Scene: after the attack on Damcyan", 0x054A7, 35),
    FixedSong("Scene: Rydia calls Titan", 0x05339, 66),
    FixedSong("Scene: Giant of Bab-il 3", 0x04844, 44),
    FixedSong("Scene: the last monster changes", 0x1F592, 66),
)
"""Found in the 1.1 ROM by the code that starts a song. The offset is that of the number."""


def fixed_song(session: Session, place: int) -> int:
    data = session.entries(FIXED)[place]
    return data[0] if data else FIXED_SONGS[place].song


def set_fixed_song(session: Session, place: int, song: int) -> None:
    session.set_entry(FIXED, place, b"" if song == FIXED_SONGS[place].song else bytes((song,)))


def sound_changes(session: Session) -> list[tuple[int, bytes, bytes, str]]:
    """The changes, each with its place, what is there before, what to write, and a name."""
    result = []
    for place, fixed in enumerate(FIXED_SONGS):
        song = fixed_song(session, place)
        if song != fixed.song:
            result.append((fixed.offset, bytes((fixed.song,)), bytes((song,)), fixed.name))
    if session.expanded:
        result += _expanded(session)
    elif {"brrSamples", "songScripts"} & set(session.changed_tables()):
        part = pool_of(False, "songScripts").parts[-1]
        result.append(_distance(session, _SONGS_AT, part.pointers.offset))
    return result


def _distance(session: Session, at: int, target: int) -> tuple[int, bytes, bytes, str]:
    offset = SOUND_BASE + at
    after = (target - SOUND_BASE).to_bytes(3, "little")
    return offset, session.rom.data[offset : offset + 3], after, "Places of the sound tables"


def _expanded(session: Session) -> list[tuple[int, bytes, bytes, str]]:
    songs = pool_of(True, "songScripts").parts[0].pointers
    more = session.entries("moreSampleSettings")
    loops = b"".join(session.entries("brrSampleLoopStart"))
    loops += b"".join(more[i][:4] for i in range(MORE_SAMPLES))
    tuning = b"".join(session.entries("brrSampleFrequencyMultiplier"))
    tuning += b"".join(more[i][4:] for i in range(MORE_SAMPLES))
    assert songs.count == SONG_COUNT and len(tuning) == 1 + SAMPLE_COUNT + MORE_SAMPLES
    return [
        _distance(session, _SONGS_AT, songs.offset),
        _distance(session, _SAMPLES_AT, SAMPLE_POINTERS),
        _distance(session, _LOOPS_AT, SAMPLE_LOOPS),
        _distance(session, _TUNING_AT, SAMPLE_TUNING),
        (SAMPLE_POINTERS, b"", bytes(3), "No instrument"),
        (SAMPLE_LOOPS, b"", loops, "Where instruments repeat"),
        (SAMPLE_TUNING, b"", tuning, "Tuning of instruments"),
    ]
