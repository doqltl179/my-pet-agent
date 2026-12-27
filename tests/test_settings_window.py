import pytest
from PySide6.QtWidgets import QApplication

from my_pet_agent import settings
from my_pet_agent.settings_window import SettingsWindow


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
