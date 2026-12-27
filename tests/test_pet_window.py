import pytest

from my_pet_agent import pet_window


@pytest.mark.parametrize(("state", "running"), [(1, True), (0, False)])
def test_narrator_counts_as_a_screen_reader(state, running, monkeypatch):
    monkeypatch.setattr(pet_window.ctypes.windll.user32, "SystemParametersInfoW", lambda *_: 1, raising=False)
    monkeypatch.setattr(pet_window.winreg, "OpenKey", lambda *_: open(__file__, encoding="utf-8"))
    monkeypatch.setattr(pet_window.winreg, "QueryValueEx", lambda *_: (state, 4))
    assert pet_window.screen_reader_running() is running
