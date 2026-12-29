"""Connects the parts: hear a call, ask Claude, and answer with the voice and the bubble."""

import contextlib
import ctypes
import signal
import sys
import time
from ctypes import wintypes
from dataclasses import replace
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QCursor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from my_pet_agent import activity, eyes, memos, models, settings
from my_pet_agent.brain import Brain, Question, Wishes
from my_pet_agent.call import (
    answer_to,
    asks_to_stop,
    is_call,
    is_echo,
    is_japanese,
    is_only_name,
    says_name,
)
from my_pet_agent.ears import Ears, PcEars
from my_pet_agent.live import LiveTranslation
from my_pet_agent.memories import Memories, Update
from my_pet_agent.memories import describe as describe_memory
from my_pet_agent.memories_window import MemoriesWindow
from my_pet_agent.pet_window import MOOD_NAMES, Bubble, PetWindow, announce, screen_reader_running, sure
from my_pet_agent.reminders import LATE, Plan, Reminder, Reminders, describe
from my_pet_agent.reminders_window import RemindersWindow
from my_pet_agent.settings_window import SettingsWindow
from my_pet_agent.translator import Translator
from my_pet_agent.voice import HUSH, speak
from my_pet_agent.watcher import FREE, Moment, Watcher
from my_pet_agent.worker import Worker

GREETING = {"ko": "응, 왜 불렀어?", "ja": "うん、どうしたの？"}
LISTENING = {"auto": "한국어와 일본어로", "ko": "한국어로", "ja": "일본어로"}
LOOKING = {"ko": "화면을 보고 있어…", "ja": "画面を見てるよ…"}
LOOKING_AT = {"ko": "{} 모니터를 보고 있어…", "ja": "{}のモニターを見てるよ…"}
SEARCH = {"ko": "찾아볼게!", "ja": "調べてみるね！"}  # Said at once, because a search takes a while.
SEARCHING = {"ko": "찾아보는 중이야…", "ja": "調べてるよ…"}
SEARCH_FAILED = {"ko": "찾아보다가 문제가 생겼어.", "ja": "調べてる途中で問題が起きちゃった。"}
MEMO = {"ko": "메모", "ja": "メモ"}
MEMO_FAILED = {"ko": "메모를 저장하지 못했어.", "ja": "メモを保存できなかったよ。"}
NOT_SAVED = {"ko": "저장 안 된 이유", "ja": "保存できなかった理由"}
MEMO_LINES, MEMO_LETTERS = 8, 200  # The bubble shows the start of a longer memo.
MEMO_GOES_ON = {"ko": "… 나머지는 '메모 보기'에 있어.", "ja": "… 続きは「메모 보기」にあるよ。"}
REMINDER = {"ko": "알림", "ja": "お知らせ"}
REMINDER_GONE = {"ko": "지운 알림", "ja": "消したお知らせ"}
REMINDER_PROBLEMS = {
    "past": {
        "ko": "그 시각은 벌써 지났어. 언제 알려 줄까?",
        "ja": "その時間はもう過ぎてるよ。いつ知らせようか？",
    },
    "unclear": {
        "ko": "알림을 맞추지 못했어. 언제, 무엇을 알려 줄지 다시 말해 줄래?",
        "ja": "お知らせをセットできなかったよ。いつ、何を知らせるか、もう一度言ってくれる？",
    },
    "unknown": {
        "ko": "그 알림을 찾지 못했어. 어떤 알림이야?",
        "ja": "そのお知らせが見つからなかったよ。どのお知らせ？",
    },
    "unsaved": {"ko": "알림 목록을 저장하지 못했어.", "ja": "お知らせを保存できなかったよ。"},
}
RECORDS = {"ko": "활동 기록", "ja": "活動の記録"}
ON_OFF = {"ko": {True: "켜짐", False: "꺼짐"}, "ja": {True: "オン", False: "オフ"}}
RECORD_PROBLEMS = {
    "unclear": {
        "ko": "활동 기록을 켤지 끌지 못 알아들었어. 다시 말해 줄래?",
        "ja": "活動の記録をつけるのか止めるのか、わからなかったよ。もう一度言ってくれる？",
    },
    "ask": {
        "ko": "처음 켤 때는 무엇을 적는지 알려 줘야 해. 화면에 띄운 안내를 읽고 눌러 줘.",
        "ja": "初めてのときは、何を記録するか知らせることになってるんだ。画面の案内を読んで押してね。",
    },
    "on": {"ko": "활동 기록을 켜지 못했어.", "ja": "活動の記録をつけられなかったよ。"},
    "off": {
        "ko": "지금은 기록을 멈췄지만 저장을 못 해서, 설정 창을 닫거나 나를 다시 켜면 또 기록할 거야.",
        "ja": "今は止めたけど保存できなくて、設定を閉じたり私をつけ直したりすると、また記録しちゃうよ。",
    },
}
TRANSLATING = {"ko": "실시간 번역", "ja": "同時通訳"}
HOW_TO_STOP = {  # With and without the microphone.
    "ko": {True: "멈추려면 '멈춰'라고 하거나 나를 눌러 줘.", False: "멈추려면 나를 누르거나 메뉴에서 꺼 줘."},
    "ja": {
        True: "止めるときは「止めて」って言うか、私をクリックしてね。",
        False: "止めるときは私をクリックするか、メニューで切ってね。",
    },
}
HEARS_THE_PC = {"ko": "이제 PC 소리를 듣고 번역할게.", "ja": "これからPCの音を聞いて訳すね。"}
TRANSLATION_ENDED = {"ko": "번역을 멈췄어.", "ja": "通訳を止めたよ。"}
MEMORY = {"ko": "기억", "ja": "覚えたこと"}
MEMORY_GONE = {"ko": "잊은 기억", "ja": "忘れたこと"}
MEMORY_PROBLEMS = {
    "private": {
        "ko": "전화번호나 카드 번호, 비밀번호 같은 건 기억하지 않아.",
        "ja": "電話番号やカード番号、パスワードみたいなものは覚えないよ。",
    },
    "unknown": {
        "ko": "그 기억을 찾지 못했어. 무엇을 잊을까?",
        "ja": "その記憶が見つからなかったよ。何を忘れようか？",
    },
    "off": {
        "ko": "지금은 기억하기가 꺼져 있어. 켜려면 나를 오른쪽 클릭해서 '기억'의 '기억하기'를 골라 줘.",
        "ja": "今は覚えないことになってるよ。私を右クリックして、「기억」の「기억하기」を選んでね。",
    },
    "unsaved": {"ko": "기억을 저장하지 못했어.", "ja": "記憶を保存できなかったよ。"},
}
MAY_REMEMBER = "대화에서 들은 것을 기억할까요?"
ABOUT_REMEMBERING = (
    "불러 달라는 이름, 취향, 요즘 하는 일, 다가오는 일처럼 이야기하다 들은 것을 펫이 스스로 골라 "
    "이 PC에 글로 저장합니다. 암호화하지는 않습니다.\n\n"
    "기억할 때마다 말풍선에 보여 줍니다. 펫은 누가 말하는지 구별하지 못해서, "
    "곁에 있는 사람의 말을 기억할 수도 있습니다.\n\n"
    "켜 두면 펫과 이야기할 때 기억 목록을 Claude로 보냅니다. "
    "기억은 말로, 또는 '기억 보기'에서 언제든 지울 수 있습니다."
)
REMEMBERING = "이제 들려준 이야기를 기억할게."
NOT_REMEMBERING = "이제 기억하지 않을게. 그동안의 기억은 '기억 보기'에서 지울 수 있어."
NOT_TURNED_ON = "기억하기를 켜지 못했어."
NOT_TURNED_OFF = "지금은 껐지만 저장을 못 해서, 나를 다시 켜면 또 기억할 거야."
LATE_NEWS = {"ko": "늦었지만 알려 줄게.", "ja": "遅くなったけど、お知らせだよ。"}
LIST_LINES = 5  # The bubble shows no more of them, except of those that are gone: nobody could look them up.
AND_MORE = {"ko": "… 그 밖에 {}개", "ja": "… ほかに{}件"}
TIDY_MS = 60 * 60 * 1000
REMINDER_SECONDS = 60  # The user may not be looking when it is time.
REMINDER_WAIT_SECONDS = 60  # The pet may still be getting ready. Later the bubble has to do.
QUIET = timedelta(hours=6)  # Long enough for guests. The next morning the pet may speak first again.
REMINDER_SOON = timedelta(minutes=1)  # First words this short before it would delay it or be cut off.
# Said when Claude has no words for it, because the user counts on this one.
TOO_LONG = {
    "game": {
        "ko": "게임을 정말 오래 했어. 우리 잠깐만 쉬자!",
        "ja": "ゲーム、すごく長くやってるよ。ちょっと休もう！",
    },
    "youtube": {
        "ko": "유튜브를 정말 오래 봤어. 우리 잠깐만 쉬자!",
        "ja": "ユーチューブ、ずっと見てるよ。ちょっと休もう！",
    },
}
MAY_RECORD = "활동 기록을 시작할까요?"
ABOUT_RECORDING = (
    "지금 쓰는 창의 앱 이름과 제목, 쓴 시간을 이 PC에만 적고 30일이 지나면 지웁니다.\n\n"
    "펫이 먼저 말을 걸 때는 앱별 시간 요약을 Claude로 보냅니다. "
    "할 일을 권한 뒤에는 30초 동안 깨어 있어서, 그때 들리는 말도 Claude로 보냅니다.\n\n"
    "창 제목 저장과 먼저 말 걸기는 설정에서 끌 수 있습니다. "
    "한 번 시작한 뒤에는 펫에게 말로도 켜고 끌 수 있습니다."
)
RECORDING = "이제 활동을 기록할게."
NOT_RECORDING = "이제 활동을 기록하지 않을게. 그동안의 기록은 그대로 있어."
DELETE_RECORDS = "그동안의 활동 기록을 모두 지울까요?"
GETTING_READY = "모델을 불러오는 중이야.\n잠깐만 기다려 줘."
VOICE_IS_BACK = "이제 목소리로 말할 수 있어."
ASKS = ("?", "？")  # What the pet says ends with one of these when it wants an answer.
GREETING_WAIT_MS = 1200  # After only the name, wait this long for the rest of the sentence.
ECHO_MS = 400  # Keep ignoring the microphone until the pet's own voice has faded.
TALK_ON_MS = 30_000  # No name is needed when the next sentence starts this soon after an answer.
TALK_ON_WITH_READER_MS = 8_000  # A screen reader talks all the time, and the pet would answer it.
TALK_ON_TRANSLATING_MS = 8_000  # The translation waits only this long for what the user has to say.
READER_CHECK_MS = 5000
READER_CHECKS = 12  # Other programs can turn the signal on, too, so it counts only after a minute.
SENTENCE_MS = 20_000  # The longest sentence to wait for.
ANSWER_SECONDS = 8  # The bubble stays at least this long after the voice has said it.
TELL_PROGRESS_SECONDS = 15
LOADING_PAUSE_SECONDS = 20  # Later downloads leave the bubble when nothing arrives for this long.
NEW_TOPIC_MS = 30_000  # A call this long after an answer usually brings up something new.
FORGET_MS = 10 * 60_000  # A later call starts a new conversation.
ONLY_PET = "my-pet-agent-is-on"  # The same for every copy of the program, wherever it is.
CLOSING_MS = 3_000  # A pet that was just told to quit is gone by then.
ALREADY_ON = (
    "펫이 이미 켜져 있어서 새로 켜지 않았습니다. "
    "다시 켜려면 펫이나 알림 영역의 아이콘을 오른쪽 클릭해 '종료'를 고른 뒤 실행하세요."
)


