"""Turning the microphone off, with the recognizer and the audio device replaced by stand-ins."""

import contextlib
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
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


class Detector:
    """Finds the sentences the test puts into `found`, as a start and a length."""

    def __init__(self, *_, **__):
        self.found = []

    def accept_waveform(self, block):
        pass

    def empty(self):
        return not self.found

    @property
    def front(self):
        start, length = self.found[0]
        return SimpleNamespace(start=start, samples=[0] * length)

    def pop(self):
        self.found.pop(0)

    def reset(self):
        self.found = []

    def is_speech_detected(self):
        return False


@pytest.fixture
def sentences(monkeypatch):
    monkeypatch.setattr(ears.models, "fetch_speech_detector", lambda: "detector")
    monkeypatch.setattr(ears.sherpa_onnx, "VoiceActivityDetector", Detector)
    return ears.Sentences()


def ends(sentences, block, *found):
    """The first and the last moment of each piece. The sound counts its own samples."""
    sentences._detector.found = list(found)
    return [(piece[0], piece[-1] + 1) for piece in sentences.feed(block)]


def test_a_sentence_gets_a_little_of_the_sound_around_it(sentences):
    sound = np.arange(10 * ears.RATE, dtype=np.float32)
    start, length = 3 * ears.RATE, ears.RATE
    around = (start - ears.BEFORE, start + length + ears.AFTER)
    assert ends(sentences, sound, (start, length)) == [around]
    sentences.forget()
    assert ends(sentences, sound, (start, length)) == [around]
    sentences.forget()
    assert ends(sentences, sound, (100, length)) == [(0, 100 + length + ears.AFTER)]


def test_a_sentence_after_a_short_pause_does_not_repeat_the_last_word(sentences):
    sound = np.arange(10 * ears.RATE, dtype=np.float32)
    end = 4 * ears.RATE
    first, second = ends(sentences, sound, (3 * ears.RATE, ears.RATE), (end + 100, ears.RATE))
    assert second[0] == end


def test_sentences_are_found_again_after_a_long_time(sentences):
    sound = np.arange(2 * ears.HISTORY, dtype=np.float32)
    ends(sentences, sound[: ears.HISTORY])
    start = 2 * ears.HISTORY - 3 * ears.RATE
    assert ends(sentences, sound[ears.HISTORY :], (start, ears.RATE)) == [
        (start - ears.BEFORE, start + ears.RATE + ears.AFTER)
    ]


@pytest.mark.parametrize(
    ("result", "heard"),
    [
        (Recognizer(" Hello there. ", "<|en|>"), ("Hello there.", "en")),
        (Recognizer("你好。", "<|zh|>"), ("你好。", "zh")),
        (Recognizer(" .", "<|en|>"), ("", "en")),
    ],
)
def test_what_the_pc_plays_is_heard_in_every_language(monkeypatch, result, heard):
    asked = []
    monkeypatch.setattr(ears, "_japanese", lambda language, progress: asked.append(language) or result)
    monkeypatch.setattr(ears, "_recognize", lambda recognizer, sound: recognizer)
    monkeypatch.setattr(ears, "Sentences", lambda *_: None)
    assert ears.AnyListener(None).read(None, "ko") == heard
    assert asked == ["auto"]


def test_the_microphone_is_not_part_of_what_the_pc_plays(monkeypatch):
    """The user counts on this: what they say themselves is never translated."""
    monkeypatch.setattr(
        ears.sounddevice, "InputStream", lambda **_: pytest.fail("The microphone was opened.")
    )
    monkeypatch.setattr(ears, "AnyListener", lambda progress: SimpleNamespace(sentences=Found(), read=read))
    monkeypatch.setattr(ears, "SILENT_MICROPHONE_SECONDS", 0.3)
    monkeypatch.setattr(ears.pc_sound, "listen", playing)
    pc, told = ears.PcEars(), []
    pc.heard.connect(lambda *sentence: told.append(sentence))
    pc.failed.connect(told.append)
    pc._run(pc._stopped, "auto", "")
    assert told == [("Hello.", "en"), "PC에서 나오는 소리가 끊겼습니다."]


class Found:
    """Every block is a sentence, and the second one is only noise."""

    def feed(self, block):
        return [block]

    def someone_is_speaking(self):
        return False


def read(sound, so_far):
    return ("Hello." if sound[0] else ""), "en"


@contextlib.contextmanager
def playing(put, rate):
    assert rate == ears.RATE
    put(np.ones(ears.BLOCK, np.float32))
    put(np.zeros(ears.BLOCK, np.float32))
    yield


def test_a_pc_that_gives_no_sound_says_so(monkeypatch):
    @contextlib.contextmanager
    def refuse(put, rate):
        raise OSError("거부됨")
        yield

    monkeypatch.setattr(ears, "AnyListener", lambda progress: None)
    monkeypatch.setattr(ears.pc_sound, "listen", refuse)
    pc, problems = ears.PcEars(), []
    pc.failed.connect(problems.append)
    pc._run(pc._stopped, "auto", "")
    assert len(problems) == 1 and problems[0].startswith("PC에서 나오는 소리를 들을 수 없습니다.")
