"""What each code in a script does. See sequencer.py, which this is a part of."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from ff4workshop.codecs.song import COMMANDS as FIRST
from ff4workshop.codecs.song import LENGTHS, size_of

if TYPE_CHECKING:
    from ff4workshop.services.sound.sequencer import Sequencer, Voice

SIZES = tuple(size_of(code) for code in range(FIRST, 0x100))
"""How many values follow each command."""
TUNING_LIST, CURVE_LIST = 0xFF00, 0x1D00
_PITCHES = (
    0x0879, 0x08FA, 0x0983, 0x0A14, 0x0AAD, 0x0B50, 0x0BFC, 0x0CB2, 0x0D74, 0x0E41, 0x0F1A,
    0x1000, 0x10F3,
)  # fmt: skip
"""From B flat to A, and one more. A sample made for 32,000 a second is an A here."""
FILTERS = (
    (0x7F, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
    (0x0C, 0x21, 0x2B, 0x2B, 0x13, 0xFE, 0xF3, 0xF9),
    (0x58, 0xBF, 0xDB, 0xF0, 0xFE, 0x07, 0x0C, 0x0C),
    (0x34, 0x33, 0x00, 0xD9, 0xE5, 0x01, 0xFC, 0xEB),
)
_MIDDLE_A = 69
_ENDLESS = 1 << 20
"""Ticks. The game hangs at a note that never ends, but the editor must not."""
Command = Callable[["Sequencer", "Voice", int], bool | None]


def frequency(pitch: int, tuning: int) -> int:
    """The pitch register for a note, before slides."""
    place = pitch - 10 & 0xFF
    low = place >= 0x80
    if low:
        place = place + 12 & 0xFF
    octave, what = divmod(place, 12)
    value = _PITCHES[what] >> low
    value = value << octave - 4 & 0xFFFF if octave > 4 else value >> 4 - octave
    result = (value >> 8) * tuning + ((value & 0xFF) * tuning >> 8)
    return (result if tuning & 0x80 else result + value) & 0xFFFF


def highest_note(tuning: int) -> int:
    """The sound chip cannot play higher ones. Its pitch register has 14 bits."""
    pitch = _MIDDLE_A
    while frequency(pitch, tuning) < frequency(pitch + 1, tuning) < 0x4000:
        pitch += 1
    return pitch


def note(player: Sequencer, voice: Voice, code: int) -> None:
    what, length = divmod(code, 15)
    ticks = voice.left = LENGTHS[length]
    if what >= 12:
        return
    if not voice.is_effect:
        if voice.mask & player.effects:
            return
        # A note is released after a part of its time, with everything that makes it longer.
        after, at = player.next_note(voice, voice.pointer)
        while 0xC3 <= after < 0xD2 and ticks < _ENDLESS:
            ticks += LENGTHS[after % 15]
            after, at = player.next_note(voice, at)
        if voice.sustain:
            ticks = (ticks >> 8) * voice.sustain + ((ticks & 0xFF) * voice.sustain >> 8)
        voice.sustain_left = ticks & 0xFFFF
    pitch = voice.octave * 12 + what & 0xFF
    voice.frequency = frequency(pitch, voice.tuning)
    if voice.bend_size:
        voice.bend_to = _bend(voice, pitch)
        voice.bend_waiting, voice.bend_left = voice.bend_wait, voice.bend_length
        voice.bend_sum = 0
    if voice.vibrato_length:
        voice.vibrato_most = voice.frequency // 12
        voice.vibrato_waiting, voice.vibrato_now = voice.vibrato_wait, voice.vibrato_rate
        voice.vibrato_at, voice.vibrato_grow = voice.vibrato_length, 1
    voice.tremolo = voice.sweep = voice.bend_value = voice.vibrato = voice.envelope = 0
    voice.wait = 1
    if voice.tremolo_length:
        voice.tremolo_at, voice.tremolo_waiting = voice.tremolo_length, voice.tremolo_wait
        voice.tremolo_now = voice.tremolo_rate
    if voice.sweep_length:
        voice.sweep_at, voice.sweep_waiting = voice.sweep_length >> 1, voice.sweep_wait
        voice.sweep_now = voice.sweep_rate
    voice.curve_at = voice.curve
    player.key_on |= voice.mask
    player.new_volume |= voice.mask
    player.new_pitch |= voice.mask
    registers, first = player.registers, voice.register
    registers[first | 4] = voice.sample
    registers[first | 5], registers[first | 6] = 0xFF, 0xE0
    registers[first | 7] = voice.gain


def _bend(voice: Voice, pitch: int) -> int:
    """How far a slide goes, as a frequency without its sign."""
    size, value = voice.bend_size, voice.frequency
    if voice.is_effect:
        if size & 0x80:
            while True:
                value >>= 1
                size += 12
                if size > 0xFF:
                    break
            size &= 0xFF
        while size >= 12:
            value = value << 1 & 0xFFFF
            size -= 12
        part = value // 12
        # The program adds the high part in the wrong place.
        target = (part & 0xFF) * size + ((part >> 8) * size & 0xFF) + value & 0xFFFF
    else:
        target = frequency(size + pitch & 0xFF, voice.tuning)
    difference = voice.frequency - target & 0xFFFF
    return -difference & 0xFFFF if difference & 0x8000 else difference


def _divide(value: int, by: int) -> int:
    return value // by if by else 0xFFFF


def _rate(player: Sequencer, voice: Voice, now: int) -> tuple[int, int, int]:
    """Read a time and a value, and return them with the change for each tick."""
    ticks, value = _word(player, voice), _byte(player, voice)
    if not ticks or now == value:
        return 0, value, 0
    rate = _divide(abs(now - value) << 8, ticks)
    return ticks, value, -rate & 0xFFFF if now >= value else rate


def _byte(player: Sequencer, voice: Voice) -> int:
    value = player.memory[voice.pointer]
    voice.pointer = voice.pointer + 1 & 0xFFFF
    return value


def _word(player: Sequencer, voice: Voice) -> int:
    return _byte(player, voice) | _byte(player, voice) << 8


def _tempo(player: Sequencer, voice: Voice, code: int) -> None:
    if voice.is_effect:
        voice.pointer = voice.pointer + 3 & 0xFFFF
        return
    ticks, value, player.tempo_rate = _rate(player, voice, player.tempo)
    player.tempo_left, player.tempo_part = ticks, 0
    if not ticks:
        player.tempo = value


def _volume(player: Sequencer, voice: Voice, code: int) -> None:
    now = voice.volume >> 8
    voice.volume_left, value, voice.volume_rate = _rate(player, voice, now)
    voice.volume = (now if voice.volume_left else value) << 8


def _pan(player: Sequencer, voice: Voice, code: int) -> None:
    now = voice.pan >> 8
    voice.pan_left, value, voice.pan_rate = _rate(player, voice, now)
    voice.pan = (now if voice.pan_left else value) << 8


def _nothing(player: Sequencer, voice: Voice, code: int) -> None:
    voice.pointer = voice.pointer + SIZES[code - FIRST] & 0xFFFF


def _echo_volume(player: Sequencer, voice: Voice, code: int) -> None:
    value = _byte(player, voice)
    if not voice.is_effect:
        player.echo_volume = player.echo_saved = value


def _echo_sound(player: Sequencer, voice: Voice, code: int) -> None:
    player.feedback = _byte(player, voice)
    player.update_delay()
    number = _byte(player, voice)
    for place, value in enumerate(FILTERS[number & 3]):
        player.registers[place << 4 | 0x0F] = value


def _slide(player: Sequencer, voice: Voice, code: int) -> None:
    voice.bend_wait = _byte(player, voice) + 1 & 0xFF
    voice.bend_length, voice.bend_size = _byte(player, voice), _byte(player, voice)
    if voice.bend_size:
        voice.bend_rate = _divide(0xFFFF, voice.bend_length)


def _tremolo(player: Sequencer, voice: Voice, code: int) -> None:
    voice.tremolo_wait = _byte(player, voice) + 1 & 0xFF
    voice.tremolo_length = _byte(player, voice) >> 1
    voice.tremolo_rate = -_divide(_byte(player, voice) << 8, voice.tremolo_length) & 0xFFFF


def _vibrato(player: Sequencer, voice: Voice, code: int) -> None:
    voice.vibrato_wait = _byte(player, voice) + 1 & 0xFF
    voice.vibrato_length = _byte(player, voice) >> 1
    voice.vibrato_rate = _divide(_byte(player, voice) << 8, voice.vibrato_length)


def _sweep(player: Sequencer, voice: Voice, code: int) -> None:
    voice.sweep_wait = _byte(player, voice) + 1 & 0xFF
    voice.sweep_length = _byte(player, voice)
    voice.sweep_rate = _divide(_byte(player, voice) << 8, voice.sweep_length >> 1)


def _octave(player: Sequencer, voice: Voice, code: int) -> None:
    if code == 0xDA:
        voice.octave = _byte(player, voice)
    else:
        voice.octave = voice.octave + (1 if code == 0xE1 else -1) & 0xFF


def _sample(player: Sequencer, voice: Voice, code: int) -> None:
    voice.sample = _byte(player, voice)
    voice.tuning = player.memory[TUNING_LIST + voice.sample]


def _curve(player: Sequencer, voice: Voice, code: int) -> None:
    voice.curve = player.word(CURVE_LIST + (_byte(player, voice) << 1 & 0xFF))


def _gain(player: Sequencer, voice: Voice, code: int) -> None:
    voice.gain = 0xA0 + (_byte(player, voice) & 0x1F)


def _sustain(player: Sequencer, voice: Voice, code: int) -> None:
    value = _byte(player, voice)
    # 100 was meant to be the whole note, but gives 39 percent of it. More than 100 is all of it.
    voice.sustain = 100 if value == 100 else 0 if value > 100 else (value << 8) // 100


def _noise_clock(player: Sequencer, voice: Voice, code: int) -> None:
    if voice.is_effect:
        player.effect_noise = True
    player.noise_clock[voice.is_effect] = _byte(player, voice) & 0x1F
    player.update_noise_clock()


def _loop(player: Sequencer, voice: Voice, code: int) -> None:
    times = _byte(player, voice)
    voice.depth += 1
    voice.loop_left[voice.depth] = times + 1 & 0xFF if times else 0
    voice.again[voice.depth] = 0
    voice.loop_at[voice.depth] = voice.pointer


def _loop_end(player: Sequencer, voice: Voice, code: int) -> None:
    depth = voice.depth
    if voice.loop_left[depth]:
        voice.loop_left[depth] -= 1
        if not voice.loop_left[depth]:
            voice.depth -= 1
            return
    voice.pointer = voice.loop_at[depth]


def _last_time(player: Sequencer, voice: Voice, code: int) -> None:
    number, target = _byte(player, voice), _word(player, voice)
    depth = voice.depth
    voice.again[depth] = voice.again[depth] + 1 & 0xFF
    if voice.again[depth] != number:
        return
    if voice.loop_left[depth]:
        voice.loop_left[depth] -= 1
        if not voice.loop_left[depth]:
            voice.depth -= 1
    voice.pointer = target


def _jump(player: Sequencer, voice: Voice, code: int) -> None:
    voice.pointer = player.word(voice.pointer)


def _slide_off(player: Sequencer, voice: Voice, code: int) -> None:
    voice.bend_size = 0


def _tremolo_off(player: Sequencer, voice: Voice, code: int) -> None:
    voice.tremolo_length = 0


def _vibrato_off(player: Sequencer, voice: Voice, code: int) -> None:
    voice.vibrato_length = 0


def _sweep_off(player: Sequencer, voice: Voice, code: int) -> None:
    voice.sweep_length = 0


def _echo(player: Sequencer, voice: Voice, code: int) -> None:
    player.echo[voice.is_effect] |= voice.mask
    player.flags &= ~0x20
    player.echo_volume = player.echo_saved
    player.update_echo()


def _echo_off(player: Sequencer, voice: Voice, code: int) -> None:
    player.echo[voice.is_effect] &= ~voice.mask
    if not any(player.echo):
        player.echo_volume = 0
        player.flags |= 0x20
    player.update_echo()


def _noise(player: Sequencer, voice: Voice, code: int) -> None:
    player.noise[voice.is_effect] |= voice.mask
    player.update_noise()


def _noise_off(player: Sequencer, voice: Voice, code: int) -> None:
    if voice.is_effect and player.noise[1] == voice.mask:
        player.effect_noise = False
    player.noise[voice.is_effect] &= ~voice.mask
    player.update_noise()


def _modulate(player: Sequencer, voice: Voice, code: int) -> None:
    player.bend[voice.is_effect] |= voice.mask
    player.update_bend()


def _modulate_off(player: Sequencer, voice: Voice, code: int) -> None:
    player.bend[voice.is_effect] &= ~voice.mask
    player.update_bend()


def _end(player: Sequencer, voice: Voice, code: int) -> bool:
    voice.pointer = 0
    if voice.is_effect:
        if player.effects == voice.mask:
            player.noise_clock[0] &= ~1
        player.effects &= ~voice.mask
        _echo_off(player, voice, code)
        _noise_off(player, voice, code)
        player.update_noise_clock()
        _modulate_off(player, voice, code)
    return True


COMMANDS: tuple[Command, ...] = (
    _tempo, _nothing, _echo_volume, _echo_sound, _slide, _tremolo, _vibrato, _sweep, _octave,
    _sample, _curve, _gain, _sustain, _noise_clock,
    _loop, _octave, _octave, _nothing, _nothing, _nothing, _slide_off, _tremolo_off,
    _vibrato_off, _sweep_off, _echo, _echo_off, _noise, _noise_off, _modulate, _modulate_off,
    _loop_end, _end, _volume, _pan, _jump, _last_time, *(_end,) * 10,
)  # fmt: skip
"""From 0xD2 to 0xFF."""
