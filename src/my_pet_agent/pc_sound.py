"""The sound this PC plays, without what this program plays itself. Nothing is kept here.

It only gives sound away. What that is good for, such as writing speech down, is up to whoever listens.
"""

import contextlib
import ctypes
import os
import threading
import traceback
from collections.abc import Callable
from concurrent.futures import Future
from ctypes import wintypes

import numpy as np

from my_pet_agent.com import Com, id_of, pointer_to

START_SECONDS = 10
LOOK_AGAIN_MS = 200  # Windows tells when there is sound. This is only for noticing the end.
BUFFER = (
    200_000  # 20 milliseconds, in units of 100 nanoseconds. Windows keeps about 30, even when asked for more.
)
ABOVE_NORMAL = 1

# From audioclientactivationparams.h. It needs build 20348, so in practice Windows 11.
PC_SOUND = "VAD\\Process_Loopback"
PROCESS_LOOPBACK, WITHOUT_TREE = 1, 1
BLOB = 65
LOOPBACK, TELL, CONVERT, CONVERT_WELL = 0x00020000, 0x00040000, 0x80000000, 0x08000000
FLOAT, SILENT = 3, 2
MANY_THREADS = 0

AUDIO_CLIENT = id_of("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
CAPTURE_CLIENT = id_of("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
KNOWN = {  # What the object below can be taken for. The last one lets any thread call it.
    id_of("00000000-0000-0000-C000-000000000046").raw,
    id_of("41D949AB-9862-444A-80F6-C261334DA5EB").raw,
    id_of("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90").raw,
}
NO_INTERFACE = -0x7FFFBFFE


class _Which(ctypes.Structure):
    _fields_ = (("kind", wintypes.DWORD), ("process", wintypes.DWORD), ("mode", wintypes.DWORD))


class _Given(ctypes.Structure):
    """A PROPVARIANT that holds a block of bytes."""

    _fields_ = (
        ("kind", wintypes.USHORT),
        ("reserved", wintypes.USHORT * 3),
        ("size", wintypes.ULONG),
        ("bytes", ctypes.c_void_p),
    )


class _Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = (
        ("kind", wintypes.WORD),
        ("channels", wintypes.WORD),
        ("rate", wintypes.DWORD),
        ("bytes_per_second", wintypes.DWORD),
        ("bytes_per_frame", wintypes.WORD),
        ("bits", wintypes.WORD),
        ("more", wintypes.WORD),
    )


class _Call:
    """The object Windows calls when the sound is ready. It is never deleted, so no call comes too late."""

    def __init__(self) -> None:
        self.came = threading.Event()
        this, number = ctypes.c_void_p, wintypes.ULONG
        self._methods = (
            ctypes.WINFUNCTYPE(ctypes.c_long, this, this, ctypes.POINTER(this))(self._take_for),
            ctypes.WINFUNCTYPE(number, this)(lambda _: 1),
            ctypes.WINFUNCTYPE(number, this)(lambda _: 1),
            ctypes.WINFUNCTYPE(ctypes.c_long, this, this)(self._on_ready),
        )
        self._table = (this * 4)(*(ctypes.cast(method, this).value for method in self._methods))
        self._object = this(ctypes.addressof(self._table))
        self.pointer = this(ctypes.addressof(self._object))

    def _take_for(self, this, wanted, result) -> int:
        known = ctypes.string_at(wanted, 16) in KNOWN
        result[0] = this if known else None
        return 0 if known else NO_INTERFACE

    def _on_ready(self, _this, _operation) -> int:
        self.came.set()
        return 0


_call = _Call()
_one_at_a_time = threading.Lock()


@contextlib.contextmanager
def listen(put: Callable[[np.ndarray], None], rate: int):
    """Give `put` the sound of this PC, piece by piece, for as long as the context lasts.

    It comes as one channel of 32-bit floats. While nothing plays, silence comes. Raises OSError when
    Windows cannot do this.
    """
    stopped, started = threading.Event(), Future()
    thread = threading.Thread(target=_pass_on, args=(put, rate, stopped, started), daemon=True)
    thread.start()
    try:
        started.result(START_SECONDS + 5)
        yield
    finally:
        stopped.set()
        thread.join()


def _pass_on(put: Callable[[np.ndarray], None], rate: int, stopped: threading.Event, started: Future) -> None:
    ole32 = ctypes.OleDLL("ole32")
    ole32.CoInitializeEx(None, MANY_THREADS)
    try:
        _fetch(put, rate, stopped, started)
    except Exception as error:
        # The error must not live on with its traceback: that keeps the Windows objects of `_fetch`, and they
        # have to be gone before the end.
        if started.done():  # Nothing more comes, and whoever listens notices that.
            traceback.print_exc()
        else:
            started.set_exception(error.with_traceback(None))
    finally:
        ole32.CoUninitialize()


def _fetch(put: Callable[[np.ndarray], None], rate: int, stopped: threading.Event, started: Future) -> None:
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateEventW.restype = kernel32.GetCurrentThread.restype = wintypes.HANDLE
    came = wintypes.HANDLE(kernel32.CreateEventW(None, False, False, None))
    try:
        client = _open(rate)
        client.call(13, came)
        sound = client.get(14, pointer_to(CAPTURE_CLIENT))
        client.call(10)
        started.set_result(None)
        # Sound that is fetched too late is lost, and other programs may keep the processor busy.
        kernel32.SetThreadPriority(wintypes.HANDLE(kernel32.GetCurrentThread()), ABOVE_NORMAL)
        try:
            while not stopped.is_set():
                kernel32.WaitForSingleObject(came, LOOK_AGAIN_MS)
                pieces = []
                while sound.get(5, gives=wintypes.UINT):
                    pieces.append(_next_piece(sound))
                if pieces:
                    put(np.concatenate(pieces))
        finally:
            client.call(11)
    finally:
        kernel32.CloseHandle(came)


def _open(rate: int) -> Com:
    which = _Which(PROCESS_LOOPBACK, os.getpid(), WITHOUT_TREE)
    given = _Given(BLOB, size=ctypes.sizeof(which), bytes=ctypes.addressof(which))
    with _one_at_a_time:
        _call.came.clear()
        pointer = ctypes.c_void_p()
        ctypes.OleDLL("mmdevapi").ActivateAudioInterfaceAsync(
            ctypes.c_wchar_p(PC_SOUND),
            AUDIO_CLIENT,
            ctypes.byref(given),
            _call.pointer,
            ctypes.byref(pointer),
        )
        operation = Com(pointer)
        if not _call.came.wait(START_SECONDS):
            raise TimeoutError("Windows가 PC 소리를 주지 않습니다.")
        problem, pointer = ctypes.c_long(), ctypes.c_void_p()
        operation.call(3, ctypes.pointer(problem), ctypes.pointer(pointer))
    if problem.value < 0:
        raise ctypes.WinError(problem.value)
    client = Com(pointer)
    wanted = _Format(FLOAT, 1, rate, 4 * rate, 4, 32, 0)
    how = wintypes.DWORD(LOOPBACK | TELL | CONVERT | CONVERT_WELL)
    length = ctypes.c_longlong
    client.call(3, ctypes.c_int(0), how, length(BUFFER), length(0), ctypes.pointer(wanted), ctypes.c_void_p())
    return client


def _next_piece(sound: Com) -> np.ndarray:
    data, frames, flags = ctypes.c_void_p(), wintypes.UINT(), wintypes.DWORD()
    nothing = ctypes.c_void_p()
    results = (ctypes.pointer(data), ctypes.pointer(frames), ctypes.pointer(flags))
    sound.call(3, *results, nothing, nothing)
    if flags.value & SILENT:
        piece = np.zeros(frames.value, dtype=np.float32)
    else:
        piece = np.frombuffer(ctypes.string_at(data, 4 * frames.value), dtype=np.float32)
    sound.call(4, frames)
    return piece
