"""The commands of a channel in words, with their values as fields of a form."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache

from ff4workshop.codecs import song as codes
from ff4workshop.codecs.song import QUARTER, Change
from ff4workshop.project.session import Session
from ff4workshop.services.data.forms import CHOICE, NUMBER, Choices, Entry

BPM = 60 * 256**-1 / 0.0045 / QUARTER
"""Quarter notes in a minute for each step of the tempo. The program looks every 4.5 ms."""
EFFECT_TEMPO = 0x78
_SILENT, _MIDDLE = 0, 128
_WAIT, _TAKES, _TOP = 0, 1, 2
_TICKS = "48 ticks are a quarter note"
_FILTERS = ((0, "Clear"), (1, "Without low notes"), (2, "Without high notes"), (3, "Thin"))


@dataclass(frozen=True)
class Kind:
    code: int
    name: str
    group: str
    new: bytes = b""
    tip: str = ""


SOUND, MOVES, ECHO, SPECIAL = "Sound", "Movement", "Echo", "Special"
KINDS = (
    Kind(codes.INSTRUMENT, "Instrument", SOUND, b"\x40"),
    Kind(codes.VOLUME, "Volume", SOUND, bytes((0, 0, 180))),
    Kind(codes.PAN, "Left or right", SOUND, bytes((0, 0, _MIDDLE))),
    Kind(codes.TEMPO, "Tempo", SOUND, bytes((0, 0, 110)), "For all channels"),
    Kind(codes.CURVE, "How notes start", SOUND, bytes((11,))),
    Kind(codes.GAIN, "How notes fade", SOUND, bytes((8,))),
    Kind(codes.SUSTAIN, "Length of notes", SOUND, bytes((95,))),
    Kind(codes.VIBRATO, "Vibrato", MOVES, bytes((48, 50, 20)), "The pitch goes up and down"),
    Kind(codes.VIBRATO_OFF, "Vibrato off", MOVES),
    Kind(codes.SLIDE, "Slide", MOVES, bytes((0, 24, 2)), "Every note slides to another one"),
    Kind(codes.SLIDE_OFF, "Slide off", MOVES),
    Kind(codes.TREMOLO, "Tremolo", MOVES, bytes((0, 40, 64)), "The volume goes up and down"),
    Kind(codes.TREMOLO_OFF, "Tremolo off", MOVES),
    Kind(codes.SWEEP, "Move from side to side", MOVES, bytes((0, 60, 60))),
    Kind(codes.SWEEP_OFF, "Move from side to side off", MOVES),
    Kind(codes.ECHO, "Echo", ECHO),
    Kind(codes.ECHO_OFF, "Echo off", ECHO),
    Kind(codes.ECHO_VOLUME, "Volume of the echo", ECHO, bytes((70,)), "For all channels"),
    Kind(codes.ECHO_SOUND, "Sound of the echo", ECHO, bytes((70, 0)), "For all channels"),
    Kind(codes.NOISE, "Noise", SPECIAL, b"", "Play noise, such as wind, in place of notes"),
    Kind(codes.NOISE_OFF, "Noise off", SPECIAL),
    Kind(codes.NOISE_PITCH, "Pitch of the noise", SPECIAL, bytes((20,)), "For all channels"),
    Kind(codes.BEND, "Bend by the previous channel", SPECIAL, b"",
         "The previous channel changes the pitch of this one, for metallic sounds"),
    Kind(codes.BEND_OFF, "Bend by the previous channel off", SPECIAL),
)  # fmt: skip
_BY_CODE = {kind.code: kind for kind in KINDS}
_ONLY_SONGS = {codes.TEMPO, codes.ECHO_VOLUME}


def kinds(*, song: bool) -> list[Kind]:
    return [kind for kind in KINDS if song or kind.code not in _ONLY_SONGS]


def kind_of(code: int) -> Kind | None:
    return _BY_CODE.get(code)


def bpm(tempo: int) -> int:
    return round(tempo * BPM)


def tempo_for(beats: int, now: int) -> int:
    """The nearest tempo. A step of a field always gets to another one."""
    tempo = round(beats / BPM)
    if tempo == now and beats != bpm(now):
        tempo += 1 if beats > bpm(now) else -1
    return max(1, min(255, tempo))


def clock(ticks: int, beats: int) -> tuple[int, int, int]:
    """Measure, beat and the ticks after it. Measures and beats are counted from 1."""
    beat, rest = divmod(ticks, QUARTER)
    measure, beat = divmod(beat, beats)
    return measure + 1, beat + 1, rest


def clock_text(ticks: int, beats: int) -> str:
    measure, beat, rest = clock(ticks, beats)
    return f"{measure}.{beat}" + (f" +{rest}" if rest else "")


@cache
def _curves(data: bytes, pointers: tuple[bytes, ...]) -> Choices:
    """Describe each curve by its loudest place."""
    result = []
    for number, pointer in enumerate(pointers):
        at = int.from_bytes(pointer, "little") - 0xF900
        curve = data[at : data.find(b"\0", at)] if 0 <= at < len(data) else b""
        if not curve:
            text = "Silent"
        else:
            peak = curve.index(max(curve))
            time = peak * 9 / 1000
            later = curve[peak:].find(min(curve[peak:]))
            if len(curve) < 2 or not peak:
                text = "At once"
            else:
                text = f"Loudest after {time:.2f} s"
            if min(curve[peak:]) < max(curve) // 2 and later:
                text += ", then softer"
        result.append((number, f"{text} ({number})"))
    return tuple(result)


def curve_choices(session: Session) -> Choices:
    return _curves(
        session.entries("volumeCurves")[0], tuple(session.entries("volumeCurvePointers"))
    )


def _signed(value: int) -> int:
    return value - 256 if value >= 128 else value


class Words:
    """Describes the commands of one song or sound."""

    def __init__(self, session: Session, instruments: Choices) -> None:
        self._instruments = dict(instruments)
        self._choices = instruments
        self._curves = curve_choices(session)

    def text(self, change: Change) -> str:
        if change.code == codes.AGAIN:
            return "The channel repeats from here"
        kind = kind_of(change.code)
        if kind is None:
            return "Nothing"
        v, code = change.values, change.code
        if code == codes.INSTRUMENT:
            return self._instruments.get(v[0], f"Instrument {v[0]}, which is not there")
        if code in (codes.TEMPO, codes.VOLUME, codes.PAN):
            ticks = int.from_bytes(v[:2], "little")
            to = "to " if ticks else ""
            what = (
                f"{to}{bpm(v[2])}" if code == codes.TEMPO
                else f"{to}{v[2]}" if code == codes.VOLUME else side(v[2])
            )  # fmt: skip
            return f"{kind.name} {what}" + (f" in {ticks} ticks" if ticks else "")
        if code == codes.CURVE:
            return f"Notes start: {dict(self._curves).get(v[0], v[0])}".lower().capitalize()
        if code == codes.GAIN:
            return f"Notes fade: {fading(v[0] & 31)}".lower().capitalize()
        if code == codes.SUSTAIN:
            return f"Notes sound for {sounding(v[0])}% of their time"
        if code == codes.SLIDE:
            size = _signed(v[2])
            notes = "note" if abs(size) == 1 else "notes"
            return f"Slide {abs(size)} {notes} {'down' if size < 0 else 'up'}"
        if code in (codes.ECHO_VOLUME, codes.NOISE_PITCH):
            return f"{kind.name} {v[0]}"
        if code == codes.ECHO_SOUND:
            return f"Echo: {dict(_FILTERS)[v[1] & 3].lower()}, repeats {v[0]}"
        return kind.name

    # Fields

    def entries(self, change: Change, put: Callable[[Change, str], None]) -> list[Entry]:
        """The values of a command. Put gets the new command and a name for the value."""
        code, v = change.code, change.values

        def one(name: str, at: int, *, most: int = 255, least: int = 0, tip: str = "",
                suffix: str = "", get=lambda x: x, back=lambda x: x) -> Entry:  # fmt: skip
            def write(value: int) -> None:
                data = bytearray(v)
                data[at] = back(value)
                put(replace(change, values=bytes(data)), name)

            return Entry(name, NUMBER, lambda: get(v[at]), write, (), least, most, suffix, tip)

        def choice(name: str, at: int, choices: Choices, tip: str = "") -> Entry:
            def write(value: int) -> None:
                data = bytearray(v)
                data[at] = value
                put(replace(change, values=bytes(data)), name)

            if v[at] not in dict(choices):
                choices = (*choices, (v[at], f"Unknown ({v[at]})"))
            return Entry(name, CHOICE, lambda: v[at], write, choices, tip=tip)

        def over() -> Entry:
            def write(ticks: int) -> None:
                values = ticks.to_bytes(2, "little") + v[2:]
                put(replace(change, values=values), "Takes")

            return Entry("Takes", NUMBER, lambda: int.from_bytes(v[:2], "little"), write, (),
                         0, 0xFFFF, " ticks", f"0 changes it at once. {_TICKS}")  # fmt: skip

        wait = "Before it starts. " + _TICKS
        fields: dict[int, Callable[[], list[Entry]]] = {
            codes.INSTRUMENT: lambda: [choice("Instrument", 0, self._choices)],
            codes.VOLUME: lambda: [one("Volume", 2), over()],
            codes.PAN: lambda: [
                one("Side", 2, least=-128, most=127, get=lambda x: x - _MIDDLE,
                    back=lambda x: x + _MIDDLE, tip="Below 0 is left, above 0 is right"), over(),
            ],
            codes.TEMPO: lambda: [
                one("Tempo", 2, least=1, most=bpm(255), get=bpm,
                    back=lambda x: tempo_for(x, v[2]), tip="Quarter notes in a minute"), over(),
            ],
            codes.CURVE: lambda: [choice("Start", 0, self._curves)],
            codes.GAIN: lambda: [
                one("Fade", 0, most=31, get=lambda x: x & 31,
                    tip="0 does not fade. Higher numbers fade faster"),
            ],
            codes.SUSTAIN: lambda: [
                one("Length", 0, least=1, most=100, get=sounding,
                    back=lambda x: 101 if x == 100 else x, suffix=" %",
                    tip="How much of its time a note sounds before it is let go"),
            ],
            codes.SLIDE: lambda: [
                one("Notes", 2, least=-128, most=127, get=_signed, back=lambda x: x & 0xFF,
                    tip="How far it goes. Below 0 is down"),
                one("Takes", 1, suffix=" ticks", tip=_TICKS),
                one("Wait", 0, most=254, suffix=" ticks", tip=wait),
            ],
            codes.VIBRATO: lambda: self._waves(one, wait),
            codes.TREMOLO: lambda: self._waves(one, wait),
            codes.SWEEP: lambda: self._waves(one, wait),
            codes.ECHO_VOLUME: lambda: [one("Volume", 0)],
            codes.ECHO_SOUND: lambda: [
                one("Repeats", 0, most=127, get=lambda x: min(x, 127),
                    tip="How loud each echo is, compared with the one before"),
                choice("Sound", 1, _FILTERS),
            ],
            codes.NOISE_PITCH: lambda: [one("Pitch", 0, most=31, get=lambda x: x & 31)],
        }  # fmt: skip
        return fields[code]() if code in fields else []

    @staticmethod
    def _waves(one, wait: str) -> list[Entry]:
        return [
            one("Strength", _TOP),
            one("Time", _TAKES, tip="For one wave. Smaller numbers are faster"),
            one("Wait", _WAIT, most=254, suffix=" ticks", tip=wait),
        ]


def side(value: int) -> str:
    away = value - _MIDDLE
    return "middle" if not away else f"{abs(away)} to the {'left' if away < 0 else 'right'}"


def fading(value: int) -> str:
    return "not at all" if not value else f"speed {value}"


def sounding(value: int) -> int:
    """The part of a note that sounds. The program makes 39 percent of 100."""
    return 39 if value == 100 else 100 if value > 100 or value == 0 else value
