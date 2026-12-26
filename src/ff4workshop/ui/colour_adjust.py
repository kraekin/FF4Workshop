"""Changing the hue, strength and brightness of many colours together."""

from collections.abc import Sequence

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.pictures.colour_tools import Change
from ff4workshop.ui.kit import XL, L, M, set_margins

_PARTS = (("Hue", 180, "°"), ("Strength", 100, "%"), ("Brightness", 100, "%"))


class AdjustDialog(QDialog):
    preview = Signal(object)
    """The new values by number."""

    def __init__(
        self, values: Sequence[int], chosen: list[int], all_: list[int], parent: QWidget
    ) -> None:
        """Chosen and all are the numbers of the colours that can change."""
        super().__init__(parent)
        self.setWindowTitle("Adjust colours")
        self._values, self._chosen, self._all = values, chosen, all_
        self.some = QRadioButton(f"The {len(chosen)} chosen colours")
        self.every = QRadioButton(f"All {len(all_)} colours of this set")
        (self.some if len(chosen) > 1 else self.every).setChecked(True)
        self.some.setVisible(len(chosen) > 1)
        self.every.setVisible(len(chosen) > 1)
        self.sliders: list[QSlider] = []
        grid = set_margins(QGridLayout(), 0, M)
        grid.setColumnStretch(1, 1)
        for row, (name, most, unit) in enumerate(_PARTS):
            slider = QSlider(Qt.Orientation.Horizontal, minimum=-most, maximum=most)
            spin = QSpinBox(minimum=-most, maximum=most, suffix=unit)
            slider.setAccessibleName(name)
            spin.setAccessibleName(name)
            for one, other in ((slider, spin), (spin, slider)):
                one.valueChanged.connect(lambda value, other=other: self._moved(other, value))
            for column, widget in enumerate((QLabel(name), slider, spin)):
                grid.addWidget(widget, row, column)
            self.sliders.append(slider)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Change")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.every.toggled.connect(self._show)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.some)
        layout.addWidget(self.every)
        layout.addLayout(grid)
        layout.addWidget(buttons)
        self.setMinimumWidth(380)

    def _moved(self, other: QWidget, value: int) -> None:
        with QSignalBlocker(other):
            other.setValue(value)
        self._show()

    def _show(self) -> None:
        self.preview.emit(self.new_values)

    @property
    def new_values(self) -> dict[int, int]:
        change = Change(*(slider.value() for slider in self.sliders))
        numbers = self._all if self.every.isChecked() else self._chosen
        return {number: change.of(self._values[number]) for number in numbers}
