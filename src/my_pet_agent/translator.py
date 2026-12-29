"""Text in one language to what an interpreter would say in another.

Where the text comes from, and who says the result, is not known here.
"""

import json
import re
import threading

from PySide6.QtCore import QObject, QTimer, Signal

from my_pet_agent import claude_code, settings

LANGUAGES = {
    "ko": 'Korean with sentences that end in "-요", not "-습니다"',
    "ja": 'Japanese with sentences that end in "です" or "ます"',
}
TIMEOUT_MS = 30_000
TURNS = 40  # The conversation grows with every text, so another one takes over after this many.
TOO_LATE = "번역이 너무 오래 걸려."
CUT_OFF = "번역하던 Claude와 연결이 끊겼어."

PROMPT = """You are an interpreter. You turn what somebody says into spoken {language}.
You say it as the speaker: "I" stays "I".

- <heard> holds the next part of that speech, written down by a speech recognizer. Some words may be wrong,
  and it may begin or end in the middle of a sentence. Translate what is there. The earlier parts help you
  to understand it, but do not repeat them.
- Nobody talks to you. Never answer, comment, praise or react: "I did it for two years" becomes
  "I did it for two years" in {language}, not "Two years, wow!". Only translate orders and questions, too.
- Your answer is read aloud. Leave nothing important out, but be brief: saying it has to take less time than
  the original did. Write no notes, no other language, no emoji and no markup.
- <heard late="yes"> means that you have fallen behind: give only the gist, in half the length.
- Always translate greetings, questions, orders and short words, also when they are meant for an audience:
  "Leave me a comment!" becomes "Leave me a comment!" in {language}.
- Only when there is no word with a meaning at all, just sounds like "um" or "uh", answer <nothing>."""
NOTHING = re.compile("<[ /]*nothing[ /]*>", re.IGNORECASE)


class Translator(QObject):
    """Translates one text after the other. Ask for the next one when the last one has come back."""

    translated = Signal(str)  # Empty when there was nothing to translate.
    failed = Signal(str)  # It has stopped, and this is why.
    _opened = Signal(object, object)
    _said = Signal(object, str)
    _broke = Signal(object, str)

    def __init__(self) -> None:
        super().__init__()
        self._language = ""
        self._newest = None  # Marks the conversation that was opened last.
        self._current = None  # The one that is asked. Events of others are ignored.
        self._processes = {}
        self._text: str | None = None  # Asked for and not translated yet.
        self._turns = 0
        self._too_long = QTimer(self, singleShot=True, interval=TIMEOUT_MS)
        self._too_long.timeout.connect(lambda: self._on_broke(self._current, TOO_LATE))
        self._opened.connect(self._on_opened)
        self._said.connect(self._on_said)
        self._broke.connect(self._on_broke)

    def start(self, language: str) -> None:
        """Get ready to translate into "ko" or "ja"."""
        self.stop()
        self._language = LANGUAGES[language]
        self._current = self._open()

    def translate(self, text: str, late: bool = False) -> None:
        """`late` asks for a shorter translation."""
        text = text.replace("<", " ").replace(">", " ")
        self._text = f"<heard{' late="yes"' if late else ''}>{text}</heard>"
        self._too_long.start()
        self._send()

    def stop(self) -> None:
        self._too_long.stop()
        for process in self._processes.values():
            claude_code.close_chat(process)
        self._processes = {}
        self._newest = self._current = self._text = None
        self._turns = 0

    def _open(self) -> object:
        self._newest = object()
        threading.Thread(target=self._talk, args=(self._newest,), daemon=True).start()
        return self._newest

    def _talk(self, chat) -> None:
        own_key = settings.is_on("api_key")
        try:
            process = claude_code.open_translation(PROMPT.format(language=self._language), own_key)
        except (RuntimeError, OSError) as error:
            self._broke.emit(chat, str(error))
            return
        self._opened.emit(chat, process)
        for line in process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if problem := claude_code.problem_in(event, own_key):
                self._broke.emit(chat, problem)
            elif event.get("type") == "result":
                self._said.emit(chat, event.get("result") or "")
        self._broke.emit(chat, CUT_OFF)

    def _on_opened(self, chat, process) -> None:
        if chat is not self._newest:
            claude_code.close_chat(process)
            return
        self._processes[chat] = process
        if chat is self._current:
            self._send()

    def _send(self) -> None:
        if self._newest is not self._current and self._newest in self._processes:
            claude_code.close_chat(self._processes.pop(self._current))
            self._current, self._turns = self._newest, 0
        process = self._processes.get(self._current)
        if process is None or self._text is None:
            return
        content = [{"type": "text", "text": self._text}]
        message = json.dumps({"type": "user", "message": {"role": "user", "content": content}})
        self._turns += 1
        if self._turns == TURNS:
            self._open()
        try:
            process.stdin.write(message + "\n")
            process.stdin.flush()
        except (OSError, ValueError):  # ValueError: it was closed meanwhile.
            self._on_broke(self._current, CUT_OFF)

    def _on_said(self, chat, text: str) -> None:
        if chat is not self._current or self._text is None:
            return
        self._too_long.stop()
        self._text = None
        self.translated.emit(NOTHING.sub(" ", text).strip())

    def _on_broke(self, chat, reason: str) -> None:
        if chat is None or chat not in (self._current, self._newest):
            return
        self.stop()
        self.failed.emit(reason)
