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
# Claude may forget to close them. Then they end where the next one begins.
NEXT = r"(?=</?(?:remember|forget|memo|remind|unremind|record|sleep|translate|look|say)\b)"
REMEMBER, FORGET = (
    re.compile(rf"<{tag}[^<>]*>(.*?)(?:</(?:remember|forget)>|{NEXT}|$)", re.DOTALL | re.IGNORECASE)
    for tag in ("remember", "forget")
)
# The numbers a text begins with, but not a date or "커피 2잔" after them. It never goes back ("+"),
# because with many numbers it would try every way to divide them, and the pet would hang.
NUMBER = r"\d{1,9}+(?![-./:]?\d)\s*+[번番]?+"
NUMBERS = re.compile(
    rf"\s*+{NUMBER}(?:\s*+(?:(?:[,、·와과と]|및)\s*+|(?=\d++\s*+(?:[번番]|\d|$))){NUMBER})*+"
)
DAY = r"\d{4}\s?[-./]\s?\d{1,2}\s?[-./]\s?\d{1,2}"
COMING = re.compile(
    rf"\s*(?:({DAY})\s*[~〜～]\s*)?({DAY})\.?(?:\s+(\d{{1,2}}:\d{{2}}))?(?:\s*[:：]\s*|\s+)(.+)", re.DOTALL
)
DATE = re.compile(r"(?<!\d)(?:19|20)\d\d\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2}(?!\d)")
# Claude says so when there is nothing to remember.
NOTHING = re.compile(
    r"\W*+(?:(?:기억할|잊을)\s*(?:것|거|게|내용)(?:이|은)?\s*)?+(?:없음|없어|なし|無し)?+\W*+"
)
DIGIT = "[\\d공영일이삼사오육륙칠팔구〇零一二三四五六七八九]"
BETWEEN = r"(?:[\s().·・~‐-―−ー/_에의の-]|[,、]\s|다시|대시)*"  # But not the commas of a sum.
PRIVATE = re.compile(
    rf"{DIGIT}(?:{BETWEEN}{DIGIT}){{7,}}"  # Phone, card and account numbers, also in words.
    r"|\S@\S|비밀\s?번호|패스\s?워드|계좌\s?번호|주민\s?등록\s?번호|暗証\s?番号|パスワード|口座\s?番号"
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
    unasked: bool = False  # Nobody spoke of remembering, so a problem must not replace the answer.


def split(answer: str, today: date) -> tuple[str, Update | None]:
    """What the pet says, and what Claude wrote about the user with it."""
    added = [_read(raw, today) for raw in REMEMBER.findall(answer)]
    added = [memory for memory in added if not NOTHING.fullmatch(memory.text)]
    removed = [raw for raw in FORGET.findall(answer) if not NOTHING.fullmatch(raw)]
    answer = FORGET.sub(" ", REMEMBER.sub(" ", answer)).strip()
    if not added and not removed:
        return answer, None
    update = Update(added, set().union(*map(_numbers, removed)))
    if any(_is_private(memory.text) for memory in added):
        update.problem = "private"
    elif not added and not update.remove:
        update.problem = "unknown"
    return answer, update


def _numbers(raw: str) -> set[int]:
    """Claude may copy a whole line of the list. Then only the number before it names a memory."""
    named = NUMBERS.match(raw)
    return {int(number) for number in re.findall(r"\d+", named[0])} if named else set()


def _is_private(text: str) -> bool:
    return PRIVATE.search(DATE.sub(" x ", unicodedata.normalize("NFKC", text))) is not None


def _read(raw: str, today: date) -> Memory:
    if coming := COMING.fullmatch(raw):
        first, last, time, text = coming.groups()
        try:
            day = date(*map(int, re.findall(r"\d+", last)))
        except ValueError:
            pass
        else:
            if not _is_over(day, today):  # Otherwise it is no news, and would be forgotten at once.
                since = f"{first}부터" if first else ""
                return Memory(clean(f"{since} {time or ''} {text}", LETTERS), today, day)
    return Memory(clean(raw, LETTERS), today)


def _is_over(day: date | None, today: date) -> bool:
    return day is not None and day < today - OVER


def describe(memory: Memory, language: str = "ko") -> str:
    return memory.text + (f" — {describe_day(memory.day, language)}" if memory.day else "")


class Memories(Kept):
    NAME = "memories"

    def __init__(self) -> None:
        super().__init__()
        self.drop_what_is_over()

    def drop_what_is_over(self) -> None:
        if len(left := self.all()) < len(self._all):
            with contextlib.suppress(OSError):
                self._keep(left[::-1])

    def all(self) -> list[Memory]:
        """The latest ones come first."""
        today = date.today()
        return [memory for memory in reversed(self._all) if not _is_over(memory.day, today)]

    def for_claude(self) -> str:
        """All of them with the numbers Claude can name them by."""
        self.drop_what_is_over()
        today, lines = date.today(), []
        for memory in self.all():
            day = f"{memory.day}{'(지남)' if memory.day < today else ''} " if memory.day else ""
            old = f" ({memory.heard:%Y-%m}에 들음)" if memory.heard < today - OLD else ""
            lines.append(f"{memory.id}번 {day}{memory.text}{old}")
        return " / ".join(lines) or "없음"

    def apply(self, update: Update) -> tuple[list[Memory], list[Memory]]:
        """Returns what was added and forgotten. Raises KeyError for only unknown numbers, or OSError."""
        # One that was over at midnight may still be in the window.
        removed = [memory for memory in self._all if memory.id in update.remove]
        if not removed and not update.add:
            raise KeyError(*update.remove)
        kept = [memory for memory in reversed(self.all()) if memory not in removed]
        added = []
        for new in update.add:
            same = [old for old in kept if (old.text, old.day) == (new.text, new.day)]
            if same:  # Claude may write the same one again. Then it is not an old one any more.
                kept.remove(same[0])
            else:
                self._last_id += 1
            kept.append(replace(new, id=same[0].id if same else self._last_id))
            added.append(kept[-1])
        self._keep(kept[-MOST:])
        return added, removed + kept[:-MOST]

    def _read(self, entry: dict) -> Memory:
        day = entry["day"]
        text = clean(entry["text"], LETTERS)
        return Memory(text, _day(entry["heard"]), _day(day) if day else None, int(entry["id"]))


def _day(text: str) -> date:
    return date.fromisoformat(text)
