from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication

from my_pet_agent import settings, settings_window
from my_pet_agent.settings_window import ABOUT_ACCOUNT, ABOUT_BILLING, SettingsWindow


@pytest.fixture
def window(monkeypatch, tmp_path):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(settings, "HOME", tmp_path)
    return SettingsWindow()


def test_making_a_voice_shows_the_download(window):
    window._designer._process = object()  # Making is under way.
    window._on_designed("loading", (1.0e9, 4.0e9))
    assert not window._loading.isHidden()
    assert window._loading.value() == 25
    assert "4.0GB 중 1.0GB" in window._status.text()

    window._on_designed("loading", (4.0e9, 4.0e9))
    assert window._loading.isHidden()
    assert "만드는 중" in window._status.text()
    window._designer._process = None


def test_a_failed_download_hides_the_bar(window):
    window._on_designed("loading", (1.0e9, 4.0e9))
    window._on_designed("failed", "연결이 끊겼습니다.")
    assert window._loading.isHidden()
    assert "연결이 끊겼습니다." in window._status.text()


def test_the_chosen_language_is_kept(window):
    window.show()
    assert window._language.currentData() == "auto"
    window._language.setCurrentIndex(window._language.findData("ja"))
    window._language.activated.emit(window._language.currentIndex())
    assert settings.language() == "ja"
    window.close()

    again = SettingsWindow()
    again.show()
    assert again._language.currentData() == "ja"
    again.close()


@pytest.mark.parametrize("agrees", [True, False])
def test_an_api_key_is_used_only_after_the_user_reads_that_it_costs_extra(window, monkeypatch, agrees):
    asked = []
    monkeypatch.setattr(settings_window, "sure", lambda *about: asked.append(about) or agrees)
    window.show()
    assert window._accounts[False].isChecked() and not settings.is_on("api_key")
    window._accounts[True].click()
    assert len(asked) == 1 and ABOUT_BILLING in asked[0]
    assert window._accounts[True].isChecked() is settings.is_on("api_key") is agrees
    window._accounts[agrees].click()
    window._accounts[False].click()
    assert len(asked) == 1  # Nothing new costs extra.
    assert window._accounts[False].isChecked() and not settings.is_on("api_key")
    window.close()


def test_an_account_that_cannot_be_saved_is_told(window, monkeypatch):
    def fail(*_):
        raise PermissionError(13, "디스크가 잠겨 있음")

    monkeypatch.setattr(settings_window, "sure", lambda *_: True)
    window.show()
    with monkeypatch.context() as locked:
        locked.setattr(settings, "turn", fail)
        window._accounts[True].click()
    assert window._accounts[False].isChecked()
    assert "디스크가 잠겨 있음" in window._about_account.text()
    window._accounts[True].click()
    assert window._about_account.text() == ABOUT_ACCOUNT
    window.close()


def test_the_window_fits_on_the_screen_with_large_text(window):
    usual = QApplication.font()
    large = QApplication.font()
    large.setPointSizeF(3 * usual.pointSizeF())
    QApplication.setFont(large)
    try:
        window = SettingsWindow()
        window.show()
        QApplication.processEvents()
        assert window.height() < window.screen().availableGeometry().height()
        assert window._scroll.verticalScrollBar().maximum() > 0
        assert window._scroll.horizontalScrollBar().maximum() == 0
        window._tell("다 만들었습니다.")
        assert not window._status.visibleRegion().isEmpty()
    finally:
        QApplication.setFont(usual)


def write(field, text):
    field.setText(text)
    field.textEdited.emit(text)


def test_names_are_kept_when_the_window_closes(window):
    window.show()
    assert [field.text() for field in window._names.values()] == ["모모", "モモ"]
    write(window._names["ko"], " 초코 ")
    write(window._names["ja"], "チョコ")
    assert settings.names() == settings.NAMES
    window.close()
    assert settings.names() == {"ko": "초코", "ja": "チョコ"}


def test_the_letter_in_the_making_belongs_to_the_name(window, monkeypatch):
    window.show()
    field = window._names["ko"]
    write(field, "구름")
    keyboard = SimpleNamespace(commit=lambda: field.setText("구름이"))
    monkeypatch.setattr(settings_window.QGuiApplication, "inputMethod", lambda: keyboard)
    window.close()
    assert settings.names()["ko"] == "구름이"


def test_a_name_that_cannot_be_heard_is_explained_and_not_kept(window, monkeypatch):
    told, closed = [], []
    monkeypatch.setattr(settings_window, "announce", lambda widget, text: told.append(text))
    window.closed.connect(closed.append)
    window.show()
    write(window._names["ko"], "초")
    write(window._names["ja"], "チョコ")
    assert window._about_names.text() == settings_window.ABOUT_NAMES  # "초코" may be in the making.
    assert told == []
    window._names["ko"].editingFinished.emit()
    problem = "한국어 이름은 한글 2~6글자로 적어 주세요. 그 전까지는 그대로 '모모'입니다."
    assert told == [window._about_names.text()] == [f"이름을 바꾸지 못했습니다. {problem}"]
    assert window._names["ko"].accessibleDescription() == problem
    assert window._names["ja"].accessibleDescription() == settings_window.ABOUT_NAMES
    write(window._names["ko"], "초ㅋ")
    assert window._about_names.text() == settings_window.ABOUT_NAMES
    window.close()
    assert closed == [{"ko": problem}]
    assert settings.names() == {"ko": "모모", "ja": "チョコ"}
    window.show()
    assert window._names["ko"].text() == "모모"
    assert window._about_names.text() == settings_window.ABOUT_NAMES
    window.close()


def test_the_choices_about_records_are_kept_when_the_window_closes(window, tmp_path):
    window.show()
    window.close()
    assert not (tmp_path / "settings.json").exists()  # Nothing was changed.

    window.show()
    window._switches["record_titles"].click()
    window._hours["game"].setValue(5)
    window._hours["youtube"].lineEdit().setText("4시간")  # Typed, but not entered.
    window.close()
    assert not settings.is_on("record_titles")
    assert settings.is_on("speak_first")
    assert (settings.hours("game"), settings.hours("youtube")) == (5, 4)

    again = SettingsWindow()
    again.show()
    assert not again._switches["record_titles"].isChecked()
    assert again._hours["game"].value() == 5
    again.close()


def test_the_wheel_does_not_change_the_hours(window):
    window.show()
    field = window._hours["game"]
    at, turn = QPointF(5, 5), QPoint(0, -120)
    held = Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase
    wheel = QWheelEvent(at, field.mapToGlobal(at), QPoint(), turn, *held, False)
    QApplication.sendEvent(field, wheel)
    assert field.value() == settings.hours("game")
    window.close()
