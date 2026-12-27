"""What Windows tells about the user's activity, without administrator rights. Nothing is kept here."""

import ctypes
import functools
import os
import re
import time
import uuid
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import PureWindowsPath

BROWSERS = (
    *("chrome", "chromium", "msedge", "firefox", "whale", "brave", "opera", "vivaldi"),
    *("arc", "librewolf", "waterfox", "zen", "floorp", "palemoon", "duckduckgo", "iexplore"),
)
# Its private windows say so in the title. In Chrome they look like any other window.
TELLS_PRIVATE = ("msedge",)
LOCK_SCREEN = ("lockapp", "logonui")
TITLE_LETTERS = 200
LONGEST_TITLE = 8192  # Edge writes at the very end that a window is private.
# Edge writes how many other tabs there are after the page: "… - YouTube 외 페이지 3개 - Microsoft Edge".
YOUTUBE = re.compile(r"(?:^| [-–—] )YouTube(?=$| [-–—] | (?:외|and|他) )")
PRIVATE = re.compile("InPrivate|Incognito|Private Browsing|시크릿|사생활 보호|シークレット|プライベート")
# A count of unread messages or a turning wheel changes all the time, but the window is the same.
COUNTER = re.compile(r"^(?:\(\d+\+?\)|[^\w\s\"'(\[{<#.])\s+")

NOBODY_THERE, PRESENTING, NOT_FULL_SCREEN = 1, 4, 5  # From QUERY_USER_NOTIFICATION_STATE.
SYSTEM_EXECUTION_STATE, DISPLAY_REQUIRED = 16, 2
QUERY_LIMITED_INFORMATION = 0x1000
CAPTURE, ACTIVE, ALL_CONTEXTS = 1, 1, 23

_user32 = ctypes.WinDLL("user32")
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
_user32.GetWindowTextW.argtypes = wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
_kernel32.QueryFullProcessImageNameW.argtypes = (
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
)
_kernel32.GetTickCount.restype = wintypes.DWORD
_powrprof = ctypes.WinDLL("powrprof")
_shell32 = ctypes.WinDLL("shell32")


@dataclass(frozen=True)
class Seen:
    app: str  # The name of the program file, without ".exe".
    title: str
    kind: str  # "game", "youtube" or "other"


def in_front() -> Seen | None:
    """The window in use, or None for the lock screen and the pet's own windows."""
    window, process = _user32.GetForegroundWindow(), wintypes.DWORD()
    _user32.GetWindowThreadProcessId(window, ctypes.byref(process))
    path = _program(process.value)
    app = PureWindowsPath(path).stem
    if not app or process.value == os.getpid() or app.lower() in LOCK_SCREEN:
        return None
    text = ctypes.create_unicode_buffer(LONGEST_TITLE)
    _user32.GetWindowTextW(window, text, len(text))
    return seen(path, text.value)


def seen(path: str, title: str) -> Seen:
    app = PureWindowsPath(path).stem
    browser, tells = app.lower() in BROWSERS, app.lower() in TELLS_PRIVATE
    private = bool(PRIVATE.search(title))
    kind = "game" if is_game(path) else "other"
    if browser and YOUTUBE.search(title) and not (tells and private):
        kind = "youtube"
    if private or (browser and not tells):
        title = ""
    tidy = COUNTER.sub("", _printable(title))[:TITLE_LETTERS].strip()
    return Seen(_printable(app), tidy, kind)


def _printable(text: str) -> str:
    return "".join(letter if letter.isprintable() else " " for letter in text)


