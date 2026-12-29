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
    """Finds the sentences the test puts into `found`, as a start and a length.

    `speaking` is where the one who is speaking now began.
    """

    def __init__(self, *_, **__):
        self.found, self.speaking = [], None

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
        return self.speaking is not None

    @property
    def current_segment(self):
        return SimpleNamespace(start=self.speaking)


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


def test_what_somebody_is_still_saying_can_be_read_part_by_part(sentences):
    sound = np.arange(10 * ears.RATE, dtype=np.float32)
    assert len(sentences.unfinished()) == 0
    sentences._detector.speaking = start = 3 * ears.RATE
    sentences.feed(sound[: 6 * ears.RATE])
    unfinished = sentences.unfinished()
    assert (unfinished[0], unfinished[-1] + 1) == (start - ears.BEFORE, 6 * ears.RATE)
    sentences.cut(ears.RATE)
    assert sentences.unfinished()[0] == start - ears.BEFORE + ears.RATE
    sentences._detector.speaking = None
    rest = ends(sentences, sound[6 * ears.RATE :], (start, 4 * ears.RATE))
    assert rest == [(start - ears.BEFORE + ears.RATE, 7 * ears.RATE + ears.AFTER)]
    assert len(sentences.unfinished()) == 0


SAID = ["So", ",", " it", " is", " late", ".", " We", " go", ",", " now", "."]
WHEN = [0.2, 0.4, 0.6, 1.0, 1.4, 1.9, 2.1, 2.6, 3.0, 3.2, 3.6]


@pytest.mark.parametrize(
    ("words", "times", "seconds", "over"),
    [
        (SAID, WHEN, 4, ("So, it is late.", 1.9)),
        (SAID, WHEN, 4.4, ("So, it is late. We go, now.", 3.6)),
        (SAID[:6], WHEN[:6], 2.5, ("", 0)),  # The recognizer puts the last mark there, whatever comes next.
        (
            ["今", "日", "は", "。", "明", "日", "。"],
            [0.1, 0.3, 0.5, 0.8, 1.2, 1.5, 2.4],
            2.5,
            ("今日は。", 0.8),
        ),
        ([" A", ",", " b", ",", " c", "."], [0.2, 0.5, 1, 2.8, 3, 3.8], 3.9, ("", 0)),
        ([" A", ",", " b", ",", " c", "."], [0.2, 0.5, 1, 2.8, 3, 3.9], 4, (" A, b,", 2.8)),
        (
            [" A", ",", " b", " c", "."],
            [0.2, 0.5, 1, 3, 3.9],
            4,
            ("", 0),
        ),  # Too little for a part of its own.
        ([" A", " b", " c", " d", "."], [0.5, 1, 4, 5, 7.9], 7.9, ("", 0)),
        ([" A", " b", " c", " d", "."], [0.5, 1, 4.5, 5.5, 7.9], 8, (" A b", 3.8)),
        ([" A", " b", "c", " d", "."], [0.5, 1, 4.5, 6, 7.9], 8, (" A bc", 5.3)),  # Not inside a word.
        ([" A", " b", "."], [0, 1, 7.9], 8, (" A b", 6.6)),
        ([" A", " b", " c", "."], [0.5, 3.5, 5, 7.9], 8, (" A b c", 6.6)),  # Not much would be told.
        ([" A", "b", "c", "d"], [0, 1, 2, 7.5], 8, (" Abc", 6.6)),
        ([" up", " 3", ".", "5", "%", "."], [1, 1.5, 1.8, 2, 2.2, 3.4], 3.5, ("", 0)),
        ([" sold", " 1", ",", "0", "0", "0", "."], [1, 2, 2.3, 2.4, 2.5, 2.6, 4.4], 4.5, ("", 0)),
        ([" In", " 1", "9", ".", " 5", "."], [0.5, 0.8, 1, 1.2, 1.6, 3.4], 3.5, (" In 19.", 1.2)),
        ([" D", "r", ".", " Lee", " left", "."], [0.2, 0.3, 0.6, 1, 1.3, 3.4], 3.5, ("", 0)),
        ([" at", " a", ".", "com", "."], [1, 1.5, 1.8, 2, 3.4], 3.5, ("", 0)),
        ([" Yes", ".", "No", "."], [1, 1.5, 2, 3.4], 3.5, (" Yes.", 1.5)),  # Some spaces are missing.
        ([], [], 7, ("", 0)),
        ([], [], 8, ("", 7.3)),
    ],
)
def test_a_sentence_is_over_when_somebody_has_gone_on(words, times, seconds, over):
    text, end = ears.first_sentences(words, times, seconds)
    assert (text, end) == (over[0], pytest.approx(over[1]))


