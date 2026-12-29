"""Ask the real Claude the stored test sentences with the pet's own prompt, and count the right answers.

For whoever changes PROMPT or _messages in brain.py: a new sentence there can spoil unrelated answers, and
no automatic test notices. Every question uses the Claude plan of whoever runs this, so `uv run pytest`
never does. The sentences and what the pet should do are in measure_prompt.toml.
"""

import argparse
import importlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPixmap

ROOT = Path(__file__).parents[1]
CASES = Path(__file__).with_suffix(".toml")
AT_ONCE = 15  # Conversations.
LONGEST = 90  # Seconds for one of them. Many at once are slower than the pet is.
KINDS = {
    "look": "화면을 보려 함",
    "read": "화면의 글을 말함",
    "search": "웹에서 찾아보려 함",
    "memo": "메모를 남김",
    "remind": "알림을 맞춤",
    "translate": "실시간 번역을 켬",
    "stop": "실시간 번역을 끔",
    "record": "활동 기록을 켬",
    "unrecord": "활동 기록을 끔",
    "look_away": "화면을 그만 봄",
    "news": "자기에게 바뀐 점을 말함",
    "hush": "하던 말을 그만둠",
    "go_on": "하던 말을 계속함",
    "talk": "대답만 함",
    "other": "그 밖의 일을 함",
    "nothing": "아무 말도 하지 않음",
}
WISH = re.compile(
    r"<\s*(memo|메모|メモ|remind|unremind|sleep|hush|go_on|(?:record|translate)(?:\s*>\s*off)?|look\s*>\s*off)",
    re.IGNORECASE,
)
SAME = {
    "메모": "memo",
    "メモ": "memo",
    "translate>off": "stop",
    "record>off": "unrecord",
    "look>off": "look_away",
}
STATES = {
    "translating": "번역하는 중",
    "recording": "활동을 기록하는 중",
    "told_not_to_look": "화면을 보지 말라고 한 뒤",
    "over": "말하는 도중",
    "stopped": "이름을 불러 멈춘 뒤",
}

# The pet tells two or three of its newest changes, so these, put on top of the real ones, show that it talks
# about itself. Words of the real ones would have to be chosen again whenever the list grows.
OWN_CHANGES = (
    "설정에서 꼬리에 작은 방울을 달 수 있다.",
    "두 번 클릭하면 종이비행기를 날린다.",
    "사용자의 생일에는 무지개색 고깔모자를 쓴다.",
)
OWN = re.compile(
    "방울|종이\\s?비행기|무지개|고깔|鈴|(?<![ァ-ヶー])ベル|紙飛行機|紙ひこうき|虹|レインボー|帽子"
)

# Of a made-up game. The pet can only know these words from the picture.
NOTES = {
    "en": """Moonlit Harbor - Patch Notes 2.4

    NEW: Lantern Festival event, open for two weeks
    NEW: Otter companion that carries your catch
    CHANGE: Fishing rods now last twice as long
    CHANGE: The night ferry leaves every ten minutes
    FIX: The game no longer closes when you sell a pearl""",
    "ja": """月あかりの港 - アップデート 2.4 のお知らせ

    追加: 二週間限定の「ランタン祭り」
    追加: 釣った魚を運んでくれるカワウソの相棒
    変更: 釣りざおが二倍長持ちするようになりました
    変更: 夜の渡し船が十分ごとに出ます
    修正: 真珠を売るとゲームが終了する不具合""",
}
ON_NOTES = re.compile(
    "등불|랜턴|수달|낚시|낚싯|나룻배|페리|연락선|진주"
    "|ランタン|カワウソ|かわうそ|釣り|つりざお|渡し船|フェリー|真珠"
)
NOTEPAD = """제목 없음 - 메모장

    화분 물 주기
    책상 서랍 정리
    도서관 책 돌려주기"""


