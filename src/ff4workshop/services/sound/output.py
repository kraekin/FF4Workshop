"""Sending sound to the speakers, with what Windows has built in."""

import ctypes
import sys
import threading
from collections import deque
from typing import Protocol

from ff4workshop.services.sound.sequencer import RATE

BUFFERS = 5
_FRAME = 4
"""Bytes of one sample, left and right."""


class Output(Protocol):
    def write(self, data: bytes) -> None:
        """Queue sound, and wait while enough of it is queued."""

    def played(self) -> int:
        """How many samples have been heard."""

    def drain(self) -> None:
        """Wait until everything has been heard, or until it is closed."""

    def close(self) -> None:
        """Stop at once."""


def why_not() -> str:
    """Why sound cannot be played here, or nothing."""
    if sys.platform != "win32":
        return "Sound can only be played on Windows. You can still save it as a WAV file"
    if not ctypes.WinDLL("winmm").waveOutGetNumDevs():
        return "Windows has no device for sound"
    return ""


class _Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = (
        ("tag", ctypes.c_ushort), ("channels", ctypes.c_ushort), ("rate", ctypes.c_uint32),
        ("bytes_a_second", ctypes.c_uint32), ("align", ctypes.c_ushort),
        ("bits", ctypes.c_ushort), ("extra", ctypes.c_ushort),
    )  # fmt: skip


class _Header(ctypes.Structure):
    _fields_ = (
        ("data", ctypes.c_void_p), ("length", ctypes.c_uint32), ("recorded", ctypes.c_uint32),
        ("user", ctypes.c_size_t), ("flags", ctypes.c_uint32), ("loops", ctypes.c_uint32),
        ("next", ctypes.c_void_p), ("reserved", ctypes.c_size_t),
    )  # fmt: skip


class _Time(ctypes.Structure):
    _fields_ = (("kind", ctypes.c_uint32), ("value", ctypes.c_uint32), ("rest", ctypes.c_uint32))


class WindowsOutput:
    _DONE, _DEFAULT, _SAMPLES = 1, 0xFFFFFFFF, 2

    def __init__(self) -> None:
        self._library = ctypes.WinDLL("winmm")
        self._handle = ctypes.c_void_p()
        self._queue: deque[tuple[_Header, ctypes.Array]] = deque()
        self._closed = threading.Event()
        self._lock = threading.Lock()
        sound = _Format(1, 2, RATE, RATE * _FRAME, _FRAME, 16, 0)
        problem = self._library.waveOutOpen(
            ctypes.byref(self._handle), self._DEFAULT, ctypes.byref(sound), None, None, 0
        )
        if problem:
            raise OSError("Windows could not open the device for sound")

    def write(self, data: bytes) -> None:
        self._wait(BUFFERS - 1)
        with self._lock:
            if self._closed.is_set():
                return
            memory = ctypes.create_string_buffer(data, len(data))
            header = _Header(ctypes.cast(memory, ctypes.c_void_p), len(data))
            size = ctypes.sizeof(header)
            self._library.waveOutPrepareHeader(self._handle, ctypes.byref(header), size)
            self._library.waveOutWrite(self._handle, ctypes.byref(header), size)
            self._queue.append((header, memory))

    def played(self) -> int:
        with self._lock:
            if self._closed.is_set():
                return 0
            time = _Time(self._SAMPLES)
            size = ctypes.sizeof(time)
            self._library.waveOutGetPosition(self._handle, ctypes.byref(time), size)
            return time.value if time.kind == self._SAMPLES else time.value // _FRAME

    def drain(self) -> None:
        self._wait(0)

    def _wait(self, most: int) -> None:
        while not self._closed.is_set():
            with self._lock:
                while self._queue and self._queue[0][0].flags & self._DONE:
                    self._forget(self._queue.popleft()[0])
                if len(self._queue) <= most:
                    return
            self._closed.wait(0.004)

    def _forget(self, header: _Header) -> None:
        self._library.waveOutUnprepareHeader(
            self._handle, ctypes.byref(header), ctypes.sizeof(header)
        )

    def close(self) -> None:
        with self._lock:
            if self._closed.is_set():
                return
            self._closed.set()
            self._library.waveOutReset(self._handle)
            while self._queue:
                self._forget(self._queue.popleft()[0])
            self._library.waveOutClose(self._handle)
