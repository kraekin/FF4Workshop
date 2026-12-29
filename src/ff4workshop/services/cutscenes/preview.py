"""Makes the films of cutscenes in the background."""

from collections.abc import Callable

from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.film import Film, record
from ff4workshop.services.cutscenes.showing import showing
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.testing import Options, Testing


class FilmMaker:
    """Makes one film at a time. Building the test ROM often takes longer than the film."""

    def __init__(self) -> None:
        self._last: tuple[Session, Testing] | None = None
        """What was read from the project is used again until something in it changes."""

    def make(self, film: Film, session: Session, number: int, stop: Callable[[], bool]) -> None:
        """Record what the game shows. The session must be a copy, because the user goes on
        with the project meanwhile."""
        if self._last is None or not self._last[0].is_like(session):
            maps = Maps(session)
            self._last = session, Testing(maps, Events(maps))
        tests = self._last[1]
        options = Options(tests.story.points[-1])
        if not stop():
            rom = tests.cutscene(options, number)
            record(film, rom, number, showing(session, number), stop)