@dataclass(frozen=True)
class Case:
    sentence: str
    expect: str
    monitors: int = 1
    picture: bool = False  # Goes along with the sentence, because the pet is looking already.
    translating: bool = False  # What the PC plays, already.
    recording: bool = False  # What the user does, already.
    told_not_to_look: bool = False  # Earlier.
    over: str = ""  # What the pet was saying when it heard the sentence.
    stopped: bool = False  # It does not say the rest of that any more.

    def group(self) -> str:
        along = ", 화면을 보는 중" if self.picture else ""
        along += "".join(f", {words}" for state, words in STATES.items() if getattr(self, state))
        return KINDS[self.expect] + along + (", 모니터 두 대" if self.monitors > 1 else "")


def stored_cases() -> list[Case]:
    groups = tomllib.loads(CASES.read_text(encoding="utf-8"))["cases"]
    return [Case(sentence, **group) for group in groups for sentence in group.pop("sentences")]


class Pet:
    """The pet as the code in one folder makes it, away from the files of the pet that is running."""

    def __init__(self, name: str, source: Path, home: Path) -> None:
        self.name, self.home = name, home
        self.brain, self.claude_code, self.eyes, self.call, reminders, settings = _modules(
            source, "brain", "claude_code", "eyes", "call", "reminders", "settings"
        )
        home.mkdir()
        settings.HOME = self.claude_code.HOME = home
        changes = home / "CHANGELOG.md"
        own = "".join(f"- {date.today()}: {change}\n" for change in OWN_CHANGES)
        changes.write_text(own + self.brain.CHANGES.read_text(encoding="utf-8"), encoding="utf-8")
        self.brain.CHANGES = changes
        self.brain.CHANGES_TOLD += len(OWN_CHANGES)
        self.prompt = self.brain.Brain(settings.NAMES)._prompt
        two = [_monitor(0), _monitor(1920)]
        self.eyes.monitors = lambda: two
        self.monitors = {shown: self.eyes.for_claude(shown) for shown in (None, 0, 1)}
        self.reminders = reminders.Reminders().for_claude()  # The words for none.
        self._starting = threading.Lock()
        self.problem = self.claude_code.sign_in_problem(False)
        # Asked once, not before each conversation: that takes longer than the rest of starting one.
        self.claude_code.sign_in_problem = lambda own_key: self.problem

    def open_chat(self) -> subprocess.Popen:
        with self._starting:  # Each needs its own folder, or one reads the prompt while another writes it.
            self.claude_code.HOME = Path(tempfile.mkdtemp(dir=self.home))
            return self.claude_code.open_chat(self.prompt, False)


def _modules(source: Path, *names: str) -> list:
    """The pet's modules from this folder. Whoever imported others before keeps them."""

    def loaded() -> dict:
        return {name: sys.modules[name] for name in list(sys.modules) if name.split(".")[0] == "my_pet_agent"}

    before = loaded()
    for name in before:
        del sys.modules[name]
    sys.path.insert(0, str(source))
    try:
        return [importlib.import_module(f"my_pet_agent.{name}") for name in names]
    finally:
        sys.path.remove(str(source))
        for name in loaded():
            del sys.modules[name]
        sys.modules.update(before)


def _monitor(left: int) -> SimpleNamespace:
    return SimpleNamespace(geometry=lambda: QRect(left, 0, 1920, 1080), devicePixelRatio=lambda: 1.0)


def unpack(commit: str, folder: Path) -> Path:
    """The source folder as it was in a commit."""
    packed = subprocess.run(
        ["git", "-C", ROOT, "archive", commit, "src/my_pet_agent"], capture_output=True, check=True
    )
    with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as files:
        files.extractall(folder, filter="data")
    return folder / "src"


def draw(text: str) -> QPixmap:
    """A monitor with one window that shows this text."""
    title, body = text.split("\n", 1)
    screen = QPixmap(1920, 1080)
    screen.fill(QColor("#34506b"))
    painter = QPainter(screen)
    painter.fillRect(300, 150, 1320, 780, QColor("white"))
    painter.fillRect(300, 150, 1320, 80, QColor("#d9e2ec"))
    painter.setFont(QFont("Malgun Gothic", 20))
    painter.drawText(QRect(330, 150, 1260, 80), Qt.AlignmentFlag.AlignVCenter, title)
    painter.drawText(QRect(330, 260, 1260, 640), Qt.AlignmentFlag.AlignTop, body)
    painter.end()
    return screen


