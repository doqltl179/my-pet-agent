"""The list of reminders."""

from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from my_pet_agent import kept_window, settings
from my_pet_agent.reminders import Plan, Reminder, Reminders
from my_pet_agent.reminders_window import RemindersWindow

LOST, NOTHING = RemindersWindow.LOST, RemindersWindow.NOTHING


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "HOME", tmp_path)
    return Reminders()


@pytest.fixture
def window(store, monkeypatch):
    QApplication.instance() or QApplication([])
    told = []
    monkeypatch.setattr(kept_window, "announce", lambda _, text: told.append(text))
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


def test_the_first_one_is_chosen_when_the_list_opens(store, window):
    add(store, "약 먹기")
    window.close()
    window.show()
    assert QTest.qWaitForWindowActive(window)
    assert window._chosen() == {1}  # With a single one, no arrow key would choose it.
    add(store, "빨래")
    window._table.selectRow(1)
    chosen = window._chosen()
    window.hide()
    window.show()
    assert window._chosen() == chosen != {1}


def test_a_key_held_too_long_removes_only_one(window):
    (delete,) = window._table.findChildren(QShortcut)
    assert not delete.autoRepeat()


def test_a_screen_reader_can_tell_which_reminder_it_is(store, window):
    assert window._table.accessibleDescription() == NOTHING
    add(store, "약 먹기", "빨래")
    first = window._table.item(0, 0)
    told = first.data(Qt.ItemDataRole.AccessibleTextRole)
    assert told == f"{first.text()}, 약 먹기, 매달"
    assert window._table.accessibleDescription() == ""
    window._table.setCurrentCell(0, 1)
    window._remove()
    assert window._table.currentColumn() == 1


@pytest.mark.parametrize("long", ["병원 예약 전화하기 " * 7, "병원예약전화하기" * 7])
def test_a_long_reminder_can_be_read_whole(store, window, long):
    add(store, "약 먹기", long)
    table = window._table
    assert table.item(1, 1).data(Qt.ItemDataRole.AccessibleTextRole) == long
    assert table.rowHeight(1) > 1.8 * table.rowHeight(0)
    window.resize(3 * window.width(), window.height())
    QApplication.processEvents()
    assert table.rowHeight(1) < 1.8 * table.rowHeight(0)


def test_the_window_fits_on_the_screen_with_large_text(store, window):
    usual = QApplication.font()
    large = QApplication.font()
    large.setPointSizeF(3 * usual.pointSizeF())
    QApplication.setFont(large)
    try:
        window = RemindersWindow(store)
        window.show()
        QApplication.processEvents()
        room = window.screen().availableGeometry()
        assert window.height() < room.height()
        assert window.width() <= room.width()
        assert not window._remove_button.visibleRegion().isEmpty()
    finally:
        QApplication.setFont(usual)


def test_what_claude_wrote_is_never_shown_as_html(store, window):
    add(store, "<img src='//example.invalid/a.png'>")
    window._table.selectRow(0)
    window._remove()
    assert window._status.textFormat() == Qt.TextFormat.PlainText
    assert "<img" in window._status.text()


def test_the_button_keeps_the_focus_when_the_pet_changes_the_list(store, window):
    add(store, "약 먹기", "빨래")
    window._table.selectRow(1)
    window._remove_button.setFocus()
    store.apply(Plan(remove={1}))
    assert window._remove_button.hasFocus()
    assert window._chosen() == {2}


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
