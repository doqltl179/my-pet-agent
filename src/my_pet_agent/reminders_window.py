"""The list of reminders, where the user can see and remove them."""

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

from my_pet_agent.pet_window import announce, breakable
from my_pet_agent.reminders import Plan, Reminders, describe_repeat, describe_time

COLUMNS = ("언제", "무엇", "반복")
NOTHING = "맞춰 둔 알림이 없습니다."
LOST = "맞춰 둔 알림을 읽지 못했습니다. 읽지 못한 파일은 .my-pet-agent 폴더에 그대로 두었습니다."
HOW = (
    "알림은 펫에게 말해서 맞추고 바꿉니다. 이렇게 말해 보세요.\n"
    "“내일 아침 8시에 약 먹으라고 알려 줘”, “평일마다 저녁 7시에 운동하라고 알려 줘”, "
    "“약 알림 9시로 바꿔 줘”\n"
    "고른 알림은 Delete 키로도 지울 수 있습니다."
)


class RemindersWindow(QWidget):
    def __init__(self, reminders: Reminders) -> None:
        super().__init__()
        self.setWindowTitle("알림 목록")
        self._reminders = reminders
        self._table = QTableWidget(0, len(COLUMNS))
        self._table.setAccessibleName("알림 목록")
        self._table.setHorizontalHeaderLabels(COLUMNS)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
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
        self._remove_button = QPushButton("고른 알림 지우기")
        self._remove_button.clicked.connect(self._remove)
        self._status = QLabel()
        self._status.setTextFormat(Qt.TextFormat.PlainText)  # It shows what Claude wrote.
        how = QLabel(HOW)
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
        reminders.changed.connect(self._show_all)
        self._show_all()

    def showEvent(self, event) -> None:
        self._show_all()  # "올해" may have become last year.
        self._table.setFocus()
        if not self._chosen():  # Otherwise no key but Space chooses the first one.
            self._table.setCurrentCell(0, 0)
        super().showEvent(event)

    def _show_all(self) -> None:
        chosen = self._chosen()
        reminders = self._reminders.all()
        quiet = QSignalBlocker(self._table)  # The button would lose the focus when it is off for a moment.
        self._table.setRowCount(len(reminders))
        self._table.clearSelection()
        mode = self._table.selectionMode()
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for row, reminder in enumerate(reminders):
            texts = describe_time(reminder.at), reminder.about, describe_repeat(reminder.repeat) or "한 번"
            for column, text in enumerate(texts):
                item = QTableWidgetItem(breakable(text))
                item.setData(Qt.ItemDataRole.AccessibleTextRole, text)
                item.setData(Qt.ItemDataRole.UserRole, reminder.id)
                self._table.setItem(row, column, item)
            # A screen reader says only the cell with the focus, and the time does not tell which one it is.
            self._table.item(row, 0).setData(Qt.ItemDataRole.AccessibleTextRole, ", ".join(texts))
            if reminder.id in chosen:
                self._table.selectRow(row)
        self._table.setSelectionMode(mode)
        self._table.resizeRowsToContents()
        quiet.unblock()
        status = "" if reminders else LOST if self._reminders.lost else NOTHING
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
            _, removed = self._reminders.apply(Plan(remove=chosen))
        except OSError as problem:
            text = f"지우지 못했습니다. {problem.strerror or problem}"
        else:
            text = f"지웠습니다: {', '.join(reminder.about for reminder in removed)}"
            left = self._table.rowCount()
            if left:  # The next one can be removed at once.
                self._table.setCurrentCell(min(row, left - 1), column)
            else:
                text += f"\n{NOTHING}"
        self._status.setText(text)
        announce(self, text)