class Talk:
    """A recognizer for somebody who counts from 0 on, once a second, with a "." after every fifth number.

    The sound counts its own samples.
    """

    def __init__(self):
        self.lengths = []

    def read(self, sound):
        self.lengths.append(len(sound) / ears.RATE)
        numbers = [at for at in range(100) if sound[0] <= at * ears.RATE < sound[-1]]
        words, times = [], []
        for number in numbers:
            at = number - sound[0] / ears.RATE
            words.append(f" {number}")
            times.append(at)
            if number % 5 == 4:
                words.append(".")
                times.append(at + 0.5)
        words, times = [*words, "."], [*times, len(sound) / ears.RATE]
        return SimpleNamespace(tokens=words, timestamps=times, text="".join(words), lang="<|en|>")


def test_somebody_who_never_pauses_is_written_down_sentence_by_sentence(monkeypatch, sentences):
    talk = Talk()
    monkeypatch.setattr(ears, "_japanese", lambda *_: talk)
    monkeypatch.setattr(ears, "_recognize", lambda recognizer, sound: recognizer.read(sound))
    monkeypatch.setattr(ears, "Sentences", lambda *_: sentences)
    listener, heard = ears.AnyListener(None), []
    sound = np.arange(14 * ears.RATE, dtype=np.float32)
    sentences._detector.speaking = 0
    for at in range(0, 13 * ears.RATE, ears.BLOCK):
        heard += [(round(at / ears.RATE), *one) for one in listener.hear(sound[at : at + ears.BLOCK], "")]
    assert heard == [(6, "0 1 2 3 4.", "en"), (11, "5 6 7 8 9.", "en")]
    assert len(talk.lengths) < 12 and max(talk.lengths) < 7  # Reading it all the time would cost too much.
    sentences._detector.speaking, sentences._detector.found = None, [(0, 13 * ears.RATE)]
    assert listener.hear(sound[at + ears.BLOCK :], "") == [("10 11 12 13.", "en")]


def test_sound_without_words_does_not_pile_up(monkeypatch, sentences):
    lengths, nothing = [], SimpleNamespace(tokens=[], timestamps=[], text="", lang="")
    monkeypatch.setattr(ears, "_japanese", lambda *_: None)
    monkeypatch.setattr(ears, "_recognize", lambda _, sound: lengths.append(len(sound)) or nothing)
    monkeypatch.setattr(ears, "Sentences", lambda *_: sentences)
    listener = ears.AnyListener(None)
    sentences._detector.speaking = 0
    for _ in range(40):
        assert listener.hear(np.zeros(ears.RATE, dtype=np.float32), "") == []
    assert max(lengths) < 10 * ears.RATE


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
    monkeypatch.setattr(ears, "AnyListener", lambda progress: SimpleNamespace(sentences=Found(), hear=hear))
    monkeypatch.setattr(ears, "SILENT_MICROPHONE_SECONDS", 0.3)
    monkeypatch.setattr(ears.pc_sound, "listen", playing)
    pc, told = ears.PcEars(), []
    pc.heard.connect(lambda *sentence: told.append(sentence))
    pc.failed.connect(told.append)
    pc._run(pc._stopped, "auto", "")
    assert told == [("Hello.", "en"), "PC에서 나오는 소리가 끊겼습니다."]


class Found:
    def someone_is_speaking(self):
        return False


def hear(block, so_far):
    """Every block is a sentence, and the second one is only noise."""
    return [("Hello.", "en")] if block[0] else []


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
