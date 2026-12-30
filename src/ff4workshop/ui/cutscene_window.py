"""The window for cutscenes: the picture, the timeline below it, and what is chosen."""

from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.model.cutscene import Cutscene, Kind
from ff4workshop.model.data_refs import CUTSCENE, DataRef
from ff4workshop.services.cutscenes import editing
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, SCENE, Choice
from ff4workshop.services.cutscenes.limits import when
from ff4workshop.services.cutscenes.motion import camera_at
from ff4workshop.services.cutscenes.program_sections import ProgramSections
from ff4workshop.services.cutscenes.sections import CutsceneSections
from ff4workshop.ui.cutscene_buttons import CutsceneButtons
from ff4workshop.ui.cutscene_list import CutsceneList
from ff4workshop.ui.cutscene_menus import effect_menu, object_menu
from ff4workshop.ui.cutscene_player import CutscenePlayer
from ff4workshop.ui.cutscene_stage import CutsceneStage
from ff4workshop.ui.cutscene_timeline import Timeline
from ff4workshop.ui.data_form import DataForm
from ff4workshop.ui.film_pane import FilmPane
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.room import make_room
from ff4workshop.ui.use_tree import UseTree

_LABELS = 100
_ICON = 24


class CutsceneWindow(QDialog):
    edited = Signal()
    test = Signal(int)

    def __init__(self, book: CutsceneBook, parent: QWidget, shortcuts: list[QAction]) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setWindowTitle("Cutscenes")
        self.addActions(shortcuts)
        self.book = book
        self._state = WindowState("cutscenes")
        self.number = 0
        self.choice = Choice()
        self._on_key = False
        """Whether a point was chosen, so that Delete means the point and not the object."""
        self.list = CutsceneList(book)
        self.new, self.copy, self.delete = self.list.new, self.list.copy, self.list.delete
        self.uses = UseTree()
        self.stage = CutsceneStage(book)
        self.player = CutscenePlayer(book.session)
        self.film = FilmPane(book)
        self.timeline = Timeline(book.events.labels)
        self.form = DataForm(_LABELS)
        self.problem = mark(QLabel(wordWrap=True), role="error")
        self.buttons = buttons = CutsceneButtons()
        self.add_object, self.add_effect = buttons.add_object, buttons.add_effect
        self.copy_object, self.point = buttons.copy_object, buttons.point
        self.remove = buttons.remove
        self.try_it = QPushButton("Test in the game", autoDefault=False)
        self._build()
        self._connect()
        self._state.restore(self, self._splitters)
        self.refresh()

    # Building

    def _build(self) -> None:
        self.split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        for widget in (self._build_left(), self._build_middle(), self.form):
            self.split.addWidget(widget)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([260, 770, 345])
        self.form.setMinimumWidth(360)
        self.try_it.setToolTip("Start the game right before this cutscene")
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.problem, 1)
        buttons.addWidget(self.try_it, 0, Qt.AlignmentFlag.AlignBottom)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split, 1)
        layout.addLayout(buttons)
        self._splitters = [self.split, self.centre, self.left]
        self.setMinimumSize(1300, 760)
        self.resize(1400, 960)

    def _build_left(self) -> QWidget:
        below = QWidget()
        column = set_margins(QVBoxLayout(below), 0, M)
        column.addWidget(mark(QLabel("Played by"), role="heading"))
        column.addWidget(self.uses, 1)
        column.addWidget(self.uses.go, 0, Qt.AlignmentFlag.AlignLeft)
        self.left = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.left.addWidget(self.list)
        self.left.addWidget(below)
        self.left.setSizes([600, 200])
        self.left.setMinimumWidth(215)
        return self.left

    def _build_middle(self) -> QWidget:
        top, below = QWidget(), QWidget()
        column = set_margins(QVBoxLayout(top), 0, M)
        column.addWidget(self.stage, 1)
        column.addWidget(self.player)

        def now() -> Cutscene:
            return self.scene

        self.buttons.set_menus(
            object_menu(self, self.book.pictures, self.put_object, now),
            effect_menu(self, self.put_effect, now),
        )
        column = set_margins(QVBoxLayout(below), 0, M)
        column.addWidget(self.buttons)
        column.addWidget(self.timeline, 1)
        self.centre = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.centre.addWidget(top)
        self.centre.addWidget(below)
        self.centre.setStretchFactor(0, 1)
        self.centre.setSizes([600, 310])
        self.pages = QStackedWidget()
        self.pages.addWidget(self.centre)
        self.pages.addWidget(self.film)
        holder = QWidget()
        set_margins(QVBoxLayout(holder), 0, 0).addWidget(self.pages)
        holder.layout().setContentsMargins(M, 0, M, 0)
        holder.setMinimumWidth(670)
        return holder

    def _connect(self) -> None:
        self.list.chosen.connect(self._open_other)
        self.new.clicked.connect(lambda: self._add(self.book.new))
        self.copy.clicked.connect(lambda: self._add(lambda: self.book.copy(self.number)))
        self.delete.clicked.connect(self._put_back_or_delete)
        for widget in (self.stage, self.timeline):
            widget.changed.connect(self._pull)
            widget.released.connect(self._pulled)
            widget.chosen.connect(self.choose)
            widget.time_wanted.connect(self._go_to_point)
        self.timeline.menu_wanted.connect(self._show_menu)
        self.player.moved.connect(self._show_moment)
        self.player.playing_changed.connect(self._show_moment)
        self.form.wanted.connect(self._do)
        self.copy_object.clicked.connect(self._copy_object)
        self.point.clicked.connect(self._change_point)
        self.remove.clicked.connect(self._remove)
        self.try_it.clicked.connect(lambda: self.test.emit(self.number))
        for key, work in (
            ("Space", lambda: self._playing(lambda one: one.set_playing(not one.playing))),
            (",", lambda: self._playing(lambda one: one.go(one.time - 1))),
            (".", lambda: self._playing(lambda one: one.go(one.time + 1))),
            ("Home", lambda: self._playing(lambda one: one.go(0))),
            ("Delete", self._delete_key),
            ("Ctrl+D", self._copy_object),
        ):
            action = QAction(self)
            action.setShortcut(key)
            action.triggered.connect(work)
            self.addAction(action)

    # Showing

    @property
    def ref(self) -> DataRef:
        return DataRef(CUTSCENE, self.number)

    @property
    def scene(self) -> Cutscene:
        return self.book.scene(self.number)

    @property
    def has_timeline(self) -> bool:
        """The others are programs of the game, which have settings and a film."""
        return self.book.has_timeline(self.number)

    def _playing(self, work: Callable[[CutscenePlayer], None]) -> None:
        work(self.player if self.has_timeline else self.film.player)

    def show_one(self, ref: DataRef) -> None:
        if self.book.exists(ref.index):
            self.refresh(ref.index)

    def refresh(self, number: int | None = None) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        wanted = self.number if number is None else number
        if not self.book.exists(wanted):
            wanted = min(self.list.numbers(), key=lambda one: abs(one - wanted))
        self.list.show_all(wanted)
        self._open(wanted)

    def _open_other(self, number: int) -> None:
        self.refresh(number)

    def _open(self, number: int) -> None:
        if number != self.number:
            self._leave()
        self.number = number
        uses = self.book.uses(number)
        self.uses.show_uses({"Events": uses} if uses else {})
        self.pages.setCurrentWidget(self.centre if self.has_timeline else self.film)
        if not self.has_timeline:
            self.choice = Choice()
            self.problem.clear()
            self.form.show_sections((self.ref, None), ProgramSections(self.book, number).all(), [])
            self.film.show_cutscene(number)
            return
        self.film.stop()
        if not editing.chosen_exists(self.scene, self.choice):
            self.choice = Choice()
        self.stage.forget_pictures()
        self._show_scene()
        if self.player.playing:
            # What the form is about may be gone.
            self._show_chosen()

    def _leave(self) -> None:
        """Begin at the start with another cutscene. This one may be gone already."""
        self.player.stop()
        self.player.time, self.choice, self._on_key = 0, Choice(), False
        self.timeline.scale = None

    def _show_scene(self, problems: bool = True) -> None:
        self.player.load(self.scene)
        self._show_moment()
        if problems:
            self._show_problems()

    def _show_problems(self) -> None:
        # The events of the game take care of what is unusual in the original ones.
        own = not self.book.is_original(self.number) or self.book.is_changed(self.number)
        found = self.book.problems(self.scene) if own else ()
        self.problem.setText("\n".join(map(when, found)))
        mark(self.problem, role="error" if any(one.stops for one in found) else "hint")

    def _show_moment(self) -> None:
        """Show the time of the player in the picture, on the timeline and in the form."""
        scene, time, playing = self.scene, self.player.time, self.player.playing
        self.stage.marks = not playing
        self.stage.show_moment(scene, time, self.choice)
        self.timeline.show_moment(scene, time, self.choice)
        if playing:
            self.timeline.follow()
            return
        self._show_chosen()

    def _show_chosen(self) -> None:
        self.buttons.show_state(self.scene, self.choice, self.player.time)
        sections = CutsceneSections(self.book, self.number, self.choice, self.player.time)
        self.form.show_sections((self.ref, self.choice), sections.all(), [])

    # Choosing

    def choose(self, choice: Choice) -> None:
        self.player.set_playing(False)
        self._on_key = False
        if choice != self.choice:
            self.choice = choice
            self._show_moment()

    def _go_to_point(self, time: int) -> None:
        self.player.go(time)
        scene = self.scene
        self._on_key = (
            self.choice.what in (ACTOR, CAMERA)
            and editing.key_at(scene, self.choice, time) is not None
        )

    def _show_menu(self, choice: Choice, place: QPoint) -> None:
        menu = QMenu(self)
        if choice.what == ACTOR:
            last = len(self.scene.actors) - 1
            front = menu.addAction("Put in front", lambda: self._reorder(0))
            behind = menu.addAction("Put behind the others", lambda: self._reorder(last))
            front.setEnabled(choice.index > 0)
            behind.setEnabled(choice.index < last)
            menu.addSeparator()
            menu.addAction("Copy object", self._copy_object)
        if choice.what in (ACTOR, EFFECT):
            menu.addAction(self.remove.text(), self._remove)
            menu.exec(place)

    # Changing

    def _change(self, scene: Cutscene, name: str, choice: Choice | None = None) -> None:
        if choice is not None:
            self.choice = choice
        self._do(lambda: self.book.put(self.number, scene, name))

    def put_object(self, number: int) -> None:
        self.player.set_playing(False)
        scene = editing.add_actor(self.book.zoom, self.scene, number, self.player.time)
        self._change(scene, "Add an object", Choice(ACTOR, len(scene.actors) - 1))

    def put_effect(self, kind: Kind) -> None:
        self.player.set_playing(False)
        values = None
        if kind is Kind.TILES:
            camera = camera_at(self.scene, self.player.time)
            values = self.book.pictures.map_tiles(self.scene).at_camera(camera)
        scene = editing.add_effect(self.scene, kind, self.player.time, values)
        self._change(scene, "Add an effect", Choice(EFFECT, len(scene.effects) - 1))

    def _copy_object(self) -> None:
        if self.choice.what == ACTOR:
            index = self.choice.index
            scene = editing.copy_actor(self.scene, index)
            self._change(scene, "Copy an object", Choice(ACTOR, index + 1))

    def _reorder(self, new: int) -> None:
        scene = editing.reorder(self.scene, self.choice.index, new)
        self._change(scene, "Change what is in front", Choice(ACTOR, new))

    def _change_point(self) -> None:
        scene, time = self.scene, self.player.time
        at = editing.key_at(scene, self.choice, time)
        if at is None:
            self._change(editing.add_key(scene, self.choice, time), "Add a point")
        else:
            self._change(editing.remove_key(scene, self.choice, at), "Remove a point")

    def _remove(self) -> None:
        if self.choice.what in (ACTOR, EFFECT):
            scene, what = editing.remove(self.scene, self.choice), self.choice.what
            name = "Delete an object" if what == ACTOR else "Delete an effect"
            self._change(scene, name, Choice())

    def _delete_key(self) -> None:
        """A point if one was chosen, and otherwise the whole object or effect."""
        if self._on_key and self.point.isEnabled() and self.choice.what in (ACTOR, CAMERA):
            self._on_key = False
            self._change_point()
        elif self.choice.what != SCENE:
            self._remove()

    def _pull(self, scene: Cutscene, name: str) -> None:
        """The mouse has moved something, and is still down."""
        if scene == self.scene:
            return
        try:
            self.book.put(self.number, scene, name, "pull")
        except WorkshopError as error:
            # A box would get in the way of the mouse.
            self.problem.setText(f"{error}.")
            mark(self.problem, role="error")
        else:
            # Looking for problems takes a moment, and can wait until the end.
            self._show_scene(problems=False)

    def _pulled(self) -> None:
        self._show_problems()
        self.book.session.end_merge()
        self.edited.emit()

    def _put_back_or_delete(self) -> None:
        book, number = self.book, self.number
        self._do(lambda: (book.put_back if book.is_original(number) else book.delete)(number))

    def _add(self, make: Callable[[], int]) -> None:
        def work() -> None:
            number = make()
            self._leave()
            self.number = number

        self._do(work)

    def _do(self, work: Callable[[], object]) -> None:
        try:
            work()
        except WorkshopError as error:
            box = QMessageBox(
                QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.", parent=self
            )
            box.setInformativeText(f"{error}.")
            box.exec()
        else:
            make_room(self, self.book.session)
        self.refresh()
        self.edited.emit()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.player.set_playing(False)
        self.film.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._state.save(self, self._splitters)
        event.accept()

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()
