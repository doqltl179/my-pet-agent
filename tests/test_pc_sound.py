"""Hearing what the PC plays, with Windows itself. What plays here is nobody's business: only the shapes."""

import ctypes
import threading
import time

import numpy as np
import pytest

from my_pet_agent import pc_sound

RATE = 16000


def test_windows_gives_the_sound_until_nobody_listens_any_more():
    pieces, threads = [], threading.active_count()
    for _ in range(2):  # It can be turned on again.
        pieces.clear()
        with pc_sound.listen(pieces.append, RATE):
            end = time.monotonic() + 5
            while sum(map(len, pieces)) < RATE // 5 and time.monotonic() < end:  # Also when nothing plays.
                time.sleep(0.01)
        assert sum(map(len, pieces)) >= RATE // 5
        assert all(piece.ndim == 1 and piece.dtype == np.float32 for piece in pieces)
        heard = len(pieces)
        time.sleep(0.1)
        assert len(pieces) == heard
    assert threading.active_count() == threads


def test_when_the_sound_breaks_off_everything_is_put_back_in_order(monkeypatch, capsys):
    """Windows objects that outlive their thread's use of Windows can end the whole program."""
    order = []

    class Com(pc_sound.Com):
        def __del__(self):
            super().__del__()
            order.append("object")

    class Ole32:
        def __getattr__(self, name):
            if name == "CoUninitialize":
                order.append("end")
            return getattr(ole32, name)

    ole32, open_library = ctypes.OleDLL("ole32"), ctypes.OleDLL
    monkeypatch.setattr(pc_sound, "Com", Com)
    monkeypatch.setattr(
        pc_sound.ctypes, "OleDLL", lambda name: Ole32() if name == "ole32" else open_library(name)
    )
    broke = threading.Event()

    def break_off(_):
        broke.set()
        raise OSError("끊김")

    with pc_sound.listen(break_off, RATE):
        assert broke.wait(5)
    assert order[-1] == "end" and order.count("object") >= 2
    assert "끊김" in capsys.readouterr().err


def test_a_refusal_of_windows_is_told_to_who_wants_to_listen(monkeypatch):
    monkeypatch.setattr(pc_sound, "PC_SOUND", "nothing like this")
    threads = threading.active_count()
    with pytest.raises(OSError), pc_sound.listen(lambda _: None, RATE):
        pytest.fail("It cannot listen.")
    assert threading.active_count() == threads
