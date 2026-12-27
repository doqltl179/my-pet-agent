"""Turning the microphone off, with the recognizer and the audio device replaced by stand-ins."""

import contextlib
import threading
from pathlib import Path

import pytest

from my_pet_agent import ears


@pytest.fixture
def listening(monkeypatch):
    """Ears whose microphone gives no sound at all, like an unplugged headset."""
    monkeypatch.setattr(ears, "Listener", lambda *_: None)
    monkeypatch.setattr(ears, "SILENT_MICROPHONE_SECONDS", 0.3)
    monkeypatch.setattr(ears.sounddevice, "InputStream", lambda **_: contextlib.nullcontext())
    return ears.Ears()


def test_a_lost_microphone_is_reported(listening):
    problems = []
    listening.failed.connect(problems.append)
    listening._run(listening._stopped, "auto", "모모")
    assert problems == ["마이크 소리가 끊겼습니다."]


def test_a_microphone_lost_after_turning_listening_off_is_not(listening):
    problems = []
    listening.failed.connect(problems.append)
    while_waiting = threading.Timer(0.05, listening.stop)
    listening.ready.connect(while_waiting.start)
    listening._run(listening._stopped, "auto", "모모")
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
    listening._run(listening._stopped, "auto", "모모")
    assert told == [(1.0, 4.0)]


class Recognizer:
    """Hears the same sentence in every sound."""

    def __init__(self, text, lang=""):
        self.text, self.lang = text, lang


@pytest.fixture
def listener(monkeypatch):
    monkeypatch.setattr(ears, "_recognize", lambda recognizer, sound: recognizer)
    listener = ears.Listener.__new__(ears.Listener)
    listener._korean = Recognizer("모모야 뭐 해")
    return listener


@pytest.mark.parametrize(
    ("japanese", "so_far", "heard"),
    [
        (Recognizer("ももちゃん、何 してる？", "<|ja|>"), "ko", ("ももちゃん、何してる？", "ja")),
        (Recognizer("모모야모해", "<|ko|>"), "ja", ("모모야 뭐 해", "ko")),
        (Recognizer("もも。", "<|ja|>"), "ko", ("もも。", "ko")),
        (Recognizer("嗯。", "<|zh|>"), "ja", ("うん。", "ja")),
        (Recognizer(".", "<|en|>"), "ja", ("", "ja")),
    ],
)
def test_each_sentence_is_written_down_in_its_language(listener, japanese, so_far, heard):
    listener._japanese = japanese
    assert listener.read(None, so_far) == heard


def test_a_cough_is_not_a_japanese_sentence(listener):
    listener._korean, listener._japanese = None, Recognizer(" .", "<|en|>")
    assert listener.read(None, "ja") == ("", "ja")


@pytest.mark.parametrize(("name", "called"), [("초코", "초코야"), ("달콩", "달콩아")])
def test_the_recognizer_expects_the_name(monkeypatch, tmp_path, name, called):
    (tmp_path / "tokens.txt").write_text("a 1\n", encoding="utf-8")
    monkeypatch.setattr(ears, "HOME", tmp_path / "home")
    monkeypatch.setattr(ears.models, "fetch", lambda *_: tmp_path)
    monkeypatch.setattr(ears.models, "HEAR_FILES", ("encoder", "decoder", "joiner", "tokens.txt"))
    monkeypatch.setattr(ears.sherpa_onnx.OfflineRecognizer, "from_transducer", lambda **options: options)
    options = ears._korean(name, lambda done, total: None)
    assert Path(options["hotwords_file"]).read_text(encoding="utf-8").split() == [called, name]