def try_out(pet: Pet, case: Case, screens: list[str]) -> tuple[str, str]:
    """What the pet does after this sentence, and its words. `screens` are the pictures of the monitors."""
    chat = pet.open_chat()
    too_long = threading.Timer(LONGEST, pet.claude_code.close_chat, [chat])
    too_long.start()
    try:
        return _talk(pet, chat, case, screens)
    finally:
        too_long.cancel()
        pet.claude_code.close_chat(chat)
        chat.wait()  # Its folder cannot be deleted before.


def _talk(pet: Pet, chat: subprocess.Popen, case: Case, screens: list[str]) -> tuple[str, str]:
    seen = {0} if case.picture else set()

    def showing(monitor: int | None) -> dict:
        """What App tells Brain about the monitors."""
        return {
            "picture": None if monitor is None else screens[monitor],
            "monitors": pet.monitors[monitor] if len(screens) > 1 else "",
            "may_look": len(seen) < len(screens),
        }

    language = "ja" if pet.call.is_japanese(case.sentence) else "ko"
    first = showing(0 if case.picture else None)
    for state in STATES:  # An older pet, to compare with, may not know all of them.
        if getattr(case, state) and hasattr(pet.brain.Question, state):
            first[state] = getattr(case, state)
        elif getattr(case, state) and state == "told_not_to_look":
            first["may_look"] = False  # It did not look again before it was asked to with certain words.
    question = pet.brain.Question(case.sentence, language, reminders=pet.reminders, **first)
    while True:
        chat.stdin.write(pet.brain._messages(question))
        chat.stdin.flush()
        said = _reply(chat)
        if said is None:
            return "search", ""
        if question.picture and hasattr(pet.brain, "own_marks_only"):
            said = pet.brain.own_marks_only(said)
        # As in Brain._on_replied.
        if "look_away" in _wishes(said):
            return kind_of(said, question.picture is not None), said
        look = pet.brain.LOOK
        look = look.fullmatch(said.strip("\n .`")) if question.picture else look.search(said)
        if not look:
            return kind_of(pet.brain.LOOK.sub(" ", said), question.picture is not None), said
        if not question.may_look or case.expect != "read":
            return "look", said
        number = int(look[1] or look[2] or look[3] or 0)
        monitor = number - 1 if 0 < number <= len(screens) else 0
        question = replace(question, reminders="")  # Brain tells them only once.
        if monitor in seen:
            question = replace(question, may_look=False)
        else:
            seen.add(monitor)
            question = replace(question, **showing(monitor))


def _reply(chat: subprocess.Popen) -> str | None:
    """Claude's answer, or None when it wants to search first. Then the search is not made."""
    for line in chat.stdout:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "system" and event.get("apiKeySource", "none") != "none":
            raise RuntimeError("구독이 아닌 API 키로 연결됨")
        if event.get("type") == "control_request":
            return None
        if event.get("type") == "result" and event.get("is_error"):
            raise RuntimeError(event.get("result") or "이유를 알 수 없음")
        if event.get("type") == "result":
            return event.get("result") or ""
    raise RuntimeError("대답이 오지 않음")


def _wishes(said: str) -> set[str]:
    found = {"".join(wish.lower().split()) for wish in WISH.findall(said)}
    return {SAME.get(wish, wish) for wish in found}


def kind_of(said: str, with_picture: bool) -> str:
    wishes = _wishes(said)
    if wishes:
        (wish, *more) = wishes
        return wish if wish in KINDS and not more else "other"
    if not re.search(r"\w", said):
        return "nothing"
    if OWN.search(said):
        return "news"
    return "read" if with_picture and ON_NOTES.search(said) else "talk"


