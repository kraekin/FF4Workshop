"""Everything that can be set in the cutscenes that are programs or only change a value.

The numbers of the settings are in projects, so a new one goes to the end and none may move.
"""

from ff4workshop.services.cutscenes.settings import (
    Setting,
    SettingValues,
    Writes,
    byte,
    halves,
    together,
    word,
)

TENT, PROLOGUE, SHIP, WALLS_1, WALLS_2, WALLS_3, NEAR_BARON = 5, 9, 13, 25, 26, 27, 28
WHALE_TO_GIANT, NEAR_CASTLE, WHALE_STARTS, WHALE_FLIES, WHALE_TO_MOON = 32, 40, 45, 47, 48
PROPHECY, TELESCOPE, PLANETS_1, PLANETS_2, CREDITS = 50, 52, 55, 56, 57
QUIETER, LOUDER, LAST_BATTLE = 61, 62, 63

NUMBER, CHOICE, TIME, CHECK, ANGLE, PLACE, TEXT, MEMBER = (
    "number", "choice", "time", "check", "angle", "place", "text", "member",
)  # fmt: skip
"""Shapes. An angle has 512 steps for the whole circle, and a place is x, y and the world."""
_FLIGHTS = (WHALE_TO_GIANT, WHALE_FLIES, WHALE_TO_MOON)
_SPACE = (PLANETS_1, PLANETS_2)
_ALL_SPACE = (*_SPACE, CREDITS)
_PIXELS = " pixels"


def place(x: int, y: int, world: int = 0) -> int:
    return x | y << 8 | world << 16


def _fades(steps: int) -> tuple[tuple[int, str], ...]:
    """The light changes after 1, 2, 4... screens. That number has to be a power of 2."""
    return tuple((every - 1, f"{every * steps / 60:.1f} seconds") for every in (1, 2, 4, 8, 16, 32))


_IN_ROOMS, _IN_SPACE = _fades(16), _fades(15)
_TEXT_SPEEDS = ((7, "Half as fast"), (3, "Normal"), (1, "2 times as fast"),
                (0, "4 times as fast"))  # fmt: skip
_PLANET_SPEEDS = ((0, "Stands still"), (1, "Normal"), (2, "2 times as fast"),
                  (4, "4 times as fast"), (0xFFFF, "The other way round"))  # fmt: skip
_EARTH_SPEEDS = _PLANET_SPEEDS[1:4]


def _text_speed(mask: int) -> Writes:
    """The text of the credits comes in rows of 8 pixels, so both have to stay together."""
    return (0x9E3F1, bytes((mask,))), (0x9EBF7, bytes((mask * 8 + 7,)))


def _page_speed(mask: int) -> Writes:
    return (0x0314F, bytes((mask,))), (0x03157, bytes((mask * 4 + 3,)))


_LINE_STEP, _ADD_STEP, _HIDE_STARS = 0x045AB, 0x07D40, 0x07D50
"""The last two are in the empty end of bank $00, which has 651 bytes of $FF from $FD31 on.
patches/members.asm uses more of it, from $FD60 on."""
_OLD_STEP = bytes.fromhex("e620e620")
"""inc $20 / inc $20"""


def _empty(code: bytes) -> bytes:
    return b"\xff" * len(code)


def _line_speed(step: int) -> Writes:
    # lda $20 / clc / adc #step / sta $20 / rts
    routine = bytes((0xA5, 0x20, 0x18, 0x69, step, 0x85, 0x20, 0x60))
    if step == 2:
        return (_LINE_STEP, _OLD_STEP), (_ADD_STEP, _empty(routine))
    # jsr $FD40 / nop
    return (_LINE_STEP, bytes.fromhex("2040fdea")), (_ADD_STEP, routine)


_ALL_STARS, _LIST_OF_STARS = 124, 256
_HIDE = bytes.fromhex("990303 8a c578 b005 a9f0 990103 60")
"""sta $0303,y / txa / cmp $78 / bcs show / lda #$F0 / sta $0301,y / show: rts"""


