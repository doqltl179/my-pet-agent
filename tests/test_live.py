"""Live translation as a combination: any ears, any translator, and whoever says it."""

import pytest
from PySide6.QtCore import QObject, Signal

from my_pet_agent.live import LiveTranslation


class FakeEars(QObject):
    loading, ready, heard, failed = Signal(float, float), Signal(), Signal(str, str), Signal(str)
    on = False

    def start(self):
        self.on = True

    def stop(self):
        self.on = False


class FakeTranslator(QObject):
    translated, failed = Signal(str), Signal(str)

    def __init__(self):
        super().__init__()
        self.language, self.asked = None, []

    def start(self, language):
        self.language = language

    def stop(self):
        self.language = None

    def translate(self, text, late=False):
        self.asked.append((text, late))


@pytest.fixture
def live():
    live = LiveTranslation(FakeEars(), FakeTranslator())
    live.ears, live.translator = live._ears, live._translator
    live.told, live.problems = [], []
    live.say.connect(live.told.append)
    live.failed.connect(live.problems.append)
    live.start("ko")
    return live


def asked(live):
    return [text for text, _ in live.translator.asked]


def test_it_goes_on_from_where_it_stopped(live):
    assert (live.on, live.ears.on, live.translator.language) == (True, True, "ko")
    live.ears.heard.emit("One.", "en")
    live.ears.heard.emit("Two.", "en")  # While the first is being translated.
    assert asked(live) == ["One."]
    live.translator.translated.emit("하나.")
    assert live.told == ["하나."]
    assert asked(live) == ["One.", "Two."]  # Already while the first is being said.
    live.translator.translated.emit("둘.")
    live.ears.heard.emit("Three.", "en")
    live.ears.heard.emit("四。", "ja")
    assert live.told == ["하나."]
    live.said()
    assert live.told == ["하나.", "둘."]
    assert asked(live) == ["One.", "Two.", "Three. 四。"]  # All that came since, and nothing twice.
    live.translator.translated.emit("셋. 넷.")
    live.said()
    live.said()
    assert live.told == ["하나.", "둘.", "셋. 넷."]
    assert len(live.translator.asked) == 3


def test_noise_does_not_stop_it(live):
    live.ears.heard.emit("Um.", "en")
    live.ears.heard.emit("Hello.", "en")
    live.translator.translated.emit("")
    assert live.told == []
    live.translator.translated.emit("안녕하세요.")
    assert live.told == ["안녕하세요."]


def test_only_other_languages_are_translated(live):
    live.ears.heard.emit("안녕하세요.", "ko")
    assert live.translator.asked == []
    live.start("ja")
    live.ears.heard.emit("こんにちは。", "ja")
    live.ears.heard.emit("안녕하세요.", "ko")
    assert asked(live) == ["안녕하세요."]


@pytest.mark.parametrize(
    ("letter", "language", "many"), [("b", "en", 200), ("あ", "ja", 100), ("好", "zh", 100)]
)
def test_it_says_when_it_has_fallen_behind(live, letter, language, many):
    live.ears.heard.emit(letter * many, language)
    live.ears.heard.emit(letter * many, language)
    live.ears.heard.emit(letter, language)
    live.translator.translated.emit("가")
    assert [late for _, late in live.translator.asked] == [False, True]


def test_it_keeps_listening_while_somebody_else_speaks(live):
    live.wait()
    live.ears.heard.emit("One.", "en")
    live.translator.translated.emit("하나.")
    live.ears.heard.emit("Two.", "en")
    assert live.told == []
    live.said()
    assert live.told == ["하나."]
    assert asked(live) == ["One.", "Two."]


def test_it_can_go_on_in_another_language(live):
    live.ears.heard.emit("Zero.", "en")
    live.translator.translated.emit("영.")
    live.ears.heard.emit("One.", "en")  # Not said yet when the language changes.
    live.ears.heard.emit("二。", "ja")
    live.turn_to("ja")
    assert (live.on, live.ears.on, live.translator.language) == (True, True, "ja")
    live.ears.heard.emit("셋.", "ko")
    live.ears.heard.emit("四。", "ja")  # Nobody needs this one now.
    live.said()
    live.translator.translated.emit("1。")
    assert asked(live) == ["Zero.", "One.", "One.", "셋."] and live.told == ["영.", "1。"]


def test_what_waits_to_be_said_is_told_in_the_other_language(live):
    live.wait()
    live.ears.heard.emit("One.", "en")
    live.translator.translated.emit("하나.")
    live.turn_to("ja")
    live.said()
    live.translator.translated.emit("1。")
    assert asked(live) == ["One.", "One."] and live.told == ["1。"]


def test_after_the_end_nothing_comes(live):
    live.ears.heard.emit("One.", "en")
    live.stop()
    assert (live.on, live.ears.on, live.translator.language) == (False, False, None)
    live.translator.translated.emit("하나.")
    live.ears.heard.emit("Two.", "en")
    live.ears.ready.emit()
    live.said()
    assert live.told == [] and asked(live) == ["One."]
    live.start("ko")  # And it does not catch up on what came before.
    live.ears.heard.emit("Three.", "en")
    live.translator.translated.emit("셋.")
    assert live.told == ["셋."] and asked(live) == ["One.", "Three."]


@pytest.mark.parametrize("who", ["ears", "translator"])
def test_a_failure_of_either_ends_both(live, who):
    getattr(live, who).failed.emit("끊겼어.")
    assert live.problems == ["끊겼어."]
    assert (live.on, live.ears.on, live.translator.language) == (False, False, None)
    getattr(live, who).failed.emit("끊겼어.")
    assert len(live.problems) == 1
