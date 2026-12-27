"""The pet's eyes: a picture of the screen, taken only for a question the user wants it to look for.

The picture goes to Claude with that question and is never written to a file.
"""

import base64
import ctypes
import re
from ctypes import wintypes

from PySide6.QtCore import QBuffer, Qt
from PySide6.QtGui import QGuiApplication, QPixmap, QScreen

from my_pet_agent.call import plain_letters

LONGEST_SIDE = 1568  # Pixels. Claude reads normal text at this size, and a larger picture makes it slower.
NEAREST_MONITOR = 2

# Only a clear request opens the eyes. "화면 보호기", "화면 보고 있는데" and "画面を見てたら" are not one.
SCREEN = "화면|스크린|画面|すくりーん"
LOOK = re.compile(
    "(?:화면|스크린).{0,6}(?:봐|볼래|볼수있|보고(?!있)|보면서|보이|보인|보여|읽어|확인해)"
    "|(?:画面|すくりーん).{0,6}(?:(?:見|み)(?:て(?!いる|いた|います|いまし|る|た)|える|れる|られる|ながら)|読んで|確認して)"
)
STOP = re.compile(
    "(?:화면|스크린).{0,8}(?:보지|그만|안봐|안보|꺼|끄)"
    "|(?:画面|すくりーん).{0,8}(?:(?:見|み)(?:ない|なくて|るの)|やめて|もういい)"
)


def about_the_screen(text: str) -> bool:
    return re.search(SCREEN, plain_letters(text)) is not None


def asks_to_stop(text: str) -> bool:
    return STOP.search(plain_letters(text)) is not None


def asks_to_look(text: str) -> bool:
    return LOOK.search(plain_letters(text)) is not None and not asks_to_stop(text)


def picture() -> str | None:
    """The screen the user works on right now, as a base64 JPEG, or None when Windows gives no picture."""
    seen = _active_screen().grabWindow(0)
    return None if seen.isNull() else _packed(seen)


def _packed(seen: QPixmap) -> str:
    if max(seen.width(), seen.height()) > LONGEST_SIDE:
        fit, smooth = Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        seen = seen.scaled(LONGEST_SIDE, LONGEST_SIDE, fit, smooth)
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    seen.save(buffer, "JPG", 85)
    return base64.b64encode(buffer.data().data()).decode("ascii")


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    )


def _active_screen() -> QScreen:
    """The screen with the window in use. The pet never takes the focus, so it is not the pet's own."""
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.MonitorFromWindow.argtypes = wintypes.HWND, wintypes.DWORD
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)
    about = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    monitor = user32.MonitorFromWindow(user32.GetForegroundWindow(), NEAREST_MONITOR)
    if user32.GetMonitorInfoW(monitor, ctypes.byref(about)):
        corner = about.monitor.left, about.monitor.top
        for screen in QGuiApplication.screens():
            if screen.geometry().topLeft().toTuple() == corner:  # Qt scales sizes, but not this corner.
                return screen
    return QGuiApplication.primaryScreen()