def reading_seconds(text: str) -> float:
    return 3 + len(text) / (4 if is_japanese(text) else 8)


def _open(window: QWidget) -> None:
    window.show()
    window.raise_()
    window.activateWindow()


class Pet(QObject):
    def __init__(self) -> None:
        super().__init__()
        # idle: dozes until called; open: hears everything; then thinking; talking: goes on hearing.
        self.state = "idle"
        self._names = settings.names()
        answer_to(self._names)
        self.window = PetWindow(self._names["ko"])
        self.bubble = Bubble(self.window)
        self.ears = Ears()
        self.brain = Brain(self._names)
        self.voice = Worker()
        self.live = LiveTranslation(PcEars(), Translator())
        self.watcher = Watcher()
        self.settings = SettingsWindow()
        self.reminders = Reminders()
        self.reminder_list = RemindersWindow(self.reminders)
        self.memories = Memories()
        self.memory_list = MemoriesWindow(self.memories)
        self._ears_ready = self._voice_ready = self._greeted = False
        self._ears_news_waits = False
        self._watching = False  # It sees the screen with every question until it falls asleep.
        self._monitor = 0  # The one it sees then: the main one until Claude chooses another.
        self._monitors = []  # What it was chosen from.
        self._seen: set[int] = set()  # The monitors Claude has seen for this question.
        self._may_look = True  # Claude may ask for the screen, for the sentence that it answers now.
        self._told_not_to_look = False  # Until sleep, or until Claude finds that the user wants it again.
        self._searching = False  # Claude searches the web for the answer.
        self._moment: Moment | None = None  # Claude thinks about what to say first.
        self._words: str | None = None  # They wait until somebody has finished speaking.
        self._name_needed = False  # After these words the pet sleeps until it is called.
        self._asks_to_record = False  # The question is on the screen.
        self._quiet_until = datetime.min  # The user talks to others, so only its name opens its ears.
        self._hearing = False  # Somebody is speaking.
        self._said = self._over = ""  # What the voice says, and what it said when somebody began to speak.
        # Words, their language and `_over`: what Claude thinks about while the pet goes on talking, and what
        # was heard after that.
        self._meanwhile: tuple[str, str, str] | None = None
        self._more: tuple[str, str, str] | None = None
        self._unsaid = 0  # Sentences the voice was given and has not finished.
        self._read_until = 0.0  # When a screen reader is through with the search words.
        self._unread = ""  # What was only shown and not said. It must stay until `_shown_until`.
        self._shown_until = 0.0
        # For live translation: tell how to stop it, once it hears.
        self._explains = self._hears_the_pc = False
        self._listens_first = False  # Before it goes on: the user only called, or was asked something.
        self._translated = False  # When Claude was asked.
        self._translates_for = ""  # What the user spoke then. It need not be what is told.
        self._news = ""  # What to tell between two parts of it.
        self._voice_problem = self._brain_problem = self._clip = None
        self._loading: dict[str, tuple[float, float]] = {}
        self._progress = GETTING_READY
        self._told_tenth = -1
        self._told_at = 0.0
        self._answer = self._memo = ""  # What it says, and what the bubble shows below that.
        # The memo and its seconds until the voice is done, because a screen reader reads it only then.
        self._untold: tuple[str, float] = "", 0
        self._answer_seconds = ANSWER_SECONDS
        self._reminded = ""  # What it has just reminded the user of, until Claude knows it.
        self._talked = True  # Not only a reminder, which Claude does not hear of until the user answers.
        self._due_since: float | None = None
        self._open_until = 0.0
        self._reader_seen = 0  # Checks in a row that found a screen reader.
        self._less_time = False  # Because of a screen reader.

        self._greet = QTimer(self, singleShot=True, interval=GREETING_WAIT_MS)
        self._greet.timeout.connect(lambda: self._reply(GREETING[self.ears.language]))
        self._talk_on = QTimer(self, singleShot=True)
        self._talk_on.timeout.connect(self._fall_asleep)
        self._forget = QTimer(self, singleShot=True, interval=FORGET_MS)
        self._forget.timeout.connect(self.brain.start)
        self._forget_reminded = QTimer(self, singleShot=True, interval=FORGET_MS)
        self._forget_reminded.timeout.connect(self._drop_reminded)
        self._new_topic = self._start_after_answer = False
        self._listen_again = QTimer(self, singleShot=True)
        self._listen_again.timeout.connect(self._stay_open)
        self._translation_read = QTimer(self, singleShot=True)  # When the bubble must stay for now.
        self._translation_read.timeout.connect(self._on_read)
        self._check_reader = QTimer(self, interval=READER_CHECK_MS)
        self._check_reader.timeout.connect(self._look_for_reader)
        self._check_reader.start()
        self._check_reminders = QTimer(self, interval=1000)
        self._check_reminders.timeout.connect(self._look_for_reminders)
        self._check_reminders.start()
        self._tidy = QTimer(self, interval=TIDY_MS)
        self._tidy.timeout.connect(self.memories.drop_what_is_over)
        self._tidy.start()

        self.ears.loading.connect(lambda done, total: self._on_loading("ears", done, total))
        self.ears.ready.connect(self._on_ears_ready)
        self.ears.speaking.connect(self._on_speaking)
        self.ears.quiet.connect(self._on_quiet)
        self.ears.heard.connect(self._on_heard)
        self.ears.failed.connect(self._on_ears_failed)
        self.brain.answered.connect(self._on_answered)
        self.brain.wished.connect(self._on_wished)
        self.brain.searching.connect(self._on_searching)
        self.brain.wants_to_look.connect(self._on_wants_to_look)
        self.brain.kept_quiet.connect(self._on_kept_quiet)
        self.brain.had_enough.connect(self._on_had_enough)
        self.brain.not_for_it.connect(self._on_not_for_it)
        self.brain.failed.connect(self._on_brain_failed)
        self.brain.locked_out.connect(self._on_brain_locked_out)
        self.voice.event.connect(self._on_voice)
        self.live.loading.connect(lambda done, total: self._on_loading("pc", done, total))
        self.live.ready.connect(self._on_translation_ready)
        self.live.say.connect(self._on_translation)
        self.live.failed.connect(self._on_translation_failed)
        self.watcher.moment.connect(self._on_moment)
        self.watcher.failed.connect(self._on_recording_failed)
        self.settings.opened.connect(self._on_settings_opened)
        self.settings.closed.connect(self._on_settings_closed)
        self.settings.graphics_needed.connect(self._stop_voice)

        self.menu = QMenu()
        self._stop_saying = self.menu.addAction("그만 말하기", self._stop_talking)  # First: it is urgent.
        self._stop_saying.setEnabled(False)
        self.menu.addAction("설정", self._open_settings)
        self._listening = self.menu.addAction("듣기", self._toggle_listening)
        self._listening.setCheckable(True)
        self._listening.setChecked(True)
        self._stop_looking = self.menu.addAction(
            "화면 그만 보기", lambda: self._stop_conversation(but_translate=True)
        )
        self._stop_looking.setEnabled(False)
        self._translating = self.menu.addAction("실시간 번역", self._toggle_translating)
        self._translating.setCheckable(True)
        self.menu.addAction("메모 보기", self._show_memos)
        self.menu.addAction("알림 보기", lambda: _open(self.reminder_list))
        memory = self.menu.addMenu("기억")
        self._remembering = memory.addAction("기억하기", self._toggle_remembering)
        self._remembering.setCheckable(True)
        self._remembering.setChecked(settings.is_on("remember"))
        self.brain.remember(self._remembering.isChecked())
        memory.addAction("기억 보기", lambda: _open(self.memory_list))
        records = self.menu.addMenu("활동 기록")
        self._recording = records.addAction("기록하기", self._toggle_recording)
        self._recording.setCheckable(True)
        records.addAction("활동 요약 보기", self._show_activity)
        records.addAction("기록 모두 지우기…", self._delete_activity)
        self.menu.addSeparator()
        self.menu.addAction("종료", QApplication.quit)
        self.window.menu_wanted.connect(lambda at: self.menu.popup(at))
        self.window.clicked.connect(self._on_clicked)
        self.tray = QSystemTrayIcon(self._icon())
        self._show_signs()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_tray)

    def start(self) -> None:
        self.window.move_to_corner()
        self.window.show()
        self.tray.show()
        self._say_it_loads()
        self.brain.start()
        self._start_ears()
        self._start_voice()
        self.watcher.start()
        self._show_signs()
        if self.reminders.lost:  # The greeting tells it, too, but may never come.
            self.tray.showMessage(f"{self._names['ko']}: 알림", RemindersWindow.LOST)
        if self.memories.lost:
            self.tray.showMessage(f"{self._names['ko']}: 기억", MemoriesWindow.LOST)

    def close(self) -> None:
        self.watcher.stop()
        self.live.stop()
        self.ears.stop()
        self.voice.stop()
        self.brain.close()

    # Getting ready

    def _on_loading(self, who: str, done: float, total: float) -> None:
        self._loading[who] = done, total
        if not (self._listening.isChecked() or self.live.on):  # Told to rest, so it is quiet about this, too.
            return
        if not self._bubble_is_free():
            return
        done, total = (sum(amounts) for amounts in zip(*self._loading.values(), strict=True))
        if done >= total:
            self._say_it_loads()
            return
        self._progress = f"모델을 내려받는 중이야. {100 * done / total:.0f}%\n{models.amount(done, total)}"
        # A screen reader reads every announcement to the end, so it gets far fewer than there are changes.
        tenth, now = int(10 * done / total), time.monotonic()
        tell = tenth != self._told_tenth and now - self._told_at > TELL_PROGRESS_SECONDS
        if tell:
            self._told_tenth, self._told_at = tenth, now
        self.bubble.say(self._progress, self._loading_seconds(), aloud=not tell, done=done / total)

    def _say_it_loads(self) -> None:
        self.bubble.say(GETTING_READY, self._loading_seconds(), busy=True)

    def _loading_seconds(self) -> float | None:
        return LOADING_PAUSE_SECONDS if self._greeted else None

    def _bubble_is_free(self) -> bool:
        """Answers and problems must stay readable, so news only follows other news or an empty bubble."""
        news = (GETTING_READY, VOICE_IS_BACK, self._progress)
        return not self.bubble.isVisible() or self.bubble.text in news

    def _start_ears(self) -> None:
        self._ears_ready = self._ears_news_waits = False
        self._loading.pop("ears", None)
        self._language = settings.language()
        self.ears.start(self._language, self._names["ko"])

    def _on_ears_ready(self) -> None:
        self._ears_ready = True
        if self._greeted:
            self._refresh()
            self._ears_news_waits = True
            self._tell_it_listens()
        self._say_hello()

    def _tell_it_listens(self) -> None:
        if not self._ears_news_waits or self.settings.isVisible():  # It is told when the window closes.
            return
        if self.voice.running and not (self._voice_ready or self._voice_problem):  # Then when that is done.
            return
        self._ears_news_waits = False
        if not self._listening.isChecked() or not self._bubble_is_free():
            return
        listening = f"이제 {LISTENING[self._language]} 들을게. '{self._how_to_call()}' 하고 불러 줘."
        news = self._brain_problem or listening
        self.bubble.say(news, reading_seconds(news))

    def _how_to_call(self) -> str:
        # In Japanese a bare name is short enough to be missed more often.
        return (
            self._names["ko"]
            if self.ears.language == "ko"
            else f"{self._names['ja'].removesuffix('ちゃん')}ちゃん"
        )

    def _on_ears_failed(self, reason: str) -> None:
        self._listening.setChecked(False)
        problem = f"{reason} 확인한 뒤 나를 껐다가 다시 켜 줘."
        if self.live.on:  # That hears the PC and not the microphone, so it goes on.
            self.ears.stop()
            self._refresh()
            problem = f"{problem} 번역은 계속할게. {HOW_TO_STOP['ko'][False]}"
            self.tray.showMessage(self._names["ko"], problem)
            self._explains = False  # That just did.
            self._tell_in_between(problem)
            return
        if self.state == "open":
            self._rest("마이크나 음성 인식에 문제가 생김")
        self._stop_listening()
        self.bubble.say(problem)

    def _start_voice(self) -> None:
        self._stop_voice()
        self._voice_problem = None
        self._clip = settings.chosen_voice()
        self.voice.start(speak, str(self._clip.wav), self._clip.text)

    def _stop_voice(self) -> None:
        self._voice_ready = False
        waits, self._unsaid = self._unsaid, 0
        self.voice.stop()
        if self._loading.pop("voice", None) and self.bubble.text == self._progress:
            # This download has stopped, so its numbers must not stay on the screen.
            if self._greeted:
                self.bubble.hide()
            else:
                self._say_it_loads()
        if self.state == "talking":
            self._show_only()
        elif self.state == "translating" and waits:
            self._show_translation()

    def _say_hello(self) -> None:
        listening = self._listening.isChecked()
        if self._greeted or (listening and not self._ears_ready):
            return
        if not (self._voice_ready or self._voice_problem):
            return
        self._greeted = True
        if self.state != "idle":  # Already called while it was getting ready.
            if self.bubble.text in (GETTING_READY, self._progress):
                self.bubble.hide()
            return
        self._refresh()
        if not listening:
            return
        if self._brain_problem:
            self.bubble.say(self._brain_problem)
            return
        hello = f"준비됐어! '{self._how_to_call()}' 하고 불러 줘."
        if self._voice_problem:
            hello += f" 목소리는 못 내서 글로만 답할게. {self._voice_problem}"
        if self.reminders.lost:
            hello += " 맞춰 둔 알림은 읽지 못했어. 다시 맞춰 줘."
        self.bubble.say(hello, reading_seconds(hello))

    # Conversation

    def _set_state(self, state: str) -> None:
        self.state = state
        self._stop_saying.setEnabled(state == "talking")
        self._searching = False
        self._refresh()

    def _may_listen(self) -> bool:
        # Every voice sample says the pet's name, so it does not listen while samples can be played.
        return self._listening.isChecked() and not self.settings.isVisible()

    def _refresh(self) -> None:
        """Match the microphone and the pet's face to the state, the menu and the settings window."""
        if self._searching:
            mood = "searching"
        elif self.state == "thinking" and self._watching:
            mood = "looking"
        elif self.state in ("thinking", "talking", "translating"):
            mood = self.state
        elif not self._may_listen():
            mood = "resting"
        elif self.state == "open":
            mood = "listening"
        else:
            # It must never look awake while it ignores words without its name.
            mood = "dozing" if self._greeted and self._ears_ready else "sleeping"
        self.window.set_mood(mood)
        # While it thinks about what to say first, the user can still call it.
        deaf = mood in ("thinking", "looking", "searching", "resting") and not self._moment
        if mood == "talking":  # When it is done, a screen reader may read the rest.
            reads = self._listen_again.isActive() and screen_reader_running()
            deaf = reads or not self._may_listen()
        if deaf:
            self._hearing = False
            self.ears.cover()
        else:
            self.ears.uncover()

    def _on_speaking(self) -> None:
        self._hearing = True
        reads = time.monotonic() < self._read_until and screen_reader_running()  # The search words, still.
        self._over = self._said if self.state == "talking" and not reads else ""
        self._greet.stop()
        if self.state == "open":
            self._talk_on.start(max(SENTENCE_MS, self._talk_on.remainingTime()))

    def _on_quiet(self) -> None:
        self._hearing = False
        self._say_what_waits()
        if self.state == "open":
            self._talk_on.start(max(0, int((self._open_until - time.monotonic()) * 1000)))

    def _on_heard(self, text: str, language: str) -> None:
        self._hearing = False
        if self._may_listen() and is_call(text):
            self._drop_moment()  # The user comes first.
        self._say_what_waits()
        if self.live.on and self.state in ("translating", "open") and asks_to_stop(text):
            self._stop_translating()
            return
        self._hear(text, language, self._over)

    def _hear(self, text: str, language: str, over: str) -> None:
        """`over` is what the pet was saying when the user began to say this."""
        # A sentence can arrive after the user turned listening off.
        if not self._may_listen() or self.state not in ("idle", "open", "talking", "translating"):
            return
        named = says_name(text) and not says_name(over)  # Or it may have said its name itself.
        called = named and is_call(text)
        meanwhile = over or self._meanwhile
        may_be_for_it = self.state == "open" or (meanwhile and self._may_be_interrupted())
        if not called and (not may_be_for_it or (is_echo(text, over) and not named)):
            return  # Somebody else says it, or it comes out of the speakers.
        if self._meanwhile:
            self._heed_a_no(text)
            if self._more:
                text, over = f"{self._more[0]} {text}", self._more[2] or over
            self._more = text, language, over
            if called:
                self._stop_talking()
            return
        self._take(text, language, over)

    def _take(self, text: str, language: str, over: str) -> None:
        """These words may be for the pet."""
        called = is_call(text) and not says_name(over)
        if called and self.state != "open":
            self._quiet_until, self._name_needed = datetime.min, False
            self.window.hop()
            # Calling only the name starts the timer again, so what was found then still counts.
            paused = FORGET_MS - self._forget.remainingTime() > NEW_TOPIC_MS
            self._new_topic = self._forget.isActive() and (self._new_topic or paused)
            if self.state == "translating":
                self._pause_translating()
            elif self.state == "talking":
                self._stop_talking()
        if over and not called:
            self._ask_meanwhile(text, language, over)
            return
        self._listen_again.stop()
        self.ears.language = language
        if is_only_name(text):
            self._talked = True
            self._listens_first = True
            self._stay_open()
            self._greet.start()
            return
        self._ask(text, language, over)

    def _may_be_interrupted(self) -> bool:
        """The pet talks with the user, so what it hears meanwhile can be for it without its name."""
        if self.live.on and not self._listens_first:  # The PC's sound can come out of the speakers.
            return False
        return self.state == "talking" and not self._name_needed and datetime.now() >= self._quiet_until

    def _ask(self, text: str, language: str, over: str) -> None:
        for timer in (self._greet, self._talk_on, self._forget, self._listen_again):
            timer.stop()
        self.ears.language = language
        if self._untold[0] or not over:  # Otherwise it belongs to an older answer.
            self._memo = self._untold[0]
        picture = self._look(text)
        self._set_state("thinking")
        if picture:
            self._say_it_looks()
        else:
            self.bubble.say("…", aloud=True)
        self._put_to_claude(Question(text, language, picture, over=over, stopped=True))

    def _ask_meanwhile(self, text: str, language: str, over: str) -> None:
        """Go on talking until Claude has found out whether the user wants something else."""
        for timer in (self._greet, self._talk_on, self._forget):
            timer.stop()
        self._meanwhile = text, language, over
        self._may_look = True
        self._heed_a_no(text)
        if self.state != "talking":  # It has just finished.
            self._set_state("talking")
        self._put_to_claude(Question(text, language, over=over))

    def _put_to_claude(self, question: Question) -> None:
        self._talked = True
        if self._start_after_answer:  # The conversation before knows an old name or too much.
            self._start_after_answer = False
            self.brain.start()
        self._seen = {self._monitor} if question.picture else set()
        known = {"new_topic": self._new_topic, "may_look": self._may_look and self._sees_more()}
        known |= {"reminders": self.reminders.for_claude(), "reminded": self._reminded}
        self._translated = self.live.on
        known["recording"], known["translating"] = self.watcher.recording, self._translated
        known["told_not_to_look"] = self._told_not_to_look
        known["memories"] = self.memories.for_claude() if self._remembering.isChecked() else ""
        known["monitors"] = eyes.for_claude(self._monitor if question.picture else None)
        self.brain.ask(replace(question, **known))
        self._new_topic = False

    def _break_off(self) -> None:
        """What Claude thought about meanwhile was for the pet, so that comes first now."""
        if not self._meanwhile or self.state == "thinking":
            return
        self.ears.language = self._meanwhile[1]
        self._listen_again.stop()
        self._set_state("thinking")
        if self._unsaid:
            self.voice.send(HUSH)

    def _end_meanwhile(self) -> tuple[str, str, str] | None:
        """Claude is done with it. Returns what the user has said since."""
        if self._meanwhile and self._hearing and not self._over:
            self._over = self._meanwhile[2]  # The user is still saying more, and only began after the talk.
        self._break_off()
        more, self._meanwhile, self._more = self._more, None, None
        return more

    def _asks_again(self) -> bool:
        """Ask once more with everything, when the user had not said all of it."""
        asked = self._meanwhile
        more = self._end_meanwhile()
        if more:
            self._ask(f"{asked[0]} {more[0]}", asked[1], asked[2])
        return more is not None

    def _on_had_enough(self) -> None:
        if self.state == "thinking":  # It has stopped already.
            self._set_state("talking")
        if self.state == "talking":
            self._stop_talking()
            self._hear_more()

    def _on_not_for_it(self) -> None:
        if self.state != "talking":
            self._on_had_enough()  # There is nothing to go on with.
            return
        self._meanwhile = None
        if not self._unsaid and not self._listen_again.isActive():
            self._stay_open()
        self._hear_more()

    def _hear_more(self) -> None:
        """Go on with what was said while Claude was thinking about the words before."""
        more, self._meanwhile, self._more = self._more, None, None
        if more and self.state in ("open", "talking"):
            self._take(*more)

    def _look(self, text: str) -> str | None:
        """A picture of the screen, but only from a request to look until the end of that conversation."""
        self._may_look = True
        if not self._heed_a_no(text) and eyes.asks_to_look(text):
            self._watch(True)
            self._told_not_to_look = False
        if self._may_look and eyes.names_a_monitor(text) and len(eyes.monitors()) > 1:
            return None  # Claude chooses the monitor first, so no other one is sent.
        if self._monitors != eyes.monitors():  # One came or went, so the number may mean another one.
            self._monitor = 0
        picture = eyes.picture(self._monitor) if self._watching else None
        if picture is None:
            self._watch(False)
        return picture

    def _heed_a_no(self, text: str) -> bool:
        """Close the eyes at once, whatever Claude makes of these words."""
        if eyes.refuses_to_show(text):
            self._may_look = False
            self._stop_watching()
        elif eyes.asks_to_stop(text):
            self._watch(False)
        else:
            return False
        return True

    def _on_wants_to_look(self, number: int) -> None:
        """Claude found that it cannot answer without the screen, or without another monitor."""
        if self._asks_again():
            return
        monitors = eyes.monitors()
        monitor = number - 1 if 0 < number <= len(monitors) else 0
        may_look = self._may_look and monitor not in self._seen
        picture = eyes.picture(monitor) if may_look else None
        if picture is None:
            self.brain.refuse_to_show()
            return
        self._monitor, self._monitors = monitor, monitors
        self._told_not_to_look = False
        self._watch(True)
        self._refresh()
        self._say_it_looks()
        self._seen.add(monitor)
        self.brain.show(picture, eyes.for_claude(monitor), self._sees_more())

    def _sees_more(self) -> bool:
        return len(self._seen) < len(eyes.monitors())

    def _say_it_looks(self) -> None:
        language = self.ears.language
        other = LOOKING_AT[language].format(eyes.side(self._monitor, language))
        self.bubble.say(other if self._monitor else LOOKING[language])

    def _stop_watching(self) -> None:
        self._watch(False)
        self._told_not_to_look = True

    def _watch(self, on: bool) -> None:
        self._watching = on
        self._stop_looking.setEnabled(on)
        self._show_signs()
        if not on:
            self._monitor = 0
            self.brain.forget_picture()

    def _show_signs(self) -> None:
        """The user can always see that the pet looks at the screen, records, or hears what the PC plays."""
        recording, translating = self.watcher.recording, self.live.on
        self._recording.setChecked(recording)
        self._translating.setChecked(translating)
        self.window.set_watching(self._watching)
        self.window.set_recording(recording)
        self.window.set_translating(translating)
        signs = ["화면 보기 켜짐"] * self._watching + ["활동 기록 중"] * recording
        signs += ["실시간 번역 중"] * translating
        self.tray.setToolTip(": ".join([self._names["ko"], *([", ".join(signs)] if signs else [])]))

    def _on_moment(self, moment: Moment) -> None:
        """Speak first, unless the pet is busy or told to rest, or has just had a conversation."""
        told = self._reminded and self.bubble.isVisible()  # The user may not have seen the reminder yet.
        soon = self.reminders.is_due(datetime.now() + REMINDER_SOON)
        busy = self.state != "idle" or self._hearing or self._forget.isActive() or told or soon
        if busy or not self._greeted or not self._may_listen():
            return
        if datetime.now() < self._quiet_until and moment.kind == FREE:  # Too long is still too long.
            return
        self._moment = moment
        self._talked = True
        self._set_state("thinking")  # Without a bubble: Claude may find nothing to say.
        self.brain.ask(Question(moment.facts, self.ears.language, may_look=False, first=True))

    def _on_kept_quiet(self) -> None:
        self.brain.start()  # The next conversation need not know about this.
        self._end_moment()

    def _end_moment(self, words: str = "") -> None:
        """Say Claude's words. Without any, only what went on for too long is told."""
        if self._hearing:  # It may become a call.
            self._words = words
            return
        moment, self._moment, self._words = self._moment, None, None
        self.watcher.take(moment)
        if not words and moment.kind in TOO_LONG:
            words = TOO_LONG[moment.kind][self.ears.language]
        if not words:
            self._rest("먼저 할 말이 없음")
            return
        self.watcher.spoke(moment)
        # Nobody expects a voice now. It must not talk over a screen reader, which reads the bubble instead.
        self._reply(words, aloud=not screen_reader_running())
        self._name_needed = moment.kind in TOO_LONG  # What a game or video says is not for Claude.

    # Live translation

    def _translate_as_wished(self, wish: str) -> tuple[str, str]:
        """What to say when it went wrong, and what the bubble shows."""
        language = self.ears.language
        into = wish if wish in TRANSLATING else language
        if not self.live.on and wish == "off":
            return "", ""
        if wish == "off":
            self._end_translation()
            return "", f"\n\n{TRANSLATING[language]}: {ON_OFF[language][False]}"
        if self.live.on:
            if wish == "on" and language == self._translates_for:
                return "", ""  # Another language that the user has chosen stays.
            self._translates_for = language
            if into != self.live.language:
                self.live.turn_to(into)
            return "", ""
        if self._translated or not self._may_listen():  # The user stopped it while Claude was thinking.
            return TRANSLATION_ENDED[language], ""
        self._start_translating(into, explains=False)  # The bubble does it already.
        return "", f"\n\n{TRANSLATING[language]}: {ON_OFF[language][True]}\n{HOW_TO_STOP[language][True]}"

    def _toggle_translating(self) -> None:
        if self.live.on:
            self._stop_translating()
            return
        self._drop_moment()
        self._start_translating(self.ears.language, explains=True)
        if self.state == "translating":
            self._say_it_loads()

    def _start_translating(self, language: str, explains: bool) -> None:
        """Hear and translate at once, but say it only after the answer that is on its way."""
        self._explains, self._hears_the_pc = explains, False
        self._translates_for = self.ears.language
        self.live.start(language)
        if self.state in ("thinking", "talking"):
            self.live.wait()
        else:
            self._go_on_translating()
        self._show_signs()

    def _pause_translating(self) -> None:
        """The user calls. After the answer it goes on with all that was heard meanwhile."""
        self.live.wait()
        self._translation_read.stop()
        if self._unsaid:
            self.voice.send(HUSH)

    def _go_on_translating(self) -> None:
        self._listens_first = False
        for timer in (self._greet, self._talk_on):
            timer.stop()
        self._watch(False)
        self._set_state("translating")
        self._let_it_be_read()

    def _let_it_be_read(self) -> None:
        """With a voice, go on at once and keep what is unread below the parts. Otherwise wait."""
        left = self._shown_until - time.monotonic()
        if left > 0 and (not self._voice_ready or screen_reader_running()):
            self.live.wait()
            self._translation_read.start(int(left * 1000))
        else:
            self._tell_next()

    def _on_read(self) -> None:
        self._shown_until = 0.0
        self._tell_next()

    def _still_unread(self) -> str:
        return self._unread if time.monotonic() < self._shown_until else ""

    def _is_telling(self) -> bool:
        """Something is being said, or has to stay in the bubble because no voice said it."""
        return self._unsaid > 0 or self._translation_read.isActive()

    def _tell_in_between(self, news: str) -> None:
        self._news = f"{self._news}\n\n{news}" if self._news else news
        if self.state == "translating" and not self._is_telling():
            self._tell_next()

    def _tell_next(self) -> None:
        """What was in the bubble is done or stays below, so the next part may take its place."""
        self._look_for_reminders()
        if self.state != "translating":
            return
        news, self._news = self._news, ""
        if self._explains and self._hears_the_pc:
            self._explains, language = False, self.ears.language
            how = f"{HEARS_THE_PC[language]} {HOW_TO_STOP[language][self._may_listen()]}"
            news = f"{news}\n\n{how}" if news else how
        if not news:
            self.live.said()
            return
        news += self._still_unread()
        reading = reading_seconds(news)
        self.bubble.say(news, reading)
        self._unread, self._shown_until = f"\n\n{news}", time.monotonic() + reading
        self._let_it_be_read()

    def _on_translation_ready(self) -> None:
        self._loading.pop("pc", None)
        self._hears_the_pc = True
        if self._bubble_is_free():  # Also after a long download that hid what the answer said about it.
            self._explains = True
        if self._explains and self.state == "translating" and not self._is_telling():
            self._tell_next()

    def _on_translation(self, text: str) -> None:
        self._answer, self._memo = text, self._still_unread()
        if self._voice_ready:
            self.bubble.say(text + self._memo, aloud=True)
            self._say(text)
        else:
            self._show_translation()

    def _show_translation(self) -> None:
        """Without a voice, the next part comes when this one can have been read."""
        shown = self._answer + self._memo
        reading = reading_seconds(shown)
        self.bubble.say(shown, reading + ANSWER_SECONDS)
        self._translation_read.start(int(reading * 1000))

    def _on_translation_failed(self, reason: str) -> None:
        self._stop_translating(f"{TRANSLATION_ENDED[self.ears.language]} {reason}")

    def _on_clicked(self) -> None:
        if self.live.on:
            self._stop_translating()
        else:
            self._stop_saying.trigger()  # Nothing happens while that is disabled.

    def _stop_translating(self, problem: str = "") -> None:
        if self.state == "translating" or (self.state == "open" and not problem):
            self._rest("실시간 번역을 멈춤")
        else:
            self._end_translation()
        if problem:
            self._tell(problem)
        elif self.state == "idle":  # A screen reader has said it already, because the sign is gone.
            self.bubble.say(TRANSLATION_ENDED[self.ears.language], 3, aloud=True)

    def _end_translation(self) -> None:
        """At once, in the middle of a word. Only an answer or a reminder is still said."""
        self.live.stop()
        self._explains, self._news = False, ""
        self._translation_read.stop()
        self._loading.pop("pc", None)
        if self.state == "translating":
            self.bubble.hide()
            self._shown_until = 0.0
            if self._unsaid:
                self.voice.send(HUSH)
        self._show_signs()

    def _say_what_waits(self) -> None:
        if self._words is not None:
            self._end_moment(self._words)

    def _drop_moment(self) -> None:
        """The watcher does not learn of it, so the moment may come again."""
        if self._moment:
            self._moment = self._words = None
            self.brain.start()
            self._rest("먼저 하려던 말을 그만둠")

    def _on_searching(self, words: str) -> None:
        self._break_off()
        if self.state != "thinking":
            return
        language = self.ears.language
        if self._voice_ready and not self._searching:
            self._say(SEARCH[language])
        self._searching = True
        self._refresh()
        shown = f"{SEARCHING[language]}\n{words}"
        self.bubble.say(shown, aloud=self._voice_ready)
        if self._voice_ready:  # The voice does not say what goes out to the web.
            announce(self.bubble, words)
        self._read_until = max(time.monotonic(), self._read_until) + reading_seconds(shown)

    def _on_answered(self, text: str) -> None:
        if self._asks_again():
            return
        self._brain_problem = None
        if self._moment:
            self._end_moment(text)
        else:
            self._drop_reminded()
            self._listens_first = self.live.on and text.endswith(ASKS)
            self._reply(text)

    def _on_wished(self, text: str, wishes: Wishes) -> None:
        more = self._end_meanwhile()
        self._brain_problem = None
        self._drop_reminded()
        translated, done = self.live.on, []
        if wishes.stop_looking:
            self._stop_watching()
        if wishes.update:
            done.append(self._learn(wishes.update))
        if wishes.plan:
            done.append(self._arrange(wishes.plan))
        if wishes.record:
            done.append(self._switch_recording(wishes.record))
        if wishes.memo:
            done.append(self._keep_memo(wishes.memo))
        if wishes.translate:
            done.append(self._translate_as_wished(wishes.translate))
        problems = " ".join(problem for problem, _ in done if problem)
        if wishes.sleep and not problems:  # Most problems end with a question to the user.
            self._quiet_until = datetime.now() + QUIET
            if wishes.translate in ("", "off"):
                self._end_translation()
        shown = "".join(shown for _, shown in done)
        if more:  # Claude knows only what was said first, and that is done now.
            said = problems or text
            self._keep_untold(f"\n\n{said}{shown}" if said else shown, ANSWER_SECONDS)
            self._ask(*more)
            return
        self._listens_first = translated and (problems or text).endswith(ASKS)
        self._reply(problems or text, shown)

    def _keep_memo(self, memo: str) -> tuple[str, str]:
        """What to say when it went wrong, and what the bubble shows."""
        language = self.ears.language
        try:
            memos.save(memo)
        except OSError as problem:
            return MEMO_FAILED[language], f"\n\n{NOT_SAVED[language]}: {problem.strerror or problem}"
        start = "\n".join(memo.splitlines()[:MEMO_LINES])[:MEMO_LETTERS].rstrip()
        return "", f"\n\n{MEMO[language]}: {start}{'' if start == memo else MEMO_GOES_ON[language]}"

    def _learn(self, update: Update) -> tuple[str, str]:
        """What to say when it went wrong, and what the bubble shows."""
        language, problem, reason = self.ears.language, update.problem, ""
        if not self._remembering.isChecked():  # Turned off while Claude was thinking.
            problem = "off"
        if not problem:
            try:
                changed = zip((MEMORY, MEMORY_GONE), self.memories.apply(update), strict=True)
                return "", "".join(
                    self._list(title, [describe_memory(memory, language) for memory in found])
                    for title, found in changed
                )
            except KeyError:
                problem = "unknown"
            except OSError as error:
                problem, reason = "unsaved", f"\n\n{NOT_SAVED[language]}: {error.strerror or error}"
        return "" if update.unasked else MEMORY_PROBLEMS[problem][language], reason

    def _arrange(self, plan: Plan) -> tuple[str, str]:
        """What to say when it went wrong, and what the bubble shows."""
        language, reason = self.ears.language, ""
        if not plan.problem:
            try:
                added, removed = self.reminders.apply(plan)
                return "", self._list_reminders(REMINDER_GONE, removed) + self._list_reminders(
                    REMINDER, added
                )
            except KeyError:
                plan.problem = "unknown"
            except OSError as problem:
                plan.problem = "unsaved"
                reason = f"\n\n{NOT_SAVED[language]}: {problem.strerror or problem}"
        return REMINDER_PROBLEMS[plan.problem][language], reason

    def _list_reminders(self, title: dict[str, str], reminders: list[Reminder]) -> str:
        language = self.ears.language
        return self._list(title, [f"{one.about} — {describe(one, language)}" for one in reminders])

    def _list(self, title: dict[str, str], entries: list[str]) -> str:
        language = self.ears.language
        lines = [f"{title[language]}: {entry}" for entry in entries]
        if len(lines) > LIST_LINES and title not in (MEMORY_GONE, REMINDER_GONE):
            lines[LIST_LINES:] = [AND_MORE[language].format(len(lines) - LIST_LINES)]
        return "\n\n" + "\n".join(lines) if lines else ""

    def _look_for_reminders(self) -> None:
        now = datetime.now()
        if not self.reminders.is_due(now):
            self._due_since = None
            return
        if self._due_since is None:
            self._due_since = time.monotonic()
        if self.state in ("thinking", "talking") and not self._moment:  # The user waits for an answer.
            return
        if self.state == "open" and (self._hearing or self._greet.isActive()):
            return
        if self.state == "translating" and (self._is_telling() or time.monotonic() < self._shown_until):
            return  # The user can stop it until this part ends, and read what is below it.
        speaks = self._voice_ready or self._voice_problem or not self.voice.running
        hears = self._ears_ready or not self._listening.isChecked()  # The user may want to answer.
        if not (speaks and hears) and time.monotonic() - self._due_since < REMINDER_WAIT_SECONDS:
            return
        if due := self.reminders.take_due(now):
            self._drop_moment()  # Nobody waits for what it wanted to say first.
            self.live.wait()
            self._remind(due, now)

    def _remind(self, due: list[Reminder], now: datetime) -> None:
        late = [reminder for reminder in due if now - reminder.at >= LATE]
        lines = [reminder.say for reminder in due if reminder not in late]
        if late:
            language = "ja" if is_japanese(late[0].say) else "ko"
            lines += [LATE_NEWS[language], *(reminder.say for reminder in late)]
        self._reminded = ", ".join(reminder.about for reminder in due)
        self._forget_reminded.start()
        self._talked = False
        self.window.hop()
        self.tray.showMessage(f"{self._names['ko']}: 알림", self._reminded)
        # Also aloud beside a screen reader, which may not read the bubble while another program is in use.
        self._reply(" ".join(lines), self._list_reminders(REMINDER, due), REMINDER_SECONDS)

    def _drop_reminded(self) -> None:
        self._reminded = ""

    def _reply(self, text: str, memo: str = "", seconds: float = ANSWER_SECONDS, aloud: bool = True) -> None:
        self._talk_on.stop()
        self._keep_untold(memo, seconds)
        self._answer, (self._memo, self._answer_seconds) = text, self._untold
        self._set_state("talking")
        if text and self._voice_ready and aloud:  # No text would only stop the voice.
            self._say(text)
        else:
            self._show_only()

    def _keep_untold(self, memo: str, seconds: float) -> None:
        """Below what was cut off before everybody could read it, because the later line may undo that."""
        before, left = self._untold
        self._untold = before + memo, max(seconds, left) if before else seconds

    def _say(self, text: str) -> None:
        self._unsaid += 1
        self._said = text
        self.voice.send(text)

    def _stop_talking(self) -> None:
        """The user has heard enough. Then it goes on as if the pet had said all of it.

        What it did is done, so the bubble still tells that.
        """
        self._stop_saying.setEnabled(False)
        self._answer, self._memo, self._answer_seconds = "", self._memo.strip(), 0
        self._read_until = 0.0
        reading = reading_seconds(self._memo)
        self.bubble.say(self._memo, reading, aloud=self._unsaid > 0)
        if self._unsaid:
            self.voice.send(HUSH)  # The rest happens when the voice has finished.
        else:
            self._listen_after(reading, self._memo)

    def _show_only(self) -> None:
        self._said = ""
        self.window.set_mouth(0)
        shown = self._answer + self._memo
        reading = reading_seconds(shown)
        self.bubble.say(shown, reading + self._answer_seconds)
        self._listen_after(reading, shown)

    def _listen_after(self, reading: float, unread: str) -> None:
        """Listen again, but not while a screen reader says the text aloud: the pet must not answer that."""
        self._untold = "", 0
        self._unread = f"\n\n{unread.strip()}" if unread else ""
        self._shown_until = time.monotonic() + (reading if unread else 0)
        left = max(0, self._read_until - time.monotonic()) + reading
        self._listen_again.start(max(int(left * 1000) if screen_reader_running() else 0, ECHO_MS))
        self._refresh()

    def _on_voice(self, name: str, value: object) -> None:
        if name == "ready":
            self._voice_ready = True
            self._tell_it_listens()
            hears = self._ears_ready or not self._listening.isChecked()
            if self._greeted and hears and self.bubble.text == GETTING_READY:
                self.bubble.say(VOICE_IS_BACK, reading_seconds(VOICE_IS_BACK))
            self._say_hello()
        elif name == "started" and self.state == "talking" and self._unsaid == 1:
            self.bubble.say(self._answer + self._memo, aloud=True)
        elif name == "loading":
            self._on_loading("voice", *value)
        elif name == "level":
            self.window.set_mouth(value)
        elif name == "finished":
            self._unsaid -= 1
            if not self._unsaid:
                self._said = ""
            self.window.set_mouth(0)  # It may have been stopped in the middle of a word.
            if self.state == "translating" and not self._unsaid:
                self.bubble.say(self._answer + self._memo, ANSWER_SECONDS, aloud=True)
                self._tell_next()
                return
            if self.state != "talking" or self._unsaid:  # "찾아볼게!" ended, and the answer comes next.
                return
            if self._listen_again.isActive():  # It was cut off for something that is only shown.
                return
            shown = self._answer + self._memo
            # The voice did not read the memo. After a stop from the menu a screen reader may talk, too.
            reading = reading_seconds(shown) if self._memo or not self._answer else 0
            if self.bubble.text == shown:
                self.bubble.say(shown, max(reading, self._answer_seconds), aloud=True)
                if self._memo:
                    announce(self.bubble, self._memo.strip())
            self._listen_after(reading, self._memo)
        elif name == "failed":
            self._voice_ready = False
            waits, self._unsaid = self._unsaid, 0
            self._voice_problem = str(value)
            self._loading.pop("voice", None)
            if self.state == "talking":
                self._show_only()
            elif self.state == "translating" and waits:
                self._show_translation()
            problem = f"목소리를 못 내게 됐어. 글로만 답할게. {value}"
            if self.live.on:
                self._tell_in_between(problem)
                self._ears_news_waits = False  # This matters more.
            elif self._greeted and self.state != "talking":
                self.bubble.say(problem, reading_seconds(problem))
                self._ears_news_waits = False
            self._say_hello()

    def _on_brain_locked_out(self, reason: str) -> None:
        self._break_off()
        self._brain_problem = reason
        if self._moment:
            self._end_moment()
            return
        self._start_after_answer = False  # The next conversation is a new one anyway.
        shown, self._untold = reason + self._untold[0], ("", 0)
        self._rest("Claude에 연결하지 못함")
        self.bubble.say(shown, reading_seconds(shown) if self._greeted else None)

    def _on_brain_failed(self, reason: str) -> None:
        self._end_meanwhile()
        if self._moment:  # The user asked nothing, so there is nothing to explain.
            self._end_moment()
            return
        self._listens_first = self.live.on
        if self._searching and self._voice_ready:  # It promised aloud to look it up.
            self._reply(SEARCH_FAILED[self.ears.language], f"\n\n{reason}")
            return
        self._watch(False)
        self._reply(reason, aloud=False)  # And stay awake, so that the user can simply say it again.

    def _stay_open(self) -> None:
        if self._meanwhile:  # What Claude finds out decides how it goes on.
            return
        if self._start_after_answer:
            self._start_after_answer = False
            self.brain.start()
        if self._talked:  # Otherwise reminders could keep an old conversation and its pictures forever.
            self._forget.start()
        if self.live.on and not (self._listens_first and self._may_listen()):
            self._go_on_translating()
            return
        if not self._may_listen():
            self._rest("듣기가 꺼져 있거나 설정 창이 열려 있음")
            return
        if datetime.now() < self._quiet_until:
            self._rest("자거나 조용히 있어 달라고 함")
            return
        if self._name_needed:
            self._rest("오래 한다고 알린 뒤라 이름을 기다림")
            return
        self._less_time = self._reader_seen >= READER_CHECKS
        talk_on = TALK_ON_WITH_READER_MS if self._less_time else TALK_ON_MS
        if self.live.on:
            talk_on = TALK_ON_TRANSLATING_MS
        self._open_until = time.monotonic() + talk_on / 1000
        self._talk_on.start(max(SENTENCE_MS, talk_on) if self._hearing else talk_on)
        self._set_state("open")

    def _look_for_reader(self) -> None:
        self._reader_seen = self._reader_seen + 1 if screen_reader_running() else 0

    def _fall_asleep(self) -> None:
        if self.live.on:
            self._go_on_translating()
            return
        reader = ", 화면 낭독기 때문에 8초만 기다림" if self._less_time else ""
        self._rest(f"말이 없었음{reader}")
        announce(self.window, MOOD_NAMES["dozing"])  # Not everybody sees that it dozes.

    def _rest(self, why: str) -> None:
        self._end_translation()
        slept = self.state == "idle"
        for timer in (self._greet, self._talk_on, self._listen_again):
            timer.stop()
        self._watch(False)
        self._meanwhile = self._more = None
        if self._untold[0]:  # The user called in the middle of the answer, and then said nothing.
            announce(self.window, self._untold[0].strip())
            self._untold = "", 0
        self._told_not_to_look = False
        self._name_needed = False
        self._set_state("idle")
        if not slept:  # Nothing that was said goes in here.
            with contextlib.suppress(OSError, ValueError):  # Not every terminal or file can take it.
                print(f"{time.strftime('%H:%M:%S')} 잠듦: {why}", flush=True)

    # Menu and settings

    def _on_tray(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.menu.popup(QCursor.pos())

    def _on_settings_opened(self) -> None:
        self._stop_conversation()
        self._translating.setEnabled(False)  # The account and the voice may change.

    def _open_settings(self) -> None:
        _open(self.settings)

    def _show_memos(self) -> None:
        try:
            memos.show()
        except OSError as problem:
            self.bubble.say(f"메모 폴더를 열지 못했어. {problem.strerror or ''}".strip(), 8)

    def _toggle_remembering(self) -> None:
        on = self._remembering.isChecked()
        if on:
            self._remembering.setChecked(False)  # The user may talk to the pet before agreeing.
            self._remembering.setEnabled(False)  # Only the open question decides.
            agreed = sure("기억하기", MAY_REMEMBER, ABOUT_REMEMBERING, "기억 시작")
            self._remembering.setEnabled(True)
            if not agreed:
                return
        news = REMEMBERING if on else NOT_REMEMBERING
        try:
            settings.turn("remember", on)
        except OSError as problem:
            news = f"{NOT_TURNED_ON if on else NOT_TURNED_OFF} {problem.strerror or problem}"
            on = False
        self._remembering.setChecked(on)
        self.brain.remember(on)
        self._start_over()  # Claude still knows them, or not yet what to do with them.
        self._tell(news)

    def _toggle_recording(self) -> None:
        if self._asks_to_record:  # Only the open question decides.
            self._show_signs()
            return
        on = self._recording.isChecked()
        if on:
            self._asks_to_record = True
            agreed = sure("활동 기록", MAY_RECORD, ABOUT_RECORDING, "기록 시작")
            self._asks_to_record = False
            if not agreed:
                self._show_signs()
                return
        if problem := self._record(on):
            self._tell(f"{RECORD_PROBLEMS['on' if on else 'off']['ko']} {problem}")
        else:
            self._tell(RECORDING if on else NOT_RECORDING)

    def _record(self, on: bool) -> str:
        """Returns why the choice could not be saved."""
        if not on:
            self.watcher.stop()  # Even when the choice cannot be saved.
            self._drop_moment()
        try:
            settings.turn("record", on)
        except OSError as problem:
            return problem.strerror or str(problem)
        else:
            self.watcher.start()
            return ""
        finally:
            self._show_signs()

    def _switch_recording(self, wish: str) -> tuple[str, str]:
        """What to say when it went wrong, and what the bubble shows."""
        language, on = self.ears.language, wish == "on"
        if on and not (settings.agreed_to_record() or self.watcher.recording):
            wish = "ask"
            if not self._asks_to_record:  # The user may ask again before reading it.
                QTimer.singleShot(0, self._recording.trigger)
        if wish not in ("on", "off"):
            return RECORD_PROBLEMS[wish][language], ""
        done = self.watcher.recording == settings.is_on("record") == on
        if not done and (problem := self._record(on)):
            return RECORD_PROBLEMS[wish][language], f"\n\n{NOT_SAVED[language]}: {problem}"
        return "", f"\n\n{RECORDS[language]}: {ON_OFF[language][self.watcher.recording]}"

    def _show_activity(self) -> None:
        self.watcher.save()
        try:
            activity.show(datetime.now().date())
        except OSError as problem:
            self.bubble.say(f"활동 요약을 열지 못했어. {problem.strerror or ''}".strip(), 8)

    def _delete_activity(self) -> None:
        if not sure("활동 기록", DELETE_RECORDS, "되돌릴 수 없습니다.", "모두 지우기"):
            return
        self._drop_moment()  # It came from these records.
        try:
            self.watcher.forget()
            news = "활동 기록을 모두 지웠어."
        except OSError as problem:
            news = f"활동 기록을 다 지우지 못했어. {problem.strerror or ''}".strip()
        self._tell(news)

    def _on_recording_failed(self, reason: str) -> None:
        self._tell(f"활동을 기록하지 못하고 있어. {reason}")

    def _tell(self, news: str) -> None:
        if self.state == "idle":
            self.bubble.say(news, reading_seconds(news))
        else:  # The bubble holds an answer.
            self.tray.showMessage(self._names["ko"], news)

    def _on_settings_closed(self, name_problems: dict[str, str]) -> None:
        QTimer.singleShot(ECHO_MS, self._on_settings_gone)
        self._translating.setEnabled(True)
        self.watcher.start()  # With the new limits.
        self._show_signs()
        loads = not self.voice.running or settings.chosen_voice() != self._clip
        if loads:
            self._start_voice()
        renamed = settings.names() != self._names
        if renamed:
            self._rename()
        moved = settings.is_on("api_key") != self.brain.own_key
        if moved:
            self._brain_problem = None  # It was about the other account.
        if renamed or moved:
            self._start_over()
        if self._listening.isChecked() and (renamed or settings.language() != self._language):
            self.ears.stop()
            self._start_ears()
            loads = True
        if loads and self._listening.isChecked() and self._bubble_is_free():
            self._say_it_loads()
        if name_problems:  # The window is gone, and the user may be calling the new name already.
            self._tell(" ".join(["이름을 바꾸지 못했어.", *name_problems.values()]))

    def _rename(self) -> None:
        self._names = settings.names()
        answer_to(self._names)
        self.window.rename(self._names["ko"])
        self._show_signs()  # The tray icon shows the name, too.
        self.brain.rename(self._names)

    def _start_over(self) -> None:
        """Only a new conversation knows a new name or uses another account."""
        if self.state == "idle":
            self.bubble.hide()  # It may still tell the old name, or what was wrong with the other account.
        if self.state in ("thinking", "talking"):  # A sign-in problem would cut the answer off.
            self._start_after_answer = True
        else:
            self.brain.start()

    def _on_settings_gone(self) -> None:
        self._refresh()
        self._tell_it_listens()

    def _toggle_listening(self) -> None:
        if self._listening.isChecked():
            self._start_ears()
            self._refresh()
            self._say_it_loads()
        else:
            self._stop_listening()
            self.bubble.say("이제 안 들을게.", 3)

    def _stop_listening(self) -> None:
        self.ears.stop()
        self._stop_conversation()

    def _stop_conversation(self, but_translate: bool = False) -> None:
        """Stop waiting for more, but let an answer that is on its way finish."""
        self._drop_moment()
        self._more = None
        if self.state == "thinking" and self._watching and not self._searching:
            self.bubble.say("…", aloud=True)
        self._watch(False)
        self._may_look = False  # Also not for the answer that is on its way.
        self._told_not_to_look = self.state != "idle"  # Asleep, there is nothing to say no to.
        if but_translate and self.live.on:
            self._refresh()
            return
        if self.state in ("open", "translating"):
            self._rest("설정이나 메뉴에서 대화를 멈춤")
        else:
            self._end_translation()
            self._refresh()

    def _icon(self) -> QIcon:
        picture = QPixmap(self.window.size())
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        self.window.render(painter, QPoint())
        painter.end()
        return QIcon(picture)


def is_only_pet() -> bool:
    """Whether no other pet of this user is on. Then none can start until this process ends.

    Windows gives the mutex back even when the process is killed. A file could stay behind.
    """
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = wintypes.HANDLE, wintypes.DWORD
    mutex = kernel32.CreateMutexW(None, False, ONLY_PET)  # Never closed, so it lasts as long as the pet.
    free, left_behind = 0, 0x80  # Anything else: another pet has it, maybe one run as administrator.
    return kernel32.WaitForSingleObject(mutex, CLOSING_MS) in (free, left_behind)


def run() -> int:
    if not is_only_pet():
        print(ALREADY_ON, file=sys.stderr)
        return 1
    app = QApplication(sys.argv)
    app.setApplicationName("my-pet-agent")
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C in the terminal ends the pet.
    pet = Pet()
    app.aboutToQuit.connect(pet.close)
    pet.start()
    return app.exec()
