"""Reminders: when the pet speaks up by itself and why, kept in one file on this PC."""

import calendar
import contextlib
import json
import os
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from my_pet_agent import settings

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
NAMED_DAYS = {"daily": DAYS, "weekdays": DAYS[:5], "weekends": DAYS[5:]}
MONTHS = {"monthly": 1, "yearly": 12}
SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
LATE = timedelta(minutes=5)  # From then on the pet says that it is late.
ABOUT_LETTERS, SAY_LETTERS = 80, 200
LONGEST_MINUTES = 366 * 24 * 60  # A larger number would end after the last year there is.
BRACKETS = re.compile(
    r"[\[\]<>]"
)  # In a list for Claude, what follows them would look like the user's words.
REMIND = re.compile(r"<remind>(.*?)(?:</remind>|$)", re.DOTALL | re.IGNORECASE)
UNREMIND = re.compile(r"<unremind>(.*?)(?:</unremind>|$)", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True)
class Reminder:
    about: str
    say: str  # What the pet says when it is time.
    start: datetime  # The first time. The later ones are counted from it.
    repeat: str  # "" for once, days like "mon,wed", "monthly", "yearly", or minutes like "30m".
    at: datetime  # The next time.
    id: int = 0


@dataclass
class Plan:
    """What Claude wants to change."""

    add: list[Reminder] = field(default_factory=list)
    remove: set[int] = field(default_factory=set)
    problem: str = ""  # "past", "unclear", "unknown" or "looked_up"; then nothing may be changed.


def split(answer: str, now: datetime) -> tuple[str, Plan | None]:
    """What the pet says, and the changes Claude wrote with it."""
    added, removed = REMIND.findall(answer), UNREMIND.findall(answer)
    answer = UNREMIND.sub(" ", REMIND.sub(" ", answer)).strip()
    if not added and not removed:
        return answer, None
    numbers = [re.findall(r"\d{1,9}", ids) for ids in removed]
    plan = Plan(remove={int(number) for found in numbers for number in found})
    try:
        plan.add = [_read(json.loads(raw), now) for raw in added]
    except (ValueError, TypeError, AttributeError, OverflowError):
        plan.problem = "unclear"
        return answer, plan
    if not all(reminder.at for reminder in plan.add):
        plan.problem = "past"
    elif not all(numbers):  # Otherwise a changed reminder would stay beside the new one.
        plan.problem = "unknown"
    return answer, plan


def _read(raw: dict, now: datetime) -> Reminder:
    """Raises ValueError and the like for what cannot be understood."""
    about = _clean(raw.get("about"), ABOUT_LETTERS)
    if not about:
        raise ValueError("no reason")
    when, repeat = str(raw.get("when") or "").strip(), str(raw.get("repeat") or "").strip().lower()
    if later := re.fullmatch(r"\+\s*(\d+)\s*([smhd])", when.lower()):
        start = now.replace(microsecond=0) + timedelta(seconds=int(later[1]) * SECONDS[later[2]])
    elif ":" not in when:
        raise ValueError("no time")  # It would become midnight.
    else:
        start = _time(when)
    repeat = _repeat(repeat, start)
    # "Now" may be a few seconds ago by the time the answer is here.
    at = next_time(start, repeat, now - timedelta(minutes=1))
    return Reminder(about, _clean(raw.get("say"), SAY_LETTERS) or about, start, repeat, at)


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=None)


def _clean(text: object, letters: int) -> str:
    text = " ".join(BRACKETS.sub(" ", str(text or "")).split())[:letters]
    return text.encode("utf-8", "replace").decode("utf-8")  # Half an emoji cannot be written to a file.


def _repeat(repeat: str, start: datetime) -> str:
    if repeat in ("", "none", "once"):
        return ""
    if repeat in MONTHS:
        return repeat
    if every := re.fullmatch(r"(\d+)\s*([mh])", repeat):
        minutes = int(every[1]) * (60 if every[2] == "h" else 1)
        if 0 < minutes <= LONGEST_MINUTES:
            return f"{minutes}m"
    days = (DAYS[start.weekday()],) if repeat == "weekly" else NAMED_DAYS.get(repeat)
    if not days:
        days = [re.fullmatch(f"({'|'.join(DAYS)})[a-z]*", day)[1] for day in re.split(r"[,\s]+", repeat)]
    return ",".join(day for day in DAYS if day in days)


