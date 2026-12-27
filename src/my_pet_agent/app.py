"""Connects the parts: hear a call, ask Claude, and answer with the voice and the bubble."""

import signal
import sys
import threading

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from my_pet_agent import settings
from my_pet_agent.brain import Brain
from my_pet_agent.call import is_call, is_only_name
from my_pet_agent.claude_code import sign_in_problem
from my_pet_agent.ears import Ears
from my_pet_agent.pet_window import Bubble, PetWindow
from my_pet_agent.settings_window import SettingsWindow
from my_pet_agent.voice import speak
from my_pet_agent.worker import Worker

NAME = "모모"
GREETING = "응, 왜 불렀어?"
GREETING_WAIT_MS = 1200  # After only the name, wait this long for the rest of the sentence.
ECHO_MS = 400  # Keep ignoring the microphone until the pet's own voice has faded.
TALK_ON_MS = 8_000  # No name is needed when the next sentence starts this soon after an answer.
SENTENCE_MS = 20_000  # The longest sentence to wait for.
FORGET_MS = 10 * 60_000  # A later call starts a new conversation.


def reading_seconds(text: str) -> float:
    return 3 + len(text) / 8


class Pet(QObject):
    _sign_in_checked = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.state = "idle"  # idle: needs its name; open: listens to everything; then thinking and talking.
        self.window = PetWindow(NAME)
        self.bubble = Bubble(self.window)
        self.ears = Ears(NAME)
        self.brain = Brain(NAME)
        self.voice = Worker()
        self.settings = SettingsWindow()
        self._ears_ready = self._voice_ready = self._greeted = False
        self._voice_problem = self._sign_in_problem = self._clip = None
        self._answer = ""

        self._greet = QTimer(self, singleShot=True, interval=GREETING_WAIT_MS)
        self._greet.timeout.connect(lambda: self._reply(GREETING))
        self._talk_on = QTimer(self, singleShot=True)
        self._talk_on.timeout.connect(self._rest)
        self._forget = QTimer(self, singleShot=True, interval=FORGET_MS)
        self._forget.timeout.connect(self.brain.start)
        self._listen_again = QTimer(self, singleShot=True, interval=ECHO_MS)
        self._listen_again.timeout.connect(self._stay_open)

        self.ears.ready.connect(self._on_ears_ready)
        self.ears.speaking.connect(self._on_speaking)
        self.ears.heard.connect(self._on_heard)
        self.ears.failed.connect(self._on_ears_failed)
        self.brain.answered.connect(self._reply)
        self.brain.failed.connect(self._on_brain_failed)
        self.voice.event.connect(self._on_voice)
        self.settings.opened.connect(self._pause)
        self.settings.closed.connect(self._resume)
        self.settings.graphics_needed.connect(self._stop_voice)
        self._sign_in_checked.connect(self._on_sign_in_checked)

        self.menu = QMenu()
        self.menu.addAction("설정", self._open_settings)
        self._listening = self.menu.addAction("듣기", self._toggle_listening)
        self._listening.setCheckable(True)
        self._listening.setChecked(True)
        self.menu.addSeparator()
        self.menu.addAction("종료", QApplication.quit)
        self.window.menu_wanted.connect(lambda at: self.menu.popup(at))
        self.tray = QSystemTrayIcon(self._icon())
        self.tray.setToolTip(NAME)
        self.tray.setContextMenu(self.menu)

    def start(self) -> None:
        self.window.move_to_corner()
        self.window.show()
        self.tray.show()
        self.bubble.say("준비하는 중이야. 처음 켤 때는 모델을 내려받느라 오래 걸려.")
        threading.Thread(target=lambda: self._sign_in_checked.emit(sign_in_problem()), daemon=True).start()
        self.ears.start()
        self._start_voice()

    def close(self) -> None:
        self.ears.stop()
        self.voice.stop()
        self.brain.close()

    # Getting ready

    def _on_sign_in_checked(self, problem: str | None) -> None:
        self._sign_in_problem = problem
        if problem is None:
            self.brain.start()
        else:
            self.bubble.say(problem)

    def _on_ears_ready(self) -> None:
        self._ears_ready = True
        self._say_hello()

    def _on_ears_failed(self, reason: str) -> None:
        self._listening.setChecked(False)
        if self.state == "open":
            self._rest()
        self.bubble.say(f"{reason} 메뉴에서 '듣기'를 다시 켜 줘.")

    def _start_voice(self) -> None:
        self._stop_voice()
        self._voice_problem = None
        self._clip = settings.chosen_voice()
        self.voice.start(speak, str(self._clip.wav), self._clip.text)

    def _stop_voice(self) -> None:
        self._voice_ready = False
        self.voice.stop()
        if self.state == "talking":
            self._listen_again.start()

    def _say_hello(self) -> None:
        if self._greeted or not self._ears_ready or not (self._voice_ready or self._voice_problem):
            return
        self._greeted = True
        self._rest()
        if self._sign_in_problem:
            self.bubble.say(self._sign_in_problem)
            return
        hello = f"준비됐어! '{NAME}야' 하고 불러 줘."
        if self._voice_problem:
            hello += f" 목소리는 못 내서 글로만 답할게. {self._voice_problem}"
        self.bubble.say(hello, reading_seconds(hello))

    # Conversation

    def _on_speaking(self) -> None:
        self._greet.stop()
        if self.state == "open":
            self._talk_on.start(SENTENCE_MS)

    def _on_heard(self, text: str) -> None:
        if self.state not in ("idle", "open") or (self.state == "idle" and not is_call(text, NAME)):
            return
        if is_only_name(text, NAME):
            self._stay_open()
            self._greet.start()
            return
        self.state = "thinking"
        self._greet.stop()
        self._talk_on.stop()
        self._forget.stop()
        self.ears.cover()
        self.window.set_mood("thinking")
        self.bubble.say("…")
        self.brain.ask(text)

    def _reply(self, text: str) -> None:
        self.state = "talking"
        self._talk_on.stop()
        self._answer = text
        self.ears.cover()
        if self._voice_ready:
            self.voice.send(text)
        else:
            self._show_only(text)

    def _show_only(self, text: str) -> None:
        self.bubble.say(text)
        self._listen_again.start()

    def _on_voice(self, name: str, value: object) -> None:
        if name == "ready":
            self._voice_ready = True
            self._say_hello()
        elif name == "started" and self.state == "talking":
            self.window.set_mood("talking")
            self.bubble.say(self._answer)
        elif name == "level":
            self.window.set_mouth(value)
        elif name == "finished" and self.state == "talking":
            self._listen_again.start()
        elif name == "failed":
            self._voice_ready = False
            self._voice_problem = str(value)
            if self.state == "talking":
                self._show_only(self._answer)
            elif self._greeted:
                self.bubble.say(f"목소리를 못 내게 됐어. 글로만 답할게. {value}")
            self._say_hello()

    def _on_brain_failed(self, reason: str) -> None:
        self._rest()
        self.bubble.say(reason, reading_seconds(reason))

    def _stay_open(self) -> None:
        self._forget.start()
        if not self._listening.isChecked():
            self._rest()
            return
        self.state = "open"
        if not self.settings.isVisible():
            self.ears.uncover()
        self.window.set_mood("listening")
        self._talk_on.start(TALK_ON_MS)

    def _rest(self) -> None:
        self.state = "idle"
        for timer in (self._greet, self._talk_on, self._listen_again):
            timer.stop()
        if not self.settings.isVisible():
            self.ears.uncover()
        self.window.set_mood("idle" if self._greeted else "sleeping")
        if self._answer and self.bubble.text == self._answer:
            self.bubble.hide()

    # Menu and settings

    def _open_settings(self) -> None:
        self.settings.show()
        self.settings.raise_()
        self.settings.activateWindow()

    def _pause(self) -> None:
        """Stop listening while voices are previewed, because every sample says the pet's name."""
        self.ears.cover()

    def _resume(self) -> None:
        if self.state in ("idle", "open"):
            QTimer.singleShot(ECHO_MS, self.ears.uncover)
        if not self.voice.running or settings.chosen_voice() != self._clip:
            self._start_voice()

    def _toggle_listening(self) -> None:
        if self._listening.isChecked():
            self.ears.start()
            self.bubble.say("이제 다시 들을게.", 3)
        else:
            self.ears.stop()
            if self.state == "open":
                self._rest()
            self.bubble.say("이제 안 들을게.", 3)

    def _icon(self) -> QIcon:
        picture = QPixmap(self.window.size())
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        self.window.render(painter, QPoint())
        painter.end()
        return QIcon(picture)


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("my-pet-agent")
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C in the terminal ends the pet.
    pet = Pet()
    app.aboutToQuit.connect(pet.close)
    pet.start()
    return app.exec()