def _stars(start: int, end: int):
    """On each screen the game shows 124 stars of a list of 256, and goes on in the list. All of
    them still take their turn, so that the others twinkle as before, but only the first part
    of the list can be seen."""

    def writes(stars: int) -> Writes:
        if stars == _ALL_STARS:
            code = b"\xa2\x00\x00", bytes.fromhex("990303e8e8"), _empty(_HIDE)
        else:
            last = round(stars * _LIST_OF_STARS / _ALL_STARS) - 1
            # ldx #last, and jsr $FD50 / nop / nop
            code = bytes((0xA2, last, 0)), bytes.fromhex("2050fdeaea"), _HIDE
        return tuple(zip((start, end, _HIDE_STARS), code, strict=True))

    return writes


def _speed(at: int):
    """The planets go backwards through the steps of the circle."""
    return word(at, times=-1)


def _growth(steps: int) -> Writes:
    """dex, up to three times."""
    return ((0x9E234, (b"\xca" * steps).ljust(3, b"\xea")),)


def _parked(at: int):
    """Both ways to park the Enterprise have the same length, one for each world."""

    def writes(value: int) -> Writes:
        where = value.to_bytes(4, "little")[:2]
        if value >> 16:
            code = bytes.fromhex("a9018d1f178d1c1764b7a2") + where + bytes.fromhex("8e1d17")
        else:
            code = bytes.fromhex("9c1f1764b7a2") + where + bytes.fromhex("8e1d17a9018d1c17")
        return ((at, code),)

    return writes


def _others(hp: int) -> Writes:
    return (0x0422C, bytes((0 if hp else 0x80,))), (0x04231, bytes((hp,)))


def _four(table: int):
    """A picture of two by two pieces: where its left or upper pieces are, and the others."""

    def across(value: int) -> Writes:
        return tuple((table + i * 4, bytes((value + 8 * (i & 1),))) for i in range(4))

    def down(value: int) -> Writes:
        return tuple((table + i * 4 + 1, bytes((value + 8 * (i >> 1),))) for i in range(4))

    return across, down


_MOONS, _EARTH, _MOON = _four(0xA7A56), _four(0xA7AD6), _four(0xA7AE6)
_FAR_ONE = (
    "The small one that is far away. The large one of the flights always comes from the middle, so "
    "the small one can be seen beside it if you move it. The telescope only shows what is in its "
    "lens"
)
_LINES = "How far away the words are when it begins. Each row takes 8 pixels"

