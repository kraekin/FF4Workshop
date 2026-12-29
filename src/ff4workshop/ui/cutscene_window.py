"""The window for cutscenes: the picture, the timeline below it, and what is chosen."""

from collections.abc import Callable

from PySide6.QtCore import QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.model.cutscene import Cutscene, Kind
from ff4workshop.model.data_refs import CUTSCENE, DataRef
from ff4workshop.services.cutscenes import editing
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.checks import when
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, SCENE, Choice
from ff4workshop.services.cutscenes.sections import CutsceneSections
from ff4workshop.ui.cutscene_menus import effect_menu, object_menu
from ff4workshop.ui.cutscene_player import CutscenePlayer
from ff4workshop.ui.cutscene_stage import CutsceneStage
from ff4workshop.ui.cutscene_timeline import Timeline
from ff4workshop.ui.data_form import DataForm
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.room import make_room
from ff4workshop.ui.use_tree import UseTree

_NUMBER = Qt.ItemDataRole.UserRole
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
        self.number: int | None = None
        self.choice = Choice()
        self._on_key = False
        """Whether a point was chosen, so that Delete means the point and not the object."""
        self.list = QListWidget()
        self.new = QPushButton("New", autoDefault=False)
        self.copy = QPushButton("Copy", autoDefault=False)
        self.delete = QPushButton("Delete", autoDefault=False)
        self.uses = UseTree()
        self.stage = CutsceneStage(book)
        self.player = CutscenePlayer(book.session)
        self.timeline = Timeline(book.events.labels)
        self.form = DataForm(_LABELS)
        self.problem = mark(QLabel(wordWrap=True), role="error")
        self.empty = mark(QLabel(
            "There are no new cutscenes yet.\nClick New to make the first one."
        ), role="hint")  # fmt: skip
        self.add_object = QToolButton(text="Add object")
        self.add_effect = QToolButton(text="Add effect")
        self.copy_object = QPushButton("Copy object", autoDefault=False)
        self.point = QPushButton(autoDefault=False)
        self.remove = QPushButton("Delete", autoDefault=False)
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
        self.split.setSizes([215, 805, 345])
        self.form.setMinimumWidth(335)
        self.try_it.setToolTip("Start the game right before this cutscene")
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.problem, 1)
        buttons.addWidget(self.try_it, 0, Qt.AlignmentFlag.AlignBottom)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split, 1)
        layout.addLayout(buttons)
        self._splitters = [self.split, self.centre, self.left]
        self.setMinimumSize(1235, 760)
        self.resize(1400, 960)

    def _build_left(self) -> QWidget:
        top, below = QWidget(), QWidget()
        column = set_margins(QVBoxLayout(top), 0, M)
        column.addWidget(self.list, 1)
        row = set_margins(QHBoxLayout(), 0, M)
        for button in (self.new, self.copy, self.delete):
            row.addWidget(button)
        column.addLayout(row)
        column = set_margins(QVBoxLayout(below), 0, M)
        column.addWidget(mark(QLabel("Played by"), role="heading"))
        column.addWidget(self.uses, 1)
        column.addWidget(self.uses.go, 0, Qt.AlignmentFlag.AlignLeft)
        self.left = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.left.addWidget(top)
        self.left.addWidget(below)
        self.left.setSizes([600, 200])
        self.left.setMinimumWidth(215)
        return self.left

    def _build_middle(self) -> QWidget:
        top, below = QWidget(), QWidget()
        column = set_margins(QVBoxLayout(top), 0, M)
        column.addWidget(self.stage, 1)
        column.addWidget(self.empty, 1, Qt.AlignmentFlag.AlignCenter)
        column.addWidget(self.player)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for button, menu in (
            (self.add_object, object_menu(self, self.book.pictures, self.put_object)),
            (self.add_effect, effect_menu(self, self.put_effect)),
        ):
            button.setMenu(menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.add_object.setToolTip("Put a ship or something else here, from this moment on")
        self.add_effect.setToolTip("Fades, explosions, sounds and music, from this moment on")
        self.copy_object.setToolTip("The same object next to it, with the same path (Ctrl+D)")
        row = set_margins(QHBoxLayout(), 0, M)
        for button in (self.add_object, self.add_effect, self.copy_object, self.point):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.remove)
        column = set_margins(QVBoxLayout(below), 0, M)
        column.addLayout(row)
        column.addWidget(self.timeline, 1)
        self.centre = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.centre.addWidget(top)
        self.centre.addWidget(below)
        self.centre.setStretchFactor(0, 1)
        self.centre.setSizes([600, 310])
        holder = QWidget()
        set_margins(QVBoxLayout(holder), 0, 0).addWidget(self.centre)
        holder.layout().setContentsMargins(M, 0, M, 0)
        holder.setMinimumWidth(640)
        return holder

    def _connect(self) -> None:
        self.list.currentItemChanged.connect(self._list_chosen)
        self.new.clicked.connect(lambda: self._add(self.book.new))
        self.copy.clicked.connect(lambda: self._add(lambda: self.book.copy(self.number)))
        self.delete.clicked.connect(lambda: self._do(lambda: self.book.delete(self.number)))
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
            ("Space", lambda: self.player.set_playing(not self.player.playing)),
            (",", lambda: self.player.go(self.player.time - 1)),
            (".", lambda: self.player.go(self.player.time + 1)),
            ("Home", lambda: self.player.go(0)),
            ("Delete", self._delete_key),
            ("Ctrl+D", self._copy_object),
        ):
            action = QAction(self)
            action.setShortcut(key)
            action.triggered.connect(work)
            self.addAction(action)

    # Showing

    @property
    def ref(self) -> DataRef | None:
        return None if self.number is None else DataRef(CUTSCENE, self.number)

    @property
    def scene(self) -> Cutscene | None:
        return None if self.number is None else self.book.scene(self.number)

    def show_one(self, ref: DataRef) -> None:
        if self.book.exists(ref.index):
            self.refresh(ref.index)

    def refresh(self, number: int | None = None) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        numbers = self.book.numbers()
        wanted = self.number if number is None else number
        if wanted not in numbers:
            wanted = min(numbers, key=lambda one: abs(one - (wanted or 0)), default=None)
        with QSignalBlocker(self.list):
            self.list.clear()
            for one in numbers:
                item = QListWidgetItem(self.book.title(one), self.list)
                item.setData(_NUMBER, one)
                item.setToolTip(item.text())
                if one == wanted:
                    self.list.setCurrentItem(item)
        self._open(wanted)

    def _list_chosen(self) -> None:
        item = self.list.currentItem()
        self._open(item.data(_NUMBER) if item else None)

    def _open(self, number: int | None) -> None:
        if number != self.number:
            self.player.set_playing(False)
            self.player.time, self.choice, self._on_key = 0, Choice(), False
            self.timeline.scale = None
        self.number = number
        scene = self.scene
        if scene is None or not editing.chosen_exists(scene, self.choice):
            self.choice = Choice()
        self.stage.setVisible(scene is not None)
        self.empty.setVisible(scene is None)
        self.form.setVisible(scene is not None)
        for button in (self.copy, self.delete, self.add_object, self.add_effect, self.try_it):
            button.setEnabled(scene is not None)
        self.uses.show_uses({"Events": self.book.uses(number)} if self._uses(number) else {})
        self.stage.forget_pictures()
        self._show_scene()

    def _uses(self, number: int | None) -> bool:
        return number is not None and bool(self.book.uses(number))

    def _show_scene(self) -> None:
        self.player.load(self.scene)
        self._show_moment()
        self._show_problems()

    def _show_problems(self) -> None:
        found = self.book.problems(self.scene) if self.scene else ()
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
        self._show_form()
        self._show_buttons()

    def _show_form(self) -> None:
        if self.scene is not None:
            sections = CutsceneSections(self.book, self.number, self.choice, self.player.time)
            self.form.show_sections((self.ref, self.choice), sections.all(), [])

    def _show_buttons(self) -> None:
        scene, what = self.scene, self.choice.what
        has_points = scene is not None and what in (ACTOR, CAMERA)
        self.copy_object.setEnabled(what == ACTOR)
        self.point.setEnabled(False)
        self.point.setText("Add point")
        self.point.setToolTip("Choose an object or the camera first")
        if has_points:
            keys = editing.keys_of(scene, self.choice)
            at = editing.key_at(scene, self.choice, self.player.time)
            there = what == CAMERA or self._is_there()
            self.point.setText("Add point" if at is None else "Remove point")
            self.point.setEnabled(there and (at is None or len(keys) > 1))
            self.point.setToolTip(
                "It is not there at this moment" if not there
                else "Keep the place that it has at this moment" if at is None
                else "The last point cannot go" if len(keys) < 2
                else "The path then goes straight to the next point"
            )  # fmt: skip
        self.remove.setEnabled(what in (ACTOR, EFFECT))
        self.remove.setText({ACTOR: "Delete object", EFFECT: "Delete effect"}.get(what, "Delete"))
        self.remove.setToolTip(
            "" if what in (ACTOR, EFFECT) else "Choose an object or an effect first"
        )

    def _is_there(self) -> bool:
        actor = self.scene.actors[self.choice.index]
        return actor.start <= self.player.time < actor.until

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
        scene = editing.add_effect(self.scene, kind, self.player.time)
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
            self._show_scene()

    def _pulled(self) -> None:
        self.book.session.end_merge()
        self.edited.emit()

    def _add(self, make: Callable[[], int]) -> None:
        def work() -> None:
            self.number = make()
            self.player.time, self.choice = 0, Choice()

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
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._state.save(self, self._splitters)
        event.accept()

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()
