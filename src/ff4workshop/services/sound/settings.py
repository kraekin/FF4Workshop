"""The settings that a channel has at a time: its instrument, volume and so on."""

from dataclasses import replace

from ff4workshop.codecs import song as codes
from ff4workshop.codecs.song import AGAIN, Change, Channel

_SAME = {
    codes.SLIDE_OFF: codes.SLIDE, codes.TREMOLO_OFF: codes.TREMOLO,
    codes.VIBRATO_OFF: codes.VIBRATO, codes.SWEEP_OFF: codes.SWEEP,
    codes.ECHO_OFF: codes.ECHO, codes.NOISE_OFF: codes.NOISE, codes.BEND_OFF: codes.BEND,
}  # fmt: skip
"""Commands that undo another one. Only the last of the two counts."""
FOR_ALL = {codes.TEMPO, codes.ECHO_VOLUME, codes.ECHO_SOUND, codes.NOISE_PITCH}
"""These are for the whole song, in whichever channel they are."""
_FADES = {codes.TEMPO, codes.VOLUME, codes.PAN}


def group_of(code: int) -> int:
    """The same number for all commands of which only the last one counts."""
    return _SAME.get(code, code)


def finished(change: Change) -> Change:
    """The same command without the time that it takes."""
    if change.code in _FADES:
        return replace(change, values=bytes(2) + change.values[2:])
    return change


def settings_at(channel: Channel, at: int, *, before: bool = False) -> dict[int, Change]:
    """The commands that count at a time, with what begins just then, or without it."""
    found = {}
    for change in channel.changes:
        if change.code != AGAIN and (change.at < at or (change.at == at and not before)):
            found[group_of(change.code)] = finished(change)
    return found