SETTINGS = (
    # The prologue
    Setting(0, "prologue_in", (PROLOGUE,), "Light", "Gets bright in", 7, byte(0x05232),
            CHOICE, choices=_IN_ROOMS),
    Setting(1, "prologue_out", (PROLOGUE,), "Light", "Gets dark in", 7, byte(0x0524D),
            CHOICE, choices=_IN_ROOMS),
    Setting(2, "prologue_text", (PROLOGUE,), "The words", "Text", 0xD0, byte(0x0523B), TEXT,
            tip="Each page of the text scrolls up by itself"),
    Setting(3, "prologue_scroll", (PROLOGUE,), "The words", "Speed", 7, _page_speed, CHOICE,
            choices=((15, "Half as fast"), (7, "Normal"), (3, "2 times as fast"),
                     (1, "4 times as fast"))),
    Setting(4, "moons_x", (PROLOGUE,), "The moons", "From the left", 0x40, _MOONS[0],
            most=240, suffix=_PIXELS),
    Setting(5, "moons_y", (PROLOGUE,), "The moons", "From the top", 0x68, _MOONS[1],
            least=84, most=200, suffix=_PIXELS, tip="Higher up they would be behind the words"),
    # The prophecy
    Setting(6, "prophecy_in", (PROPHECY,), "Light", "Gets bright in", 3, byte(0x04554),
            CHOICE, choices=_IN_ROOMS),
    Setting(7, "prophecy_out", (PROPHECY,), "Light", "Gets dark in", 3, byte(0x045E3),
            CHOICE, choices=_IN_ROOMS),
    Setting(8, "prophecy_text", (PROPHECY,), "The words", "Text", 0x6A, byte(0x044F4), TEXT,
            tip="It shows this text and the next pages of it, 4 at most"),
    Setting(9, "prophecy_lines", (PROPHECY,), "The words", "Lines", 13, byte(0x045DC),
            least=1, most=16, tip="How many lines appear before it ends"),
    Setting(10, "prophecy_speed", (PROPHECY,), "The words", "A line appears in", 2, _line_speed,
            CHOICE, choices=tuple((n, f"{256 / n / 60:.1f} seconds") for n in (1, 2, 4, 8, 16))),
    # The telescope and the flights of the whale
    Setting(11, "moon_x", (TELESCOPE, WHALE_TO_MOON, WHALE_FLIES), "The moon",
            "From the left", 0x70, _MOON[0], most=240,
            suffix=_PIXELS, tip=_FAR_ONE),
    Setting(12, "moon_y", (TELESCOPE, WHALE_TO_MOON, WHALE_FLIES), "The moon",
            "From the top", 0x70, _MOON[1], most=200, suffix=_PIXELS, tip=_FAR_ONE),
    Setting(13, "telescope_stars", (TELESCOPE,), "The stars", "Stars", 124,
            _stars(0x04425, 0x04449), least=1, most=_ALL_STARS),
    Setting(14, "earth_x", (WHALE_TO_GIANT, WHALE_FLIES), "The Earth",
            "From the left", 0x70, _EARTH[0], most=240, suffix=_PIXELS, tip=_FAR_ONE),
    Setting(15, "earth_y", (WHALE_TO_GIANT, WHALE_FLIES), "The Earth",
            "From the top", 0x70, _EARTH[1], most=200, suffix=_PIXELS, tip=_FAR_ONE),
    Setting(16, "flight_away", _FLIGHTS, "The flight through space", "First half", 192,
            lambda value: together(byte(0x02297), byte(0x0229B, add=-1))(value // 2),
            TIME, least=16, most=440, step=2),
    Setting(17, "flight_near", _FLIGHTS, "The flight through space", "Second half", 224,
            byte(0x022D7, add=-1), TIME, least=16, most=255),
    Setting(18, "flight_stars", _FLIGHTS, "The flight through space", "Stars", 124,
            _stars(0x02363, 0x0237F), least=1, most=_ALL_STARS),
    Setting(19, "giant_place", (WHALE_TO_GIANT,), "Where it lands", "On the overworld",
            place(40, 232), word(0x04658, 0x0467D), PLACE, most=0xFFFF),
    Setting(20, "moon_place", (WHALE_TO_MOON,), "Where it lands", "On the moon",
            place(19, 39), word(0x04604, 0x04622), PLACE, most=0xFFFF, world=2),
    # The planets
    Setting(21, "planets_1_length", (PLANETS_1,), "Length", "Length", 0x13E0,
            halves(0x9D660, 0x9D666), TIME, least=60, most=0xFFFF, step=6,
            tip="Without getting bright and dark"),
    Setting(22, "planets_2_length", (PLANETS_2,), "Length", "Length", 0x0A80,
            halves(0x9D645, 0x9D64B), TIME, least=60, most=0xFFFF, step=6,
            tip="Without getting bright and dark"),
    Setting(23, "space_in", _ALL_SPACE, "Light", "Gets bright in", 15, byte(0x9D722),
            CHOICE, choices=_IN_SPACE),
    Setting(24, "space_out", _SPACE, "Light", "Gets dark in", 15, byte(0x9D70F),
            CHOICE, choices=_IN_SPACE),
    Setting(25, "space_text", (PLANETS_1, CREDITS), "The words", "Speed", 3, _text_speed,
            CHOICE, choices=_TEXT_SPEEDS, tip="Change the length too, or the end is cut off"),
    Setting(26, "text_wait", (PLANETS_1,), "The words", "Rows before", 64,
            word(0x9D92E, times=-8), most=250, tip=_LINES),
    Setting(27, "sun_x", _SPACE, "The sun", "From the left", 0x70, word(0x9DCEE, 0x9DCF8),
            most=240, suffix=_PIXELS, tip="Everything else goes around it"),
    Setting(28, "sun_y", _SPACE, "The sun", "From the top", 0x50, word(0x9DCF3, 0x9DCFD),
            most=200, suffix=_PIXELS, tip="Everything else goes around it"),
    Setting(29, "earth_across", _SPACE, "The Earth", "To the side", 192,
            word(0x9DD0E, times=2), most=255, suffix=_PIXELS),
    Setting(30, "earth_down", _SPACE, "The Earth", "Up and down", 32,
            word(0x9DD08, times=2), most=120, suffix=_PIXELS),
    Setting(31, "earth_start", _SPACE, "The Earth", "Starts at", 256, word(0x9DD59),
            ANGLE, most=508),
    Setting(32, "earth_speed", _SPACE, "The Earth", "Speed", 1, _speed(0x9E399),
            CHOICE, choices=_EARTH_SPEEDS),
    Setting(33, "middle_across", _SPACE, "The middle planet", "To the side", 128,
            word(0x9DD32, times=2), most=255, suffix=_PIXELS),
    Setting(34, "middle_down", _SPACE, "The middle planet", "Up and down", 12,
            word(0x9DD2C, times=2), most=120, suffix=_PIXELS),
    Setting(35, "middle_start", _SPACE, "The middle planet", "Starts at", 340,
            word(0x9DD62), ANGLE, most=508),
    Setting(36, "middle_speed", _SPACE, "The middle planet", "Speed", 1, _speed(0x9E3A2),
            CHOICE, choices=_PLANET_SPEEDS),
    Setting(37, "inner_across", _SPACE, "The inner planet", "To the side", 80,
            word(0x9DD3E, times=2), most=255, suffix=_PIXELS),
    Setting(38, "inner_down", _SPACE, "The inner planet", "Up and down", 4,
            word(0x9DD38, times=2), most=120, suffix=_PIXELS),
    Setting(39, "inner_start", _SPACE, "The inner planet", "Starts at", 244,
            word(0x9DD6B, add=512), ANGLE, most=508),
    Setting(40, "inner_speed", _SPACE, "The inner planet", "Speed", 1, _speed(0x9E3AB),
            CHOICE, choices=_PLANET_SPEEDS),
    Setting(41, "moons_across", _SPACE, "The moons", "To the side", 32,
            word(0x9DB2D, times=2), most=120, suffix=_PIXELS,
            tip="While the Earth is in front of the sun"),
    Setting(42, "moons_down", _SPACE, "The moons", "Up and down", 16,
            word(0x9DB24, times=2), most=120, suffix=_PIXELS,
            tip="While the Earth is in front of the sun"),
    Setting(43, "far_moons_across", _SPACE, "The moons", "Far: to the side", 8,
            word(0x9DB1A, times=2), most=120, suffix=_PIXELS,
            tip="While the Earth is behind the sun"),
    Setting(44, "far_moons_down", _SPACE, "The moons", "Far: up, down", 4,
            word(0x9DB11, times=2), most=120, suffix=_PIXELS,
            tip="While the Earth is behind the sun"),
    Setting(45, "first_moon_speed", _SPACE, "The moons", "First moon", 1,
            _speed(0x9E377), CHOICE, choices=_PLANET_SPEEDS,
            tip="How fast it goes around the Earth. It leaves in the second scene"),
    Setting(46, "second_moon_speed", _SPACE, "The moons", "Second moon", 1,
            _speed(0x9E380), CHOICE, choices=_PLANET_SPEEDS,
            tip="How fast it goes around the Earth"),
    # The moon that leaves
    Setting(47, "leaves_at", (PLANETS_2,), "The moon leaves", "The Earth is at", 384,
            word(0x9E4BE, add=-512), ANGLE, most=508,
            tip="The Earth goes from where it starts to this place, against the clock"),
    Setting(48, "leaves_size", (PLANETS_2,), "The moon leaves", "Size at first", 10,
            lambda percent: word(0x9DC9E)(round(25600 / percent)), least=5, most=100, suffix=" %",
            tip="A larger one flies past sooner. From 30 % on, you see it in the corner before"),
    Setting(49, "leaves_growth", (PLANETS_2,), "The moon leaves", "Comes closer", 3, _growth,
            CHOICE, choices=((1, "3 times as slow"), (2, "A bit slower"), (3, "Normal"))),
    Setting(50, "leaves_across", (PLANETS_2,), "The moon leaves", "To the side", 96,
            word(0x9DD1A, times=2), most=255, suffix=_PIXELS),
    Setting(51, "leaves_down", (PLANETS_2,), "The moon leaves", "Up and down", 32,
            word(0x9DD14, times=2), most=255, suffix=_PIXELS),
    # The credits
    Setting(52, "credits_length", (CREDITS,), "Length", "Until The End", 0x0A20,
            halves(0x9D61E, 0x9D624), NUMBER, least=60, most=0xFFFF, step=20, suffix=" steps",
            tip="The preview shows how long that takes"),
    Setting(53, "credits_stars", (CREDITS,), "The stars", "Stars", 80, word(0x9D69E),
            least=1, most=128, tip="With fewer stars everything goes faster, also the names"),
    Setting(54, "end_wait", (CREDITS,), "The End", "Appears after", 128, word(0x9EE59), TIME,
            least=1, most=3600),
    Setting(55, "song_wait", (CREDITS,), "The End", "Music after", 180, word(0x9F005),
            TIME, least=1, most=3600),
    # Things that take one moment
    Setting(56, "tent_x", (TENT,), "The tent or cabin", "From the left", 0x70, byte(0x0514E),
            most=240, suffix=_PIXELS),
    Setting(57, "tent_y", (TENT,), "The tent or cabin", "From the top", 0x70, byte(0x0514F),
            most=208, suffix=_PIXELS),
    Setting(58, "ship_place", (SHIP,), "Where the ship is", "On the overworld",
            place(222, 56), word(0x050C0), PLACE, most=0xFFFF),
    Setting(59, "baron_place", (NEAR_BARON,), "Where the Enterprise is", "Place",
            place(102, 158), _parked(0x04D48), PLACE, most=0x1FFFF),
    Setting(60, "castle_place", (NEAR_CASTLE,), "Where the Enterprise is", "Place",
            place(102, 82, 1), _parked(0x04D5B), PLACE, most=0x1FFFF),
    Setting(61, "walls_1_x", (WALLS_1,), "The part of the map in layer 2", "From the left", 0,
            word(0x04D78), most=511, step=16, suffix=_PIXELS),
    Setting(62, "walls_1_y", (WALLS_1,), "The part of the map in layer 2", "From the top", 0x2E0,
            word(0x04D7D), most=1023, step=16, suffix=_PIXELS),
    Setting(63, "walls_1_only", (WALLS_1,), "The part of the map in layer 2", "Hide layer 1", 1,
            lambda on: ((0x04D6F, b"\x16" if on else b"\x17"),), CHECK, most=1),
    Setting(64, "walls_2_x", (WALLS_2,), "The part of the map in layer 2", "From the left", 0x100,
            word(0x04D88), most=511, step=16, suffix=_PIXELS),
    Setting(65, "walls_2_y", (WALLS_2,), "The part of the map in layer 2", "From the top", 0x2E0,
            word(0x04D8D), most=1023, step=16, suffix=_PIXELS),
    Setting(66, "walls_3_x", (WALLS_3,), "The part of the map in layer 2", "From the left", 0x100,
            word(0x04D98), most=511, step=16, suffix=_PIXELS),
    Setting(67, "walls_3_y", (WALLS_3,), "The part of the map in layer 2", "From the top", 0x1E0,
            word(0x04D9D), most=1023, step=16, suffix=_PIXELS),
    Setting(68, "quieter", (QUIETER,), "The music", "It does this", 0x87, byte(0x0425F), CHOICE,
            choices=((0x87, "Goes down to half"), (0x85, "Fades out"))),
    Setting(69, "louder", (LOUDER,), "The music", "It does this", 0x89, byte(0x0426F), CHOICE,
            choices=((0x89, "Comes back"), (0x87, "Goes down to half"), (0x85, "Fades out"))),
    Setting(70, "survivor", (LAST_BATTLE,), "Who can still stand", "Character", 0x0B,
            byte(0x04220), MEMBER, least=1, most=21),
    Setting(71, "survivor_hp", (LAST_BATTLE,), "Who can still stand", "HP", 1, byte(0x04227),
            least=1),
    Setting(72, "others_hp", (LAST_BATTLE,), "Everybody else", "HP", 0, _others,
            tip="With 0 HP they lie on the ground"),
)  # fmt: skip


def settings_of(scene: int) -> list[Setting]:
    return [setting for setting in SETTINGS if scene in setting.scenes]


def values_of(session) -> SettingValues:
    return SettingValues(session, SETTINGS)
