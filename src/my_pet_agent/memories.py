"""What the pet knows about the user from their talks, kept in one file on this PC."""

import contextlib
import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from my_pet_agent.kept import Kept, clean, describe_day

LETTERS = 80
MOST = 50  # All of them go to Claude with every conversation.
OVER = timedelta(days=14)  # So long after its day, something that was coming up is forgotten.
OLD = timedelta(days=60)  # "These days" may not be true any more.
REMEMBER = re.compile(r"<remember[^<>]*>(.*?)(?:</remember>|$)", re.DOTALL | re.IGNORECASE)
FORGET = re.compile(r"<forget[^<>]*>(.*?)(?:</forget>|$)", re.DOTALL | re.IGNORECASE)
COMING = re.compile(r"\s*(\d{4}-\d{2}-\d{2})(?:\s+(\d{1,2}:\d{2}))?(?:\s*[:：]\s*|\s+)(.+)", re.DOTALL)
DATE = re.compile(r"(?<!\d)(?:19|20)\d\d\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2}(?!\d)")
NOTHING = re.compile(
    r"[\s.。]*(?:없음|없어|なし|無し)?[\s.。]*"
)  # Claude says so when there is nothing to remember.
DIGIT = "[\\d공영일이삼사오육륙칠팔구〇零一二三四五六七八九]"
PRIVATE = re.compile(
    rf"{DIGIT}(?:[\s().·~–에의の-]*{DIGIT}){{7,}}"  # Phone, card and account numbers, also in words.
    r"|\S@\S|비밀번호|패스워드|계좌\s?번호|주민\s?등록\s?번호|暗証番号|パスワード|口座番号"
)


@dataclass(frozen=True)
class Memory:
    text: str
    heard: date
    day: date | None = None  # Of something that comes up only once.
    id: int = 0


@dataclass
class Update:
    """What Claude learned about the user, or shall forget."""

    add: list[Memory] = field(default_factory=list)
    remove: set[int] = field(default_factory=set)
    # "private", "unknown", "off", "looked_up" or "unsure"; then nothing may be changed.
    problem: str = ""


def split(answer: str, today: date) -> tuple[str, Update | None]:
    """What the pet says, and what Claude wrote about the user with it."""
    added, removed = (
        [raw for raw in tag.findall(answer) if not NOTHING.fullmatch(raw)] for tag in (REMEMBER, FORGET)
    )
    answer = FORGET.sub(" ", REMEMBER.sub(" ", answer)).strip()
    if not added and not removed:
        return answer, None
    update = Update(remove={int(number) for ids in removed for number in re.findall(r"\d{1,9}", ids)})
    update.add = [memory for memory in (_read(raw, today) for raw in added) if memory.text]
    if any(_is_private(memory.text) for memory in update.add):
        update.problem = "private"
    elif not update.add and not update.remove:
        if not removed:
            return answer, None
        update.problem = "unknown"
    return answer, update


def _is_private(text: str) -> bool:
    return PRIVATE.search(DATE.sub(" x ", unicodedata.normalize("NFKC", text))) is not None


def _read(raw: str, today: date) -> Memory:
    if coming := COMING.fullmatch(raw):
        try:
            day = date.fromisoformat(coming[1])
        except ValueError:
            pass
        else:
            if day + OVER >= today:  # Otherwise it is no news, and would be forgotten at once.
                return Memory(clean(f"{coming[2] or ''} {coming[3]}", LETTERS), today, day)
    return Memory(clean(raw, LETTERS), today)


def describe(memory: Memory, language: str = "ko") -> str:
    return memory.text + (f" — {describe_day(memory.day, language)}" if memory.day else "")


class Memories(Kept):
    NAME = "memories"

    def __init__(self) -> None:
        super().__init__()
        self._drop_what_is_over()

    def _drop_what_is_over(self) -> None:
        if len(left := self.all()) < len(self._all):
            with contextlib.suppress(OSError):
                self._keep(left[::-1])

    def all(self) -> list[Memory]:
        """The latest ones come first."""
        today = date.today()
        return [memory for memory in reversed(self._all) if not memory.day or memory.day + OVER >= today]

    def for_claude(self) -> str:
        """All of them with the numbers Claude can name them by."""
        self._drop_what_is_over()
        today, lines = date.today(), []
        for memory in self.all():
            day = f"{memory.day}{'(지남)' if memory.day < today else ''} " if memory.day else ""
            old = f" ({memory.heard:%Y-%m}에 들음)" if memory.heard + OLD < today else ""
            lines.append(f"{memory.id}번 {day}{memory.text}{old}")
        return " / ".join(lines) or "없음"

    def apply(self, update: Update) -> tuple[list[Memory], list[Memory]]:
        """Returns what was added and forgotten. Raises KeyError for only unknown numbers, or OSError."""
        kept = self.all()[::-1]
        removed = [memory for memory in kept if memory.id in update.remove]
        if not removed and not update.add:
            raise KeyError(*update.remove)
        kept = [memory for memory in kept if memory not in removed]
        added = []
        for new in update.add:
            same = [old for old in kept if (old.text, old.day) == (new.text, new.day)]
            if not same:  # Claude may write the same one again.
                self._last_id += 1
                kept.append(replace(new, id=self._last_id))
            added += same or kept[-1:]
        self._keep(kept[-MOST:])
        return added, removed + kept[:-MOST]

    def _read(self, entry: dict) -> Memory:
        day = entry["day"]
        text = clean(entry["text"], LETTERS)
        return Memory(text, _day(entry["heard"]), day and _day(day), int(entry["id"]))


def _day(text: str) -> date:
    return date.fromisoformat(text)
