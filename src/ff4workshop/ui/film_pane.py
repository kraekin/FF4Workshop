"""Shows the cutscenes that are programs, as the game's own code draws them."""

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QSlider, QVBoxLayout, QWidget

from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.film import Film
from ff4workshop.services.cutscenes.preview import FilmMaker
from ff4workshop.services.cutscenes.showing import PICTURES, showing, song_before
from ff4workshop.services.cutscenes.soundtrack import film_track
from ff4workshop.services.sound.player import Track
from ff4workshop.ui.cutscene_player import CutscenePlayer
from ff4workshop.ui.kit import M, Worker, run_in_thread, set_margins
from ff4workshop.ui.shot_picture import ShotPicture
from ff4workshop.ui.shot_player import ShotView
from ff4workshop.ui.turns import Turns

_WAIT, _LOOK = 250, 30
"""Milliseconds from a change to a new recording, and between two looks at one."""
_CLICKS = 150
"""Milliseconds to wait whether another one is chosen, so that nothing is made for no use."""
_TURN = 0.008
"""Seconds that the recording may go on before the next picture."""
_KEPT = 8
"""How many recordings are kept. The longest one takes 50 MB."""
_NOTHING = "This one shows no picture."
_PREPARING = "Preparing the preview..."


class FilmPlayer(CutscenePlayer):
    """Also plays a film that is still being recorded."""

    song: int | None = None

    def _track(self) -> Track | None:
        return film_track(self._session, self._scene, self.time, self.song)

    @property
    def _is_ready(self) -> bool:
        return self._scene.done


class FilmPane(QWidget):
    def __init__(self, book: CutsceneBook) -> None:
        super().__init__()
        self._book = book
        self._number: int | None = None
        self._films: list[tuple[int, Session, Film]] = []
        """Finished recordings, with the project that they show. The newest is the last."""
        self._wanted: Film | None = None
        """The newest recording. It is shown as soon as it has the moment that is on the screen."""
        self._film: Film | None = None
        self._worker: Worker | None = None
        self._maker = FilmMaker()
        self._turns = Turns()
        self._picture = ShotPicture()
        self._from_start = False
        """Whether Play begins at the start, because only a good moment was chosen before."""
        self.view = ShotView()
        self.player = FilmPlayer(book.session)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Place in the cutscene")
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addWidget(self.view, 1)
        column.addWidget(self.slider)
        column.addWidget(self.player)
        self._later = QTimer(self, singleShot=True, interval=_WAIT)
        self._later.timeout.connect(self._record)
        self._look = QTimer(self, interval=_LOOK)
        self._look.timeout.connect(self._show_newest)
        self.slider.valueChanged.connect(self._go_to)
        self.player.moved.connect(self._moved)
        self.player.playing_changed.connect(self._playing_changed)

    @property
    def is_recording(self) -> bool:
        return self._worker is not None or self._later.isActive()

    # What to show

    def show_cutscene(self, number: int) -> None:
        """Show it as it is in the project now. It stays at the same moment after a change."""
        if number != self._number:
            self.stop()
            how = showing(self._book.session, number)
            self._number, self._film, self._wanted = number, None, None
            self.player.time, self.player.song = how.look_at, song_before(self._book.events, number)
            self._from_start = bool(how.look_at)
            shows, moment = number in PICTURES, bool(how.is_moment)
            self.player.setVisible(shows and not moment)
            self.slider.setVisible(shows and not moment)
            self.view.show_image(QImage(), _PREPARING if shows else _NOTHING)
        if number in PICTURES:
            self._later.start(_WAIT if self._film else _CLICKS)

    def stop(self) -> None:
        """Nothing of this is seen any more."""
        self.player.set_playing(False)
        self.player.load(None)
        self._later.stop()
        self._look.stop()
        self._number = None
        if self._worker is not None:
            self._worker.cancelled = True

    # Recording

    def _record(self) -> None:
        if self._worker is not None:
            self._worker.cancelled = True  # It says when it has stopped.
            return
        if self._number is None:
            return
        number, now = self._number, self._book.session.copy()
        for one in self._films:
            if one[0] == number and one[1].is_like(now):
                self._films.remove(one)
                self._films.append(one)
                self._wanted = one[2]
                self._show_newest()
                return
        self._wanted = film = Film()

        def work(worker: Worker) -> None:
            def stop() -> bool:
                self._turns.wait()
                return worker.cancelled

            self._maker.make(film, now, number, stop)

        def recorded() -> None:
            if film.done:
                self._films = [*self._films, (number, now, film)][-_KEPT:]
            self._recorded()

        self._worker = run_in_thread(work, on_error=self._failed, on_finished=recorded)
        self._look.start()

    def _recorded(self) -> None:
        stopped = self._worker.cancelled
        self._worker = None
        self._look.stop()
        if not stopped:
            self._show_newest()
        elif not self._later.isActive():
            self._record()

    def _failed(self, text: str) -> None:
        self._fail(text.splitlines()[0])

    def _fail(self, text: str) -> None:
        self._film = self._wanted = None
        self.player.load(None)
        self.view.show_image(QImage(), f"This cannot be shown.\n{text}.")

    def _show_newest(self) -> None:
        """Take over as much as there is of the recording."""
        film = self._wanted
        if film is None or not film.shots:
            return
        if film is not self._film:
            if not film.done and film.length <= self.player.time:
                return
            self._film = film
            self.player.load(film)
            self._show()
        self._show_length()

    # Showing

    def _show(self) -> None:
        film, player = self._film, self.player
        if film is None or not film.shots:
            return
        if self._from_start and player.playing:
            self._from_start = False
            player.time = 0
            player._restart()
        self._turns.take()
        self.view.show_image(self._picture.draw(film.shots[min(player.time, film.length - 1)]))
        self._turns.give(_TURN if player.playing else None)
        self._show_length()

    def _moved(self) -> None:
        if not self.player.playing:
            self._from_start = False
        self._show()

    def _show_length(self) -> None:
        with QSignalBlocker(self.slider):
            self.slider.setRange(0, max(self._film.length - 1, 0))
            self.slider.setValue(self.player.time)
        self.player.show_count()

    def _go_to(self, time: int) -> None:
        self._from_start = False
        self.player.go(time)

    def _playing_changed(self) -> None:
        self._show()
        if not self.player.playing:
            self._turns.give()
