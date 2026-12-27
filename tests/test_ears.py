"""Turning the microphone off, with the recognizer and the audio device replaced by stand-ins."""

import contextlib
import threading

import pytest

from my_pet_agent import ears


@pytest.fixture
def listening(monkeypatch):
    """Ears whose microphone gives no sound at all, like an unplugged headset."""
    monkeypatch.setattr(ears, "Listener", lambda *_: None)
    monkeypatch.setattr(ears, "SILENT_MICROPHONE_SECONDS", 0.3)
    monkeypatch.setattr(ears.sounddevice, "InputStream", lambda **_: contextlib.nullcontext())
    return ears.Ears("모모")


def test_a_lost_microphone_is_reported(listening):
    problems = []
    listening.failed.connect(problems.append)
    listening._run(listening._stopped, "auto")
    assert problems == ["마이크 소리가 끊겼습니다."]


def test_a_microphone_lost_after_turning_listening_off_is_not(listening):
    problems = []
    listening.failed.connect(problems.append)
    while_waiting = threading.Timer(0.05, listening.stop)
    listening.ready.connect(while_waiting.start)
    listening._run(listening._stopped, "auto")
    assert problems == []


def test_ears_turned_off_during_a_download_stay_silent(listening, monkeypatch):
    told = []
    listening.loading.connect(lambda *amounts: told.append(amounts))
    listening.ready.connect(lambda: told.append("ready"))

    def download(name, language, progress):
        progress(1.0, 4.0)
        listening.stop()
        progress(2.0, 4.0)

    monkeypatch.setattr(ears, "Listener", download)
    listening._run(listening._stopped, "auto")
    assert told == [(1.0, 4.0)]
