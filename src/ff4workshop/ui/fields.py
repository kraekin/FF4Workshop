"""Small input fields that several forms share."""

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QIcon, QKeySequence, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QLabel,
    QLineEdit,
    QSpinBox,
    QStyle,
    QStyleOptionComboBox,
    QWidget,
)
from shiboken6 import isValid

from ff4workshop.services.records import MOST_GP, nearest_gp

_LETTERS = 8
"""How much of a name a narrow list shows at least."""


def finish_typing() -> None:
    """Take over what is still being typed in a field, in whichever window that is."""
    field = QApplication.focusWidget()
    if isinstance(field, QAbstractSpinBox | QLineEdit):
        field.clearFocus()
        # The change can have replaced the field.
        if isValid(field) and field.isVisible():
            field.setFocus()


class UndoKeys(QObject):
    """Lets the keys for undo reach the project while a field has the focus.

    Every field with text keeps these keys for itself, although it has nothing to undo once its
    value is in the project. Only text that is still being typed is undone by the field.
    """

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        QApplication.instance().focusChanged.connect(self._follow)

    def _follow(self, old: QWidget | None, new: QWidget | None) -> None:
        if old is not None and isValid(old):
            old.removeEventFilter(self)
        if isinstance(new, QAbstractSpinBox | QComboBox | QLineEdit):
            new.installEventFilter(self)

    _KEYS = QKeySequence.StandardKey.Undo, QKeySequence.StandardKey.Redo

    def eventFilter(self, field: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() != QEvent.Type.ShortcutOverride:
            return False
        if not any(map(event.matches, self._KEYS)) or _is_typing(field):
            return False
        event.ignore()
        return True


def _is_typing(field: QObject) -> bool:
    """Whether there is text that is not in the project yet. True for everything unknown."""
    if isinstance(field, QSpinBox | QDoubleSpinBox):
        special = field.specialValueText() if field.value() == field.minimum() else ""
        text = f"{field.prefix()}{field.textFromValue(field.value())}{field.suffix()}"
        return field.text() != (special or text)
    if isinstance(field, QComboBox):
        return field.isEditable() and field.currentText() != field.itemText(field.currentIndex())
    return not isinstance(field, QLineEdit) or field.isModified()


class NarrowCombo(QComboBox):
    """A list that may be narrower than its longest name.

    It is as wide as with AdjustToMinimumContentsLengthWithIcon. But with that, Qt starts a timer
    for each list, and complains in the terminal when a window has more than 16 of them.
    """

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics, icon = self.fontMetrics(), self.iconSize()
        inside = QSize(
            _LETTERS * metrics.horizontalAdvance("X") + icon.width() + 4,
            max(metrics.lineSpacing(), 14, icon.height() + 2),
        )
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        kind = QStyle.ContentsType.CT_ComboBox
        return self.style().sizeFromContents(kind, option, inside, self)

    minimumSizeHint = sizeHint  # noqa: N815


def narrow_combo() -> QComboBox:
    return NarrowCombo()


def fill_combo(combo: QComboBox, options: dict[int, str]) -> None:
    """Fill a list with names, and keep the number of each as its data."""
    combo.clear()
    for value, name in options.items():
        combo.addItem(name, value)


class SearchCombo(NarrowCombo):
    """A long list. Typing part of a name finds it."""

    def __init__(self) -> None:
        super().__init__(editable=True)
        self.setInsertPolicy(self.InsertPolicy.NoInsert)
        self.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.lineEdit().editingFinished.connect(self._put_back)
        self._names: list[str] = []
        self._values: list = []

    def set_names(self, names: list[str], values: list | None = None) -> None:
        """Fill the list, unless it already has these names. Values default to 0, 1, 2..."""
        values = list(values) if values else list(range(len(names)))
        if names != self._names or values != self._values:
            self._names, self._values = list(names), values
            with QSignalBlocker(self):
                self.clear()
                for place, name in enumerate(names):
                    self.addItem(name, values[place])

    def set_icons(self, icons: dict[int, QIcon], size: QSize) -> None:
        """Pictures in front of the names, by their places in the list."""
        self.setIconSize(size)
        for place, icon in icons.items():
            self.setItemIcon(place, icon)
        self.lineEdit().setCursorPosition(0)

    def show_value(self, value: object) -> None:
        with QSignalBlocker(self):
            self.setCurrentIndex(self.findData(value))
            self._put_back()

    def _put_back(self) -> None:
        """Text that is not in the list changes nothing."""
        name = self.itemText(self.currentIndex()) if self.currentIndex() >= 0 else ""
        if self.lineEdit().text() != name:
            self.lineEdit().setText(name)
        self.lineEdit().setCursorPosition(0)


class ElidedLabel(QLabel):
    """One line that ends in dots if it does not fit. The tooltip then has all of it."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(60, super().minimumSizeHint().height())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        self.setToolTip(self.text() if text != self.text() else "")
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, text)


def cell_spin(name: str) -> QSpinBox:
    """A column or row of a map. Typing a number counts once it is finished."""
    spin = QSpinBox(maximum=31, keyboardTracking=False)
    spin.setAccessibleName(name)
    spin.setToolTip(name)
    return spin


class GpSpin(QSpinBox):
    """Steps through the amounts a chest can hold."""

    def __init__(self) -> None:
        super().__init__(maximum=MOST_GP, keyboardTracking=False)
        self.setSuffix(" GP")
        self.setGroupSeparatorShown(True)
        self.setToolTip("Tens up to 1,270, then thousands up to 127,000")

    def stepBy(self, steps: int) -> None:  # noqa: N802
        size = 10 if self.value() + steps * 10 <= 1270 else 1000
        value = self.value() + steps * size
        self.setValue(nearest_gp(value) if steps < 0 or value <= 1270 else -(-value // size) * size)


def show_number(spin: QSpinBox, value: int) -> None:
    with QSignalBlocker(spin):
        spin.setValue(value)