def is_game(path: str) -> bool:
    # A game that was just installed becomes known later, so what is remembered is good for five minutes.
    return _is_game(path.lower(), int(time.monotonic() // 300))


@functools.lru_cache(maxsize=64)
def _is_game(path: str, _when: int) -> bool:
    return "\\steamapps\\common\\" in path or path in _games_windows_knows()


def _games_windows_knows() -> set[str]:
    """The programs the Game Bar took for games."""
    games = set()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"System\GameConfigStore\Children") as children:
            for index in range(winreg.QueryInfoKey(children)[0]):
                with winreg.OpenKey(children, winreg.EnumKey(children, index)) as game:
                    try:
                        games.add(str(winreg.QueryValueEx(game, "MatchedExeFullPath")[0]).lower())
                    except OSError:  # Some entries name no program.
                        continue
    except OSError:
        pass
    return games


def seconds_without_input() -> float:
    """Since the last key or mouse movement. Game controllers and headsets do not count for Windows."""

    class LastInput(ctypes.Structure):
        _fields_ = (("size", wintypes.UINT), ("time", wintypes.DWORD))

    last = LastInput(size=ctypes.sizeof(LastInput))
    _user32.GetLastInputInfo(ctypes.byref(last))
    return ((_kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000  # The counter starts again at 2**32.


def screen_kept_on() -> bool:
    """Whether a program keeps the screen on, as browsers do while a video plays."""
    state = wintypes.ULONG()
    size = ctypes.sizeof(state)
    _powrprof.CallNtPowerInformation(SYSTEM_EXECUTION_STATE, None, 0, ctypes.byref(state), size)
    return bool(state.value & DISPLAY_REQUIRED)


def notification_state() -> int:
    """NOBODY_THERE, PRESENTING, NOT_FULL_SCREEN, or something else while a program fills the screen."""
    state = ctypes.c_int(NOBODY_THERE)
    _shell32.SHQueryUserNotificationState(ctypes.byref(state))
    return state.value


def in_a_call() -> bool:
    """Whether another program uses the microphone. Games do not count: some hold it all the time."""
    try:
        users = _microphone_users()
    except (OSError, ValueError):  # ValueError: a method gave nothing.
        return True  # When Windows does not tell, the pet had better stay quiet.
    return any(user != os.getpid() and not is_game(_program(user)) for user in users)


def _program(process: int) -> str:
    handle = _kernel32.OpenProcess(QUERY_LIMITED_INFORMATION, False, process)
    if not handle:
        return ""
    path, length = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    known = _kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length))
    _kernel32.CloseHandle(handle)
    return path.value if known else ""


class _Com:
    """A Windows object whose methods are called by their place in the interface."""

    def __init__(self, pointer: ctypes.c_void_p) -> None:
        self._pointer = pointer
        self._methods = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]

    def get(self, place: int, *given, gives: type = ctypes.c_void_p):
        """Raises OSError when the method fails."""
        result = gives()
        kinds = (type(value) for value in given)
        method = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *kinds, ctypes.POINTER(gives))
        method(self._methods[place])(self._pointer, *given, ctypes.byref(result))
        return _Com(result) if gives is ctypes.c_void_p else result.value

    def __del__(self) -> None:
        ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(self._methods[2])(self._pointer)


def _id(text: str) -> ctypes.Array:
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def _pointer_to(buffer: ctypes.Array) -> ctypes.c_void_p:
    return ctypes.c_void_p(ctypes.addressof(buffer))


DEVICES, DEVICES_INTERFACE = (
    _id("BCDE0395-E52F-467C-8E3D-C4579291692E"),
    _id("A95664D2-9614-4F35-A746-DE8DB63617E6"),
)
SESSION_MANAGER = _id("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
SESSION_WITH_PROCESS = _id("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")


def _microphone_users() -> set[int]:
    """The processes that record right now. This only asks who does, and records nothing itself.

    The list in the registry (CapabilityAccessManager) missed programs that were recording.
    """
    pointer = ctypes.c_void_p()
    ctypes.OleDLL("ole32").CoCreateInstance(
        DEVICES, None, ALL_CONTEXTS, DEVICES_INTERFACE, ctypes.byref(pointer)
    )
    microphones = _Com(pointer).get(3, ctypes.c_int(CAPTURE), wintypes.DWORD(ACTIVE))
    users = set()
    for number in range(microphones.get(3, gives=wintypes.UINT)):
        microphone = microphones.get(4, wintypes.UINT(number))
        nothing = ctypes.c_void_p()
        manager = microphone.get(3, _pointer_to(SESSION_MANAGER), wintypes.DWORD(ALL_CONTEXTS), nothing)
        sessions = manager.get(5)
        for index in range(sessions.get(3, gives=ctypes.c_int)):
            session = sessions.get(4, ctypes.c_int(index))
            if session.get(3, gives=ctypes.c_int) == ACTIVE:
                users.add(session.get(0, _pointer_to(SESSION_WITH_PROCESS)).get(14, gives=wintypes.DWORD))
    return users
