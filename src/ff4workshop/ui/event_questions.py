"""Asking what to do before changing an event or a script that other places use too."""

from PySide6.QtWidgets import QMessageBox, QPushButton, QWidget

from ff4workshop.services.use import Use
from ff4workshop.ui.kit import L
from ff4workshop.ui.shared_question import EVERYWHERE, EXPAND, SEPARATE

_NO_ROOM = (
    "The original ROM size has no unused event left. Expanding the ROM to 2 MB makes room for "
    "255 more, and the game plays the same."
)


def ask_shared_event(
    parent: QWidget, name: str, uses: list[Use], *, may_copy: bool, expand: bool
) -> str | None:
    """Return EVERYWHERE, SEPARATE, EXPAND or None to stop.

    EXPAND means to expand the ROM first, and then make the copy.
    """
    box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", "", parent=parent)
    count = len(uses)
    others = f"{count} other place{'s' * (count != 1)}"
    box.setText(f"{name} also runs in {others}.")
    if may_copy:
        text = "A copy lets you change what happens here, and leaves the others as they are."
        box.setInformativeText(f"{text}\n\n{_NO_ROOM}" if expand else text)
    box.setDetailedText("\n".join(use.text for use in uses))
    roles = QMessageBox.ButtonRole
    copy = None
    if may_copy:
        copy = box.addButton("Expand and copy" if expand else "Make a copy", roles.AcceptRole)
    everywhere = box.addButton("Change it everywhere", roles.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    _set_default(box, copy or everywhere)
    box.exec()
    clicked = box.clickedButton()
    if copy is not None and clicked is copy:
        return EXPAND if expand else SEPARATE
    return EVERYWHERE if clicked is everywhere else None


def ask_shared_choices(parent: QWidget, what: str, uses: list[Use]) -> str | None:
    """Ask before changing which event runs for a character or tile that is in several places."""
    box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", "", parent=parent)
    count = len(uses)
    box.setText(f"{what} is also in {count} other place{'s' * (count != 1)}.")
    box.setInformativeText(
        "It does the same everywhere. You can change all of them, or only this one."
    )
    box.setDetailedText("\n".join(use.text for use in uses))
    roles = QMessageBox.ButtonRole
    alone = box.addButton("Change only this one", roles.AcceptRole)
    everywhere = box.addButton("Change it everywhere", roles.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    _set_default(box, alone)
    box.exec()
    return {alone: SEPARATE, everywhere: EVERYWHERE}.get(box.clickedButton())


def ask_expand(parent: QWidget) -> bool:
    """Offer to expand the ROM, because every event is taken."""
    box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", "", parent=parent)
    box.setText("There is no room for a new event.")
    box.setInformativeText(_NO_ROOM)
    expand = box.addButton("Expand the ROM", QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    _set_default(box, expand)
    box.exec()
    return box.clickedButton() is expand


def ask_expand_for_steps(parent: QWidget, what: str) -> bool:
    """Offer to expand the ROM, because the original one has no room for something new."""
    box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", "", parent=parent)
    box.setText(f"{what} needs the 2 MB ROM.")
    box.setInformativeText(
        "The original game cannot do this. Expanding the ROM to 2 MB makes room for the new code. "
        "Everything else plays the same."
    )
    expand = box.addButton("Expand the ROM", QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    _set_default(box, expand)
    box.exec()
    return box.clickedButton() is expand


def _set_default(box: QMessageBox, button: QPushButton) -> None:
    box.setDefaultButton(button)
    # The default button has bolder text, which the box does not plan for.
    button.setMinimumWidth(button.sizeHint().width() + 2 * L)