def next_time(start: datetime, repeat: str, after: datetime) -> datetime | None:
    """The first time later than `after`, or None when there is none."""
    if start > after and (not repeat or repeat[-1] == "m" or repeat in MONTHS):
        return start
    if not repeat:
        return None
    if repeat in MONTHS:
        step = MONTHS[repeat]
        passed = (after.year - start.year) * 12 + after.month - start.month
        for months in range(passed // step * step, passed + 2 * step + 1, step):
            time = _months_later(start, months)
            if time > after:
                return time
    if repeat[-1] == "m":
        step = timedelta(minutes=int(repeat[:-1]))
        return start + ((after - start) // step + 1) * step
    first = max(start, after)
    for days in range(8):
        time = datetime.combine(first.date() + timedelta(days=days), start.time())
        if time > after and DAYS[time.weekday()] in repeat.split(","):
            return time
    raise ValueError(repeat)


def _months_later(start: datetime, months: int) -> datetime:
    """The same day of the month, or the last one when the month is too short."""
    years, month = divmod(start.month - 1 + months, 12)
    year = start.year + years
    return start.replace(
        year=year, month=month + 1, day=min(start.day, calendar.monthrange(year, month + 1)[1])
    )


def describe(reminder: Reminder, language: str = "ko") -> str:
    """The next time and how it repeats, for the user."""
    how = describe_repeat(reminder.repeat, language)
    return describe_time(reminder.at, language) + (f", {how}" if how else "")


def describe_time(at: datetime, language: str = "ko") -> str:
    japanese = language == "ja"
    year = "" if at.year == datetime.now().year else f"{at.year}年" if japanese else f"{at.year}년 "
    clock = f"{at.hour % 12 if japanese else at.hour % 12 or 12}:{at:%M}"
    if japanese:
        noon = "午前" if at.hour < 12 else "午後"
        return f"{year}{at.month}月{at.day}日（{'月火水木金土日'[at.weekday()]}）{noon}{clock}"
    noon = "오전" if at.hour < 12 else "오후"
    return f"{year}{at.month}월 {at.day}일 ({'월화수목금토일'[at.weekday()]}) {noon} {clock}"


def describe_repeat(repeat: str, language: str = "ko") -> str:
    japanese = language == "ja"
    if not repeat:
        return ""
    if repeat in MONTHS:
        names = ("毎月", "毎年") if japanese else ("매달", "매년")
        return names[repeat == "yearly"]
    if repeat[-1] == "m":
        minutes = int(repeat[:-1])
        amount, hours = (minutes, False) if minutes % 60 else (minutes // 60, True)
        unit = ("時間" if hours else "分") if japanese else ("시간" if hours else "분")
        return f"{amount}{unit}{'ごと' if japanese else '마다'}"
    days = tuple(repeat.split(","))
    if days in NAMED_DAYS.values():
        names = ("毎日", "平日", "週末") if japanese else ("매일", "평일", "주말")
        return names[list(NAMED_DAYS.values()).index(days)]
    letters = "月火水木金土日" if japanese else "월화수목금토일"
    return ("毎週" if japanese else "매주 ") + "·".join(letters[DAYS.index(day)] for day in days)


class Reminders(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.lost = False  # The file could not be read.
        self._in_the_way = False  # And it is still there, so nothing can be saved yet.
        self._all = self._load()
        self._last_id = max((reminder.id for reminder in self._all), default=0)

    def all(self) -> list[Reminder]:
        return sorted(self._all, key=lambda reminder: reminder.at)

    def for_claude(self) -> str:
        """All reminders with the numbers Claude can remove them by."""
        lines = [
            f"{reminder.id}번 {reminder.at:%Y-%m-%d %H:%M} {describe_repeat(reminder.repeat) or '한 번'} "
            f"{reminder.about}"
            for reminder in self.all()
        ]
        return " / ".join(lines) or "없음"

    def apply(self, plan: Plan) -> tuple[list[Reminder], list[Reminder]]:
        """Returns what was added and removed. Raises KeyError for an unknown number, or OSError."""
        removed = [reminder for reminder in self.all() if reminder.id in plan.remove]
        if len(removed) < len(plan.remove):  # The pet would say that it removed all of them.
            raise KeyError(*plan.remove)
        kept = [reminder for reminder in self._all if reminder not in removed]
        added = []
        for new in plan.add:
            same = [old for old in kept if replace(old, id=0, say="") == replace(new, id=0, say="")]
            if not same:  # Claude may write the same one again.
                self._last_id += 1
                kept.append(replace(new, id=self._last_id))
            added += same or kept[-1:]
        self._save(kept)
        self._all = kept
        self.changed.emit()
        return added, removed

    def is_due(self, now: datetime) -> bool:
        return any(reminder.at <= now for reminder in self._all)

    def take_due(self, now: datetime) -> list[Reminder]:
        """The reminders to tell now. Those that repeat move on to their next time."""
        due = [reminder for reminder in self.all() if reminder.at <= now]
        self._all = [reminder for reminder in self._all if reminder not in due] + [
            replace(reminder, at=next_time(reminder.start, reminder.repeat, now))
            for reminder in due
            if reminder.repeat
        ]
        with contextlib.suppress(OSError):  # Better told again after the next start than not at all.
            self._save(self._all)
        self.changed.emit()
        # "Every 30 minutes" is of no use for the time the PC was off.
        return [reminder for reminder in due if reminder.repeat[-1:] != "m" or now - reminder.at < LATE]

    def _load(self) -> list[Reminder]:
        try:
            entries = json.loads(_file().read_text(encoding="utf-8"))
            return [
                Reminder(
                    _clean(entry["about"], ABOUT_LETTERS),
                    _clean(entry["say"], SAY_LETTERS),
                    start := _time(entry["start"]),
                    _repeat(entry["repeat"], start),
                    _time(entry["at"]),
                    int(entry["id"]),
                )
                for entry in entries
            ]
        except FileNotFoundError:
            return []
        except OSError:  # Another program may use it just now, so the next start may read it.
            self.lost = self._in_the_way = True
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            self.lost = self._in_the_way = True
            with contextlib.suppress(OSError):
                self._put_aside()
        return []

    def _put_aside(self) -> None:
        with contextlib.suppress(FileNotFoundError):  # The user may have moved it.
            _file().replace(_file().with_name(f"reminders-broken {datetime.now():%Y-%m-%d %H-%M-%S}.json"))
        self._in_the_way = False

    def _save(self, reminders: list[Reminder]) -> None:
        entries = [asdict(reminder) for reminder in reminders]
        text = json.dumps(entries, ensure_ascii=False, indent=2, default=datetime.isoformat)
        settings.HOME.mkdir(parents=True, exist_ok=True)
        if self._in_the_way:
            self._put_aside()
        new = _file().with_suffix(".new")  # Never half a file, even when the PC turns off now.
        with new.open("w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        new.replace(_file())


def _file() -> Path:
    return settings.HOME / "reminders.json"
