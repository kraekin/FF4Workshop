"""A single note as a channel plays it, to be heard while it is written."""

from dataclasses import replace

from ff4workshop.codecs import song as codes
from ff4workshop.codecs.song import SONG_START, Change, Channel, Note, Song, write_song
from ff4workshop.services.sound.memory import OWN_SAMPLE, song_memory
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.settings import settings_at
from ff4workshop.services.sound.tune import Tune

_LENGTH = 192
_HEARD = (
    codes.INSTRUMENT, codes.CURVE, codes.GAIN, codes.SLIDE, codes.VIBRATO, codes.NOISE,
)  # fmt: skip
"""What makes the sound of a note. Its volume and side are always the same, to hear it well."""


def note_piece(tune: Tune, channel: Channel, at: int, pitch: int) -> Piece | None:
    """A long note with the instrument that the channel has at a time.

    There is nothing to hear if the channel has none, or if it is one of the song that plays
    in the game at the same time.
    """
    settings = settings_at(channel, at)
    uses = settings.get(codes.INSTRUMENT) or next(
        (change for change in channel.changes if change.code == codes.INSTRUMENT), None
    )
    if uses is None or (not tune.is_song and uses.values[0] >= OWN_SAMPLE):
        return None
    settings[codes.INSTRUMENT] = uses
    changes = [
        Change(0, codes.TEMPO, bytes((0, 0, 110))), Change(0, codes.VOLUME, bytes((0, 0, 220))),
        Change(0, codes.PAN, bytes((0, 0, 128))), Change(0, codes.SUSTAIN, bytes((95,))),
        *(replace(settings[code], at=0) for code in _HEARD if code in settings),
    ]  # fmt: skip
    noises = [
        change for one in (*tune.channels, channel) if one for change in one.changes
        if change.code == codes.NOISE_PITCH and change.at <= at
    ]  # fmt: skip
    if noises:
        changes.append(replace(max(noises, key=lambda change: change.at), at=0))
    one = Channel((Note(0, _LENGTH, pitch),), tuple(changes), _LENGTH)
    script = write_song(Song((one, *[None] * 7)))[2:]
    memory = bytearray(song_memory(tune.session, tune.ref.index if tune.is_song else None))
    memory[SONG_START : SONG_START + len(script)] = script
    return Piece(bytes(memory))
