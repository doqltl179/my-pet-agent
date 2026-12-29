"""Hearing what the PC plays, with Windows itself. What plays here is nobody's business: only the shapes."""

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


def test_a_refusal_of_windows_is_told_to_who_wants_to_listen(monkeypatch):
    monkeypatch.setattr(pc_sound, "PC_SOUND", "nothing like this")
    threads = threading.active_count()
    with pytest.raises(OSError), pc_sound.listen(lambda _: None, RATE):
        pytest.fail("It cannot listen.")
    assert threading.active_count() == threads
