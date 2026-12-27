"""The list of reminders."""

from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from my_pet_agent import reminders_window, settings
from my_pet_agent.reminders import Plan, Reminder, Reminders
from my_pet_agent.reminders_window import LOST, NOTHING, RemindersWindow


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "HOME", tmp_path)
    return Reminders()


@pytest.fixture
def window(store, monkeypatch):
    QApplication.instance() or QApplication([])
    told = []
    monkeypatch.setattr(reminders_window, "announce", lambda _, text: told.append(text))
    window = RemindersWindow(store)
    window.told = told
    window.show()
    assert QTest.qWaitForWindowActive(window)  # Before that no key reaches it.
    yield window
    window.close()


def add(store, *abouts):
    start = datetime.now().replace(microsecond=0) + timedelta(days=1)
    for number, about in enumerate(abouts):
        when = start + timedelta(hours=number)
        store.apply(Plan(add=[Reminder(about, about, when, "" if number else "monthly", when)]))


def shown(window):
    table = window._table
    return [table.item(row, 1).text() for row in range(table.rowCount())]


def test_the_list_follows_the_reminders(store, window):
    assert (shown(window), window._status.text()) == ([], NOTHING)
    add(store, "약 먹기", "빨래")
    assert (shown(window), window._status.text()) == (["약 먹기", "빨래"], "")
    table = window._table
    assert [table.item(row, 2).text() for row in (0, 1)] == ["매달", "한 번"]
    assert not window._remove_button.isEnabled()


@pytest.mark.parametrize("way", ["button", "key"])
def test_a_reminder_is_removed(way, store, window):
    add(store, "약 먹기", "빨래", "운동")
    window._table.selectRow(1)
    if way == "button":
        window._remove_button.click()
    else:
        QTest.keyClick(window._table, Qt.Key.Key_Delete)
    assert shown(window) == ["약 먹기", "운동"]
    assert window.told == [window._status.text()] == ["지웠습니다: 빨래"]
    assert window._chosen() == {store.all()[1].id}  # The next one, for people who go on with the key.
    assert [reminder.about for reminder in Reminders().all()] == ["약 먹기", "운동"]


def test_the_whole_list_can_be_used_with_the_keys(store, window):
    add(store, "약 먹기", "빨래", "운동")
    table, button = window._table, window._remove_button
    table.setCurrentCell(2, 1)
    assert len(table.selectedItems()) == 3  # The whole row, so that it is clear what goes.
    QTest.keyClick(table, Qt.Key.Key_Tab)
    assert button.hasFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert table.hasFocus()
    assert window._chosen() == {2}  # The last one is gone, so the one before it is next.


def test_the_choice_stays_when_the_pet_changes_the_list(store, window):
    add(store, "약 먹기", "빨래", "운동")
    window._table.selectAll()
    store.apply(Plan(remove={2}))
    assert (shown(window), window._chosen()) == (["약 먹기", "운동"], {1, 3})


def test_the_last_one_and_a_problem_are_told(store, window, monkeypatch):
    add(store, "약 먹기")
    window._table.selectRow(0)
    with monkeypatch.context() as broken:
        broken.setattr(store, "_save", lambda _: (_ for _ in ()).throw(PermissionError(13, "막힘")))
        window._remove()
    assert (shown(window), window.told) == (["약 먹기"], ["지우지 못했습니다. 막힘"])
    window._remove()
    assert (shown(window), window.told[-1]) == ([], f"지웠습니다: 약 먹기\n{NOTHING}")
    window._remove()  # Nothing is chosen, so nothing happens.
    assert len(window.told) == 2


def test_the_window_tells_that_the_file_could_not_be_read(monkeypatch, tmp_path):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(settings, "HOME", tmp_path)
    (tmp_path / "reminders.json").write_text("{", encoding="utf-8")
    assert RemindersWindow(Reminders())._status.text() == LOST
