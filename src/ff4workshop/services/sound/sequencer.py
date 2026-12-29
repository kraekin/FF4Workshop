"""The game's sound program in Python: it reads scripts and sets the registers of the sound chip.

This follows the original instruction by instruction, with its rounding and its mistakes, so that
an edited song sounds in the editor as it does in the game. The tests compare both. It is adapted
from the disassembly by everything8215/ff4 (GPL-3.0).

Voices 0 to 7 are the channels of a song. Voices 13 to 15 are sound effects, which take over
channels 5 to 7. Volumes and frequencies are 16-bit numbers, of which the high byte is used.
"""

from enum import IntEnum

from ff4workshop.codecs.song import SONG_START
from ff4workshop.services.sound.commands import COMMANDS as RUN
from ff4workshop.services.sound.commands import SIZES, note

STEP = 144
"""Samples between two steps of the program: 4.5 ms at 32,000 samples a second."""
RATE = 32000
EFFECT_LIST = 0xFD00
EFFECT_TEMPO, EFFECT_VOICES, VOICES = 0x78, (13, 14, 15), 16
_NORMAL, _FULL = 0x48, 0xFFFF
_HALF = 0x8000
KEY_ON, KEY_OFF, FLAGS, ECHO_ON = 0x4C, 0x5C, 0x6C, 0x4D
FEEDBACK, ECHO_LEFT, ECHO_RIGHT, ECHO_DELAY, ECHO_PLACE = 0x0D, 0x2C, 0x3C, 0x7D, 0x6D
NO_ECHO = 0x20
SAMPLES = 0x5D


class Fade(IntEnum):
    """How the volume of a song changes: by how much in each step. (Interrupts $85, $87, $89)"""

    NONE = 0
    OUT = -0x70
    HALF = -0x38
    """Only down to half of the full volume."""
    UP = 0x38


class Voice:
    __slots__ = (
        "again", "bend_length", "bend_left", "bend_rate", "bend_size", "bend_sum", "bend_to",
        "bend_value", "bend_wait", "bend_waiting", "curve", "curve_at", "depth", "envelope",
        "frequency", "gain", "is_effect", "left", "loop_at", "loop_left", "mask", "number",
        "octave", "pan", "pan_left", "pan_rate", "pointer", "register", "sample", "sustain",
        "sustain_left", "sweep", "sweep_at", "sweep_length", "sweep_now", "sweep_rate",
        "sweep_wait", "sweep_waiting", "tremolo", "tremolo_at", "tremolo_length", "tremolo_now",
        "tremolo_rate", "tremolo_wait", "tremolo_waiting", "tuning", "vibrato", "vibrato_at",
        "vibrato_grow", "vibrato_length", "vibrato_most", "vibrato_now", "vibrato_rate",
        "vibrato_wait", "vibrato_waiting", "volume", "volume_left", "volume_rate", "wait",
    )  # fmt: skip

    def __init__(self, number: int) -> None:
        for name in self.__slots__:
            setattr(self, name, 0)
        self.number = number
        self.is_effect = number >= 8
        self.mask = 1 << (number & 7)
        self.register = (number & 7) << 4
        self.loop_at, self.loop_left, self.again = [0] * 260, [0] * 260, [0] * 260

    def begin(self, pointer: int) -> None:
        """What the program sets when a channel starts. Everything else stays as it was."""
        self.pointer = pointer
        if pointer >> 8:
            self.left = 1
            self.depth = -1
        self.bend_size = self.vibrato_length = self.tremolo_length = self.sweep_length = 0


