"""Playing songs and sounds in the background."""

import threading
from array import array
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from ff4workshop.services.sound.mixer import Mixer
from ff4workshop.services.sound.output import Output, WindowsOutput, why_not
from ff4workshop.services.sound.sequencer import RATE, STEP, Fade, Sequencer

_CHUNK = 6
"""Steps that are sent to the speakers at once, 27 ms."""
_ENDING = 2.5
"""Seconds of echo to wait for after the last note."""


@dataclass(frozen=True)
class Piece:
    """Something to play."""

    memory: bytes
    effect: int | None = None
    """A sound effect. Otherwise it is the song in the memory."""
    start: int = 0
    """Skip to this tick of the song."""
    silent: int = 0
    pan: int = 0x80
    """From how far right a sound comes, up to 255."""
    longest: float | None = None
    """Seconds after which it fades out, for something that never ends."""


@dataclass(frozen=True)
class Cue:
    """Something that happens during a track, at a step of the sound program."""

    step: int
    effect: int | None = None
    memory: bytes | None = None
    """The memory with another song."""
    pan: int = 0x80
    """From how far right a sound effect comes, up to 255."""
    fade: Fade = Fade.NONE
    """The song gets quieter or louder."""


@dataclass(frozen=True)
class Track(Piece):
    """The music and sounds of a whole scene, one after another. The start is a step."""

    cues: tuple[Cue, ...] = ()
    end: int = 0


class Machine:
    """The sound chip with a piece in it. It goes on for as long as it is asked."""

    def __init__(self, piece: Piece) -> None:
        self.sequencer = Sequencer(piece.memory)
        self.mixer = Mixer(piece.memory)
        self.mixer.silent = piece.silent
        if piece.effect is None:
            self.sequencer.play_song()
        else:
            self.sequencer.play_effect(piece.effect, piece.pan)
        self._is_effect = piece.effect is not None
        while self.at < piece.start and self.sequencer.is_playing:
            self.sequencer.step()

    @property
    def at(self) -> int:
        """The tick that is heard. The first one comes at once."""
        ticks = self.sequencer.effect_ticks if self._is_effect else self.sequencer.ticks
        return max(0, ticks - 1)

    def steps(self) -> Iterator[tuple[int, list[int], list[int]]]:
        """Each step with its tick, until the echo of the last note is gone."""
        quiet = 0
        while quiet < _ENDING * RATE / STEP:
            self.sequencer.step()
            left, right = self.mixer.render(self.sequencer.registers)
            yield self.at, left, right
            loud = any(left[::16]) and max(map(abs, left)) + max(map(abs, right)) > 24
            quiet = 0 if self.sequencer.is_playing or loud else quiet + 8


class TrackMachine:
    def __init__(self, track: Track) -> None:
        self._track = track
        self.sequencer, self.mixer = Sequencer(track.memory), Mixer(track.memory)
        songs = [cue.step for cue in track.cues if cue.memory and cue.step <= track.start]
        self.at = max(songs, default=track.start)
        # Go on in the middle of a song that has begun earlier.
        while self.at < track.start:
            self._begin(self.at)
            self.sequencer.step()
            self.at += 1

    def _begin(self, step: int) -> None:
        for cue in self._track.cues:
            if cue.step != step:
                continue
            if cue.memory:
                self.sequencer, self.mixer = Sequencer(cue.memory), Mixer(cue.memory)
                self.sequencer.play_song()
            if cue.effect is not None:
                self.sequencer.play_effect(cue.effect, cue.pan)
            if cue.fade:
                self.sequencer.fade = cue.fade

    def steps(self) -> Iterator[tuple[int, list[int], list[int]]]:
        while self.at < self._track.end:
            self._begin(self.at)
            self.sequencer.step()
            left, right = self.mixer.render(self.sequencer.registers)
            yield self.at, left, right
            self.at += 1


def frames(left: list[int], right: list[int], volume: float = 1.0) -> bytes:
    both = array("h", bytes(4 * len(left)))
    if volume != 1.0:
        left = [round(value * volume) for value in left]
        right = [round(value * volume) for value in right]
    both[::2], both[1::2] = array("h", left), array("h", right)
    return both.tobytes()


class Player:
    """Plays one piece at a time. Everything here can be called from the window's thread."""

    def __init__(self, output: Callable[[], Output] = WindowsOutput, blocked: str = "") -> None:
        self.blocked = blocked or (why_not() if output is WindowsOutput else "")
        """Why nothing can be played, or nothing."""
        self.volume = 1.0
        self._make_output = output
        self._now: _Playing | None = None

    def play(self, piece: Piece) -> None:
        self.stop()
        if self.blocked:
            return
        try:
            output = self._make_output()
        except OSError as error:
            self.blocked = str(error)
            return
        self._now = _Playing(piece, output, self)
        self._now.start()

    def stop(self) -> None:
        if self._now:
            self._now.cancel()
            self._now = None

    @property
    def piece(self) -> Piece | None:
        """What is playing now."""
        return self._now.piece if self.is_playing else None

    @property
    def is_playing(self) -> bool:
        return self._now is not None and self._now.is_alive()

    @property
    def tick(self) -> int | None:
        """The tick of the song that is heard now."""
        return self._now.tick if self.is_playing else None

    def set_silent(self, channels: int) -> None:
        if self._now:
            self._now.silent = channels


class _Playing(threading.Thread):
    def __init__(self, piece: Piece, output: Output, player: Player) -> None:
        super().__init__(daemon=True)
        self.piece, self.silent = piece, piece.silent
        self._output, self._player = output, player
        self._ticks: list[int] = []
        self._cancelled = threading.Event()

    @property
    def tick(self) -> int:
        ticks = self._ticks
        if not ticks:
            return self.piece.start
        return ticks[min(len(ticks) - 1, self._output.played() // STEP)]

    def cancel(self) -> None:
        self._cancelled.set()
        self._output.close()
        if self.is_alive():
            self.join(1)

    def run(self) -> None:
        is_track = isinstance(self.piece, Track)
        machine = TrackMachine(self.piece) if is_track else Machine(self.piece)
        most = self.piece.longest and int(self.piece.longest * RATE / STEP)
        fade = RATE // STEP
        chunk: list[bytes] = []
        for number, (tick, left, right) in enumerate(machine.steps()):
            volume = self._player.volume
            if most:
                volume *= max(0.0, min(1.0, (most - number) / fade))
            self._ticks.append(tick)
            chunk.append(frames(left, right, volume))
            machine.mixer.silent = self.silent
            if len(chunk) == _CHUNK:
                self._output.write(b"".join(chunk))
                chunk.clear()
            if self._cancelled.is_set() or (most and number >= most):
                break
        if not self._cancelled.is_set():
            self._output.write(b"".join(chunk))
            self._output.drain()
            self._output.close()