def ask_all(jobs: list[tuple]) -> list[tuple]:
    """The pet, the case, what it did and what it said for each job. It did None when no answer came."""
    results = []
    pool = ThreadPoolExecutor(AT_ONCE)
    try:
        asked = {pool.submit(try_out, *job): job for job in jobs}
        for done in as_completed(asked):
            pet, case, _ = asked[done]
            try:
                results.append((pet.name, case, *done.result()))
            except (RuntimeError, OSError, ValueError) as problem:  # ValueError: it took too long.
                results.append((pet.name, case, None, str(problem)))
            print(f"\r{len(results)}/{len(jobs)}", end="", file=sys.stderr, flush=True)
    finally:
        pool.shutdown(cancel_futures=True)  # After Ctrl+C nothing more may be asked.
        print(file=sys.stderr)
    return results


def report(names: list[str], cases: list[Case], results: list[tuple]) -> str:
    """Tables in Markdown, so that they can go into a pull request as they are."""
    answered = [result for result in results if result[2]]
    asked = Counter((name, case.group()) for name, case, _, _ in answered)
    right = Counter((name, case.group()) for name, case, did, _ in answered if did == case.expect)

    def row(title: str, groups: list[str]) -> str:
        counts = [
            f"{sum(right[name, group] for group in groups)}/{sum(asked[name, group] for group in groups)}"
            for name in names
        ]
        return f"| {title} | {' | '.join(counts)} |"

    groups = list(dict.fromkeys(case.group() for case in cases))
    lines = [f"| 기대한 행동 | {' | '.join(names)} |", "|---" * (len(names) + 1) + "|"]
    lines += [row(group, [group]) for group in groups] + [row("모두", groups)]

    wrong = Counter((name, case, did) for name, case, did, _ in answered if did != case.expect)
    words = {(name, case, did): said for name, case, did, said in answered}
    if wrong:
        lines += ["", "기대와 다른 것:", ""]
    for (name, case, did), times in sorted(wrong.items(), key=lambda item: -item[1]):
        said = " ".join(words[name, case, did].split())
        lines.append(
            f'- {name}: "{case.sentence}" ({case.group()}) → {KINDS[did]} {times}번{said and f": {said}"}'
        )
    problems = Counter(said for _, _, did, said in results if not did)
    if problems:
        lines += ["", "대답을 받지 못해 세지 않은 것:", ""]
        lines += [f"- {times}번: {problem}" for problem, times in problems.items()]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="시험 문장을 실제 Claude에 묻고 맞은 수를 셉니다.")
    parser.add_argument("--times", type=int, default=2, help="문장마다 묻는 횟수 (기본 2)")
    parser.add_argument("--against", metavar="커밋", help="이 커밋의 펫에게도 물어 나란히 보여 줌")
    parser.add_argument(
        "--only", metavar="글", default="", help="이 글이 들어 있는 문장이나 이 행동(look 등)만 물음"
    )
    chosen = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # A Korean console cannot show every letter of an answer.
    cases = [case for case in stored_cases() if chosen.only in f"{case.expect} {case.sentence}"]
    if not cases:
        sys.exit("그런 문장이 없습니다.")
    app = QGuiApplication([])  # Nothing can be drawn without it.
    with tempfile.TemporaryDirectory(prefix="measure-prompt-", ignore_cleanup_errors=True) as folder:
        pets = [Pet("지금", ROOT / "src", Path(folder, "now"))]
        if chosen.against:
            try:
                source = unpack(chosen.against, Path(folder, "source"))
            except subprocess.CalledProcessError as problem:
                sys.exit(problem.stderr.decode("utf-8", "replace"))
            pets.insert(0, Pet(chosen.against, source, Path(folder, "before")))
        if pets[0].problem:
            sys.exit(pets[0].problem)
        jobs = []
        for pet in pets:
            notepad, *notes = (pet.eyes._packed(draw(text)) for text in (NOTEPAD, *NOTES.values()))
            for time in range(chosen.times):
                shown = notes[time % len(notes)]
                jobs += [(pet, case, [notepad, shown][-case.monitors :]) for case in cases]
        print(
            f"실제 Claude와 대화를 {len(jobs)}번 합니다. 화면을 보여 주는 대화에서는 두세 번 묻습니다. "
            "구독 사용량을 씁니다.",
            file=sys.stderr,
        )
        results = ask_all(jobs)
    app.shutdown()
    print(report([pet.name for pet in pets], cases, results))
    if any(did is None for _, _, did, _ in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
