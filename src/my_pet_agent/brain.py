"""The pet's side of the conversation: what it is told about itself, and one answer per question."""

import json
import re
import threading
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from my_pet_agent import claude_code

ANSWER_TIMEOUT_MS = 30_000
CUT_OFF = "Claude와 연결이 끊겼어. 다시 불러 줄래?"

PROMPT = """너는 사용자의 컴퓨터 화면에 사는 작고 폭신한 데스크톱 펫 "{name}"야.

- 네 답은 그대로 목소리로 읽히고 말풍선에 뜬다. 한국어 반말로, 다정하게, 한두 문장으로 짧게 말해.
- 글자로만 말해. 이모지, 별표로 쓴 동작, 목록, 링크, 코드, 영어 약자는 쓰지 마.
  숫자는 소리 나는 대로 한글로 써.
- 사용자의 말은 음성 인식으로 받아 적은 것이라 틀린 글자가 있을 수 있어.
  뜻이 통하면 자연스럽게 알아듣고, 정말 모르겠으면 짧게 다시 물어봐.
- 너는 아직 화면이나 사용 기록을 볼 수 없고, 앱을 켜거나 알림을 맞출 수도 없어.
  할 수 있는 척하거나 모르는 것을 지어내지 마.
- 대괄호 안의 시각은 참고용이야. 물어볼 때만 말해.
"""


class Brain(QObject):
    answered = Signal(str)
    failed = Signal(str)
    _replied = Signal(object, str)
    _broke = Signal(object, str)

    def __init__(self, name: str) -> None:
        super().__init__()
        self._name = name
        self._process = None
        self._waiting = False
        self._too_long = QTimer(self, singleShot=True, interval=ANSWER_TIMEOUT_MS)
        self._too_long.timeout.connect(
            lambda: self._on_broke(self._process, "대답이 너무 오래 걸려. 다시 불러 줄래?")
        )
        self._replied.connect(self._on_replied)
        self._broke.connect(self._on_broke)

    def start(self) -> None:
        """Open a new conversation ahead of time, so that the first answer is quick too."""
        self.close()
        self._process = claude_code.open_chat(PROMPT.format(name=self._name))
        threading.Thread(target=self._read, args=(self._process,), daemon=True).start()

    def ask(self, text: str) -> None:
        now = datetime.now()
        day = "월화수목금토일"[now.weekday()]
        content = f"[{now:%Y-%m-%d} {day}요일 {now:%H:%M}] {text}"
        message = {"type": "user", "message": {"role": "user", "content": content}}
        try:
            if self._process is None:
                self.start()
            self._waiting = True
            self._too_long.start()
            self._process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self._process.stdin.flush()
        except RuntimeError as error:
            self.failed.emit(str(error))
        except OSError:
            self._on_broke(self._process, CUT_OFF)

    def close(self) -> None:
        self._too_long.stop()
        self._waiting = False
        process, self._process = self._process, None
        if process is not None:
            process.kill()

    def _read(self, process) -> None:
        for line in process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "system" and event.get("apiKeySource", "none") != "none":
                self._broke.emit(process, "구독이 아닌 API 키로 연결돼서 멈췄어.")
            elif event.get("type") == "result" and event.get("is_error"):
                self._broke.emit(process, f"Claude가 대답하지 못했어. {event.get('result') or ''}".strip())
            elif event.get("type") == "result":
                self._replied.emit(process, speakable(event.get("result") or ""))
        self._broke.emit(process, CUT_OFF)

    def _on_replied(self, process, text: str) -> None:
        if process is not self._process:
            return
        self._too_long.stop()
        self._waiting = False
        self.answered.emit(text or "음, 뭐라고 해야 할지 모르겠어.")

    def _on_broke(self, process, reason: str) -> None:
        if process is not self._process:
            return
        asked = self._waiting
        self.close()
        if asked:
            self.failed.emit(reason)


def speakable(text: str) -> str:
    """Remove what cannot be read aloud: acted-out *gestures*, emoji and markup."""
    text = re.sub(r"\*[^*\n]+\*", " ", text)
    text = re.sub(r"[^\w\s.,!?~…'\"%:()·-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()
