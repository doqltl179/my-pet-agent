"""A window with a kept list, where the user can see and remove the entries."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from my_pet_agent.kept import Kept
from my_pet_agent.pet_window import announce, breakable


class KeptWindow(QWidget):
    TITLE = REMOVE = ""
    COLUMNS: tuple[str, ...] = ()
    WHAT = 0  # The column that says what the entry is about.
    NOTHING = LOST = HOW = ""

    def __init__(self, kept: Kept) -> None:
        super().__init__()
        self.setWindowTitle(self.TITLE)
        self._kept = kept
        self._table = QTableWidget(0, len(self.COLUMNS))
        self._table.setAccessibleName(self.TITLE)
        self._table.setHorizontalHeaderLabels(self.COLUMNS)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(self.WHAT, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().sectionResized.connect(
            self._table.resizeRowsToContents,
            Qt.ConnectionType.QueuedConnection,  # The new widths count only after the signal.
        )
        self._table.verticalHeader().hide()
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setTabKeyNavigation(False)  # Tab goes on to the button.
        self._table.itemSelectionChanged.connect(self._refresh_button)
        delete = QShortcut(QKeySequence.StandardKey.Delete, self._table, self._remove)
        delete.setAutoRepeat(False)  # A key held too long must not empty the list.
        self._remove_button = QPushButton(self.REMOVE)
        self._remove_button.clicked.connect(self._remove)
        self._status = QLabel()
        self._status.setTextFormat(Qt.TextFormat.PlainText)  # It shows what Claude wrote.
        how = QLabel(self.HOW)
        for label in (self._status, how):
            label.setWordWrap(True)
        layout = QVBoxLayout(self)
        for widget in (self._table, self._status, self._remove_button, how):
            layout.addWidget(widget)
        line = (
            self.fontMetrics().height()
        )  # Large letters need a large window, but it has to fit on the screen.
        room = self.screen().availableGeometry()
        self.resize(min(room.width(), 35 * line), min(room.height() - 60, 28 * line))
        kept.changed.connect(self._show_all)
        self._show_all()

    def _texts(self, entry) -> tuple[str, ...]:
        """What the columns show."""
        raise NotImplementedError

    def _forget(self, chosen: set[int]) -> list:
        """Returns what was removed, or raises OSError."""
        raise NotImplementedError

    def showEvent(self, event) -> None:
        self._show_all()  # "올해" may have become last year.
        self._table.setFocus()
        if not self._chosen():  # Otherwise no key but Space chooses the first one.
            self._table.setCurrentCell(0, 0)
        super().showEvent(event)

    def _show_all(self) -> None:
        chosen = self._chosen()
        entries = self._kept.all()
        quiet = QSignalBlocker(self._table)  # The button would lose the focus when it is off for a moment.
        self._table.setRowCount(len(entries))
        self._table.clearSelection()
        mode = self._table.selectionMode()
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for row, entry in enumerate(entries):
            texts = self._texts(entry)
            for column, text in enumerate(texts):
                item = QTableWidgetItem(breakable(text))
                item.setData(Qt.ItemDataRole.AccessibleTextRole, text)
                item.setData(Qt.ItemDataRole.UserRole, entry.id)
                self._table.setItem(row, column, item)
            # A screen reader says only the cell with the focus, and a time does not tell which one it is.
            self._table.item(row, 0).setData(Qt.ItemDataRole.AccessibleTextRole, ", ".join(texts))
            if entry.id in chosen:
                self._table.selectRow(row)
        self._table.setSelectionMode(mode)
        self._table.resizeRowsToContents()
        quiet.unblock()
        status = "" if entries else self.LOST if self._kept.lost else self.NOTHING
        self._status.setText(status)
        self._table.setAccessibleDescription(status)
        self._refresh_button()

    def _chosen(self) -> set[int]:
        return {item.data(Qt.ItemDataRole.UserRole) for item in self._table.selectedItems()}

    def _refresh_button(self) -> None:
        self._remove_button.setEnabled(bool(self._chosen()))

    def _remove(self) -> None:
        chosen = self._chosen()
        if not chosen:
            return
        row, column = self._table.currentRow(), self._table.currentColumn()
        try:
            removed = self._forget(chosen)
        except OSError as problem:
            text = f"지우지 못했습니다. {problem.strerror or problem}"
        else:
            text = f"지웠습니다: {', '.join(self._texts(entry)[self.WHAT] for entry in removed)}"
            left = self._table.rowCount()
            if left:  # The next one can be removed at once.
                self._table.setCurrentCell(min(row, left - 1), column)
            else:
                text += f"\n{self.NOTHING}"
        self._status.setText(text)
        announce(self, text)
