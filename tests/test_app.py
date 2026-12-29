"""The conversation flow, with the microphone, Claude and the voice replaced by stand-ins."""

import io
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, QRect, Signal
from PySide6.QtWidgets import QApplication

from my_pet_agent import app, claude_code, pet_window, settings
from my_pet_agent.brain import Wishes
from my_pet_agent.call import is_call
from my_pet_agent.memories import Memory, Update
from my_pet_agent.reminders import Plan, Reminder, describe
from my_pet_agent.watcher import FREE, Moment


class FakeEars(QObject):
    ready, speaking, quiet, heard, failed = Signal(), Signal(), Signal(), Signal(str, str), Signal(str)
    loading = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.covered = False
        self.on = False
        self.language = "ko"
        self.started = []
        self.names = []

    def start(self, language="auto", name=""):
        self.on = True
        self.started.append(language)
        self.names.append(name)

    def stop(self):
        self.on = False

    def cover(self):
        self.covered = True

    def uncover(self):
        self.covered = False


class FakeBrain(QObject):
    answered, failed, locked_out = Signal(str), Signal(str), Signal(str)
    wished, searching, wants_to_look = Signal(str, Wishes), Signal(str), Signal(int)
    kept_quiet, had_enough, not_for_it = Signal(), Signal(), Signal()

    def __init__(self, names):
        super().__init__()
        self.names = names
        self.own_key = False
        self.started = 0
        self.asked = []
        self.languages = []
        self.pictures = []
        self.new_topics = []
        self.may_look = []
        self.reminders = []
        self.memories = []
        self.remembers = None
        self.first = []
        self.recording = []
        self.translating = []
        self.told_not_to_look = []
        self.over = []
        self.shown = []
        self.monitors = []
        self.forgotten = 0

    def rename(self, names):
        self.names = names

    def remember(self, on):
        self.remembers = on

    def start(self):
        self.started += 1
        self.own_key = settings.is_on("api_key")

    def close(self):
        pass

    def ask(self, question):
        self.asked.append(question.text)
        self.languages.append(question.language)
        self.pictures.append(question.picture)
        self.new_topics.append(question.new_topic)
        self.may_look.append(question.may_look)
        self.reminders.append((question.reminders, question.reminded))
        self.memories.append(question.memories)
        self.first.append(question.first)
        self.recording.append(question.recording)
        self.translating.append(question.translating)
        self.told_not_to_look.append(question.told_not_to_look)
        self.over.append((question.over, question.stopped))
        self.monitors.append(question.monitors)

    def show(self, picture, monitors="", may_look=False):
        self.shown.append(picture)
        self.monitors.append(monitors)
        self.may_look.append(may_look)

    def refuse_to_show(self):
        self.shown.append(None)

    def forget_picture(self):
        self.forgotten += 1


class FakeWorker(QObject):
    event = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.running = False
        self.said = []

    def start(self, target, *args):
        self.running = True

    def send(self, text):
        self.said.append(text)

    def stop(self):
        self.running = False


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
        self.asked.append(text)


def plug_in(monkeypatch, *corners):
    """The monitors, the main one first."""
    screens = []
    for corner in corners:
        area = QRect(*corner, 2560, 1440)
        screens.append(SimpleNamespace(geometry=lambda area=area: area, devicePixelRatio=lambda: 1.0))
    monkeypatch.setattr(app.eyes, "monitors", lambda: screens)


@pytest.fixture
def new_pet(monkeypatch, tmp_path):
    """A pet that is still getting ready."""
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(settings, "HOME", tmp_path)
    monkeypatch.setattr(app, "Ears", FakeEars)
    monkeypatch.setattr(app, "PcEars", FakeEars)
    monkeypatch.setattr(app, "Translator", FakeTranslator)
    monkeypatch.setattr(app, "Brain", FakeBrain)
    monkeypatch.setattr(app, "Worker", FakeWorker)
    monkeypatch.setattr(app, "screen_reader_running", lambda: False)
    monkeypatch.setattr(app, "sure", lambda *_: True)
    monkeypatch.setattr(app.eyes, "picture", lambda _: pytest.fail("Nobody asked the pet to look."))
    plug_in(monkeypatch, (0, 0))
    pet = app.Pet()
    pet.start()
    yield pet
    pet.close()


@pytest.fixture
def pet(new_pet):
    new_pet.ears.ready.emit()
    new_pet.voice.event.emit("ready", None)
    return new_pet


def finish(timer):
    """Let a running timer end now."""
    assert timer.isActive()
    timer.stop()
    timer.timeout.emit()


def test_speech_for_someone_else_never_reaches_claude(pet):
    pet.ears.heard.emit("오늘 저녁 뭐 먹을까?", "ko")
    assert pet.brain.asked == []
    assert pet.state == "idle"


def test_a_call_is_answered_with_voice_and_bubble(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    assert pet.brain.asked == ["모모야 뭐 해?"]
    assert pet.ears.covered
    pet.brain.answered.emit("너 기다렸지!")
    assert pet.voice.said == ["너 기다렸지!"]
    pet.voice.event.emit("started", None)
    assert pet.bubble.text == "너 기다렸지!"
    assert not pet.bubble._hide.isActive()  # Stays until the pet has said all of it.
    pet.voice.event.emit("finished", None)
    assert 7000 < pet.bubble._hide.remainingTime() <= 8000  # The pet listens longer than that.
    finish(pet._listen_again)
    assert not pet.ears.covered


def test_the_name_is_not_needed_right_after_an_answer(pet):
    test_a_call_is_answered_with_voice_and_bubble(pet)
    pet.ears.heard.emit("나도 보고 싶었어", "ko")
    assert pet.brain.asked[-1] == "나도 보고 싶었어"


def test_the_name_is_needed_again_later(pet):
    test_a_call_is_answered_with_voice_and_bubble(pet)
    finish(pet._talk_on)
    pet.ears.heard.emit("밥 먹으러 가자", "ko")
    assert len(pet.brain.asked) == 1


def test_the_pet_looks_awake_exactly_while_it_needs_no_name(pet):
    assert pet.window._mood == "dozing"
    pet.ears.heard.emit("모모야", "ko")
    assert pet.window._mood == "listening"
    assert pet._talk_on.remainingTime() > 29_000
    finish(pet._talk_on)
    assert pet.window._mood == "dozing"


def test_the_pet_soon_sleeps_beside_a_screen_reader(pet, monkeypatch):
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    for _ in range(app.READER_CHECKS):
        pet._check_reader.timeout.emit()
    pet.ears.heard.emit("모모야", "ko")
    assert pet._talk_on.remainingTime() <= 8000  # Whatever it reads aloud would go to Claude.
    pet.ears.speaking.emit()
    pet.ears.quiet.emit()
    assert pet._talk_on.remainingTime() <= 8000


def test_a_short_screen_reader_signal_does_not_send_the_pet_to_sleep(pet, monkeypatch):
    for on in [True] * (app.READER_CHECKS - 1) + [False, True]:
        monkeypatch.setattr(app, "screen_reader_running", lambda on=on: on)
        pet._check_reader.timeout.emit()
    test_a_call_is_answered_with_voice_and_bubble(pet)
    assert pet._talk_on.remainingTime() > 29_000


def test_the_terminal_tells_why_the_pet_fell_asleep_but_not_what_was_said(pet, capsys):
    test_a_call_is_answered_with_voice_and_bubble(pet)
    finish(pet._talk_on)
    assert capsys.readouterr().out[8:] == " 잠듦: 말이 없었음\n"
    pet.brain.locked_out.emit("로그인이 필요해.")  # It sleeps already.
    assert capsys.readouterr().out == ""


def test_the_terminal_tells_that_a_screen_reader_or_the_microphone_was_the_reason(pet, monkeypatch, capsys):
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    for _ in range(app.READER_CHECKS):
        pet._check_reader.timeout.emit()
    test_a_call_is_answered_with_voice_and_bubble(pet)
    monkeypatch.setattr(app, "screen_reader_running", lambda: False)
    pet._check_reader.timeout.emit()  # It was closed, but the time was already short.
    finish(pet._talk_on)
    assert capsys.readouterr().out[8:] == " 잠듦: 말이 없었음, 화면 낭독기 때문에 8초만 기다림\n"
    pet.ears.heard.emit("모모야", "ko")
    pet.ears.failed.emit("마이크를 찾지 못했어.")
    assert capsys.readouterr().out[8:] == " 잠듦: 마이크나 음성 인식에 문제가 생김\n"


def test_the_pet_sleeps_even_when_the_terminal_cannot_show_korean(pet, monkeypatch):
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="cp1252"))
    test_a_call_is_answered_with_voice_and_bubble(pet)
    pet._fall_asleep()
    assert pet.state == "idle"


def test_falling_asleep_is_told_to_a_screen_reader(pet, monkeypatch):
    said = []
    monkeypatch.setattr(app, "announce", lambda _, text: said.append(text))
    pet.ears.heard.emit("모모야", "ko")
    assert said == []
    finish(pet._talk_on)
    assert said == [pet_window.MOOD_NAMES["dozing"]]
    assert pet.state == "idle"  # Otherwise it would answer the screen reader.


@pytest.fixture
def pause(pet, monkeypatch):
    """Say how long ago the pet last waited for more words."""

    def pause(milliseconds):
        monkeypatch.setattr(pet._forget, "remainingTime", lambda: app.FORGET_MS - milliseconds)

    return pause


def answer_and_rest(pet):
    pet.brain.answered.emit("응!")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    finish(pet._talk_on)


def test_a_call_after_a_pause_is_a_new_topic(pet, pause):
    pet.ears.heard.emit("모모야, 철은 어디에 많아?", "ko")
    answer_and_rest(pet)
    pause(app.NEW_TOPIC_MS + 1000)
    pet.ears.heard.emit("모모야, 배고프다", "ko")
    answer_and_rest(pet)
    pause(app.NEW_TOPIC_MS - 1000)
    pet.ears.heard.emit("모모야, 뭐 먹지?", "ko")
    assert pet.brain.new_topics == [False, True, False]  # Nothing was said before the first.


def test_words_that_follow_an_answer_are_not_a_new_topic(pet, pause):
    test_a_call_is_answered_with_voice_and_bubble(pet)
    pause(app.NEW_TOPIC_MS + 1000)  # A long sentence, still without the name.
    pet.ears.heard.emit("그럼 철은?", "ko")
    assert pet.brain.new_topics == [False, False]


def test_the_name_alone_does_not_hide_the_pause(pet, pause):
    pet.ears.heard.emit("모모야, 철은 어디에 많아?", "ko")
    answer_and_rest(pet)
    pause(app.NEW_TOPIC_MS + 1000)
    pet.ears.heard.emit("모모야", "ko")
    finish(pet._talk_on)
    pause(app.NEW_TOPIC_MS - 1000)
    pet.ears.heard.emit("모모야", "ko")
    pet.ears.heard.emit("배고프다", "ko")
    assert pet.brain.new_topics == [False, True]


def test_a_forgotten_conversation_has_no_old_topic(pet, pause):
    pet.ears.heard.emit("모모야, 철은 어디에 많아?", "ko")
    answer_and_rest(pet)
    pause(app.NEW_TOPIC_MS + 1000)
    pet.ears.heard.emit("모모야", "ko")
    finish(pet._talk_on)
    finish(pet._forget)
    pet.ears.heard.emit("모모야, 배고프다", "ko")
    assert pet.brain.new_topics == [False, False]


def test_noise_after_an_answer_does_not_keep_the_pet_listening(pet):
    test_a_call_is_answered_with_voice_and_bubble(pet)
    pet._talk_on.start(1000)
    pet.ears.speaking.emit()
    assert pet._talk_on.remainingTime() > 19_000  # Time for the longest sentence.
    pet.ears.quiet.emit()
    assert app.TALK_ON_MS - 5000 < pet._talk_on.remainingTime() <= app.TALK_ON_MS
    pet.ears.speaking.emit()
    assert pet._talk_on.remainingTime() > app.TALK_ON_MS - 5000  # A sound does not shorten the time either.
    pet._open_until = 0
    pet.ears.speaking.emit()
    pet.ears.quiet.emit()
    assert pet._talk_on.remainingTime() == 0


def test_only_the_name_gets_a_greeting(pet):
    pet.ears.heard.emit("모모야", "ko")
    finish(pet._greet)
    assert pet.brain.asked == []
    assert pet.voice.said == [app.GREETING["ko"]]


def test_the_sentence_after_the_name_replaces_the_greeting(pet):
    pet.ears.heard.emit("모모야", "ko")
    pet.ears.speaking.emit()
    assert not pet._greet.isActive()
    pet.ears.heard.emit("오늘 며칠이야?", "ko")
    assert pet.brain.asked == ["오늘 며칠이야?"]


