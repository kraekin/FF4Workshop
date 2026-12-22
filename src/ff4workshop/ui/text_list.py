"""The kinds of text, the list of texts, and searching and replacing in them."""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.texts import TextRef
from ff4workshop.services.text_search import Query
from ff4workshop.services.texts import KINDS, TextKind, Texts, kind_of
from ff4workshop.ui.kit import COLORS, M, S, mark, set_margins

ALL, CHANGED = "All texts", "Changed texts"
SCOPES: tuple[str | TextKind, ...] = (ALL, CHANGED, *KINDS)
_PLACE_WIDTH = 210


class TextModel(QAbstractTableModel):
    """Only the rows on screen are read, so long lists open quickly."""

    def __init__(self, texts: Texts) -> None:
        super().__init__()
        self._texts = texts
        self.refs: list[TextRef] = []
        self._rows: dict[TextRef, int] = {}

    def show(self, refs: list[TextRef]) -> None:
        self.beginResetModel()
        self.refs = refs
        self._rows = {ref: row for row, ref in enumerate(refs)}
        self.endResetModel()

    def index_of(self, ref: TextRef | None) -> QModelIndex:
        row = self._rows.get(ref)
        return QModelIndex() if row is None else self.index(row, 0)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802, B008
        return 0 if parent.isValid() else len(self.refs)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802, B008
        return 0 if parent.isValid() else 2

    def headerData(self, section: int, way: Qt.Orientation, role: int = 0) -> str | None:  # noqa: N802
        if role == Qt.ItemDataRole.DisplayRole and way == Qt.Orientation.Horizontal:
            return ("Where", "Text")[section]
        return None

    def data(self, index: QModelIndex, role: int = 0) -> object:
        ref = self.refs[index.row()]
        if not self._texts.exists(ref):
            return None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            if index.column() == 0:
                return self._texts.title(ref)
            return self._texts.codes.plain(self._texts.get(ref))
        if role == Qt.ItemDataRole.ForegroundRole and self._texts.is_changed(ref):
            return QColor(COLORS["warning"])
        return None


class TextList(QWidget):
    picked = Signal(object)
    replace_wanted = Signal(bool)
    """True means in every text of the list."""

    def __init__(self, texts: Texts) -> None:
        super().__init__()
        self._texts = texts
        self._scope: str | TextKind = ALL
        self.model = TextModel(texts)
        self.search = QLineEdit(placeholderText="e.g. Baron", clearButtonEnabled=True)
        self.new = QLineEdit(placeholderText="e.g. Damcyan")
        self.match_case = QCheckBox("Match case")
        self.whole_words = QCheckBox("Whole words")
        self.replace = QPushButton("Replace")
        self.replace_all = QPushButton("Replace all")
        self.found = mark(QLabel(), role="hint")
        self.view = QTreeView(rootIsDecorated=False, uniformRowHeights=True)
        self.view.setModel(self.model)
        self.view.setAllColumnsShowFocus(True)
        header = self.view.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.resizeSection(0, _PLACE_WIDTH)
        self._build()
        self.search.textChanged.connect(self._filter)
        self.match_case.toggled.connect(self._filter)
        self.whole_words.toggled.connect(self._filter)
        self.replace.clicked.connect(lambda: self.replace_wanted.emit(False))
        self.replace_all.clicked.connect(lambda: self.replace_wanted.emit(True))
        self.view.selectionModel().currentRowChanged.connect(self._changed)

    def _build(self) -> None:
        fields = set_margins(QGridLayout(), 0, M)
        fields.setColumnStretch(1, 1)
        fields.addWidget(QLabel("Find"), 0, 0)
        fields.addWidget(self.search, 0, 1, 1, 3)
        fields.addWidget(QLabel("Replace with"), 1, 0)
        fields.addWidget(self.new, 1, 1)
        fields.addWidget(self.replace, 1, 2)
        fields.addWidget(self.replace_all, 1, 3)
        options = set_margins(QHBoxLayout(), 0, M)
        options.addWidget(self.match_case)
        options.addWidget(self.whole_words)
        options.addStretch(1)
        options.addWidget(self.found)
        layout = set_margins(QVBoxLayout(self), 0, M)
        layout.addLayout(fields)
        layout.addLayout(options)
        layout.addSpacing(S)
        layout.addWidget(self.view, 1)

    @property
    def query(self) -> Query:
        return Query(self.search.text(), self.match_case.isChecked(), self.whole_words.isChecked())

    @property
    def current(self) -> TextRef | None:
        index = self.view.currentIndex()
        return self.model.refs[index.row()] if index.isValid() else None

    def set_scope(self, scope: str | TextKind) -> None:
        self._scope = scope
        self._filter()

    def refresh(self) -> None:
        """Show the list again, after texts were added, removed or changed elsewhere."""
        self._filter()

    def repaint_rows(self) -> None:
        """Show new texts in the rows that are there."""
        self.view.viewport().update()

    def _refs(self) -> list[TextRef]:
        if isinstance(self._scope, TextKind):
            return self._texts.refs(self._scope)
        refs = [ref for kind in KINDS for ref in self._texts.refs(kind)]
        if self._scope == CHANGED:
            refs = [ref for ref in refs if self._texts.is_changed(ref)]
        return refs

    def _matches(self, ref: TextRef, query: Query) -> bool:
        text = self._texts.get(ref)
        return (
            query.finds(text)
            or query.finds(self._texts.codes.plain(text))
            or query.finds(self._texts.title(ref))
        )

    def _filter(self, _: object = None) -> None:
        query, before = self.query, self.current
        refs = self._refs()
        if query.text:
            refs = [ref for ref in refs if self._matches(ref, query)]
        self.view.selectionModel().blockSignals(True)
        self.model.show(refs)
        self.view.selectionModel().blockSignals(False)
        count = len(refs)
        nothing = "Nothing has been changed yet" if self._scope == CHANGED else "Nothing found"
        self.found.setText(f"{count:,} text{'' if count == 1 else 's'}" if count else nothing)
        self._update_buttons()
        if before in refs:
            self.select(before)
        else:
            self.view.setCurrentIndex(self.model.index(0, 0) if refs else QModelIndex())
            if not refs:
                self.picked.emit(None)

    def _update_buttons(self) -> None:
        for button, tip in (
            (self.replace, "In the text on the right"),
            (self.replace_all, "In every text of this list, as one step to undo"),
        ):
            ready = bool(self.search.text() and self.model.refs)
            button.setEnabled(ready)
            button.setToolTip(tip if ready else "Type what to find first")

    def select(self, ref: TextRef) -> bool:
        index = self.model.index_of(ref)
        if index.isValid():
            self.view.setCurrentIndex(index)
            self.view.scrollTo(index)
        return index.isValid()

    def show_text(self, ref: TextRef) -> None:
        """Select a text, even if the search hides it."""
        if not self.select(ref):
            self.search.clear()
            if not self.select(ref):
                self.set_scope(kind_of(ref))
                self.select(ref)

    def _changed(self, index: QModelIndex) -> None:
        self.picked.emit(self.model.refs[index.row()] if index.isValid() else None)
