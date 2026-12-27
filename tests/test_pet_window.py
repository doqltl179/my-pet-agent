import os
import subprocess
import sys

import pytest

from my_pet_agent import pet_window


@pytest.mark.parametrize(("state", "running"), [(1, True), (0, False)])
def test_narrator_counts_as_a_screen_reader(state, running, monkeypatch):
    monkeypatch.setattr(pet_window.ctypes.windll.user32, "SystemParametersInfoW", lambda *_: 1, raising=False)
    monkeypatch.setattr(pet_window.winreg, "OpenKey", lambda *_: open(__file__, encoding="utf-8"))
    monkeypatch.setattr(pet_window.winreg, "QueryValueEx", lambda *_: (state, 4))
    assert pet_window.screen_reader_running() is running


def test_showing_the_desktop_does_not_hide_the_pet():
    """Uses a real window, out of sight, because the other tests run without Windows' own windows."""
    real = os.environ | {"QT_QPA_PLATFORM": "windows"}
    result = subprocess.run([sys.executable, "-c", MINIMIZED_PET], env=real, capture_output=True, text=True)
    assert result.stdout.split() == ["minimized", "back"], result.stderr


MINIMIZED_PET = """
import ctypes, time
from ctypes import wintypes
from PySide6.QtWidgets import QApplication
from my_pet_agent.pet_window import PetWindow

application = QApplication([])
pet = PetWindow("pet")
pet.move(-9000, -9000)
pet.show()
windows, handle = ctypes.windll.user32, wintypes.HWND(int(pet.winId()))
windows.ShowWindow(handle, 6)  # SW_MINIMIZE
if windows.IsIconic(handle):
    print("minimized")
end = time.monotonic() + 2
while windows.IsIconic(handle) and time.monotonic() < end:
    application.processEvents()
if not windows.IsIconic(handle) and (pet.x(), pet.y()) == (-9000, -9000):
    print("back")
"""
