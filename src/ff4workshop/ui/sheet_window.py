"""The test sheet: one click starts a check, next to what should happen."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ff4workshop import __version__
from ff4workshop.services.test_sheet import Check, load_sheets
from ff4workshop.ui.kit import COLORS, XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.tester import PROBLEM, WORKS, Tester

_CHECK = Qt.ItemDataRole.UserRole
_RESULTS = {"": "Not checked", WORKS: "Works", PROBLEM: "Problem"}


class SheetWindow(QDialog):
    show_map = Signal(int)

    def __init__(self, tester: Tester, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tester = tester
        self._state = WindowState("sheet")
        self.setWindowTitle("Test sheet")
        self.setMinimumSize(560, 460)
        self.resize(720, 620)
        self._sheets = load_sheets(tester.service)
        self._build()
        self._state.restore(self)
        self._load(0)

    def _build(self) -> None:
        self.sheet = QComboBox()
        self.sheet.addItems([sheet.name for sheet in self._sheets])
        self.sheet.currentIndexChanged.connect(self._load)
        self.count = mark(QLabel(), role="hint")
        self.copy = QPushButton("Copy results")
        self.copy.setToolTip("Copy the results and notes of this sheet as text")
        self.copy.clicked.connect(self._copy)
        self.copy.setAutoDefault(False)
        top = set_margins(QHBoxLayout(), 0, M)
        top.addWidget(self.sheet)
        top.addWidget(self.count, 1)
        top.addWidget(self.copy)

        self.checks = QTreeWidget(rootIsDecorated=False, uniformRowHeights=True)
        self.checks.setHeaderLabels(["Check", "Result"])
        self.checks.header().setStretchLastSection(False)
        self.checks.header().setSectionResizeMode(0, self.checks.header().ResizeMode.Stretch)
        self.checks.currentItemChanged.connect(self._show)
        self.checks.itemDoubleClicked.connect(lambda: self._start())

        self.expect = QLabel(wordWrap=True)
        self.expect.setTextFormat(Qt.TextFormat.PlainText)
        self.expect.setMinimumHeight(110)
        self.expect.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.group = QButtonGroup(self)
        results = set_margins(QHBoxLayout(), 0, L)
        self.buttons = {}
        for key, text in _RESULTS.items():
            self.buttons[key] = QRadioButton(text)
            self.group.addButton(self.buttons[key])
            self.buttons[key].clicked.connect(lambda _, key=key: self._set_result(key))
            results.addWidget(self.buttons[key])
        self.note = QLineEdit(placeholderText="Note, such as what went wrong")
        self.note.editingFinished.connect(self._save_note)
        results.addWidget(self.note, 1)
        self.start = mark(QPushButton("Start this check"), primary=True)
        self.start.setDefault(True)
        self.start.clicked.connect(self._start)
        results.addWidget(self.start)

        layout = set_margins(QVBoxLayout(self), XL, M)
        layout.addLayout(top)
        layout.addWidget(self.checks, 1)
        layout.addWidget(mark(QLabel("What should happen"), role="heading"))
        layout.addWidget(self.expect)
        layout.addLayout(results)

    def _load(self, index: int) -> None:
        self.checks.clear()
        for check in self._sheets[index].checks:
            item = QTreeWidgetItem(self.checks, [check.name])
            item.setData(0, _CHECK, check)
            self._update(item)
        self.checks.setCurrentItem(self.checks.topLevelItem(0))
        self._count()

    def _current(self) -> Check:
        return self.checks.currentItem().data(0, _CHECK)

    def _update(self, item: QTreeWidgetItem) -> None:
        result = self._tester.result(item.data(0, _CHECK).id)
        item.setText(1, _RESULTS[result])
        name = {"": "text_dim", PROBLEM: "danger"}.get(result, "text")
        item.setForeground(1, QColor(COLORS[name]))

    def _count(self) -> None:
        checks = self._sheets[self.sheet.currentIndex()].checks
        done = sum(1 for check in checks if self._tester.result(check.id))
        self.count.setText(f"{done} of {len(checks)} checked")

    def _show(self, item: QTreeWidgetItem | None) -> None:
        if item is None:
            return
        check = self._current()
        self.expect.setText(check.expect)
        self.buttons[self._tester.result(check.id)].setChecked(True)
        self.note.setText(self._tester.note(check.id))

    def _set_result(self, result: str) -> None:
        self._tester.set_result(self._current().id, result)
        self._update(self.checks.currentItem())
        self._count()

    def _save_note(self) -> None:
        self._tester.set_note(self._current().id, self.note.text().strip())

    def _start(self) -> None:
        check = self._current()
        if "error" in check.start:
            raise RuntimeError("An error on purpose")
        if self._tester.check(check) and check.map is not None:
            self.show_map.emit(check.map)

    def results_text(self) -> str:
        sheet = self._sheets[self.sheet.currentIndex()]
        lines = [f"{sheet.name} (FF4Workshop {__version__})"]
        for check in sheet.checks:
            note = self._tester.note(check.id)
            result = _RESULTS[self._tester.result(check.id)]
            lines.append(f"- {check.name}: {result}" + (f". {note}" if note else ""))
        return "\n".join(lines)

    def _copy(self) -> None:
        self._save_note()
        QGuiApplication.clipboard().setText(self.results_text())
        self.count.setText("Copied")

    def done(self, result: int) -> None:
        self._save_note()
        self._state.save(self)
        super().done(result)
