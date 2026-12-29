"""The list of what the pet remembers. What it shares with the reminders is tested there."""

from datetime import date, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from my_pet_agent import kept_window
from my_pet_agent.kept import describe_day
from my_pet_agent.memories import Memories, Memory, Update
from my_pet_agent.memories_window import MemoriesWindow

TODAY = date.today()


@pytest.fixture
def window(monkeypatch):
    QApplication.instance() or QApplication([])
    told = []
    monkeypatch.setattr(kept_window, "announce", lambda _, text: told.append(text))
    window = MemoriesWindow(Memories())
    window.told = told
    window.show()
    assert QTest.qWaitForWindowActive(window)
    yield window
    window.close()


def shown(window):
    table = window._table
    return [[table.item(row, column).text() for column in range(2)] for row in range(table.rowCount())]


def test_the_user_sees_all_of_it(window):
    assert (shown(window), window._status.text()) == ([], window.NOTHING)
    day = TODAY + timedelta(days=7)
    window._kept.apply(Update([Memory("차를 좋아한다", TODAY), Memory("면접을 본다", TODAY, day)]))
    today = describe_day(TODAY)
    assert shown(window) == [[f"면접을 본다 — {describe_day(day)}", today], ["차를 좋아한다", today]]
    assert window._table.item(1, 0).data(Qt.ItemDataRole.AccessibleTextRole) == f"차를 좋아한다, {today}"


def test_the_user_can_make_it_forget_everything(window):
    window._kept.apply(Update([Memory("차를 좋아한다", TODAY), Memory("수채화를 배운다", TODAY)]))
    window._table.setFocus()
    QTest.keyClick(window._table, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(window._table, Qt.Key.Key_Delete)
    assert Memories().all() == []
    assert window.told == [f"지웠습니다: 차를 좋아한다, 수채화를 배운다\n{window.NOTHING}"]
