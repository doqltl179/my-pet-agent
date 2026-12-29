import os
import subprocess
import sys

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from my_pet_agent import pet_window
from my_pet_agent.pet_window import Bubble, PetWindow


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


def bar_of(bubble):
    """The dark part of the bar, as a start and an end between 0 and 1."""
    picture = bubble.grab().toImage()
    y = picture.height() - bubble.TAIL - bubble.MARGIN - 1
    row = [picture.pixelColor(x, y).lightness() for x in range(bubble.MARGIN + 6, picture.width() - 24)]
    dark = [x for x, light in enumerate(row) if light < 120]
    return dark[0] / len(row), dark[-1] / len(row)


def test_a_bar_moves_while_nobody_knows_how_long_it_takes(monkeypatch):
    now = 0.4 * Bubble.BAR_SECONDS
    monkeypatch.setattr(pet_window.time, "monotonic", lambda: now)
    monkeypatch.setattr(pet_window, "wants_less_motion", lambda: False)
    pet = PetWindow("모모")
    pet.move(300, 400)  # With room for the bubble above it.
    bubble = Bubble(pet)
    bubble.say("모델을 불러오는 중이야.", busy=True)
    start, _ = bar_of(bubble)
    now = 0.7 * Bubble.BAR_SECONDS
    assert bar_of(bubble)[0] > start + 0.2
    assert bubble._clock.isActive()

    monkeypatch.setattr(pet_window, "wants_less_motion", lambda: True)
    still = bar_of(bubble)
    now = 0.4 * Bubble.BAR_SECONDS
    assert bar_of(bubble) == still

    bubble.hide()
    assert not bubble._clock.isActive()
    bubble.show()
    assert bubble._clock.isActive()
    bubble.say("준비됐어!")
    assert not bubble._clock.isActive()


def test_a_click_is_not_a_drag():
    pet, clicks = PetWindow("모모"), []
    pet.clicked.connect(lambda: clicks.append(pet.pos()))
    pet.move(300, 400)
    pet.show()
    left, middle = Qt.MouseButton.LeftButton, QPoint(60, 60)
    QTest.mouseClick(pet, left, pos=middle)
    assert len(clicks) == 1
    QTest.mouseClick(pet, Qt.MouseButton.RightButton, pos=middle)
    far = QPoint(QApplication.startDragDistance() + 5, 0)
    drag(pet, middle, far)
    assert len(clicks) == 1
    assert pet.pos() == QPoint(300, 400) + far
    drag(pet, middle, far, -far)  # Also when it ends where it began.
    assert len(clicks) == 1
    drag(pet, middle, QPoint(1, 0))  # Few hands are perfectly still.
    assert len(clicks) == 2
    pet.close()


def drag(pet, start, *steps):
    QTest.mousePress(pet, Qt.MouseButton.LeftButton, pos=start)
    for step in steps:  # The window moves along, so the mouse is always at the same place in it.
        QTest.mouseMove(pet, start + step)
    QTest.mouseRelease(pet, Qt.MouseButton.LeftButton, pos=start)


def test_everybody_can_tell_that_the_pet_hears_the_pc(monkeypatch):
    told = []
    monkeypatch.setattr(pet_window, "announce", lambda _, words: told.append(words))
    pet = PetWindow("모모")
    before = pet.grab().toImage()
    pet.set_translating(True)
    assert "PC 소리 듣는 중" in pet.accessibleDescription()
    assert pet.grab().toImage() != before
    pet.set_translating(False)
    pet.set_translating(False)
    assert "PC 소리" not in pet.accessibleDescription()
    assert told.count("실시간 번역 꺼짐") == 1