def test_without_a_voice_the_bubble_answers(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet.brain.answered.emit("너 기다렸지!")
    pet.voice.event.emit("failed", "그래픽 메모리가 부족합니다.")
    assert pet.bubble.text == "너 기다렸지!"
    assert pet._listen_again.remainingTime() <= app.ECHO_MS
    assert pet.bubble._hide.remainingTime() > app.ANSWER_SECONDS * 1000 + 3000  # Time to read it.
    finish(pet._listen_again)
    pet.ears.heard.emit("그랬구나", "ko")
    pet.brain.answered.emit("응!")
    assert pet.bubble.text == "응!"


def test_the_pet_does_not_hear_a_screen_reader(pet, monkeypatch):
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    pet.voice.event.emit("failed", "그래픽 메모리가 부족합니다.")
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet.brain.answered.emit("너 기다렸지!")
    assert pet.ears.covered
    assert pet._listen_again.remainingTime() > 3000


def test_a_failed_answer_is_explained_and_can_be_retried(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet.brain.failed.emit("연결이 끊겼어.")
    assert pet.bubble.text == "연결이 끊겼어."
    assert pet.voice.said == []  # It can be a technical message in English.
    finish(pet._listen_again)
    assert not pet.ears.covered
    pet.ears.heard.emit("뭐 해?", "ko")  # The pet is still awake, so it needs no name.
    assert len(pet.brain.asked) == 2


def test_the_pet_rests_when_claude_cannot_be_asked_at_all(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet.brain.locked_out.emit("로그인이 필요해.")
    assert pet.bubble.text == "로그인이 필요해."
    assert pet.window._mood == "dozing"
    assert not pet._listen_again.isActive()


def test_turning_listening_off_during_an_answer_ends_the_conversation(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet._listening.trigger()
    assert not pet.ears.on
    pet.brain.answered.emit("너 기다렸지!")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "idle"


def test_making_a_voice_while_the_pet_talks_does_not_block_it(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet.brain.answered.emit("너 기다렸지!")
    pet.settings.graphics_needed.emit()
    finish(pet._listen_again)
    assert pet.state == "open"


def test_the_pet_does_not_listen_to_voice_samples(pet):
    pet._open_settings()
    assert pet.ears.covered
    pet.ears.heard.emit("모모야 안녕", "ko")  # Heard just before the window opened.
    pet.brain.answered.emit("안녕!")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.ears.covered
    pet.settings.close()
    assert pet.ears.covered
    assert pet.window.accessibleDescription() == "듣지 않는 중"


def test_opening_the_settings_ends_the_conversation(pet):
    test_a_call_is_answered_with_voice_and_bubble(pet)
    pet.ears.speaking.emit()
    pet._open_settings()
    assert pet.state == "idle"
    pet.settings.close()


def test_an_answer_does_not_hide_a_microphone_problem(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet.brain.answered.emit("너 기다렸지!")
    pet.voice.event.emit("started", None)
    pet.ears.failed.emit("마이크 소리가 끊겼습니다.")
    pet.voice.event.emit("finished", None)
    assert "마이크" in pet.bubble.text


def test_getting_ready_does_not_interrupt_a_conversation(pet):
    pet._greeted = False
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet.voice.event.emit("ready", None)
    assert pet.state == "thinking"
    assert pet.ears.covered


def test_a_sign_in_problem_replaces_the_welcome(pet):
    pet._greeted = False
    pet.brain.locked_out.emit("로그인되어 있지 않아.")
    pet.voice.event.emit("ready", None)
    assert pet.bubble.text == "로그인되어 있지 않아."


def test_an_old_sign_in_problem_is_forgotten_after_an_answer(pet):
    pet._greeted = False
    pet.brain.locked_out.emit("로그인되어 있지 않아.")
    test_a_call_is_answered_with_voice_and_bubble(pet)
    finish(pet._talk_on)
    pet.voice.event.emit("ready", None)
    assert "준비됐어" in pet.bubble.text


def test_the_bubble_shows_how_much_is_downloaded(new_pet):
    new_pet.ears.loading.emit(100e6, 100e6)
    assert new_pet.bubble.text == app.GETTING_READY

    new_pet.voice.event.emit("loading", (900e6, 1900e6))
    assert "50%" in new_pet.bubble.text
    assert "2.0GB 중 1.0GB" in new_pet.bubble.text
    assert new_pet.bubble._done == 0.5

    new_pet.voice.event.emit("loading", (1900e6, 1900e6))
    assert new_pet.bubble.text == app.GETTING_READY
    assert new_pet.bubble._done is None


def test_the_bubble_shows_that_models_are_loading_until_the_pet_is_ready(new_pet):
    assert new_pet.bubble.text == app.GETTING_READY
    assert new_pet.bubble._busy
    new_pet.ears.ready.emit()
    assert new_pet.bubble._busy
    new_pet.voice.event.emit("ready", None)
    assert "준비됐어" in new_pet.bubble.text
    assert not new_pet.bubble._busy


def test_the_bar_goes_away_when_the_pet_was_called_before_it_was_ready(new_pet):
    new_pet.ears.ready.emit()
    new_pet.ears.heard.emit("모모야", "ko")
    new_pet.ears.speaking.emit()  # Only a noise, but the pet waits for the rest of the sentence.
    new_pet.ears.quiet.emit()
    assert new_pet.bubble._busy
    new_pet.voice.event.emit("ready", None)
    assert not new_pet.bubble.isVisible()


def test_the_bar_stays_as_long_as_the_first_start_takes(new_pet, monkeypatch):
    monkeypatch.setattr(new_pet, "_clip", None)
    new_pet._on_settings_closed({})
    assert new_pet.bubble._busy
    assert not new_pet.bubble._hide.isActive()


def test_another_voice_shows_that_it_is_loading(pet, monkeypatch):
    pet.bubble.hide()
    pet._on_settings_closed({})
    assert not pet.bubble.isVisible()  # Nothing has changed.
    other = settings.chosen_voice()
    monkeypatch.setattr(pet, "_clip", None)
    monkeypatch.setattr(settings, "chosen_voice", lambda: other)
    pet._on_settings_closed({})
    assert pet.bubble._busy
    pet.voice.event.emit("ready", None)
    assert pet.bubble.text == app.VOICE_IS_BACK


def test_downloading_does_not_hide_a_microphone_problem(new_pet):
    new_pet.ears.failed.emit("마이크로 들을 수 없습니다.")
    new_pet.voice.event.emit("loading", (1e9, 2e9))
    assert "마이크로 들을 수 없습니다." in new_pet.bubble.text


def test_downloading_does_not_interrupt_a_conversation(pet):
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    pet.voice.event.emit("loading", (1e9, 2e9))
    assert pet.bubble.text == "…"


def test_downloading_does_not_cut_an_answer_short(new_pet):
    new_pet.ears.ready.emit()
    new_pet.voice.event.emit("loading", (1e9, 2e9))
    new_pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    new_pet.brain.answered.emit("목소리가 아직 없어서 글로 답해.")
    finish(new_pet._listen_again)
    finish(new_pet._talk_on)
    assert new_pet.state == "idle"
    new_pet.voice.event.emit("loading", (1.1e9, 2e9))
    assert new_pet.bubble.text == "목소리가 아직 없어서 글로 답해."

    new_pet.bubble.hide()
    new_pet.voice.event.emit("loading", (1.2e9, 2e9))
    assert "60%" in new_pet.bubble.text


def test_downloading_does_not_hide_a_sign_in_problem(new_pet):
    new_pet.brain.locked_out.emit("로그인이 필요해.")
    new_pet.voice.event.emit("loading", (1e9, 2e9))
    assert new_pet.bubble.text == "로그인이 필요해."


def test_a_screen_reader_does_not_hear_every_change_of_a_download(new_pet, monkeypatch):
    said = []
    monkeypatch.setattr(pet_window, "announce", lambda _, text: said.append(text.split("\n")[0][-3:]))
    now = 1000.0
    monkeypatch.setattr(app.time, "monotonic", lambda: now)
    for percent in range(5, 65, 5):
        new_pet.voice.event.emit("loading", (percent * 1e7, 1e9))
        now += 6
    assert said == [" 5%", "20%", "35%", "50%"]


def test_a_voice_that_is_downloaded_later_is_announced(pet):
    pet.bubble.hide()
    pet.voice.event.emit("loading", (2e9, 2e9))
    pet.voice.event.emit("ready", None)
    assert pet.bubble.text == "이제 목소리로 말할 수 있어."


def test_a_stopped_download_leaves_the_bubble(new_pet):
    new_pet.voice.event.emit("loading", (1e9, 2e9))
    new_pet.settings.graphics_needed.emit()
    assert new_pet.bubble.text == app.GETTING_READY

    new_pet.ears.ready.emit()
    new_pet.voice.event.emit("failed", "연결이 끊겼어.")
    new_pet.bubble.hide()
    new_pet.voice.event.emit("loading", (1e9, 2e9))
    assert new_pet.bubble.isVisible()
    new_pet.settings.graphics_needed.emit()
    assert not new_pet.bubble.isVisible()


def test_a_later_download_leaves_the_bubble_when_nothing_arrives(pet):
    pet.bubble.hide()
    pet.voice.event.emit("loading", (1e9, 2e9))
    assert 0 < pet.bubble._hide.remainingTime() <= app.LOADING_PAUSE_SECONDS * 1000


def test_the_pet_follows_the_language_it_is_called_in(pet):
    pet.ears.heard.emit("ももちゃん", "ja")
    finish(pet._greet)
    assert pet.voice.said == [app.GREETING["ja"]]
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    pet.ears.heard.emit("今日は何曜日？", "ja")
    assert (pet.brain.asked, pet.brain.languages) == (["今日は何曜日？"], ["ja"])


def test_overheard_japanese_does_not_change_the_language(pet):
    pet.ears.heard.emit("今日は何曜日？", "ja")
    assert pet.ears.language == "ko"


def test_another_language_in_the_settings_restarts_the_ears(pet):
    pet._on_settings_closed({})
    assert pet.ears.started == ["auto"]
    settings.choose_language("ja")
    pet._on_settings_closed({})
    assert pet.ears.started == ["auto", "ja"]


def test_the_pet_hops_when_it_is_called_but_not_at_every_sentence(pet, monkeypatch):
    hops = []
    monkeypatch.setattr(pet.window, "hop", lambda: hops.append(pet.state))
    pet.ears.heard.emit("오늘 뭐 먹지?", "ko")
    assert hops == []
    pet.ears.heard.emit("모모야", "ko")
    assert hops == ["idle"]
    pet.ears.heard.emit("오늘 며칠이야?", "ko")
    assert hops == ["idle"]


def test_a_dozing_pet_still_hears_its_name(pet):
    assert pet.window._mood == "dozing"
    assert not pet.ears.covered
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    assert pet.brain.asked == ["모모야, 뭐 해?"]
    assert pet.window._mood == "thinking"


def test_downloading_stays_quiet_after_listening_is_turned_off(new_pet):
    new_pet.voice.event.emit("loading", (1.0, 4.0))
    new_pet._listening.trigger()
    new_pet.bubble.hide()
    new_pet.voice.event.emit("loading", (2.0, 4.0))
    assert not new_pet.bubble.isVisible()
    new_pet._listening.trigger()
    new_pet.bubble.hide()
    new_pet.voice.event.emit("loading", (3.0, 4.0))
    assert "75%" in new_pet.bubble.text


def test_the_pet_does_not_ask_to_be_called_while_it_is_not_listening(new_pet):
    new_pet._listening.trigger()
    new_pet.voice.event.emit("ready", None)
    assert "준비됐어" not in new_pet.bubble.text
    new_pet._listening.trigger()
    new_pet.ears.ready.emit()
    assert not new_pet.ears.covered
    new_pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    assert new_pet.brain.asked == ["모모야, 뭐 해?"]


def test_the_pet_tells_when_it_listens_in_the_new_language(pet):
    pet.bubble.hide()
    settings.choose_language("ja")
    pet._on_settings_closed({})
    pet._refresh()
    assert pet.bubble.text == app.GETTING_READY
    assert pet.window.accessibleDescription() == pet_window.MOOD_NAMES["sleeping"]
    pet.ears.ready.emit()
    assert "일본어로 들을게" in pet.bubble.text
    assert pet.window.accessibleDescription() == pet_window.MOOD_NAMES["dozing"]


@pytest.mark.parametrize("first", ["ears", "voice"])
def test_the_bar_stays_until_both_the_new_language_and_the_new_voice_are_loaded(pet, first, monkeypatch):
    pet.bubble.hide()
    settings.choose_language("ja")
    monkeypatch.setattr(pet, "_clip", None)
    pet._on_settings_closed({})
    done = [pet.ears.ready.emit, lambda: pet.voice.event.emit("ready", None)]
    for load in done if first == "ears" else done[::-1]:
        assert pet.bubble._busy
        load()
    assert "일본어로 들을게" in pet.bubble.text


def test_the_new_language_is_not_told_over_a_voice_problem(pet, monkeypatch):
    settings.choose_language("ja")
    monkeypatch.setattr(pet, "_clip", None)
    pet._on_settings_closed({})
    pet.ears.ready.emit()
    pet.voice.event.emit("failed", "메모리가 모자랍니다.")
    assert "메모리가 모자랍니다." in pet.bubble.text
    pet.bubble.hide()
    pet._on_settings_gone()  # Old news by now.
    assert not pet.bubble.isVisible()


def test_the_new_language_is_told_after_the_settings_are_closed_again(pet, monkeypatch):
    pet.bubble.hide()
    settings.choose_language("ja")
    pet._on_settings_closed({})
    monkeypatch.setattr(pet.settings, "isVisible", lambda: True)
    pet.ears.ready.emit()
    assert pet.bubble.text == app.GETTING_READY
    monkeypatch.setattr(pet.settings, "isVisible", lambda: False)
    pet._on_settings_gone()
    assert "일본어로 들을게" in pet.bubble.text
    pet.bubble.hide()
    pet._on_settings_gone()  # It is news only once.
    assert not pet.bubble.isVisible()


def test_the_pet_does_not_ask_to_be_called_while_claude_is_signed_out(pet):
    pet.brain.locked_out.emit("Claude에 로그인해 줘.")
    pet._listening.trigger()
    pet._listening.trigger()
    pet.ears.ready.emit()
    assert pet.bubble.text == "Claude에 로그인해 줘."


def test_an_answer_that_once_failed_does_not_replace_later_news(pet):
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    pet.brain.failed.emit("대답이 너무 오래 걸려.")
    pet.bubble.hide()
    pet._listening.trigger()
    pet._listening.trigger()
    pet.ears.ready.emit()
    assert "불러 줘" in pet.bubble.text


def test_a_new_language_does_not_hide_an_answer(pet):
    pet.voice.event.emit("failed", "")
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    pet.brain.answered.emit("그냥 있어.")
    settings.choose_language("ja")
    pet._on_settings_closed({})
    pet.ears.ready.emit()
    assert pet.bubble.text == "그냥 있어."


def test_japanese_stays_longer_because_its_letters_take_longer_to_read():
    assert app.reading_seconds("今日は日曜日だよ") > app.reading_seconds("오늘은일요일이야")


def test_a_memo_is_saved_and_shown_but_not_read_aloud(pet, tmp_path):
    pet.ears.heard.emit("모모야, 우유 사는 거 메모해 줘", "ko")
    pet.brain.wished.emit("응, 적어 뒀어!", Wishes("우유 2개\n달걀"))
    (file,) = (tmp_path / "memos").iterdir()
    assert file.read_text(encoding="utf-8") == "우유 2개\n달걀\n"
    assert pet.voice.said == ["응, 적어 뒀어!"]
    shown = "응, 적어 뒀어!\n\n메모: 우유 2개\n달걀"
    pet.voice.event.emit("started", None)
    assert pet.bubble.text == shown
    pet.voice.event.emit("finished", None)
    assert pet.bubble.text == shown
    finish(pet._listen_again)
    pet.ears.heard.emit("고마워", "ko")
    pet.brain.answered.emit("천만에!")
    pet.voice.event.emit("started", None)
    assert pet.bubble.text == "천만에!"


def test_a_memo_is_shown_without_a_voice_too(pet):
    pet.voice.event.emit("failed", "x")
    pet.ears.heard.emit("モモちゃん、牛乳ってメモして", "ja")
    pet.brain.wished.emit("うん！", Wishes("牛乳"))
    assert pet.bubble.text == "うん！\n\nメモ: 牛乳"


@pytest.mark.parametrize("memo", ["가" * 300, "가\n" * 100])
def test_a_long_memo_is_saved_whole_but_shown_in_part(pet, tmp_path, memo):
    pet.ears.heard.emit("모모야, 이거 메모해 줘", "ko")
    pet.brain.wished.emit("응!", Wishes(memo))
    pet.voice.event.emit("started", None)
    assert pet.bubble.text.endswith("가" + app.MEMO_GOES_ON["ko"])
    assert len(pet.bubble.text) < 240 and pet.bubble.text.count("\n") < 12
    (file,) = (tmp_path / "memos").iterdir()
    assert file.read_text(encoding="utf-8") == memo + "\n"


def test_the_pet_admits_that_a_memo_was_not_saved(pet, tmp_path, monkeypatch):
    told = []
    monkeypatch.setattr(app, "announce", lambda _, text: told.append(text))
    (tmp_path / "memos").write_text("a file where the folder should be", encoding="utf-8")
    pet.ears.heard.emit("모모야, 우유 사는 거 메모해 줘", "ko")
    pet.brain.wished.emit("응, 적어 뒀어!", Wishes("우유"))
    pet.voice.event.emit("started", None)
    assert pet.voice.said == [app.MEMO_FAILED["ko"]]
    assert pet.bubble.text.startswith(app.MEMO_FAILED["ko"])
    assert "적어 뒀어" not in pet.bubble.text
    pet.voice.event.emit("finished", None)
    assert told[0].startswith(app.NOT_SAVED["ko"])  # The reason alone may be English.


def test_the_pet_listens_again_after_a_screen_reader_read_the_memo(pet, monkeypatch):
    told = []
    monkeypatch.setattr(app, "announce", lambda _, text: told.append(text))
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    pet.ears.heard.emit("모모야, 이거 메모해 줘", "ko")
    pet.brain.wished.emit("응!", Wishes("가" * 80))
    pet.voice.event.emit("started", None)
    pet.voice.event.emit("finished", None)
    assert pet._listen_again.interval() >= 10_000
    assert told == [f"메모: {'가' * 80}"]  # Without the answer, which the voice has read.


def test_the_pet_tells_that_it_searches_and_then_answers(pet):
    pet.ears.heard.emit("모모야, 내일 날씨 찾아봐 줘", "ko")
    pet.brain.searching.emit("내일 서울 날씨")
    assert pet.voice.said == [app.SEARCH["ko"]]
    assert pet.bubble.text == f"{app.SEARCHING['ko']}\n내일 서울 날씨"
    assert pet.window.accessibleDescription() == "웹에서 찾아보는 중"
    assert pet.ears.covered
    pet.voice.event.emit("started", None)
    assert pet.bubble.text.startswith(app.SEARCHING["ko"])
    pet.voice.event.emit("finished", None)
    assert pet.ears.covered and not pet._listen_again.isActive()  # The answer is still to come.
    pet.brain.searching.emit("서울 날씨 28일")
    assert len(pet.voice.said) == 1  # Said once, however often it searches.
    assert pet.bubble.text.endswith("서울 날씨 28일")
    pet.brain.answered.emit("내일은 맑대!")
    assert pet.window.accessibleDescription() == "말하는 중"
    pet.voice.event.emit("started", None)
    assert pet.bubble.text == "내일은 맑대!"
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "open" and not pet.ears.covered


def test_an_answer_waits_for_the_words_before_it(pet):
    pet.ears.heard.emit("モモちゃん、天気を調べて", "ja")
    pet.brain.searching.emit("天気")
    pet.brain.answered.emit("晴れだよ！")
    assert pet.voice.said == [app.SEARCH["ja"], "晴れだよ！"]
    pet.voice.event.emit("started", None)  # The voice only now says that it will look it up.
    assert pet.bubble.text == f"{app.SEARCHING['ja']}\n天気"
    pet.voice.event.emit("finished", None)
    assert not pet._listen_again.isActive()
    pet.voice.event.emit("started", None)
    assert pet.bubble.text == "晴れだよ！"
    pet.voice.event.emit("finished", None)
    assert pet._listen_again.isActive()


def click(pet):
    pet.window.clicked.emit()


def choose(pet):
    pet._stop_saying.trigger()


@pytest.mark.parametrize("stop", [click, choose])
def test_the_user_can_stop_an_answer_and_say_it_again(pet, stop):
    pet.ears.heard.emit("모모야, 옛날이야기 해 줘", "ko")
    pet.brain.answered.emit("옛날 옛적에…")
    pet.voice.event.emit("started", None)
    pet.voice.event.emit("level", 0.5)
    stop(pet)
    assert pet.voice.said == ["옛날 옛적에…", app.HUSH]
    assert not pet.bubble.isVisible()
    pet.voice.event.emit("finished", None)
    assert pet.window._mouth == 0
    assert not pet.bubble.isVisible()
    finish(pet._listen_again)
    pet.ears.heard.emit("아니, 무서운 이야기로", "ko")  # Without the name.
    assert pet.brain.asked[-1] == "아니, 무서운 이야기로"
    pet.brain.answered.emit("어느 깊은 밤에…")
    pet.voice.event.emit("started", None)
    assert pet.bubble.isVisible() and pet.bubble.text == "어느 깊은 밤에…"


STORY = "옛날 옛적 깊은 산속에 작은 토끼가 살았어."


@pytest.fixture
def story(pet):
    """The pet is in the middle of it."""
    pet.ears.heard.emit("모모야, 옛날이야기 해 줘", "ko")
    pet.brain.answered.emit(STORY)
    pet.voice.event.emit("started", None)
    pet.voice.said.clear()
    return pet


def interrupt(pet, text, language="ko"):
    pet.ears.speaking.emit()
    pet.ears.heard.emit(text, language)


def end_of_speech(pet):
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)


def test_the_pet_goes_on_until_claude_knows_what_the_words_mean(story):
    assert not story.ears.covered
    interrupt(story, "멈춰")  # Not even such a word does anything by itself.
    assert story.brain.asked[-1] == "멈춰" and story.brain.over[-1] == (STORY, False)
    assert story.brain.pictures[-1] is None
    assert (story.state, story.voice.said, story.bubble.text) == ("talking", [], STORY)
    story.brain.had_enough.emit()
    assert story.voice.said == [app.HUSH]
    assert not story.bubble.isVisible()
    end_of_speech(story)
    assert story.state == "open"


def test_words_for_somebody_else_do_not_stop_the_pet(story):
    interrupt(story, "엄마, 나 밥 이따 먹을게")
    story.brain.not_for_it.emit()
    assert (story.state, story.voice.said, story.bubble.text) == ("talking", [], STORY)
    end_of_speech(story)
    assert story.state == "open" and story.bubble.isVisible()


@pytest.mark.parametrize("judged", ["had_enough", "not_for_it"])
@pytest.mark.parametrize("open_already", [True, False])
def test_the_pet_listens_when_it_was_done_before_claude_was(story, judged, open_already):
    story.ears.speaking.emit()
    if open_already:  # The user was still speaking then.
        end_of_speech(story)
        story.ears.heard.emit("오, 그래서?", "ko")
    else:
        story.ears.heard.emit("오, 그래서?", "ko")
        end_of_speech(story)
    assert story.brain.over[-1] == (STORY, False)
    assert story.bubble.text == STORY and not story._talk_on.isActive()
    getattr(story.brain, judged).emit()
    if judged == "had_enough":
        finish(story._listen_again)
    assert story.state == "open" and story._talk_on.isActive()
    assert story.voice.said == []


def test_a_correction_takes_the_place_of_what_the_pet_says(story):
    interrupt(story, "うさぎじゃなくて猫の話がいい", "ja")
    assert story.ears.language == "ko"  # The words may have been for somebody else.
    story.brain.answered.emit("昔々、猫がいたよ。")
    assert story.ears.language == "ja"
    assert story.voice.said == [app.HUSH, "昔々、猫がいたよ。"]
    story.voice.event.emit("finished", None)
    story.voice.event.emit("started", None)
    assert story.bubble.text == "昔々、猫がいたよ。"
    end_of_speech(story)
    assert story.state == "open"


def test_a_wish_is_done_while_the_pet_talks(story):
    interrupt(story, "아 맞다, 우유 사라고 적어 줘")
    story.brain.wished.emit("응!", Wishes("우유"))
    assert story.voice.said == [app.HUSH, "응!"]
    assert story._memo.strip() == "메모: 우유"


def test_the_pet_searches_after_an_interruption(story):
    interrupt(story, "그거 말고 내일 날씨 알려 줘")
    story.brain.searching.emit("내일 날씨")
    assert story.voice.said == [app.HUSH, app.SEARCH["ko"]]
    assert (story.state, story.window._mood) == ("thinking", "searching")


def test_the_pet_looks_only_when_an_interruption_needs_it(story, monkeypatch):
    monkeypatch.setattr(app.eyes, "picture", lambda _: "cGljdHVyZQ==")
    interrupt(story, "그거 말고 이거 왜 안 되지?")
    assert story.brain.pictures[-1] is None and story.brain.may_look[-1]
    story.brain.wants_to_look.emit(0)
    assert story.brain.shown == ["cGljdHVyZQ=="]
    assert story.voice.said == [app.HUSH] and story.window._mood == "looking"


def test_a_problem_after_an_interruption_can_be_read(story):
    interrupt(story, "그거 말고 다른 거")
    story.brain.failed.emit("연결이 끊겼어.")
    assert story.voice.said == [app.HUSH]
    left = story.bubble._hide.interval()
    assert story.bubble.text == "연결이 끊겼어." and left > app.ANSWER_SECONDS * 1000
    end_of_speech(story)
    assert story.bubble._hide.interval() == left
    assert story.state == "open"


def test_the_pet_stops_when_claude_cannot_be_asked_any_more(story):
    interrupt(story, "그거 말고 다른 거")
    story.brain.locked_out.emit("로그인이 필요해.")
    assert story.voice.said == [app.HUSH] and story.state == "idle"
    assert story.bubble.text == "로그인이 필요해."


def test_a_reminder_can_be_read_also_when_claude_cannot_be_asked(pet):
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    line = pet._memo
    interrupt(pet, "그거 말고 다른 거")
    pet.brain.locked_out.emit("로그인이 필요해.")
    assert pet.bubble.text == f"로그인이 필요해.{line}"


@pytest.mark.parametrize("judged", ["had_enough", "not_for_it"])
def test_the_name_stops_the_pet_at_once(story, judged):
    interrupt(story, "모모야, 이제 됐어")
    assert story.voice.said == [app.HUSH]
    assert story.brain.over[-1] == (STORY, True)
    assert story.state == "thinking" and story.ears.covered
    getattr(story.brain, judged).emit()
    assert not story.bubble.isVisible()
    end_of_speech(story)
    assert story.state == "open"


def test_the_name_alone_stops_the_pet_and_it_listens(story):
    asked = len(story.brain.asked)
    interrupt(story, "모모야")
    assert story.voice.said == [app.HUSH] and story.state == "open"
    story.voice.event.emit("finished", None)
    assert len(story.brain.asked) == asked and not story.bubble.isVisible()
    finish(story._greet)
    assert story.voice.said[-1] == app.GREETING["ko"]


def test_the_pet_does_not_answer_its_own_voice(story):
    asked = len(story.brain.asked)
    interrupt(story, "깊은 산속에 작은 토끼가 살았어")
    assert len(story.brain.asked) == asked
    interrupt(story, "깊은 산속에 작은 토끼가 그만해")
    assert len(story.brain.asked) == asked + 1


def test_the_name_is_heard_in_the_middle_of_the_pets_own_voice(story):
    interrupt(story, "깊은 산속에 모모야 작은 토끼가 살았어")
    assert story.brain.over[-1] == (STORY, False)  # Only at the start or the end it is surely a call.
    story.brain.not_for_it.emit()
    interrupt(story, "모모야 깊은 산속에 작은 토끼가 살았어")
    assert story.voice.said == [app.HUSH] and story.brain.over[-1] == (STORY, True)


def test_the_pet_does_not_call_itself(pet):
    pet.ears.heard.emit("모모야, 넌 누구야?", "ko")
    pet.brain.answered.emit("모모라고 해!")
    interrupt(pet, "모모 라고")
    assert app.HUSH not in pet.voice.said
    assert pet.brain.over[-1] == ("모모라고 해!", False)


@pytest.mark.parametrize("why", ["name", "quiet", "translating"])
def test_some_talk_is_only_interrupted_by_the_name(story, why):
    if why == "name":
        story._name_needed = True
    elif why == "quiet":
        story._quiet_until = datetime.max
    else:
        story.live.start("ko")
    asked = len(story.brain.asked)
    interrupt(story, "오늘 저녁 뭐 먹을까?")
    assert len(story.brain.asked) == asked
    interrupt(story, "모모야, 이제 됐어")
    assert len(story.brain.asked) == asked + 1 and story.voice.said == [app.HUSH]


def test_words_that_began_before_the_pet_spoke_are_not_for_it(pet):
    pet.ears.speaking.emit()  # Its name is not in what follows.
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert pet.state == "talking"
    pet.ears.heard.emit("오늘 저녁 뭐 먹을까?", "ko")
    assert pet.brain.asked == [] and pet.state == "talking"


def test_more_words_are_heard_while_claude_thinks_about_the_first(story):
    interrupt(story, "오, 진짜?")
    interrupt(story, "근데 토끼")
    interrupt(story, "이름이 뭐야?")
    assert story.brain.asked[-1] == "오, 진짜?"
    story.brain.not_for_it.emit()
    assert story.brain.asked[-1] == "근데 토끼 이름이 뭐야?"
    interrupt(story, "말고 곰")
    story.brain.answered.emit("깡총이야!")  # That would answer only half of it.
    assert story.brain.asked[-1] == "근데 토끼 이름이 뭐야? 말고 곰"
    assert story.brain.over[-1] == (STORY, True)
    assert story.voice.said == [app.HUSH] and story.state == "thinking"
    story.brain.answered.emit("곰은 웅이야!")
    assert story.voice.said == [app.HUSH, "곰은 웅이야!"]


def test_a_question_after_enough_is_still_answered(story):
    interrupt(story, "알았어 알았어")
    interrupt(story, "내일 비 와?")
    story.brain.had_enough.emit()
    assert story.voice.said == [app.HUSH]
    assert story.brain.asked[-1] == "내일 비 와?"
    end_of_speech(story)
    story.brain.answered.emit("맑대!")
    assert story.voice.said[-1] == "맑대!"


def test_the_name_stops_the_pet_also_while_claude_thinks(story):
    interrupt(story, "오, 진짜?")
    interrupt(story, "모모야")
    assert story.voice.said == [app.HUSH]
    story.brain.not_for_it.emit()
    assert story.state == "open" and story._greet.isActive()


def test_a_wish_is_done_before_what_was_said_since(story, monkeypatch):
    kept = []
    monkeypatch.setattr(app.memos, "save", kept.append)
    interrupt(story, "우유 사라고 적어 줘")
    interrupt(story, "모모야, 빵도")
    story.brain.wished.emit("응!", Wishes("우유"))
    assert kept == ["우유"]
    assert story.brain.asked[-1] == "모모야, 빵도" and story.state == "thinking"
    story.brain.wished.emit("빵도 적었어!", Wishes("빵"))
    assert story.voice.said[-1] == "빵도 적었어!" and "응!" not in story.voice.said
    assert story._memo == "\n\n응!\n\n메모: 우유\n\n메모: 빵"  # Nobody could read the first one before.


def test_a_wish_that_went_wrong_is_told_after_what_was_said_since(story, monkeypatch):
    monkeypatch.setattr(app.memos, "save", lambda _: (_ for _ in ()).throw(OSError(28, "꽉 찼어")))
    interrupt(story, "우유 사라고 적어 줘")
    interrupt(story, "그리고 토끼 이름이 뭐야?")
    story.brain.wished.emit("응!", Wishes("우유"))
    story.brain.answered.emit("깡총이야!")
    assert app.MEMO_FAILED["ko"] in story._memo and "꽉 찼어" in story._memo


@pytest.mark.parametrize("done", ["answered", "wished"])
def test_a_correction_that_began_after_the_talk_is_heard(story, done):
    interrupt(story, "내일 비 와?")
    end_of_speech(story)
    story.ears.speaking.emit()
    if done == "answered":
        story.brain.answered.emit("맑대!")
    else:
        story.brain.wished.emit("응!", Wishes("우유"))
    story.ears.heard.emit("아니, 모레", "ko")
    assert story.brain.asked[-1] == "아니, 모레"


def test_what_was_said_since_waits_for_the_search(story):
    interrupt(story, "그거 말고 내일 날씨 알려 줘")
    interrupt(story, "부산 말이야")
    asked = len(story.brain.asked)
    story.brain.searching.emit("내일 날씨")  # Claude takes no other question until this is done.
    story.brain.searching.emit("내일 서울 날씨")
    assert len(story.brain.asked) == asked
    assert story.voice.said == [app.HUSH, app.SEARCH["ko"]]
    story.brain.answered.emit("서울은 맑대!")
    assert story.brain.asked[-1] == "그거 말고 내일 날씨 알려 줘 부산 말이야"
    story.brain.answered.emit("부산은 비 온대!")
    assert story.voice.said == [app.HUSH, app.SEARCH["ko"], "부산은 비 온대!"]


def test_the_pet_does_not_look_after_a_no_that_came_later(story, monkeypatch):
    monkeypatch.setattr(app.eyes, "picture", lambda _: pytest.fail("It looked."))
    interrupt(story, "그거 말고 이거 왜 안 되지?")
    interrupt(story, "아니, 화면은 보지 마")
    story.brain.wants_to_look.emit(0)
    assert story.brain.asked[-1] == "그거 말고 이거 왜 안 되지? 아니, 화면은 보지 마"
    assert story.brain.shown == [] and not story.brain.may_look[-1]


@pytest.mark.parametrize("first", [[], ["오, 진짜?"]])
@pytest.mark.parametrize("words", ["화면 보지 마", "화면 그만 봐"])
def test_a_no_closes_the_eyes_also_while_the_pet_talks(story, first, words):
    story._watch(True)
    for text in [*first, words]:
        interrupt(story, text)
    assert not story._watching and story.state == "talking"


def test_what_waits_is_forgotten_when_the_user_turns_listening_off(story):
    interrupt(story, "그거 말고 다른 거")
    interrupt(story, "화면 봐 줘")
    story._listening.trigger()
    asked = len(story.brain.asked)
    story.brain.answered.emit("그래!")
    assert len(story.brain.asked) == asked and story.voice.said == [app.HUSH, "그래!"]


def test_words_after_the_talk_are_heard_as_always(story):
    interrupt(story, "오, 진짜?")
    end_of_speech(story)
    assert story.state == "talking"  # Until Claude knows.
    interrupt(story, "내일 비 와?")
    story.brain.not_for_it.emit()
    assert story.brain.asked[-1] == "내일 비 와?" and story.brain.over[-1] == ("", True)
    assert story.state == "thinking"


def test_a_new_conversation_starts_before_an_interruption_is_asked(story):
    story._start_over()
    started = story.brain.started
    interrupt(story, "그거 말고 다른 거")
    assert story.brain.started == started + 1
    story.brain.answered.emit("그래!")
    story.voice.event.emit("finished", None)  # What it was saying.
    end_of_speech(story)
    assert story.brain.started == started + 1


def test_the_pet_waits_for_the_end_of_a_long_sentence(story):
    story.live.start("ko")
    story._listens_first = True
    story.ears.speaking.emit()
    end_of_speech(story)
    assert story.state == "open"
    assert story._talk_on.remainingTime() > app.TALK_ON_TRANSLATING_MS


@pytest.mark.parametrize("words", ["그거 말고 다른 거", "모모야, 그거 말고", "모모야"])
@pytest.mark.parametrize("fails", [False, True])
def test_what_a_reminder_shows_stays_after_an_interruption(pet, monkeypatch, words, fails):
    told = []
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    line = pet._memo
    interrupt(pet, words)
    if words == "모모야":
        pet.voice.event.emit("finished", None)
        pet.ears.heard.emit("내일 비 와?", "ko")
    monkeypatch.setattr(app, "announce", lambda _, text: told.append(text))
    if fails:
        pet.brain.failed.emit("연결이 끊겼어.")
        assert pet.bubble.text == f"연결이 끊겼어.{line}"
    else:
        pet.brain.answered.emit("맑대!")
        pet._unsaid = 1
        pet.voice.event.emit("started", None)
        assert pet.bubble.text == f"맑대!{line}"
        pet.voice.event.emit("finished", None)
        assert told == [line.strip()]
    assert pet.bubble._hide.interval() >= app.REMINDER_SECONDS * 1000
    finish(pet._listen_again)
    pet.ears.heard.emit("고마워", "ko")
    pet.brain.answered.emit("응!")
    assert pet._memo == ""  # Only once.


def test_what_was_cut_off_by_the_name_is_read_when_the_pet_falls_asleep(pet, monkeypatch):
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    line = pet._memo.strip()
    interrupt(pet, "모모야")
    told = []
    monkeypatch.setattr(app, "announce", lambda _, text: told.append(text))
    pet._fall_asleep()
    assert told[0] == line
    pet.ears.heard.emit("모모야, 안녕", "ko")
    pet.brain.answered.emit("안녕!")
    assert pet._memo == ""


def test_a_screen_reader_does_not_interrupt_while_it_reads_the_search_words(story, monkeypatch):
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    interrupt(story, "그거 말고 내일 날씨 알려 줘")
    story.brain.searching.emit("내일 날씨")
    story.brain.answered.emit("맑대!")
    asked = len(story.brain.asked)
    interrupt(story, "내일 날씨")
    assert len(story.brain.asked) == asked
    story._read_until = 0.0
    interrupt(story, "그럼 모레는?")
    assert len(story.brain.asked) == asked + 1


def test_an_older_note_does_not_come_back(pet):
    say(pet, "모모야, 우유 사라고 적어 줘", Wishes("우유"))
    pet.ears.heard.emit("고마워, 이제 됐어", "ko")
    pet.brain.had_enough.emit()
    assert not pet.bubble.isVisible()


def test_nothing_is_heard_after_the_talk_while_a_screen_reader_reads(story, monkeypatch):
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    assert not story.ears.covered
    story.voice.event.emit("finished", None)
    assert story.ears.covered
    finish(story._listen_again)
    assert not story.ears.covered


def test_nothing_is_heard_while_the_pet_talks_with_listening_off(story):
    story._listening.trigger()
    assert story.ears.covered
    asked = len(story.brain.asked)
    interrupt(story, "그만해")
    assert len(story.brain.asked) == asked


def test_an_answer_can_be_stopped_before_its_first_sound(pet):
    pet.ears.heard.emit("모모야, 이거 찾아봐 줘", "ko")
    pet.brain.searching.emit("날씨")
    pet.brain.answered.emit("내일은 맑대!")
    click(pet)
    assert pet.voice.said == [app.SEARCH["ko"], "내일은 맑대!", app.HUSH]
    pet.voice.event.emit("finished", None)
    assert not pet._listen_again.isActive()
    pet.voice.event.emit("started", None)  # The voice said so just before it was stopped.
    assert not pet.bubble.isVisible()
    pet.voice.event.emit("finished", None)
    assert not pet.bubble.isVisible()
    finish(pet._listen_again)
    assert pet.state == "open"


def test_stopping_shows_nothing_when_the_voice_breaks_then(pet):
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    pet.brain.answered.emit("너 기다렸지!")
    click(pet)
    pet.voice.event.emit("failed", "그래픽 메모리가 부족합니다.")
    assert not pet.bubble.isVisible()
    finish(pet._listen_again)
    assert pet.state == "open"


def test_a_click_means_nothing_while_the_pet_says_nothing(pet):
    shown = pet.bubble.text
    click(pet)
    assert pet.state == "idle" and pet.bubble.isVisible() and pet.bubble.text == shown
    assert not pet._stop_saying.isEnabled()
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    click(pet)
    assert pet.state == "thinking" and pet.bubble.isVisible()
    assert not pet._stop_saying.isEnabled()
    pet.brain.answered.emit("너 기다렸지!")
    assert pet._stop_saying.isEnabled()
    pet.voice.event.emit("started", None)
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    click(pet)
    assert pet.state == "open" and pet.bubble.isVisible()  # The answer can still be read.
    assert not pet._stop_saying.isEnabled()
    assert pet.voice.said == ["너 기다렸지!"]


def test_without_a_voice_stopping_only_hides_the_answer(pet):
    pet.voice.event.emit("failed", "")
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    pet.brain.answered.emit("너 기다렸지!")
    click(pet)
    assert not pet.bubble.isVisible()
    assert pet.voice.said == []
    finish(pet._listen_again)
    assert pet.state == "open"


@pytest.mark.parametrize("voice", [True, False])
def test_stopping_still_shows_what_the_pet_did(pet, voice):
    if not voice:
        pet.voice.event.emit("failed", "")
    pet.ears.heard.emit("모모야, 우유 사라고 적어 줘", "ko")
    pet.brain.wished.emit("응, 우유 말이지! 우유는…", Wishes("우유"))
    if voice:
        pet.voice.event.emit("started", None)
    click(pet)
    assert pet.bubble.isVisible() and pet.bubble.text == "메모: 우유"
    if voice:
        pet.voice.event.emit("finished", None)
    assert pet.bubble.isVisible() and pet.bubble.text == "메모: 우유"
    assert pet.bubble._hide.interval() == app.reading_seconds("메모: 우유") * 1000
    finish(pet._listen_again)
    assert pet.state == "open"


@pytest.mark.parametrize("voice", [True, False])
@pytest.mark.parametrize("memo", ["", "우유"])
def test_after_stopping_a_screen_reader_only_tells_what_the_pet_did(pet, monkeypatch, voice, memo):
    told = []
    if not voice:
        pet.voice.event.emit("failed", "")
    pet.ears.heard.emit("모모야, 우유 값 찾아서 적어 줘", "ko")
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    pet.brain.searching.emit("우유 값 " * 20)
    if voice:
        pet.voice.event.emit("finished", None)
    pet.brain.wished.emit("우유는 말이지… " * 30, Wishes(memo))
    for module in (app, pet_window):
        monkeypatch.setattr(module, "announce", lambda _, text: told.append(text))
    choose(pet)
    if voice:
        pet.voice.event.emit("finished", None)
    left = f"메모: {memo}" if memo else ""
    assert told == [left] * bool(memo)
    assert pet._listen_again.interval() == app.reading_seconds(left) * 1000
    assert not pet._stop_saying.isEnabled()
    finish(pet._listen_again)
    assert pet.state == "open"


def test_a_reply_without_words_is_not_taken_for_a_stop(pet):
    pet._reply("", "\n\n알림: 약 먹기")
    assert pet.voice.said == []
    assert pet.bubble.isVisible()
    finish(pet._listen_again)
    assert pet.state == "open"


def test_a_search_without_a_voice_is_only_shown(pet, monkeypatch):
    said = []
    monkeypatch.setattr(pet_window, "announce", lambda _, text: said.append(text))
    pet.voice.event.emit("failed", "")
    said.clear()
    pet.ears.heard.emit("모모야, 이거 찾아봐 줘", "ko")
    pet.brain.searching.emit("가" * 80)
    assert pet.voice.said == []
    assert said == [f"{app.SEARCHING['ko']}\n{'가' * 80}"]
    pet.brain.answered.emit("찾았어!")
    assert pet.bubble.text == "찾았어!"


def test_a_screen_reader_hears_what_goes_out_to_the_web(pet, monkeypatch):
    told = []
    monkeypatch.setattr(app, "announce", lambda _, text: told.append(text))
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    pet.ears.heard.emit("모모야, 이거 찾아봐 줘", "ko")
    pet.brain.searching.emit("가" * 80)
    pet.brain.searching.emit("나" * 80)
    assert told == ["가" * 80, "나" * 80]
    pet.brain.answered.emit("찾았어!")
    pet.voice.event.emit("finished", None)
    pet.voice.event.emit("finished", None)
    assert pet._listen_again.interval() > 20_000  # It still reads, and the pet must not answer that.


def test_a_search_that_fails_is_told_aloud(pet):
    pet.ears.heard.emit("모모야, 이거 찾아봐 줘", "ko")
    pet.brain.searching.emit("이거")
    pet.brain.failed.emit("대답이 너무 오래 걸려.")
    assert pet.voice.said == [app.SEARCH["ko"], app.SEARCH_FAILED["ko"]]
    pet.voice.event.emit("finished", None)
    assert not pet._listen_again.isActive()  # "찾아볼게!" ended, and the bad news comes next.
    pet.voice.event.emit("started", None)
    assert pet.bubble.text == f"{app.SEARCH_FAILED['ko']}\n\n대답이 너무 오래 걸려."
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "open"


def test_a_voice_that_fails_during_a_search_does_not_block_the_next_answer(pet):
    pet.ears.heard.emit("모모야, 이거 찾아봐 줘", "ko")
    pet.brain.searching.emit("이거")
    pet.voice.event.emit("failed", "")
    pet.voice.event.emit("ready", None)
    pet.brain.answered.emit("찾았어!")
    pet.voice.event.emit("finished", None)
    assert pet._listen_again.isActive()


def test_a_search_that_fails_ends_the_sign(pet):
    pet.voice.event.emit("failed", "")
    pet.ears.heard.emit("모모야, 이거 찾아봐 줘", "ko")
    pet.brain.searching.emit("이거")
    pet.brain.failed.emit("대답이 너무 오래 걸려.")
    finish(pet._listen_again)
    assert pet.window.accessibleDescription() == "듣는 중"
    pet.brain.searching.emit("늦은 검색")
    assert pet.window.accessibleDescription() == "듣는 중"


def test_ending_the_view_leaves_the_sign_of_the_search(pet, screen):
    pet.ears.heard.emit("모모야, 화면 봐 줘. 이 오류 찾아봐 줘", "ko")
    pet.brain.searching.emit("오류 코드")
    pet._stop_looking.trigger()
    assert pet.bubble.text.endswith("오류 코드")
    assert pet.window.accessibleDescription() == "웹에서 찾아보는 중"


def test_the_menu_opens_the_memos(pet, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(app.memos.os, "startfile", opened.append)
    (show,) = (action for action in pet.menu.actions() if action.text() == "메모 보기")
    show.trigger()
    assert opened == [tmp_path / "memos"] and opened[0].is_dir()


@pytest.fixture
def screen(pet, monkeypatch):
    """Pictures of the screen, numbered in the order they are taken."""
    taken = []

    def picture(monitor):
        taken.append(f"picture {len(taken) + 1}" + f" of monitor {monitor + 1}" * (monitor > 0))
        return taken[-1]

    monkeypatch.setattr(app.eyes, "picture", picture)
    return taken


def answer(pet):
    pet.brain.answered.emit("응, 봤어.")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)


def watching_sign(pet):
    return "화면 보기 켜짐" in pet.window.accessibleDescription() and "화면 보기" in pet.tray.toolTip()


def test_the_pet_never_looks_at_the_screen_unasked(pet, screen):
    pet.ears.heard.emit("화면 좀 봐 줘", "ko")  # Not a call.
    pet.ears.heard.emit("모모야, 오늘 며칠이야?", "ko")
    assert screen == []
    assert pet.brain.pictures == [None]
    assert not watching_sign(pet)


def test_the_pet_looks_when_asked_and_until_the_conversation_ends(pet, screen):
    pet.ears.heard.emit("모모야, 화면 좀 봐 줘", "ko")
    assert pet.brain.pictures == ["picture 1"]
    assert watching_sign(pet)
    assert pet.window._mood == "looking"
    assert pet.bubble.text == app.LOOKING["ko"]
    answer(pet)
    assert watching_sign(pet)
    pet.ears.heard.emit("그럼 이건 뭐야?", "ko")
    assert pet.brain.pictures == ["picture 1", "picture 2"]
    answer(pet)
    finish(pet._talk_on)
    assert pet.state == "idle"
    assert not watching_sign(pet)
    pet.ears.heard.emit("모모야, 이건 뭐야?", "ko")
    assert pet.brain.pictures[-1] is None
    assert len(screen) == 2


def test_claude_can_ask_to_see_the_screen(pet, screen):
    pet.ears.heard.emit("모모야, 이거 왜 안 되지?", "ko")
    assert pet.brain.pictures == [None] and pet.brain.may_look == [True]
    assert not watching_sign(pet)
    pet.brain.wants_to_look.emit(0)
    assert pet.brain.shown == ["picture 1"]
    assert watching_sign(pet)
    assert pet.window._mood == "looking"
    assert pet.bubble.text == app.LOOKING["ko"]
    answer(pet)
    pet.ears.heard.emit("그럼 이건?", "ko")
    assert pet.brain.pictures[-1] == "picture 2" and not pet.brain.may_look[-1]
    assert not any(pet.brain.monitors)  # With only one there is nothing to choose.
    answer(pet)
    finish(pet._talk_on)
    assert not watching_sign(pet)


def test_the_pet_looks_at_the_main_monitor_and_claude_can_ask_for_another(pet, screen, monkeypatch):
    plug_in(monkeypatch, (0, 0), (2560, 0))
    pet.ears.heard.emit("모모, 화면 봐 줘. 영상 제목이 뭐야?", "ko")
    assert (pet.brain.pictures, pet.brain.may_look) == (["picture 1"], [True])
    assert pet.brain.monitors == ["1번 메인, 2번 오른쪽, 그림은 1번"]
    assert pet.bubble.text == app.LOOKING["ko"]
    pet.brain.wants_to_look.emit(2)
    assert (pet.brain.shown, pet.brain.may_look[-1]) == (["picture 2 of monitor 2"], False)  # It saw both.
    assert pet.brain.monitors[-1] == "1번 메인, 2번 오른쪽, 그림은 2번"
    assert pet.bubble.text == "오른쪽 모니터를 보고 있어…"
    answer(pet)
    pet.ears.heard.emit("じゃあ、これは？", "ja")  # It keeps looking where the conversation is.
    assert (pet.brain.pictures[-1], pet.brain.may_look[-1]) == ("picture 3 of monitor 2", True)
    assert pet.bubble.text == "右のモニターを見てるよ…"
    pet.brain.wants_to_look.emit(0)
    assert pet.brain.shown[-1] == "picture 4"
    answer(pet)
    pet.ears.heard.emit("옆 화면 봐 줘", "ko")
    pet.brain.wants_to_look.emit(2)
    answer(pet)
    finish(pet._talk_on)
    pet.ears.heard.emit("모모, 화면 봐 줘", "ko")
    assert pet.brain.pictures[-1] == "picture 6"


def test_no_other_monitor_is_sent_when_the_user_names_one(pet, screen, monkeypatch):
    plug_in(monkeypatch, (0, 0), (-2560, 0), (2560, 0))
    pet.ears.heard.emit("모모, 오른쪽 화면 봐 줘", "ko")
    assert (screen, pet.brain.pictures, pet.brain.may_look) == ([], [None], [True])
    assert pet.brain.monitors == ["1번 메인, 2번 왼쪽, 3번 오른쪽"]
    pet.brain.wants_to_look.emit(3)
    assert (screen, pet.brain.may_look[-1]) == (["picture 1 of monitor 3"], True)
    pet.brain.wants_to_look.emit(3)  # It has this picture already.
    assert (len(screen), pet.brain.shown[-1]) == (1, None)


def test_the_only_monitor_is_seen_at_once_whatever_it_is_called(pet, screen):
    pet.ears.heard.emit("모모, 옆 화면 봐 줘", "ko")
    assert pet.brain.pictures == ["picture 1"]


@pytest.mark.parametrize("number", [0, 1, 3, 99])
def test_a_monitor_that_is_not_there_is_the_main_one(pet, screen, monkeypatch, number):
    plug_in(monkeypatch, (0, 0), (0, 1440))
    pet.ears.heard.emit("모모, 이거 왜 안 되지?", "ko")
    pet.brain.wants_to_look.emit(number)
    assert screen == ["picture 1"]


def test_a_monitor_can_be_unplugged_while_the_pet_looks_at_it(pet, screen, monkeypatch):
    plug_in(monkeypatch, (0, 0), (0, 1440))
    pet.ears.heard.emit("모모, 이거 왜 안 되지?", "ko")
    pet.brain.wants_to_look.emit(2)
    assert pet.bubble.text == "아래쪽 모니터를 보고 있어…"
    answer(pet)
    plug_in(monkeypatch, (0, 0))
    pet.ears.heard.emit("그럼 이건?", "ko")
    assert (pet.brain.pictures[-1], pet.brain.monitors[-1]) == ("picture 2", "")
    assert pet.bubble.text == app.LOOKING["ko"]


def test_the_pet_never_moves_on_to_a_monitor_nobody_chose(pet, screen, monkeypatch):
    plug_in(monkeypatch, (0, 0), (-2560, 0), (2560, 0))
    pet.ears.heard.emit("모모, 이거 왜 안 되지?", "ko")
    pet.brain.wants_to_look.emit(2)
    answer(pet)
    plug_in(monkeypatch, (0, 0), (2560, 0))  # Now the right one is the second.
    pet.ears.heard.emit("그럼 이건?", "ko")
    assert pet.brain.pictures[-1] == "picture 2"


def test_nothing_is_shown_for_the_words_that_say_no(pet, screen, monkeypatch):
    plug_in(monkeypatch, (0, 0), (2560, 0))
    pet.ears.heard.emit("모모, 화면 보지 말고 말해 줘", "ko")
    pet.brain.wants_to_look.emit(2)
    assert (screen, pet.brain.may_look, pet.brain.shown) == ([], [False], [None])


def test_after_a_no_claude_finds_out_when_the_pet_may_look_again(pet, screen):
    pet.ears.heard.emit("모모야, 이제 화면 보지 마", "ko")
    answer(pet)
    pet.ears.heard.emit("오늘 뭐 먹지?", "ko")
    answer(pet)
    pet.ears.heard.emit("이제 괜찮아. 이거 왜 안 되지?", "ko")
    assert pet.brain.pictures == [None] * 3 and not watching_sign(pet)
    pet.brain.wants_to_look.emit(0)
    assert pet.brain.shown == ["picture 1"] and watching_sign(pet)
    answer(pet)
    pet.ears.heard.emit("그럼 이건?", "ko")
    assert pet.brain.told_not_to_look == [True, True, True, False]


@pytest.mark.parametrize("how", ["words", "sleep"])
def test_a_no_ends(pet, screen, how):
    pet.ears.heard.emit("모모야, 이제 화면 보지 마", "ko")
    answer(pet)
    if how == "words":  # These need no answer from Claude.
        pet.ears.heard.emit("화면 봐 줘", "ko")
        assert pet.brain.pictures[-1] == "picture 1"
    else:
        finish(pet._talk_on)
        pet.ears.heard.emit("모모야, 이건 왜 그래?", "ko")
    assert pet.brain.told_not_to_look == [True, False]


def test_claude_understands_that_the_pet_should_not_look(pet, screen):
    pet.ears.heard.emit("모모야, 화면 봐 줘", "ko")
    pet.brain.wished.emit("응!", Wishes(stop_looking=True))
    assert not watching_sign(pet)
    pet.voice.event.emit("started", None)
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    pet.ears.heard.emit("그럼 이건?", "ko")
    assert pet.brain.pictures == ["picture 1", None] and pet.brain.told_not_to_look == [False, True]


@pytest.mark.parametrize("before", ["settings", "listening off and on"])
def test_what_happens_while_it_sleeps_is_not_a_no(pet, before):
    if before == "settings":
        pet._open_settings()
        pet.settings.close()
    else:
        pet._listening.trigger()
        pet._listening.trigger()
        pet.ears.ready.emit()
    pet.ears.heard.emit("모모야, 이거 왜 안 되지?", "ko")
    assert (pet.brain.may_look, pet.brain.told_not_to_look) == ([True], [False])


def test_other_words_do_not_end_a_no(pet, screen):
    popup = "이 팝업 그만 뜨게 하려면 어떻게 해?"  # Not a no itself, but it closes the eyes.
    for text in ("모모야, 화면 보지 마", popup, "화면 봐 줘", popup):
        pet.ears.heard.emit(text, "ko")
        answer(pet)
    assert pet.brain.may_look == [False, True, False, True]  # It has seen the only monitor.
    assert pet.brain.told_not_to_look == [True, True, False, False]


def test_stopping_from_the_menu_also_holds_for_the_next_sentence(pet, screen):
    pet.ears.heard.emit("모모야, 화면 봐 줘", "ko")
    pet._stop_looking.trigger()
    pet.brain.wants_to_look.emit(0)
    assert pet.brain.shown == [None]
    answer(pet)
    pet.ears.heard.emit("그럼 이건?", "ko")
    assert pet.brain.told_not_to_look == [False, True]
    assert not watching_sign(pet)


@pytest.mark.parametrize(
    "text",
    [
        "이 팝업 그만 뜨게 하려면 어떻게 해?",
        "글씨가 작아서 읽지 못하겠어. 뭐라고 쓴 거야?",
        "이거 보면 안 되는 메일이야?",
    ],
)
def test_words_that_only_look_like_a_no_do_not_blind_claude(pet, text):
    pet.ears.heard.emit(f"모모야, {text}", "ko")
    assert pet.brain.may_look == [True]


@pytest.mark.parametrize("ending", ["listening off", "settings", "no picture"])
def test_the_screen_stays_unseen_when_the_pet_may_not_look_any_more(pet, screen, monkeypatch, ending):
    pet.ears.heard.emit("모모야, 이거 왜 안 되지?", "ko")
    if ending == "listening off":
        pet._listening.trigger()
    elif ending == "settings":
        pet._open_settings()
    else:
        monkeypatch.setattr(app.eyes, "picture", lambda _: None)
    pet.brain.wants_to_look.emit(0)
    assert pet.brain.shown == [None]  # Claude still has to answer.
    assert screen == []
    assert not watching_sign(pet)


def test_the_pet_stops_looking_when_told(pet, screen):
    pet.ears.heard.emit("모모야, 화면 좀 봐 줘", "ko")
    answer(pet)
    pet.ears.heard.emit("이제 화면 보지 마", "ko")
    assert not watching_sign(pet)
    assert pet.window._mood == "thinking"
    assert pet.brain.pictures == ["picture 1", None]


@pytest.mark.parametrize("ending", ["turned off", "failed"])
def test_the_eyes_close_when_the_conversation_breaks_off(pet, screen, ending):
    pet.ears.heard.emit("모모야, 화면 좀 봐 줘", "ko")
    if ending == "failed":
        pet.brain.failed.emit("연결이 끊겼어.")
    else:
        pet._listening.trigger()
    assert not watching_sign(pet)


def test_a_screen_that_cannot_be_read_is_not_shown_as_watched(pet, monkeypatch):
    monkeypatch.setattr(app.eyes, "picture", lambda _: None)
    pet.ears.heard.emit("모모야, 화면 좀 봐 줘", "ko")
    assert pet.brain.pictures == [None]
    assert not watching_sign(pet)


def test_the_menu_ends_looking_without_a_word(pet, screen, monkeypatch):
    said = []
    monkeypatch.setattr(pet_window, "announce", lambda _, text: said.append(text))
    assert not pet._stop_looking.isEnabled()
    pet.ears.heard.emit("모모야, 화면 좀 봐 줘", "ko")
    answer(pet)
    said.clear()
    pet._stop_looking.trigger()
    assert said == ["화면 보기 꺼짐"]  # Only the sign disappears, and not everybody sees it.
    assert not watching_sign(pet)
    assert not pet._stop_looking.isEnabled()
    assert pet.state == "idle"  # Otherwise it would answer the screen reader.
    pet._rest("시험")
    assert len(said) == 1


@pytest.mark.parametrize("closed_by", ["menu", "settings"])
def test_a_sentence_that_comes_late_is_not_answered(pet, screen, closed_by):
    if closed_by == "menu":
        pet._listening.trigger()
    else:
        pet._open_settings()
    pet.ears.heard.emit("모모야, 화면 좀 봐 줘", "ko")
    assert screen == []
    assert pet.brain.asked == []


def test_a_picture_that_waits_is_dropped_when_looking_ends(pet, screen):
    pet.ears.heard.emit("모모야, 화면 좀 봐 줘", "ko")
    dropped = pet.brain.forgotten
    pet._stop_looking.trigger()
    assert pet.brain.forgotten == dropped + 1
    assert pet.bubble.text == "…"


def test_a_new_name_from_the_settings(pet):
    settings.choose_name("ko", "초코")
    settings.choose_name("ja", "チョコ")
    pet._on_settings_closed({})
    assert pet.ears.names == ["모모", "초코"]
    assert pet.window.windowTitle() == pet.window.accessibleName() == pet.tray.toolTip() == "초코"
    assert (pet.brain.names["ko"], pet.brain.started) == ("초코", 2)
    pet.ears.ready.emit()
    pet._on_settings_gone()
    assert "'초코' 하고 불러 줘" in pet.bubble.text
    pet.ears.heard.emit("모모, 뭐 해?", "ko")
    assert pet.brain.asked == []
    pet.ears.heard.emit("초코, 뭐 해?", "ko")
    assert pet.brain.asked == ["초코, 뭐 해?"]


def test_how_to_call_it_in_japanese(pet):
    settings.choose_name("ja", "チョコ")
    settings.choose_language("ja")
    pet._on_settings_closed({})
    pet.ears.language = "ja"
    pet.ears.ready.emit()
    pet._on_settings_gone()
    assert "'チョコちゃん' 하고 불러 줘" in pet.bubble.text


def test_a_name_that_was_not_kept_is_told_after_the_window_is_gone(pet):
    pet._open_settings()
    pet.settings._names["ko"].setText("초")
    pet.settings._names["ja"].setText("チョコ")
    pet.settings.close()
    pet.ears.ready.emit()
    pet._on_settings_gone()
    assert "이름을 바꾸지 못했어. 한국어 이름은 한글 2~6글자" in pet.bubble.text
    assert pet.ears.names == ["모모", "모모"]  # The other name is new.
    assert is_call("チョコ、おはよう。")


def test_a_name_that_was_not_kept_does_not_cover_an_answer(pet, monkeypatch):
    told = []
    monkeypatch.setattr(pet.tray, "showMessage", lambda title, text: told.append(text))
    pet.ears.heard.emit("모모, 뭐 해?", "ko")
    pet.brain.answered.emit("응, 봤어.")
    pet.voice.event.emit("started", None)
    pet._on_settings_closed({"ko": "한국어 이름은 한글 2~6글자로 적어 주세요."})
    assert pet.bubble.text == "응, 봤어."
    assert told == ["이름을 바꾸지 못했어. 한국어 이름은 한글 2~6글자로 적어 주세요."]


def test_the_same_names_change_nothing(pet):
    pet._open_settings()
    pet.settings.close()
    assert (pet.ears.names, pet.brain.started) == (["모모"], 1)


def test_a_new_name_does_not_lose_an_answer(pet):
    pet.ears.heard.emit("모모, 뭐 해?", "ko")
    settings.choose_name("ko", "초코")
    pet._on_settings_closed({})
    assert (pet.brain.names["ko"], pet.brain.started) == ("초코", 1)
    answer(pet)
    assert pet.voice.said
    assert pet.brain.started == 2  # Only a new conversation knows the new name.
    pet.ears.heard.emit("초코, 네 이름이 뭐야?", "ko")
    answer(pet)
    assert pet.brain.started == 2


def test_a_new_name_is_not_applied_twice_after_a_sign_in_problem(pet):
    pet.ears.heard.emit("모모, 뭐 해?", "ko")
    settings.choose_name("ko", "초코")
    pet._on_settings_closed({})
    pet.brain.locked_out.emit("로그인되어 있지 않아.")
    pet.ears.heard.emit("초코, 뭐 해?", "ko")
    answer(pet)
    assert pet.brain.started == 1  # The answer is already from a conversation with the new name.


@pytest.mark.parametrize("own_key", [True, False])
def test_another_account_answers_from_the_next_conversation_on(pet, own_key):
    settings.turn("api_key", not own_key)
    pet._on_settings_closed({})
    started = pet.brain.started
    pet._on_settings_closed({})
    assert pet.brain.started == started  # Nothing changed.
    settings.turn("api_key", own_key)
    pet._on_settings_closed({})
    assert pet.brain.started == started + 1


@pytest.mark.parametrize("while_it", ["thinks", "talks"])
def test_another_account_does_not_cut_an_answer_off(pet, while_it):
    pet.ears.heard.emit("모모, 뭐 해?", "ko")
    if while_it == "talks":
        pet.brain.answered.emit("그림 그려!")
        pet.voice.event.emit("started", None)
    settings.turn("api_key", True)
    pet._on_settings_closed({})
    assert pet.brain.started == 1
    if while_it == "thinks":
        pet.brain.answered.emit("그림 그려!")
        pet.voice.event.emit("started", None)
    assert pet.brain.started == 1 and pet.bubble.text == "그림 그려!"
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.brain.started == 2 and pet.brain.own_key


def test_the_account_that_answers_counts_and_not_the_last_choice(pet):
    settings.turn("api_key", True)
    pet._forget.timeout.emit()  # Ten minutes pass while the settings are open.
    settings.turn("api_key", False)
    pet._on_settings_closed({})
    assert not pet.brain.own_key


def test_a_problem_with_one_account_is_not_told_about_the_other(pet):
    settings.turn("api_key", True)
    pet._on_settings_closed({})
    pet.brain.locked_out.emit(claude_code.NO_KEY)
    assert pet.bubble.text == claude_code.NO_KEY
    settings.turn("api_key", False)
    pet._on_settings_closed({})
    pet._ears_news_waits = True
    pet._on_settings_gone()
    assert claude_code.NO_KEY not in pet.bubble.text


def test_the_way_to_call_has_one_chan(new_pet):
    new_pet._names["ja"] = "桜ちゃん"
    new_pet.ears.language = "ja"
    assert new_pet._how_to_call() == "桜ちゃん"


def test_the_new_name_also_works_while_not_listening(pet):
    pet._listening.trigger()
    settings.choose_name("ko", "초코")
    pet._on_settings_closed({})
    assert pet.ears.names == ["모모"]
    pet._listening.trigger()
    assert pet.ears.names == ["모모", "초코"]


def test_a_stored_name_is_used_from_the_start(new_pet):
    settings.choose_name("ko", "초코")
    pet = app.Pet()
    assert pet.window.windowTitle() == pet.brain.names["ko"] == "초코"
    assert is_call("초코, 뭐 해?")


def reminder(about="약 먹기", say="약 먹자!", minutes=60, repeat=""):
    at = datetime.now() + timedelta(minutes=minutes)
    return Reminder(about, say, at, repeat, at)


def set_reminder(pet, *args, **more):
    ((added,), _) = pet.reminders.apply(Plan(add=[reminder(*args, **more)]))
    return added


@pytest.fixture
def notes(pet, monkeypatch):
    """What Windows shows apart from the pet."""
    notes = []
    monkeypatch.setattr(pet.tray, "showMessage", lambda title, text: notes.append((title, text)))
    return notes


def test_a_reminder_is_set_before_the_pet_says_so(pet):
    pet.ears.heard.emit("모모, 한 시간 뒤에 약 먹으라고 알려 줘", "ko")
    assert pet.brain.reminders == [("없음", "")]
    pet.brain.wished.emit("응, 알려 줄게!", Wishes(plan=Plan(add=[reminder()])))
    (added,) = pet.reminders.all()
    assert pet.voice.said == ["응, 알려 줄게!"]
    pet.voice.event.emit("started", None)
    assert pet.bubble.text == f"응, 알려 줄게!\n\n알림: 약 먹기 — {describe(added)}"


def test_a_reminder_is_changed_and_a_memo_kept_in_one_answer(pet, tmp_path):
    old = set_reminder(pet)
    pet.ears.heard.emit("モモちゃん、薬を二時間後にして、メモもして", "ja")
    assert pet.brain.reminders == [(pet.reminders.for_claude(), "")]
    plan = Plan(add=[reminder("薬", minutes=120)], remove={old.id})
    pet.brain.wished.emit("うん！", Wishes("薬", plan))
    (new,) = pet.reminders.all()
    assert pet._memo.strip().split("\n\n") == [
        f"消したお知らせ: 약 먹기 — {describe(old, 'ja')}",
        f"お知らせ: 薬 — {describe(new, 'ja')}",
        "メモ: 薬",
    ]
    assert len(list((tmp_path / "memos").iterdir())) == 1


@pytest.mark.parametrize("problem", ["past", "unclear", "unknown", "unsaved"])
def test_the_pet_never_promises_a_reminder_it_did_not_set(pet, problem, monkeypatch):
    plan = Plan(add=[reminder()], problem="" if problem in ("unknown", "unsaved") else problem)
    if problem == "unknown":
        plan.remove = {9}
    if problem == "unsaved":
        monkeypatch.setattr(pet.reminders, "_save", lambda _: (_ for _ in ()).throw(OSError(28, "꽉 참")))
    pet.ears.heard.emit("모모, 알려 줘", "ko")
    pet.brain.wished.emit("응, 알려 줄게!", Wishes(plan=plan))
    assert pet.voice.said == [app.REMINDER_PROBLEMS[problem]["ko"]]
    assert pet._memo == ("\n\n저장 안 된 이유: 꽉 참" if problem == "unsaved" else "")
    assert pet.reminders.all() == []


def test_a_long_list_of_reminders_is_cut_short(pet):
    plan = Plan(add=[reminder(f"{number}번째") for number in range(7)])
    pet.ears.heard.emit("모모, 알려 줘", "ko")
    pet.brain.wished.emit("응!", Wishes(plan=plan))
    lines = pet._memo.strip().splitlines()
    assert (len(lines), lines[-1]) == (app.LIST_LINES + 1, "… 그 밖에 2개")


def test_all_that_is_deleted_is_shown(pet):
    """The user can look up what there is, but not what was there."""
    pet.reminders.apply(Plan(add=[reminder(f"{number}번째") for number in range(7)]))
    pet.ears.heard.emit("모모, 알림 다 지워 줘", "ko")
    pet.brain.wished.emit("응!", Wishes(plan=Plan(remove={one.id for one in pet.reminders.all()})))
    assert pet.reminders.all() == [] and all(f"{number}번째" in pet._memo for number in range(7))


def test_the_pet_speaks_up_when_it_is_time(pet, notes):
    pet._look_for_reminders()
    due = set_reminder(pet, minutes=0)
    assert pet.state == "idle"
    pet._look_for_reminders()
    assert pet.voice.said == ["약 먹자!"]
    assert pet._memo == f"\n\n알림: 약 먹기 — {describe(due)}"
    assert notes == [("모모: 알림", "약 먹기")]
    pet._look_for_reminders()
    assert len(notes) == 1
    pet.voice.event.emit("started", None)
    pet.voice.event.emit("finished", None)
    assert 59_000 < pet.bubble._hide.remainingTime() <= 60_000  # The user may be away for a moment.
    finish(pet._listen_again)
    pet.ears.heard.emit("십 분 뒤에 다시 알려 줘", "ko")  # Without the name.
    pet.brain.failed.emit("다시 말해 줄래?")
    finish(pet._listen_again)
    pet.ears.heard.emit("십 분 뒤에 다시 알려 줘", "ko")
    pet.brain.answered.emit("응!")
    pet.voice.event.emit("started", None)
    pet.voice.event.emit("finished", None)
    assert pet.bubble._hide.remainingTime() <= 8000
    finish(pet._listen_again)
    pet.ears.heard.emit("고마워", "ko")
    assert pet.brain.reminders == [("없음", "약 먹기")] * 2 + [("없음", "")]


def test_a_reminder_is_not_just_told_any_more_after_a_while(pet, notes):
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    finish(pet._talk_on)
    finish(pet._forget_reminded)
    pet.ears.heard.emit("모모, 안녕", "ko")
    assert pet.brain.reminders == [("없음", "")]


@pytest.mark.parametrize("wishes", [Wishes("약"), Wishes(plan=Plan(problem="unclear")), Wishes(sleep=True)])
def test_a_reminder_is_told_to_claude_only_once(pet, notes, wishes):
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    for _ in range(2):
        pet.voice.event.emit("finished", None)
        finish(pet._listen_again)
        pet.ears.heard.emit("모모, 다시 알려 줘", "ko")
        pet.brain.wished.emit("응!", wishes)
    assert pet.brain.reminders == [("없음", "약 먹기"), ("없음", "")]


def test_a_reminder_does_not_keep_an_old_conversation(pet, notes):
    def remind():
        set_reminder(pet, minutes=0)
        pet._look_for_reminders()
        pet.voice.event.emit("finished", None)
        finish(pet._listen_again)
        assert pet.state == "open"

    remind()
    assert not pet._forget.isActive()  # There is no conversation, so the pet may still speak first.
    pet.ears.heard.emit("뭐 해?", "ko")
    pet.brain.answered.emit("놀아!")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet._forget.isActive()
    pet._forget.start(60_000)
    remind()
    assert pet._forget.remainingTime() <= 60_000
    started = pet.brain.started
    finish(pet._forget)
    assert pet.brain.started == started + 1


def test_after_a_reminder_the_time_to_forget_starts_again_with_the_next_talk(pet, notes):
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    finish(pet._talk_on)
    pet._on_moment(CAME_BACK)
    assert pet.state == "idle"  # The reminder can still be read.
    pet.bubble.hide()
    pet._on_moment(CAME_BACK)
    pet.brain.answered.emit("왔어?")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet._forget.isActive()


def test_a_reminder_does_not_interrupt(pet, notes):
    set_reminder(pet, minutes=0)

    def is_quiet():
        pet._look_for_reminders()
        return notes == []

    pet.ears.speaking.emit()
    pet.ears.heard.emit("모모", "ko")
    assert is_quiet()  # The rest of the sentence may follow.
    finish(pet._greet)
    assert is_quiet()
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    pet.ears.speaking.emit()
    assert is_quiet()
    pet.ears.heard.emit("오늘 뭐 했어?", "ko")
    assert is_quiet()
    pet.brain.answered.emit("놀았어!")
    assert is_quiet()
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "open"
    assert not is_quiet()
    assert pet.voice.said[-1] == "약 먹자!"


def test_talk_that_is_not_for_the_pet_does_not_hold_a_reminder_back(pet, notes):
    pet.ears.speaking.emit()  # A video, for example.
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert len(notes) == 1


def test_a_noise_does_not_hold_a_reminder_back(pet, notes):
    pet.ears.heard.emit("모모", "ko")
    finish(pet._greet)
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    set_reminder(pet, minutes=0)
    pet.ears.speaking.emit()
    pet.ears.quiet.emit()
    pet._look_for_reminders()
    assert len(notes) == 1


def test_what_was_missed_is_told_late(pet, notes):
    set_reminder(pet, "빨래", "빨래 꺼내자!", minutes=-120)
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert pet.voice.said == ["약 먹자! 늦었지만 알려 줄게. 빨래 꺼내자!"]
    set_reminder(pet, "薬", "薬の時間だよ！", minutes=-120)
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    pet._look_for_reminders()
    assert pet.voice.said[-1] == "遅くなったけど、お知らせだよ。 薬の時間だよ！"


def test_a_reminder_is_told_aloud_beside_a_screen_reader(pet, notes, monkeypatch):
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert pet.voice.said == ["약 먹자!"]  # It may not read the bubble while another program is in use.


def test_a_reminder_waits_until_the_pet_can_hear_the_answer(new_pet):
    set_reminder(new_pet, minutes=0)
    new_pet.voice.event.emit("ready", None)
    new_pet._look_for_reminders()
    assert new_pet.voice.said == []
    new_pet.ears.ready.emit()
    new_pet._look_for_reminders()
    assert new_pet.voice.said == ["약 먹자!"]


@pytest.mark.parametrize("without", ["voice", "ears"])
def test_a_reminder_does_not_wait_for_what_will_not_come(new_pet, without):
    if without == "voice":
        new_pet.ears.ready.emit()
        new_pet.voice.event.emit("failed", "그래픽 메모리가 부족합니다.")
    else:
        new_pet._listening.trigger()
        new_pet.voice.event.emit("ready", None)
    set_reminder(new_pet, minutes=0)
    new_pet._look_for_reminders()
    assert new_pet.reminders.all() == []


def test_a_reminder_waits_for_the_voice_but_not_forever(new_pet, monkeypatch):
    new_pet.ears.ready.emit()
    shown = []
    monkeypatch.setattr(new_pet.tray, "showMessage", lambda *note: shown.append(note))
    clock = [1000.0]
    monkeypatch.setattr(app.time, "monotonic", lambda: clock[0])
    set_reminder(new_pet, minutes=0)
    new_pet._look_for_reminders()
    clock[0] += app.REMINDER_WAIT_SECONDS - 1
    new_pet._look_for_reminders()
    assert shown == []
    clock[0] += 1
    new_pet._look_for_reminders()
    assert len(shown) == 1
    assert new_pet.bubble.text.startswith("약 먹자!\n\n알림: 약 먹기")
    assert 60_000 < new_pet.bubble._hide.remainingTime()


@pytest.mark.parametrize("rests", ["listening off", "settings open"])
def test_a_reminder_comes_while_the_pet_does_not_listen(pet, notes, rests):
    if rests == "listening off":
        pet._listening.trigger()
    else:
        pet._open_settings()
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert pet.voice.said == ["약 먹자!"]
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "idle"
    assert pet.ears.covered


def test_the_pet_tells_when_it_lost_its_reminders(new_pet):
    new_pet.reminders.lost = True
    new_pet.ears.ready.emit()
    new_pet.voice.event.emit("ready", None)
    assert new_pet.bubble.text.endswith("맞춰 둔 알림은 읽지 못했어. 다시 맞춰 줘.")


def test_windows_tells_that_the_reminders_are_lost_even_without_a_greeting(new_pet, monkeypatch):
    shown = []
    monkeypatch.setattr(new_pet.tray, "showMessage", lambda *note: shown.append(note))
    new_pet.start()
    assert shown == []
    new_pet.reminders.lost = True
    new_pet.start()
    assert shown == [("모모: 알림", app.RemindersWindow.LOST)]


def test_the_menu_shows_the_reminders(pet):
    (action,) = [action for action in pet.menu.actions() if action.text() == "알림 보기"]
    action.trigger()
    assert pet.reminder_list.isVisible()
    pet.reminder_list.close()


def learn(*texts, remove=(), problem=""):
    return Wishes(update=Update([Memory(text, date.today()) for text in texts], set(remove), problem))


def test_nothing_is_remembered_until_the_user_agrees(pet, monkeypatch):
    asked = []
    monkeypatch.setattr(app, "sure", lambda *about: asked.append(about))
    pet._remembering.trigger()
    assert asked == [("기억하기", app.MAY_REMEMBER, app.ABOUT_REMEMBERING, "기억 시작")]
    assert not (settings.is_on("remember") or pet._remembering.isChecked())
    pet.memories.apply(learn("차를 좋아한다").update)  # From before it was turned off.
    off = app.MEMORY_PROBLEMS["off"]["ko"]
    assert say(pet, "모모, 나 커피 끊었어. 기억해 줘", learn("커피를 끊었다")) == (off, "")
    assert pet.brain.memories == [""]
    assert pet.brain.remembers is False
    assert len(pet.memories.all()) == 1


def test_nothing_is_remembered_while_the_user_still_reads_what_it_means(pet, monkeypatch):
    pet.memories.apply(learn("차를 좋아한다").update)

    def talk_and_cancel(*_):
        pet.ears.heard.emit("모모, 나 커피 끊었어", "ko")
        pet.brain.wished.emit("대단해!", learn("커피를 끊었다"))
        return False

    monkeypatch.setattr(app, "sure", talk_and_cancel)
    pet._remembering.trigger()
    assert pet.brain.memories == [""]
    assert [memory.text for memory in pet.memories.all()] == ["차를 좋아한다"]


def test_what_is_over_is_deleted_even_while_remembering_is_off(pet):
    over = Memory("시험을 본다", date.today(), date.today() - timedelta(days=15))
    pet.memories.apply(Update([over]))
    assert pet._tidy.isActive()
    pet._tidy.timeout.emit()
    assert pet.memories._all == []


def test_the_pet_remembers_and_shows_what(pet):
    conversations = pet.brain.started
    pet._remembering.trigger()
    assert settings.is_on("remember")
    assert pet.bubble.text == app.REMEMBERING
    assert (pet.brain.remembers, pet.brain.started) == (True, conversations + 1)  # Only a new one learns.
    said = say(pet, "모모, 나 요즘 수채화 배워", learn("수채화를 배운다"))
    assert said == ("응!", "기억: 수채화를 배운다")
    changed = learn("수채화를 그만뒀다", remove=[1])
    said = say(pet, "水彩画やめたんだ", changed, "ja")
    assert said == ("응!", "覚えたこと: 수채화를 그만뒀다\n\n忘れたこと: 수채화를 배운다")
    assert say(pet, "그거 잊어 줘", learn(remove=[2])) == ("응!", "잊은 기억: 수채화를 그만뒀다")
    assert pet.brain.memories == ["없음", "1번 수채화를 배운다", "2번 수채화를 그만뒀다"]


def test_remembering_ends_at_once(pet, monkeypatch):
    pet._remembering.trigger()
    say(pet, "모모, 나 요즘 수채화 배워", learn("수채화를 배운다"))
    conversations = pet.brain.started
    pet.ears.heard.emit("아, 나 커피도 끊었어", "ko")
    pet._remembering.trigger()
    pet.brain.wished.emit("대단해!", learn("커피를 끊었다"))  # It was on its way already.
    assert pet.voice.said[-1] == app.MEMORY_PROBLEMS["off"]["ko"]
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.brain.started == conversations + 1  # The next conversation knows nothing about the user.
    assert pet.brain.remembers is False
    assert not settings.is_on("remember")
    assert len(pet.memories.all()) == 1  # Only the user removes them.


@pytest.mark.parametrize("problem", ["private", "unknown", "unsaved"])
def test_the_pet_never_claims_a_memory_it_did_not_keep(pet, problem, monkeypatch):
    pet._remembering.trigger()
    wish = learn("커피를 끊었다", problem=problem)
    if problem == "unknown":
        wish = learn(remove=[9])
    if problem == "unsaved":
        wish = learn("커피를 끊었다")
        monkeypatch.setattr(pet.memories, "_save", lambda _: (_ for _ in ()).throw(OSError(28, "꽉 참")))
    shown = "저장 안 된 이유: 꽉 참" if problem == "unsaved" else ""
    assert say(pet, "모모, 기억해 줘", wish) == (app.MEMORY_PROBLEMS[problem]["ko"], shown)
    assert pet.memories.all() == []
    wish.update.unasked = True  # Then the answer is more important.
    assert say(pet, "모모, 나 커피 끊었어", wish) == ("응!", shown)


@pytest.mark.parametrize("on", [True, False])
def test_the_pet_admits_that_it_could_not_switch_remembering(pet, monkeypatch, on):
    if not on:
        pet._remembering.trigger()
    monkeypatch.setattr(app.settings, "turn", lambda *_: (_ for _ in ()).throw(OSError(13, "읽기 전용")))
    pet._remembering.trigger()
    assert not pet._remembering.isChecked()
    assert pet.brain.remembers is False
    assert pet.bubble.text == f"{app.NOT_TURNED_ON if on else app.NOT_TURNED_OFF} 읽기 전용"


def test_only_one_question_about_remembering_is_open(pet, monkeypatch):
    asked = []

    def sure(*_):
        asked.append(1)
        pet._remembering.trigger()  # The menu can still be opened.
        return True

    monkeypatch.setattr(app, "sure", sure)
    pet._remembering.trigger()
    assert asked == [1]
    assert pet._remembering.isEnabled()
    assert pet._remembering.isChecked() and settings.is_on("remember")


def test_the_pet_still_remembers_after_a_restart(pet):
    pet._remembering.trigger()
    pet.memories.apply(learn("수채화를 배운다").update)
    again = app.Pet()
    assert again._remembering.isChecked()
    assert again.brain.remembers is True
    assert again.memories.all() == pet.memories.all()
    again.close()


def test_what_the_pet_says_first_knows_nothing_about_the_user(pet):
    pet._remembering.trigger()
    pet.watcher.moment.emit(CAME_BACK)
    assert pet.brain.memories == [""]


def test_windows_tells_that_the_memories_are_lost(new_pet, monkeypatch):
    shown = []
    monkeypatch.setattr(new_pet.tray, "showMessage", lambda *note: shown.append(note))
    new_pet.memories.lost = True
    new_pet.start()
    assert shown == [("모모: 기억", app.MemoriesWindow.LOST)]


def test_the_menu_shows_the_memories(pet):
    (memory,) = [action.menu() for action in pet.menu.actions() if action.text() == "기억"]
    (action,) = [action for action in memory.actions() if action.text() == "기억 보기"]
    action.trigger()
    assert pet.memory_list.isVisible()
    pet.memory_list.close()


LONG_GAME = Moment("game", "사용자가 3시간 동안 쉬지 않고 하는 중인 것: 게임(Game)")
CAME_BACK = Moment(FREE, "사용자가 자리를 비웠다가 방금 돌아옴. 사용 시간 요약:\n오늘: Code 2시간")


@pytest.fixture
def words(pet, monkeypatch):
    """The moments for which the pet took the chance, and those for which it really spoke."""
    words = SimpleNamespace(taken=[], spoken=[])
    monkeypatch.setattr(pet.watcher, "take", words.taken.append)
    monkeypatch.setattr(pet.watcher, "spoke", words.spoken.append)
    return words


def test_the_pet_speaks_first_and_hears_the_reply_without_its_name(pet, words):
    before = pet.bubble.text
    pet.watcher.moment.emit(CAME_BACK)
    assert pet.brain.asked == [CAME_BACK.facts]
    assert (pet.brain.first, pet.brain.may_look, pet.brain.pictures) == ([True], [False], [None])
    assert pet.bubble.text == before  # Claude may find nothing to say.
    assert (words.taken, words.spoken) == ([], [])
    pet.brain.answered.emit("왔구나! 어제 하던 그림 이어서 그릴래?")
    assert (words.taken, words.spoken) == ([CAME_BACK], [CAME_BACK])
    assert pet.voice.said == ["왔구나! 어제 하던 그림 이어서 그릴래?"]
    pet.voice.event.emit("started", None)
    assert pet.bubble.text == "왔구나! 어제 하던 그림 이어서 그릴래?"
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    pet.ears.heard.emit("좋아, 그러자", "ko")
    assert pet.brain.asked[-1] == "좋아, 그러자"
    assert pet.brain.first[-1] is False
    pet.brain.answered.emit("신난다!")
    assert words.spoken == [CAME_BACK]


@pytest.mark.parametrize("someone_speaks", [False, True])
@pytest.mark.parametrize("moment", [CAME_BACK, LONG_GAME])
def test_a_reminder_goes_before_what_the_pet_wanted_to_say_first(pet, words, notes, moment, someone_speaks):
    pet.watcher.moment.emit(moment)
    if someone_speaks:  # Then the words wait, but the reminder does not.
        pet.ears.speaking.emit()
        pet.brain.answered.emit("왔구나!")
    set_reminder(pet, minutes=0)
    conversations = pet.brain.started
    pet._look_for_reminders()
    assert pet.voice.said == ["약 먹자!"]
    assert pet.brain.started == conversations + 1  # An answer that is on its way does not come any more.
    pet.ears.quiet.emit()
    assert (pet.voice.said, words.taken, words.spoken) == (["약 먹자!"], [], [])  # It may come again.


def test_first_words_do_not_stop_for_a_reminder_that_is_too_late(pet, words, notes):
    set_reminder(pet, minutes=-120, repeat="30m")
    pet.reminders.is_due, is_due = lambda _: False, pet.reminders.is_due
    pet.watcher.moment.emit(CAME_BACK)
    pet.reminders.is_due = is_due
    pet._look_for_reminders()
    pet.brain.answered.emit("왔구나!")
    assert (notes, pet.voice.said) == ([], ["왔구나!"])


def test_a_reminder_does_not_cut_first_words_off(pet, words, notes):
    pet.watcher.moment.emit(CAME_BACK)
    pet.brain.answered.emit("왔구나!")
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert (pet.voice.said, words.spoken) == (["왔구나!"], [CAME_BACK])


@pytest.mark.parametrize(("minutes", "asked"), [(0, 0), (0.9, 0), (1.1, 1)])
def test_the_pet_does_not_speak_first_shortly_before_a_reminder(pet, words, minutes, asked):
    set_reminder(pet, minutes=minutes)
    pet.watcher.moment.emit(CAME_BACK)
    assert len(pet.brain.asked) == asked


def test_nobody_notices_when_claude_has_nothing_to_say(pet, words):
    before, conversations = pet.bubble.text, pet.brain.started
    pet.watcher.moment.emit(CAME_BACK)
    pet.brain.kept_quiet.emit()
    assert (pet.state, pet.bubble.text, pet.voice.said, words.spoken) == ("idle", before, [], [])
    assert words.taken == [CAME_BACK]
    assert pet.brain.started == conversations + 1  # What the user did is not kept in the conversation.


@pytest.mark.parametrize("signal", ["failed", "locked_out"])
def test_a_suggestion_that_fails_is_not_explained(pet, words, signal):
    before = pet.bubble.text
    pet.watcher.moment.emit(CAME_BACK)
    getattr(pet.brain, signal).emit("연결이 끊겼어.")
    assert (pet.state, pet.bubble.text, words.spoken) == ("idle", before, [])


@pytest.mark.parametrize("language", ["ko", "ja"])
@pytest.mark.parametrize("signal", ["kept_quiet", "failed", "locked_out"])
def test_a_long_game_is_told_even_without_claude(pet, words, signal, language):
    pet.ears.language = language
    pet.watcher.moment.emit(LONG_GAME)
    getattr(pet.brain, signal).emit(*([] if signal == "kept_quiet" else ["연결이 끊겼어."]))
    assert pet.voice.said == [app.TOO_LONG["game"][language]]
    assert words.spoken == [LONG_GAME]


def test_without_a_voice_the_first_words_are_in_the_bubble(pet, words):
    pet.voice.event.emit("failed", "그래픽 메모리가 부족합니다.")
    pet.watcher.moment.emit(LONG_GAME)
    pet.brain.answered.emit("세 시간이나 했어. 잠깐 쉬자!")
    assert pet.bubble.text == "세 시간이나 했어. 잠깐 쉬자!"


def test_the_pet_never_speaks_first_into_something_else(pet, words):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet.watcher.moment.emit(LONG_GAME)  # Thinking.
    pet.brain.answered.emit("너 기다렸지!")
    pet.watcher.moment.emit(LONG_GAME)  # Talking.
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    pet.watcher.moment.emit(LONG_GAME)  # Waiting for more words.
    finish(pet._talk_on)
    pet.watcher.moment.emit(LONG_GAME)  # The conversation may go on.
    assert pet.brain.asked == ["모모야 뭐 해?"]
    finish(pet._forget)
    pet._open_settings()
    pet.watcher.moment.emit(LONG_GAME)
    pet.settings.close()
    pet._listening.trigger()
    pet.watcher.moment.emit(LONG_GAME)  # Told to rest.
    assert (pet.brain.asked, words.taken) == (["모모야 뭐 해?"], [])
    pet._listening.trigger()
    pet.watcher.moment.emit(LONG_GAME)
    assert pet.brain.asked[-1] == LONG_GAME.facts


@pytest.mark.parametrize("moment", [LONG_GAME, Moment("youtube", "사용자가 2시간 동안")])
def test_after_a_reminder_only_the_name_wakes_the_pet(pet, words, moment):
    pet.watcher.moment.emit(moment)
    pet.brain.answered.emit("오래 했네. 잠깐 쉬자!")
    pet.voice.event.emit("started", None)
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "idle"
    pet.ears.heard.emit("화면 좀 봐 주세요", "ko")  # The video goes on.
    assert len(pet.brain.asked) == 1
    pet.ears.heard.emit("모모야, 조금만 더 할게", "ko")
    pet.brain.answered.emit("알았어!")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "open"  # As after any answer.


def test_a_stopped_reminder_to_rest_still_needs_the_name(pet, words):
    pet.watcher.moment.emit(LONG_GAME)
    pet.brain.answered.emit("오래 했네. 잠깐 쉬자!")
    pet.voice.event.emit("started", None)
    click(pet)
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "idle"  # The game goes on.


def test_the_user_comes_before_the_first_words(pet, words):
    pet.watcher.moment.emit(CAME_BACK)
    assert not pet.ears.covered
    pet.ears.heard.emit("오늘 저녁 뭐 먹지", "ko")  # Not for the pet.
    assert pet.brain.asked == [CAME_BACK.facts]
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    assert pet.brain.asked == [CAME_BACK.facts, "모모야 뭐 해?"]
    assert pet.brain.first == [True, False]
    pet.brain.answered.emit("너 기다렸지!")
    assert (words.taken, words.spoken) == ([], [])


@pytest.mark.parametrize("answer", ["왔구나!", None])
def test_first_words_wait_for_the_end_of_a_call(pet, words, answer):
    pet.watcher.moment.emit(LONG_GAME)
    pet.ears.speaking.emit()
    pet.brain.answered.emit(answer) if answer else pet.brain.kept_quiet.emit()
    assert not pet.ears.covered
    assert pet.voice.said == []
    pet.ears.heard.emit("모모야, 오늘 뭐 할까?", "ko")
    assert pet.brain.asked[-1] == "모모야, 오늘 뭐 할까?"
    assert (words.taken, pet.voice.said) == ([], [])


@pytest.mark.parametrize("end", ["quiet", "heard"])
def test_first_words_come_after_what_was_no_call(pet, words, end):
    pet.watcher.moment.emit(LONG_GAME)
    pet.ears.speaking.emit()
    pet.brain.answered.emit("잠깐 쉬자!")
    pet.ears.quiet.emit() if end == "quiet" else pet.ears.heard.emit("오늘 저녁 뭐 먹지", "ko")
    assert pet.voice.said == ["잠깐 쉬자!"]
    assert pet.brain.asked == [LONG_GAME.facts]
    assert words.spoken == [LONG_GAME]


def test_deleting_the_records_also_stops_the_first_words(pet, words):
    pet.watcher.moment.emit(CAME_BACK)
    pet._delete_activity()
    assert (pet.state, pet._moment) == ("idle", None)


def test_the_pet_does_not_speak_first_while_somebody_speaks(pet, words):
    pet.ears.speaking.emit()
    pet.watcher.moment.emit(CAME_BACK)
    assert pet.brain.asked == []
    pet.ears.quiet.emit()
    pet.watcher.moment.emit(CAME_BACK)
    assert pet.brain.asked == [CAME_BACK.facts]


@pytest.mark.parametrize("stop", ["_listening", "_recording", "settings"])
def test_the_user_can_stop_the_first_words(pet, words, stop):
    pet._recording.trigger()
    pet.watcher.moment.emit(LONG_GAME)
    conversations = pet.brain.started
    pet._open_settings() if stop == "settings" else getattr(pet, stop).trigger()
    assert (pet.state, pet._moment) == ("idle", None)
    assert pet.brain.started == conversations + 1  # So that no answer comes.
    assert words.taken == []
    pet.settings.close()


def test_first_words_do_not_talk_over_a_screen_reader(pet, words, monkeypatch):
    monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    pet.watcher.moment.emit(LONG_GAME)
    pet.brain.answered.emit("세 시간이나 했어. 잠깐 쉬자!")
    assert pet.voice.said == []
    assert pet.bubble.text == "세 시간이나 했어. 잠깐 쉬자!"
    assert words.spoken == [LONG_GAME]


def test_the_pet_does_not_speak_first_before_it_is_ready(new_pet):
    new_pet.watcher.moment.emit(LONG_GAME)
    assert new_pet.brain.asked == []


def test_recording_is_off_until_the_user_turns_it_on_and_always_visible(pet):
    assert not pet.watcher._clock.isActive()
    assert not pet._recording.isChecked()
    assert "기록" not in pet.tray.toolTip() + pet.window.accessibleDescription()

    pet._recording.trigger()
    assert pet.watcher._clock.isActive()
    assert pet.bubble.text == app.RECORDING
    assert pet.tray.toolTip() == "모모: 활동 기록 중"
    assert "활동 기록 중" in pet.window.accessibleDescription()
    pet._watch(True)
    assert pet.tray.toolTip() == "모모: 화면 보기 켜짐, 활동 기록 중"
    pet._watch(False)

    pet._recording.trigger()
    assert not pet.watcher._clock.isActive()
    assert pet.bubble.text == app.NOT_RECORDING
    assert pet.tray.toolTip() == "모모"


def say(pet, text, wishes, language="ko"):
    """A sentence, and what Claude found that the user wants."""
    pet.ears.heard.emit(text, language)
    pet.brain.wished.emit("응!", wishes)
    said, shown = pet.voice.said[-1], pet._memo.strip()
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    return said, shown


def test_claude_knows_whether_the_pet_records(pet):
    for on in (False, True, False):
        pet.ears.heard.emit("모모, 지금 활동 기록하고 있어?", "ko")
        assert pet.brain.recording[-1] is on
        pet.brain.answered.emit("응!")
        pet.voice.event.emit("finished", None)
        finish(pet._listen_again)
        pet._recording.trigger()


def test_the_user_can_turn_recording_on_and_off_by_voice(pet, monkeypatch):
    pet._recording.trigger()
    asked = []
    monkeypatch.setattr(app, "sure", lambda *about: asked.append(about))
    assert say(pet, "모모, 활동 기록 꺼 줘", Wishes(record="off")) == ("응!", "활동 기록: 꺼짐")
    assert not (pet.watcher.recording or settings.is_on("record") or pet._recording.isChecked())
    assert say(pet, "모모, 아니다, 다시 켜", Wishes(record="on")) == ("응!", "활동 기록: 켜짐")
    assert pet.watcher.recording and settings.is_on("record") and pet._recording.isChecked()
    assert pet.tray.toolTip() == "모모: 활동 기록 중"
    assert say(pet, "記録つけて", Wishes(record="on"), "ja") == ("응!", "活動の記録: オン")
    assert say(pet, "記録やめて", Wishes(record="off"), "ja") == ("응!", "活動の記録: オフ")
    QApplication.processEvents()
    assert asked == []  # The user has agreed before.


@pytest.mark.parametrize("agrees", [False, True])
def test_the_first_time_recording_needs_more_than_a_word(pet, monkeypatch, agrees):
    asked = []
    monkeypatch.setattr(app, "sure", lambda *about: asked.append(about) or agrees)
    assert say(pet, "모모, 기록 끄기", Wishes(record="off")) == ("응!", "활동 기록: 꺼짐")
    assert say(pet, "모모, 활동 기록 켜 줘", Wishes(record="on")) == (app.RECORD_PROBLEMS["ask"]["ko"], "")
    assert not pet.watcher.recording
    QApplication.processEvents()
    assert asked == [("활동 기록", app.MAY_RECORD, app.ABOUT_RECORDING, "기록 시작")]
    assert pet.watcher.recording is pet._recording.isChecked() is settings.is_on("record") is agrees


def test_the_question_about_recording_opens_only_once(pet, monkeypatch):
    asked = []

    def sure(*about):
        asked.append(about)
        if len(asked) < 3:
            say(pet, "모모, 활동 기록 켜 줘", Wishes(record="on"))  # Before the user has read it.
            QApplication.processEvents()

    monkeypatch.setattr(app, "sure", sure)
    for times in (1, 2):
        say(pet, "모모, 활동 기록 켜 줘", Wishes(record="on"))
        QApplication.processEvents()
        assert len(asked) == times


def test_the_menu_cannot_agree_while_the_question_is_open(pet, monkeypatch):
    monkeypatch.setattr(app, "sure", lambda *_: pet._recording.trigger())  # And then "cancel".
    pet._recording.trigger()
    assert not (settings.agreed_to_record() or pet.watcher.recording or pet._recording.isChecked())


def test_a_wish_to_record_never_ends_recording(pet, monkeypatch):
    pet._recording.trigger()
    monkeypatch.setattr(app.settings, "agreed_to_record", lambda: False)  # The settings are lost.
    assert say(pet, "모모, 활동 기록 켜 줘", Wishes(record="on")) == ("응!", "활동 기록: 켜짐")
    QApplication.processEvents()
    assert pet.watcher.recording


def test_recording_stays_as_it_is_when_the_wish_is_unclear(pet):
    pet._recording.trigger()
    assert say(pet, "모모, 기록", Wishes(record="unclear")) == (app.RECORD_PROBLEMS["unclear"]["ko"], "")
    assert pet.watcher.recording


def test_the_pet_admits_that_it_could_not_switch_recording(pet, monkeypatch):
    def fail(*_):
        raise PermissionError(13, "읽기 전용")

    turn = settings.turn
    pet._recording.trigger()
    monkeypatch.setattr(app.settings, "turn", fail)
    reason = "저장 안 된 이유: 읽기 전용"
    assert say(pet, "모모, 기록 꺼", Wishes(record="off")) == (app.RECORD_PROBLEMS["off"]["ko"], reason)
    assert not pet.watcher.recording
    assert say(pet, "모모, 기록 켜", Wishes(record="on")) == (app.RECORD_PROBLEMS["on"]["ko"], reason)
    monkeypatch.setattr(app.settings, "turn", turn)
    assert say(pet, "모모, 기록 켜", Wishes(record="on")) == ("응!", "활동 기록: 켜짐")
    assert pet.watcher.recording
    pet.watcher.stop()  # As after an "off" that could not be saved.
    assert say(pet, "모모, 기록 꺼", Wishes(record="off")) == ("응!", "활동 기록: 꺼짐")
    assert not settings.is_on("record")


def test_everything_that_was_wished_is_done(pet, tmp_path):
    pet._recording.trigger()
    wishes = Wishes("우유", Plan(add=[reminder()]), "off", sleep=True)
    said, shown = say(pet, "모모, 우유 적고, 한 시간 뒤에 약 알려 주고, 기록 끄고 자", wishes)
    (added,) = pet.reminders.all()
    assert (said, shown.split("\n\n")) == (
        "응!",
        [f"알림: 약 먹기 — {describe(added)}", "활동 기록: 꺼짐", "메모: 우유"],
    )
    assert pet.state == "idle"


def test_the_pet_waits_for_the_answer_to_its_own_question_before_it_sleeps(pet):
    say(pet, "모모, 다섯 시에 약 알려 주고 이제 자", Wishes(plan=Plan(problem="past"), sleep=True))
    assert pet.state == "open"
    pet.ears.heard.emit("내일 다섯 시", "ko")
    assert pet.brain.asked[-1] == "내일 다섯 시"


def test_the_pet_sleeps_at_once_when_the_user_wants_it(pet):
    pet.ears.heard.emit("모모, 뭐 해?", "ko")
    pet.brain.answered.emit("놀아!")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert say(pet, "나 이제 친구랑 얘기할게", Wishes(sleep=True)) == ("응!", "")
    assert (pet.state, pet.window._mood) == ("idle", "dozing")
    pet.ears.heard.emit("그래서 어제 어디 갔어?", "ko")  # To the friend.
    assert len(pet.brain.asked) == 2
    pet.ears.heard.emit("모모, 일어나", "ko")
    pet.brain.answered.emit("응!")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "open"  # From now on as always.


def test_a_reminder_does_not_open_the_ears_of_a_pet_that_was_told_to_sleep(pet, notes):
    say(pet, "모모, 이제 자", Wishes(sleep=True))
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert pet.voice.said[-1] == "약 먹자!"
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    assert pet.state == "idle"
    pet.ears.heard.emit("모모", "ko")
    assert pet.state == "open"


def test_the_pet_does_not_stay_quiet_forever(pet, words):
    say(pet, "모모, 나 이제 잘게", Wishes(sleep=True))
    finish(pet._forget)
    pet._quiet_until -= app.QUIET
    pet.watcher.moment.emit(CAME_BACK)
    assert pet.state == "thinking"


def test_a_pet_that_was_told_to_sleep_only_speaks_first_about_what_is_too_long(pet, words):
    say(pet, "모모, 이제 자", Wishes(sleep=True))
    finish(pet._forget)
    pet.watcher.moment.emit(CAME_BACK)
    assert (pet.state, words.taken) == ("idle", [])
    pet.watcher.moment.emit(LONG_GAME)
    pet.brain.answered.emit("잠깐 쉬자!")
    pet.voice.event.emit("finished", None)
    finish(pet._listen_again)
    pet.watcher.moment.emit(CAME_BACK)
    assert (pet.state, words.taken) == ("idle", [LONG_GAME])
    pet.ears.heard.emit("모모", "ko")
    finish(pet._talk_on)
    finish(pet._forget)
    pet.watcher.moment.emit(CAME_BACK)
    assert pet.state == "thinking"


def test_recording_goes_on_after_a_restart(pet):
    pet._recording.trigger()
    again = app.Pet()
    again.start()
    assert again.watcher._clock.isActive()
    assert "활동 기록 중" in again.tray.toolTip()
    again.close()


def test_nothing_is_recorded_when_the_user_does_not_agree(pet, monkeypatch):
    monkeypatch.setattr(app, "sure", lambda *_: False)
    pet._recording.trigger()
    assert not pet.watcher.recording
    assert not pet._recording.isChecked()
    assert not settings.is_on("record")


def test_recording_ends_even_when_the_choice_cannot_be_saved(pet, monkeypatch):
    def fail(*_):
        raise PermissionError(13, "읽기 전용")

    pet._recording.trigger()
    monkeypatch.setattr(app.settings, "turn", fail)
    pet._recording.trigger()
    assert not pet.watcher.recording
    assert "읽기 전용" in pet.bubble.text and "또 기록" in pet.bubble.text
    pet._on_settings_closed({})  # This reads the settings again, and the signs tell the truth.
    assert pet.watcher.recording and pet._recording.isChecked()
    assert "활동 기록 중" in pet.tray.toolTip()


def test_news_about_records_do_not_replace_an_answer(pet, monkeypatch):
    news = []
    monkeypatch.setattr(pet.tray, "showMessage", lambda title, text: news.append(text))
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    before = pet.bubble.text
    pet._recording.trigger()
    pet.watcher.failed.emit("디스크 공간 부족")
    assert pet.bubble.text == before
    assert news == [app.RECORDING, "활동을 기록하지 못하고 있어. 디스크 공간 부족"]


@pytest.mark.parametrize(("key", "agreed"), [("Enter", False), ("Escape", False), ("go", True)])
def test_only_the_button_that_says_so_agrees(monkeypatch, key, agreed):
    QApplication.instance() or QApplication([])

    def press(box):
        assert [button.text() for button in box.buttons()] == ["기록 시작", "취소"]
        go, no = box.buttons()
        {"Enter": box.defaultButton(), "Escape": box.escapeButton(), "go": go}[key].click()

    monkeypatch.setattr(pet_window.QMessageBox, "exec", press)
    assert app.sure("활동 기록", "시작할까요?", "설명", "기록 시작") is agreed


@pytest.mark.parametrize("sure", [True, False])
def test_records_are_deleted_only_when_the_user_is_sure(pet, monkeypatch, sure):
    forgotten = []
    monkeypatch.setattr(app, "sure", lambda *_: sure)
    monkeypatch.setattr(pet.watcher, "forget", lambda: forgotten.append(True))
    pet._delete_activity()
    assert forgotten == [True] * sure
    assert ("모두 지웠어" in pet.bubble.text) == sure


def test_a_record_that_stays_is_told(pet, monkeypatch):
    def fail():
        raise PermissionError(13, "다른 프로그램이 쓰는 중")

    monkeypatch.setattr(pet.watcher, "forget", fail)
    pet._delete_activity()
    assert "다른 프로그램이 쓰는 중" in pet.bubble.text


def test_the_summary_holds_what_was_seen_until_now(pet, monkeypatch):
    done = []
    monkeypatch.setattr(pet.watcher, "save", lambda: done.append("save"))
    monkeypatch.setattr(app.activity, "show", lambda today: done.append("show"))
    pet._show_activity()
    assert done == ["save", "show"]


def test_records_that_cannot_be_written_are_told(pet):
    pet.bubble.hide()
    pet.watcher.failed.emit("디스크 공간 부족")
    assert "디스크 공간 부족" in pet.bubble.text


# Live translation


class Translating:
    """A pet that translates, and what the PC plays."""

    def __init__(self, pet):
        self.pet, self.pc, self.translator = pet, pet.live._ears, pet.live._translator

    def plays(self, *texts):
        for text in texts:
            self.pc.heard.emit(text, "en")

    def becomes(self, text):
        self.translator.translated.emit(text)

    def voice(self, *names):
        for name in names:
            self.pet.voice.event.emit(name, "그래픽 메모리 부족" if name == "failed" else None)

    @property
    def on(self):
        """The same everywhere: what works, and what the user is shown."""
        signs = {
            self.pet.live.on,
            self.pc.on,
            self.translator.language is not None,
            self.pet._translating.isChecked(),
            "실시간 번역 중" in self.pet.tray.toolTip(),
            "PC 소리 듣는 중" in self.pet.window.accessibleDescription(),
        }
        assert len(signs) == 1
        return signs.pop()


@pytest.fixture
def live(pet):
    """The user asked for it, and the pet has answered."""
    live = Translating(pet)
    assert not live.on
    pet.ears.heard.emit("모모야, 이 영상 번역해 줘", "ko")
    pet.brain.wished.emit("응, 번역해 줄게!", Wishes(translate="on"))
    assert live.on
    live.voice("started", "finished")
    finish(pet._listen_again)
    pet._shown_until = 0.0  # That was a while ago, so all of it has been read.
    assert pet.state == "translating"
    pet.voice.said.clear()
    return live


def test_the_pet_translates_what_the_pc_plays_when_asked(pet):
    live = Translating(pet)
    pet.ears.heard.emit("모모야, 이 영상 번역해 줘", "ko")
    pet.brain.wished.emit("응, 번역해 줄게!", Wishes(translate="on"))
    live.voice("started")
    assert "실시간 번역: 켜짐" in pet.bubble.text and "'멈춰'라고 하거나 나를 눌러 줘" in pet.bubble.text
    live.plays("Hello.")  # It hears that already while it answers.
    live.becomes("안녕하세요.")
    assert pet.voice.said == ["응, 번역해 줄게!"]
    live.voice("finished")
    finish(pet._listen_again)
    assert pet.voice.said == ["응, 번역해 줄게!", "안녕하세요."] and not pet.ears.covered
    assert (
        pet.bubble.text.startswith("안녕하세요.") and "나를 눌러 줘" in pet.bubble.text
    )  # Nobody said that.
    live.pc.ready.emit()  # There is no need to say it again.
    assert pet.bubble.text.startswith("안녕하세요.")
    pet._shown_until = 0.0
    assert pet.window.accessibleDescription().startswith(pet_window.MOOD_NAMES["translating"])
    live.voice("started")
    live.plays("One.", "Two.")
    live.becomes("하나.")
    assert len(pet.voice.said) == 2
    live.voice("finished")
    assert pet.voice.said[2:] == ["하나."] and pet.bubble.text == "하나."
    assert live.translator.asked == ["Hello.", "One.", "Two."]


@pytest.mark.parametrize("why", ["no voice", "screen reader"])
def test_what_no_voice_says_can_be_read_before_the_first_part(pet, monkeypatch, why):
    if why == "no voice":
        pet._voice_ready = False
    else:  # It says the bubble aloud, and the pet must not talk over that.
        monkeypatch.setattr(app, "screen_reader_running", lambda: True)
    live = Translating(pet)
    pet._translating.trigger()
    live.pc.ready.emit()
    live.plays("Hello.")
    live.becomes("안녕하세요.")
    assert "안녕하세요." not in pet.bubble.text and pet.bubble.text.endswith(app.HOW_TO_STOP["ko"][True])
    assert pet._translation_read.interval() > 3000
    finish(pet._translation_read)
    assert "안녕하세요." in pet.bubble.text


def test_the_conversation_decides_the_language(pet):
    pet.ears.heard.emit("モモちゃん、この動画、訳して", "ja")
    pet.brain.wished.emit("うん、訳すね！", Wishes(translate="on"))
    assert pet.live._translator.language == "ja"
    assert "同時通訳" in pet._memo and "止めて" in pet._memo


def test_only_a_request_to_stop_and_calls_reach_the_pet_while_it_translates(pet, live):
    live.plays("Hello.")
    live.becomes("안녕하세요.")
    live.voice("started")
    assert not pet.ears.covered  # Also while it speaks.
    asked = len(pet.brain.asked)
    pet.ears.heard.emit("오늘 저녁 뭐 먹지?", "ko")  # The speakers may have said it.
    assert live.on and len(pet.brain.asked) == asked and pet.voice.said == ["안녕하세요."]
    pet.ears.heard.emit("멈춰!", "ko")
    assert not live.on
    assert pet.voice.said == ["안녕하세요.", app.HUSH]
    assert (pet.state, pet.bubble.text) == ("idle", "번역을 멈췄어.")
    live.voice("finished")  # Of what was cut off.
    live.plays("Two.")
    assert len(pet.voice.said) == 2
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")  # And everything is as before.
    pet.brain.answered.emit("놀아!")
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.state == "open"


def test_a_call_is_answered_in_between(pet, live):
    live.plays("One.")
    live.becomes("하나.")
    live.voice("started")
    pet.ears.heard.emit("모모야, 사과가 일본어로 뭐야?", "ko")
    assert pet.voice.said == ["하나.", app.HUSH] and pet.state == "thinking"
    assert pet.brain.asked[-1] == "모모야, 사과가 일본어로 뭐야?" and pet.brain.translating[-1]
    live.plays("Two.")
    live.becomes("둘.")
    live.voice("finished")  # Of what was cut off.
    pet.brain.answered.emit("링고야!")
    live.voice("started", "finished")
    assert pet.voice.said[2:] == ["링고야!"] and live.on
    finish(pet._listen_again)
    assert pet.state == "translating" and pet.voice.said[3:] == ["둘."]


@pytest.mark.parametrize("sleeps", [False, True])
def test_claude_understands_that_it_is_enough(pet, live, sleeps):
    pet.ears.heard.emit("모모야, 고마워 다 봤어", "ko")
    pet.brain.wished.emit("응!", Wishes(translate="" if sleeps else "off", sleep=sleeps))
    assert not live.on
    live.voice("started")
    assert pet.bubble.text == ("응!" if sleeps else "응!\n\n실시간 번역: 꺼짐")
    live.voice("finished")
    finish(pet._listen_again)
    assert pet.state == ("idle" if sleeps else "open")


def test_a_wish_for_what_is_so_already_changes_nothing(pet, live):
    live.plays("One.")
    pet.ears.heard.emit("모모야, 다른 영상 틀게", "ko")
    pet.brain.wished.emit("응!", Wishes(translate="on"))
    assert live.on and pet._memo == ""
    live.becomes("하나.")  # What it heard before is not lost.
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.voice.said == ["응!", "하나."]
    pet.window.clicked.emit()
    pet.ears.heard.emit("모모야, 번역 그만해도 돼", "ko")
    pet.brain.wished.emit("응!", Wishes(translate="off"))
    assert not live.on and pet._memo == ""


@pytest.mark.parametrize(
    ("heard", "language", "wish"),
    [("モモ、この動画も訳して", "ja", "on"), ("모모야, 일본어로 번역해 줘", "ko", "ja")],
)
def test_it_goes_on_in_the_language_the_user_wants(pet, live, heard, language, wish):
    pet.ears.heard.emit(heard, language)
    pet.brain.wished.emit("うん！", Wishes(translate=wish))
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert (pet.state, live.on, live.translator.language) == ("translating", True, "ja")


def test_the_language_can_be_chosen_from_the_start(pet):
    pet.ears.heard.emit("모모야, 이 영상 일본어로 번역해 줘", "ko")
    pet.brain.wished.emit("응!", Wishes(translate="ja"))
    assert Translating(pet).translator.language == "ja" and "실시간 번역: 켜짐" in pet._memo


def test_the_chosen_language_stays_until_the_user_speaks_another(pet, live):
    for heard, language, wish, into in [
        ("모모야, 일본어로 번역해 줘", "ko", "ja", "ja"),
        ("모모야, 다른 영상 틀게", "ko", "on", "ja"),
        ("モモ、この動画も訳して", "ja", "on", "ja"),
        ("모모야, 이것도 번역해 줘", "ko", "on", "ko"),
    ]:
        pet.ears.heard.emit(heard, language)
        pet.brain.wished.emit("응!", Wishes(translate=wish))
        live.voice("started", "finished")
        finish(pet._listen_again)
        assert live.on and live.translator.language == into


@pytest.mark.parametrize("wish", ["on", "ja"])
def test_it_translates_quietly_when_the_user_wants_both(pet, wish):
    pet.ears.heard.emit("모모야, 이거 번역해 주고 넌 조용히 있어", "ko")
    pet.brain.wished.emit("응!", Wishes(translate=wish, sleep=True))
    assert Translating(pet).on


def test_not_to_look_at_the_screen_does_not_stop_it(pet, live, screen):
    pet.ears.heard.emit("모모야, 화면 봐 줘", "ko")
    assert pet.window._mood == "looking"
    pet._stop_looking.trigger()
    assert live.on and not watching_sign(pet) and pet.window._mood == "thinking"
    pet.brain.answered.emit("응!")
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.state == "translating"


def test_the_user_need_not_call_again_after_a_failure(pet, live):
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    pet.brain.failed.emit("대답하지 못했어.")
    finish(pet._listen_again)
    assert pet.state == "open" and live.on
    live.translator.failed.emit("연결이 끊겼어.")  # And now the user is speaking.
    assert pet.state == "open" and not live.on
    pet.ears.heard.emit("뭐 해?", "ko")
    assert pet.brain.asked[-1] == "뭐 해?"


def test_the_user_need_not_call_again_after_a_failed_search(pet, live):
    pet.ears.heard.emit("모모야, 내일 비 와?", "ko")
    pet.brain.searching.emit("내일 날씨")
    live.voice("started", "finished")
    pet.brain.failed.emit("대답하지 못했어.")
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.state == "open" and live.on


def test_a_late_answer_does_not_undo_a_stop(pet, live):
    pet.ears.heard.emit("모모야, 다음 영상도 계속 번역해 줘", "ko")
    pet.window.clicked.emit()
    pet.brain.wished.emit("응, 계속할게!", Wishes(translate="on"))
    assert not live.on and pet.voice.said == [app.TRANSLATION_ENDED["ko"]]


def test_after_only_its_name_it_listens_before_it_goes_on(pet, live):
    pet._quiet_until = datetime.max  # Whoever calls it wants it to listen.
    pet.ears.heard.emit("모모야", "ko")
    assert pet.state == "open" and live.on and pet._talk_on.interval() == app.TALK_ON_TRANSLATING_MS
    live.plays("One.")
    live.becomes("하나.")
    finish(pet._greet)
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.state == "open" and pet.voice.said == [app.GREETING["ko"]]
    pet.ears.heard.emit("이제 안 해도 돼", "ko")  # Without the name.
    assert pet.brain.asked[-1] == "이제 안 해도 돼" and pet.brain.translating[-1]
    pet.brain.answered.emit("응!")
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.state == "translating" and pet.voice.said[-1] == "하나."


def test_it_goes_on_when_nobody_says_more(pet, live):
    pet.ears.heard.emit("모모야", "ko")
    pet._greet.stop()
    finish(pet._talk_on)
    assert live.on and pet.state == "translating"
    pet._remind([reminder(minutes=0)], datetime.now())
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.state == "translating"  # Nobody called this time.
    pet.ears.heard.emit("모모야", "ko")
    pet.ears.heard.emit("멈춰", "ko")
    assert not live.on and pet.state == "idle"


@pytest.mark.parametrize("wishes", [None, Wishes(memo="우유")])
def test_it_waits_for_what_it_asked_about(pet, live, wishes):
    pet.ears.heard.emit("모모야, 알림 맞춰 줘", "ko")
    if wishes:
        pet.brain.wished.emit("언제 알려 줄까?", wishes)
    else:
        pet.brain.answered.emit("언제 알려 줄까?")
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.state == "open" and live.on


def test_a_call_after_a_long_translation_is_a_new_topic(pet, live, monkeypatch):
    monkeypatch.setattr(pet._forget, "remainingTime", lambda: app.FORGET_MS - app.NEW_TOPIC_MS - 1)
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    assert pet.brain.new_topics[-1]


def test_a_click_stops_it(pet, live):
    pet.window.clicked.emit()
    assert not live.on and pet.state == "idle"
    assert app.HUSH not in pet.voice.said  # Nothing was being said.
    pet.window.clicked.emit()  # Otherwise a click means nothing.
    assert not live.on


def test_it_can_be_switched_in_the_menu(pet):
    live = Translating(pet)
    pet._translating.trigger()
    assert live.on and pet.state == "translating"
    assert pet.bubble.text == app.GETTING_READY
    live.pc.loading.emit(1e8, 2e8)
    assert "50%" in pet.bubble.text
    live.pc.ready.emit()
    news = f"{app.HEARS_THE_PC['ko']} {app.HOW_TO_STOP['ko'][True]}"
    assert pet.bubble.text == news
    live.plays("Hello.")
    live.becomes("안녕하세요.")
    assert (pet.bubble.text, pet.voice.said) == (f"안녕하세요.\n\n{news}", ["안녕하세요."])
    pet._translating.trigger()
    assert not live.on and pet.state == "idle"


def test_without_the_microphone_only_a_click_is_offered(pet):
    pet._listening.trigger()
    pet._translating.trigger()
    live = Translating(pet)
    assert live.on
    live.pc.loading.emit(1e8, 2e8)
    assert "50%" in pet.bubble.text  # The user asked for it, so it is not quiet about this.
    live.pc.ready.emit()
    assert pet.bubble.text.endswith(app.HOW_TO_STOP["ko"][False])
    pet.window.clicked.emit()
    assert not live.on
    assert pet.window.accessibleDescription() == pet_window.MOOD_NAMES["resting"]


def test_the_menu_waits_for_an_answer_that_is_on_its_way(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet._translating.trigger()
    live = Translating(pet)
    live.pc.ready.emit()
    live.plays("Hello.")
    live.becomes("안녕하세요.")
    pet.brain.answered.emit("놀아!")
    live.voice("started", "finished")
    assert live.on and pet.voice.said == ["놀아!"]
    finish(pet._listen_again)
    assert pet.bubble.text.endswith(app.HOW_TO_STOP["ko"][True])
    assert pet.voice.said == ["놀아!", "안녕하세요."]


@pytest.mark.parametrize("failed", [True, False])
def test_what_was_only_shown_does_not_vanish_when_the_translation_begins(pet, failed):
    pet.ears.heard.emit("모모야, 우유 사기 메모해 줘", "ko")
    pet._translating.trigger()
    live = Translating(pet)
    live.pc.ready.emit()
    live.plays("Hello.")
    live.becomes("안녕하세요.")
    if failed:
        pet.brain.failed.emit("한도 초과")
    else:
        pet.brain.wished.emit("적어 뒀어!", Wishes("우유 사기"))
        live.voice("started", "finished")
    finish(pet._listen_again)
    if failed:  # The user may want to say it again first.
        finish(pet._talk_on)
    assert pet.voice.said[-1] == "안녕하세요." and pet.bubble.text.startswith("안녕하세요.")
    assert ("한도 초과" if failed else "메모: 우유 사기") in pet.bubble.text
    assert app.HOW_TO_STOP["ko"][True] in pet.bubble.text


def test_it_tells_how_to_stop_it_also_when_it_hears_the_pc_only_after_the_answer(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet._translating.trigger()
    pet.brain.answered.emit("놀아!")
    Translating(pet).voice("started", "finished")
    finish(pet._listen_again)
    assert pet.bubble.text == "놀아!"
    Translating(pet).pc.ready.emit()
    assert pet.bubble.text.endswith(app.HOW_TO_STOP["ko"][True])


def test_stopping_it_does_not_cut_off_an_answer(pet):
    pet.ears.heard.emit("모모야, 이 영상 번역해 줘", "ko")
    pet.brain.wished.emit("응, 번역해 줄게!", Wishes(translate="on"))
    live = Translating(pet)
    live.voice("started")
    pet.window.clicked.emit()
    assert not live.on
    assert (pet.state, pet.voice.said) == ("talking", ["응, 번역해 줄게!"])
    live.voice("finished")
    finish(pet._listen_again)
    assert pet.state == "open"


def test_a_second_click_stops_the_answer_too(pet, live):
    pet.ears.heard.emit("모모야, 뭐 해?", "ko")
    pet.brain.answered.emit("너랑 영상 보고 있지! 그리고…")
    live.voice("started")
    pet.window.clicked.emit()
    assert not live.on and app.HUSH not in pet.voice.said
    pet.window.clicked.emit()
    assert pet.voice.said[-1] == app.HUSH and not pet.bubble.isVisible()


@pytest.mark.parametrize("memo", ["", "우유"])
@pytest.mark.parametrize("voice", [True, False])
def test_the_menu_stops_only_the_answer_while_it_translates(pet, live, voice, memo):
    if not voice:
        live.voice("failed")
        finish(pet._translation_read)
    pet.ears.heard.emit("모모야, 우유 사라고 적어 줘", "ko")
    pet.brain.wished.emit("응, 우유 말이지! 우유는…", Wishes(memo))
    live.plays("One.")
    live.becomes("하나.")
    choose(pet)
    if voice:
        live.voice("finished")
    finish(pet._listen_again)
    assert live.on and pet.state == "translating"
    if memo and not voice:  # The user has to read that first.
        assert pet.bubble.text == "메모: 우유"
        finish(pet._translation_read)
    assert pet.bubble.text == ("하나.\n\n메모: 우유" if memo and voice else "하나.")


def test_turning_listening_off_while_claude_thinks_starts_nothing(pet):
    pet.ears.heard.emit("모모야, 이 영상 번역해 줘", "ko")
    pet._listening.trigger()
    pet.brain.wished.emit("응, 번역해 줄게!", Wishes(translate="on"))
    assert not Translating(pet).on
    assert pet.voice.said == [app.TRANSLATION_ENDED["ko"]]


@pytest.mark.parametrize("how", ["listening off", "settings", "close"])
def test_other_ways_to_end_it(pet, live, how):
    if how == "listening off":
        pet._listening.trigger()
    elif how == "settings":
        pet.settings.opened.emit()
        assert not pet._translating.isEnabled()  # The account and the voice may change now.
        pet._on_settings_closed({})
        assert pet._translating.isEnabled()
    else:
        pet.close()
    assert not pet.live.on and not live.pc.on and live.translator.language is None
    assert pet.state == ("translating" if how == "close" else "idle")


def test_a_reminder_comes_in_between(pet, live, notes):
    live.plays("One.")
    live.becomes("하나.")
    live.voice("started")
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    live.plays("Two.")
    live.becomes("둘.")
    live.voice("finished", "started")
    assert pet.bubble.text.startswith("약 먹자!")
    assert pet.voice.said == ["하나.", "약 먹자!"]
    live.voice("finished")
    assert live.on
    finish(pet._listen_again)
    assert pet.state == "translating" and pet.voice.said == ["하나.", "약 먹자!", "둘."]
    assert pet.bubble.text.startswith("둘.")
    assert "알림: 약 먹기" in pet.bubble.text  # The voice did not say when it was set for.


def test_a_translation_does_not_talk_over_a_reminder(pet, live, notes):
    live.plays("One.")
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    live.becomes("하나.")
    assert pet.voice.said == ["약 먹자!"]
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.voice.said == ["약 먹자!", "하나."]


def test_without_a_voice_reminders_and_parts_wait_for_each_other(pet, live, notes):
    live.voice("failed")
    assert "글로만 답할게" in pet.bubble.text
    live.plays("One.")
    live.becomes("하나.")
    assert "글로만 답할게" in pet.bubble.text
    finish(pet._translation_read)
    assert pet.bubble.text == "하나."
    live.plays("Two.")
    live.becomes("둘.")
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert pet.bubble.text == "하나."
    finish(pet._translation_read)
    assert pet.bubble.text.startswith("약 먹자!") and not pet._translation_read.isActive()
    finish(pet._listen_again)
    assert pet.bubble.text.startswith("약 먹자!") and pet._translation_read.interval() > 5000
    finish(pet._translation_read)
    assert pet.bubble.text == "둘."


def test_a_reminder_leaves_time_to_read_how_to_stop(pet, notes):
    live = Translating(pet)
    pet._translating.trigger()
    live.pc.ready.emit()
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert pet.voice.said == [] and pet.bubble.text.endswith(app.HOW_TO_STOP["ko"][True])
    pet._shown_until = 0.0
    pet._look_for_reminders()
    assert pet.voice.said == ["약 먹자!"]


def test_a_new_memory_and_the_start_of_a_translation_are_both_shown(pet):
    pet._remembering.trigger()
    wishes = replace(learn("일본어를 배운다"), translate="on")
    _, shown = say(pet, "모모, 나 일본어 배우거든. 이 영상 번역해 줘", wishes)
    assert "기억: 일본어를 배운다" in shown and "실시간 번역: 켜짐" in shown
    assert Translating(pet).on


def test_switching_the_memory_does_not_disturb_a_translation(pet, live, monkeypatch):
    told = []
    monkeypatch.setattr(pet.tray, "showMessage", lambda _, text: told.append(text))
    live.plays("One.")
    pet._remembering.trigger()
    assert live.on and pet.state == "translating" and told == [app.REMEMBERING]
    live.becomes("하나.")
    assert pet.voice.said == ["하나."]


def test_a_reminder_waits_until_a_part_was_said(pet, live, notes):
    """While the pet says a reminder it does not hear "stop", so none may begin in the middle of a part."""
    live.plays("One.")
    live.becomes("하나.")
    live.voice("started")
    live.plays("Two.")
    live.becomes("둘.")
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    assert pet.state == "translating" and not pet.ears.covered and pet.voice.said == ["하나."]
    live.voice("finished")  # It comes before the next part, or a video without pauses would keep it back.
    assert pet.state == "talking" and pet.voice.said == ["하나.", "약 먹자!"]
    live.voice("started", "finished")
    finish(pet._listen_again)
    assert pet.voice.said == ["하나.", "약 먹자!", "둘."]


def test_a_part_can_be_stopped_when_a_reminder_is_due(pet, live, notes):
    live.plays("One.")
    live.becomes("하나.")
    live.voice("started")
    set_reminder(pet, minutes=0)
    pet._look_for_reminders()
    pet.ears.heard.emit("멈춰", "ko")
    assert not live.on and pet.voice.said == ["하나.", app.HUSH]


def test_translating_goes_on_without_the_microphone(pet, live, monkeypatch):
    told = []
    monkeypatch.setattr(pet.tray, "showMessage", lambda _, text: told.append(text))
    live.plays("One.")
    live.becomes("하나.")
    live.voice("started")
    pet.ears.failed.emit("마이크 소리가 끊겼습니다.")
    assert live.on and pet.state == "translating" and not pet._listening.isChecked()
    assert "마이크 소리가 끊겼습니다." in told[0] and told[0].endswith(app.HOW_TO_STOP["ko"][False])
    assert pet.bubble.text == "하나."
    live.voice("finished")
    assert pet.bubble.text == told[0]
    live.plays("Two.")
    live.becomes("둘.")
    assert pet.voice.said == ["하나.", "둘."] and pet.bubble.text == f"둘.\n\n{told[0]}"
    pet._on_clicked()
    assert not live.on


def test_a_voice_that_cannot_start_does_not_hide_a_part(pet, live):
    pet._voice_ready = False  # It is still getting ready.
    live.plays("One.")
    live.becomes("하나.")
    live.voice("failed")
    assert pet.bubble.text == "하나."
    finish(pet._translation_read)
    assert "글로만 답할게" in pet.bubble.text and pet._translation_read.isActive()


def test_a_broken_voice_does_not_keep_the_pet_from_telling_how_to_stop(pet):
    pet.ears.heard.emit("모모야 뭐 해?", "ko")
    pet._translating.trigger()
    live = Translating(pet)
    live.pc.ready.emit()
    live.voice("failed")
    pet.brain.answered.emit("놀아!")
    finish(pet._listen_again)
    assert pet.bubble.text == "놀아!"
    finish(pet._translation_read)
    assert "글로만 답할게" in pet.bubble.text and app.HOW_TO_STOP["ko"][True] in pet.bubble.text


def test_two_problems_at_once_are_both_told(pet, live):
    live.plays("One.")
    live.becomes("하나.")
    live.voice("failed")
    pet.ears.failed.emit("마이크 소리가 끊겼습니다.")
    finish(pet._translation_read)
    assert "글로만 답할게" in pet.bubble.text and "마이크 소리가 끊겼습니다." in pet.bubble.text


@pytest.mark.parametrize("voice", [True, False])
def test_starting_again_does_not_show_the_old_text_again(pet, voice):
    pet._voice_ready = voice
    live = Translating(pet)
    for _ in range(3):
        pet._translating.trigger()
        live.pc.ready.emit()
        assert pet.bubble.text.count(app.HOW_TO_STOP["ko"][True]) == 1
        pet._on_clicked()
        assert not live.on


def test_the_pet_does_not_speak_first_while_it_translates(pet, live):
    asked = len(pet.brain.asked)
    pet._forget.stop()
    pet.watcher.moment.emit(Moment(FREE, "사실"))
    assert len(pet.brain.asked) == asked


def test_without_a_voice_the_next_part_comes_when_this_one_was_read(pet, live):
    live.plays("One.")
    live.becomes("하나.")
    live.voice("started")
    live.plays("Two.")
    live.becomes("둘.")
    live.voice("failed")  # In the middle of it.
    assert pet.bubble.text == "하나."
    finish(pet._translation_read)
    assert "글로만 답할게" in pet.bubble.text
    finish(pet._translation_read)
    assert pet.bubble.text == "둘."
    finish(pet._translation_read)
    assert live.on and pet.voice.said == ["하나."]
    live.plays("Three.")
    live.becomes("셋.")
    pet.ears.heard.emit("멈춰", "ko")
    assert not pet._translation_read.isActive() and pet.bubble.text == "번역을 멈췄어."


@pytest.mark.parametrize("who", ["pc", "translator"])
def test_the_user_learns_why_it_ended(pet, live, who):
    live.plays("One.")
    live.becomes("하나.")
    live.voice("started")
    getattr(live, who).failed.emit("소리가 끊겼습니다.")
    assert not live.on and pet.state == "idle"
    assert pet.bubble.text == "번역을 멈췄어. 소리가 끊겼습니다."
    assert pet.voice.said == ["하나.", app.HUSH]
