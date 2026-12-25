"""Lets work in the background stand aside while the window draws.

Python runs only one thread at a time, and the window has to wait for its turn at every single
drawing command. So the background stops shortly before the next picture is due, and goes on
when it is on the screen.
"""

from threading import Event
from time import perf_counter

_EARLY = 0.002
"""Seconds that the background may need to notice that it is time to stop."""
_PATIENCE = 0.05
"""Seconds after which the background goes on anyway, if the window does something else."""


class Turns:
    def __init__(self) -> None:
        self._free = Event()
        self._until: float | None = None
        self._free.set()

    def take(self) -> None:
        """The window needs the time now."""
        self._free.clear()

    def give(self, seconds: float | None = None) -> None:
        """The background may work until the window needs the time again."""
        self._until = None if seconds is None else perf_counter() + seconds - _EARLY
        self._free.set()

    def wait(self) -> None:
        """Called by the background every few milliseconds."""
        until = self._until
        if until is not None and perf_counter() > until:
            self._until = None
            self._free.clear()
        if not self._free.is_set():
            self._free.wait(_PATIENCE)
