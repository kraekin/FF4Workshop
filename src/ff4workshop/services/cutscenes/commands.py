"""The commands that patches/cutscenes.asm knows, and the pictures that they show."""

from enum import IntEnum

from ff4workshop.services.cutscenes.kinds import ALL_SHADOWS, BIG, Picture, object_kinds


class Do(IntEnum):
    """The commands, in the order of the list in patches/cutscenes.asm."""

    END = 0
    WAIT = 1
    PUT = 2
    HIDE = 3
    GO = 4
    LOOK = 5
    CAMERA = 6
    ZOOM = 7
    LIGHT = 8
    SHAKE = 9
    FLASH = 10
    SOUND = 11
    SONG = 12
    FADE_SONG = 13
    EXPLODE = 14
    CALM = 15
    CLEAR = 16
    TURN = 17
    COLOURS = 18
    GLIDE = 19
    AIM = 20
    TINT = 21
    TILES = 22
    SET = 23
    SHINE = 24
    QUAKE = 25
    LIGHTS = 26
    LIGHTS_OFF = 27
    VOLUME = 28
    LAYER = 29
    BUTTON = 30


def word(value: int) -> bytes:
    return (value & 0xFFFF).to_bytes(2, "little")


class Pictures:
    """The pictures of all objects, and where each one is."""

    def __init__(self, start: int) -> None:
        self._start = start
        self.data = bytearray()
        self._places: dict[Picture, int] = {}
        for kind in object_kinds().values():
            for picture in kind.all_pictures:
                self._add(picture)
        for picture in ALL_SHADOWS:
            self._add(picture)

    def _add(self, picture: Picture) -> None:
        if picture in self._places:
            return
        frames = []
        for frame in picture.frames:
            frames.append(self._start + len(self.data))
            big = frame[0].look & BIG if frame else 0
            assert all(part.look & BIG == big for part in frame)
            self.data.append(len(frame) | (0x80 if big else 0))
            for part in frame:
                look = part.look & ~BIG
                self.data += bytes((part.x & 0xFF, part.y & 0xFF, part.tile, look))
        self._places[picture] = self._start + len(self.data)
        self.data += bytes((len(frames) - 1, picture.speed)) + b"".join(map(word, frames))

    def place(self, picture: Picture) -> int:
        return self._places[picture]
