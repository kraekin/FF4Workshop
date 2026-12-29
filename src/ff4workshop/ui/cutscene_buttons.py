"""The buttons above the timeline: adding, copying and deleting."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QToolButton, QWidget

from ff4workshop.model.cutscene import Cutscene
from ff4workshop.services.cutscenes import editing
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, Choice
from ff4workshop.ui.kit import M, set_margins


class CutsceneButtons(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.add_object = QToolButton(text="Add object")
        self.add_effect = QToolButton(text="Add effect")
        self.copy_object = QPushButton("Copy object", autoDefault=False)
        self.point = QPushButton(autoDefault=False)
        self.remove = QPushButton("Delete", autoDefault=False)
        self.add_object.setToolTip("Put a ship or something else here, from this moment on")
        self.add_effect.setToolTip("Fades, explosions, sounds and music, from this moment on")
        self.copy_object.setToolTip("The same object next to it, with the same path (Ctrl+D)")
        row = set_margins(QHBoxLayout(self), 0, M)
        for button in (self.add_object, self.add_effect, self.copy_object, self.point):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.remove)

    def set_menus(self, objects: QMenu, effects: QMenu) -> None:
        for button, menu in ((self.add_object, objects), (self.add_effect, effects)):
            button.setMenu(menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)

    def show_state(self, scene: Cutscene, choice: Choice, time: int) -> None:
        """What can be done with what is chosen, at this moment."""
        what = choice.what
        has_points = what == ACTOR or (what == CAMERA and not scene.is_room)
        self.copy_object.setEnabled(what == ACTOR)
        self.point.setEnabled(False)
        self.point.setText("Add point")
        self.point.setToolTip(
            "On this map, the camera stays where the party is" if what == CAMERA
            else "Choose an object or the camera first"
        )  # fmt: skip
        if has_points:
            keys = editing.keys_of(scene, choice)
            at = editing.key_at(scene, choice, time)
            there = what == CAMERA or _is_there(scene, choice, time)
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


def _is_there(scene: Cutscene, choice: Choice, time: int) -> bool:
    actor = scene.actors[choice.index]
    return actor.start <= time < actor.until