class Sequencer:
    def __init__(self, memory: bytes) -> None:
        self.memory = memory
        self.registers = bytearray(128)
        self.voices = [Voice(number) for number in range(VOICES)]
        self.tempo, self.tempo_part, self.count, self.effect_count = 0, 0, 0, 0
        self.tempo_left, self.tempo_rate = 0, 0
        self.effects = 0
        """The channels that sound effects have taken over."""
        self.echo_volume = self.echo_saved = self.feedback = 0
        self.delay = 1
        self.echo = [0, 0]
        """The channels with echo: of the song, and of sound effects. The next two are alike."""
        self.noise = [0, 0]
        self.bend = [0, 0]
        self.noise_clock = [0, 0]
        self.effect_noise = False
        self.key_on = self.key_off = 0
        self.echo_on = 0
        self.flags = NO_ECHO
        self.new_volume = self.new_pitch = 0
        self.song_volume, self.fade = _FULL, Fade.NONE
        self.ticks = 0
        """Ticks of the song since it started."""
        self.effect_ticks = 0
        self.registers[0x0C] = self.registers[0x1C] = 0x40
        self.registers[SAMPLES] = 0x1E
        self.update_delay()

    # Starting

    def play_song(self) -> None:
        self.key_on, self.key_off = 0, 0xFF
        self.effects = 0
        self.echo, self.noise, self.bend = [0, 0], [0, 0], [0, 0]
        self.effect_noise = False
        self.echo_on = self.feedback = self.echo_volume = self.echo_saved = 0
        self.registers[KEY_OFF] = 0xFF
        for voice in self.voices[:8]:
            voice.begin(self.word(SONG_START + 2 * voice.number))
            voice.volume_left = voice.pan_left = 0
        for voice in self.voices[8:]:
            voice.pointer = 0
        self.tempo, self.count, self.ticks = 1, 0xFF, 0
        self.song_volume, self.fade = _FULL, Fade.NONE
        self.delay = 5
        self.update_noise()
        self.update_noise_clock()
        self.update_bend()

    def play_effect(self, number: int, pan: int = 0x80) -> None:
        place = EFFECT_LIST + 4 * number
        self.registers[KEY_OFF] = 0xC0
        self.effects = 0
        for voice in self.voices[14:]:
            voice.pan = pan << 8 | voice.pan & 0xFF
            first, second = self.word(place), self.word(place + 2)
            place += 2
            if first != second and first >> 8:
                self.effects |= voice.mask
                voice.begin(first)
            else:
                voice.pointer = 0
                voice.bend_size = voice.vibrato_length = 0
                voice.tremolo_length = voice.sweep_length = 0
        self.key_on &= ~self.effects
        self.echo[1] &= 0x3F
        self.noise[1] &= 0x3F
        self.bend[1] &= 0x3F
        self.effect_noise = False
        self.update_echo()
        self.update_noise()
        self.update_bend()
        self.update_noise_clock()
        self.effect_count, self.effect_ticks = 0x88, 0

    def word(self, at: int) -> int:
        return self.memory[at] | self.memory[at + 1 & 0xFFFF] << 8

    @property
    def is_playing(self) -> bool:
        return any(voice.pointer >> 8 for voice in self.voices)

    # Registers for all channels

    def update_echo(self) -> None:
        self.echo_on = ~self.effects & self.echo[0] | self.echo[1]

    def update_noise(self) -> None:
        self.registers[0x3D] = ~self.effects & self.noise[0] | self.noise[1]

    def update_bend(self) -> None:
        self.registers[0x2D] = ~self.effects & self.bend[0] | self.bend[1]

    def update_noise_clock(self) -> None:
        clock = self.noise_clock[self.effect_noise]
        self.registers[FLAGS] = self.registers[FLAGS] & 0xE0 | clock
        self.flags = self.flags & 0xE0 | self.registers[FLAGS] & 0x1F

    def update_delay(self) -> None:
        registers = self.registers
        if registers[ECHO_DELAY] != self.delay:
            registers[FLAGS] = self.flags | NO_ECHO
            for register in (ECHO_ON, FEEDBACK, ECHO_LEFT, ECHO_RIGHT):
                registers[register] = 0
            registers[ECHO_DELAY] = self.delay
        registers[ECHO_PLACE] = ((self.delay << 3 ^ 0xFF) + 0xF8 + 1) & 0xFF

    # Playing

    def step(self) -> None:
        """Go on for 4.5 ms. Then the registers are what the chip plays with until the next one."""
        registers = self.registers
        registers[FLAGS] = self.flags
        registers[ECHO_LEFT] = registers[ECHO_RIGHT] = self.echo_volume >> 1
        registers[FEEDBACK] = self.feedback
        registers[ECHO_ON] = self.echo_on
        registers[KEY_OFF], registers[KEY_ON] = self.key_off, self.key_on
        self.key_on = self.key_off = 0
        if self.fade:
            self._change_volume()
        self._song()
        self._effects()

    def _change_volume(self) -> None:
        """The song goes on when nobody hears it any more."""
        before = self.song_volume >> 8
        now = self.song_volume + self.fade
        if self.fade is Fade.HALF:
            if now < _HALF:
                now, self.fade = _HALF, Fade.NONE
        elif not 0 <= now <= _FULL:
            now, self.fade = max(0, min(now, _FULL)), Fade.NONE
        self.song_volume = now
        if self.song_volume >> 8 != before:
            self.new_volume = 0xFF

    def _song(self) -> None:
        self.count += self.tempo
        if self.count < 0x100:
            for voice in self.voices[:8]:
                if voice.pointer >> 8:
                    self._update(voice)
            return
        self.count &= 0xFF
        self.ticks += 1
        for voice in self.voices[:8]:
            if not voice.pointer >> 8:
                continue
            self._tick(voice)
            if not voice.mask & self.effects:
                if voice.sustain:
                    voice.sustain_left = voice.sustain_left - 1 & 0xFFFF
                    if not voice.sustain_left:
                        self.registers[voice.register | 7] = 0xB1
                        self.registers[voice.register | 5] = 0
                self._look_ahead(voice)
            if voice.pan_left:
                voice.pan_left -= 1
                voice.pan = voice.pan + voice.pan_rate & 0xFFFF
                self.new_volume |= voice.mask
            self._slide(voice)
            self._update(voice)
        if self.tempo_left:
            self.tempo_left -= 1
            tempo = (self.tempo << 8 | self.tempo_part) + self.tempo_rate
            self.tempo, self.tempo_part = tempo >> 8 & 0xFF, tempo & 0xFF

    def _effects(self) -> None:
        self.effect_count += EFFECT_TEMPO
        ticks = self.effect_count > 0xFF
        self.effect_count &= 0xFF
        self.effect_ticks += ticks
        voices = [self.voices[number] for number in EFFECT_VOICES]
        if ticks:
            for voice in voices:
                if voice.pointer >> 8:
                    self._tick(voice)
                    self._look_ahead(voice)
                    self._slide(voice)
                    self._update(voice)
        for voice in voices:
            if voice.pointer >> 8:
                self._update(voice)

    def _tick(self, voice: Voice) -> None:
        voice.left = voice.left - 1 & 0xFF
        while not voice.left:
            code = self.memory[voice.pointer]
            voice.pointer = voice.pointer + 1 & 0xFFFF
            if code < 0xD2:
                note(self, voice, code)
                return
            if RUN[code - 0xD2](self, voice, code):
                return

    def next_note(self, voice: Voice, at: int) -> tuple[int, int]:
        """Look for the next note, rest or end, and the place after it."""
        memory = self.memory
        for _ in range(0x10000):
            code = memory[at]
            at = at + 1 & 0xFFFF
            if code < 0xD2 or code == 0xF1:
                break
            if code == 0xF4:
                at = self.word(at)
            elif code == 0xF0:
                if voice.loop_left[voice.depth] != 1:
                    at = voice.loop_at[voice.depth]
            else:
                at = at + SIZES[code - 0xD2] & 0xFFFF
        return code, at

    def _look_ahead(self, voice: Voice) -> None:
        """One tick before a note ends, release it unless it goes on."""
        if voice.left == 1:
            code, _ = self.next_note(voice, voice.pointer)
            if not 0xC3 <= code < 0xD2:
                self.key_off |= voice.mask

    def _slide(self, voice: Voice) -> None:
        """What changes with each tick: slides of volume and pitch, and waiting times."""
        if voice.volume_left:
            voice.volume_left -= 1
            voice.volume = voice.volume + voice.volume_rate & 0xFFFF
            self.new_volume |= voice.mask
        if voice.bend_size:
            if voice.bend_waiting:
                voice.bend_waiting -= 1
            elif voice.bend_left:
                voice.bend_left -= 1
                voice.bend_sum = voice.bend_sum + voice.bend_rate & 0xFFFF
                part = voice.bend_sum >> 8
                value = part * (voice.bend_to >> 8) + (part * (voice.bend_to & 0xFF) >> 8)
                voice.bend_value = (-value if voice.bend_size & 0x80 else value) & 0xFFFF
                self.new_pitch |= voice.mask
        if voice.tremolo_waiting:
            voice.tremolo_waiting -= 1
        if voice.sweep_waiting:
            voice.sweep_waiting -= 1
        if voice.vibrato_waiting:
            voice.vibrato_waiting -= 1

    def _update(self, voice: Voice) -> None:
        """What changes with each step, whatever the tempo is."""
        mask, registers = voice.mask, self.registers
        voice.wait = voice.wait - 1 & 0xFF
        if not voice.wait:
            voice.wait = 2
            if voice.curve_at >> 8:
                value = self.memory[voice.curve_at]
                if value:
                    voice.envelope = value
                    voice.curve_at = voice.curve_at + 1 & 0xFFFF
                    self.new_volume |= mask
                else:
                    voice.curve_at &= 0xFF
                    if voice.is_effect or not mask & self.effects:
                        registers[voice.register | 5] = 0
        if voice.tremolo_length and not voice.tremolo_waiting:
            rate = voice.tremolo_now
            if voice.tremolo_at:
                voice.tremolo_at -= 1
            else:
                voice.tremolo_now = -rate & 0xFFFF
                voice.tremolo_at = voice.tremolo_length
            voice.tremolo = voice.tremolo + rate & 0xFFFF
            self.new_volume |= mask
        if voice.sweep_length and not voice.sweep_waiting:
            rate = voice.sweep_now
            if voice.sweep_at:
                voice.sweep_at -= 1
            else:
                voice.sweep_now = -rate & 0xFFFF
                voice.sweep_at = voice.sweep_length
            voice.sweep = voice.sweep + rate & 0xFFFF
            self.new_volume |= mask
        if voice.vibrato_length and not voice.vibrato_waiting:
            self._vibrate(voice)
        if not voice.is_effect and mask & self.effects:
            self.new_volume &= ~mask
            self.new_pitch &= ~mask
            return
        if self.new_volume & mask:
            self.new_volume &= ~mask
            volume = (voice.volume >> 8) * voice.envelope >> 8
            if voice.tremolo >> 8:
                volume = volume * (voice.tremolo >> 8) >> 8
            if not voice.is_effect:
                volume = volume * (self.song_volume >> 8) >> 8
            volume = volume * _NORMAL >> 8
            pan = (voice.pan >> 8) + (voice.sweep >> 8) & 0xFF
            registers[voice.register] = volume * (pan ^ 0xFF) >> 8
            registers[voice.register | 1] = volume * pan >> 8
        if self.new_pitch & mask:
            self.new_pitch &= ~mask
            pitch = voice.frequency + voice.bend_value + voice.vibrato & 0xFFFF
            registers[voice.register | 2] = pitch & 0xFF
            registers[voice.register | 3] = pitch >> 8

    def _vibrate(self, voice: Voice) -> None:
        rate = voice.vibrato_now
        if voice.vibrato_at:
            voice.vibrato_at -= 1
        else:
            if rate:
                voice.vibrato_now = 0
            else:
                voice.vibrato_grow = min(8, voice.vibrato_grow + 1)
                voice.vibrato_now = (
                    voice.vibrato_rate * (voice.vibrato_length * voice.vibrato_grow >> 3) & 0xFFFF
                )
            voice.vibrato_at = voice.vibrato_length
        high = rate >> 8
        voice.vibrato = (
            high * (voice.vibrato_most >> 8) + (high * (voice.vibrato_most & 0xFF) >> 8)
        ) & 0xFFFF
        self.new_pitch |= voice.mask
