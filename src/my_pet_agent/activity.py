"""Records of what the user did on this PC: one text file a day, kept only here and for a limited time."""

import json
import os
from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path

from my_pet_agent import settings

KEEP_DAYS = 30
KINDS = {"game": "게임", "youtube": "유튜브"}
SUMMARY = "요약.txt"
APPS_FOR_CLAUDE, APP_LETTERS = 8, 40
SHORTEST = 5 * 60  # Seconds. Less than this says nothing about what the user likes to do.
ENOUGH = 60 * 60  # Without this much on record, there is nothing to suggest.


def add(begun: datetime, records: Iterable[dict]) -> None:
    lines = [json.dumps({"at": f"{begun:%H:%M}"} | record, ensure_ascii=False) for record in records]
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    with _file(begun.date()).open("a", encoding="utf-8") as day:
        day.write("".join(f"{line}\n" for line in lines))


def spoken(today: date) -> list[datetime]:
    """When the pet spoke first, today and yesterday."""
    times = []
    for day in (today - timedelta(days=1), today):
        for record in _read(day):
            if "said" in record:
                try:
                    times.append(datetime.strptime(f"{day} {record.get('at')}", "%Y-%m-%d %H:%M"))
                except ValueError:  # Changed by hand.
                    continue
    return times


def for_claude(today: date) -> str:
    """How long the user used which program, or "" when too little is known.

    This leaves the PC, so it has no window titles and no times of day.
    """
    lately = _times(today - timedelta(days=back) for back in range(1, 8))
    before = _times(today - timedelta(days=back) for back in range(8, KEEP_DAYS + 1))
    now = _times([today])
    if (now + lately + before).total() < ENOUGH:
        return ""
    parts = {
        "오늘": now,
        "지난 7일 합계": lately,
        "그 전에는 했지만 지난 7일 동안 안 한 것": Counter(
            {what: seconds for what, seconds in before.items() if what not in now + lately}
        ),
    }
    lines = []
    for name, times in parts.items():
        apps = [
            f"{_name(*what)} {about(seconds)}"
            for what, seconds in times.most_common(APPS_FOR_CLAUDE)
            if seconds >= SHORTEST
        ]
        lines.append(f"{name}: {', '.join(apps) or '없음'}")
    return "\n".join(lines)


def for_user(today: date) -> str:
    """The day with window titles, and the week before it in short."""
    titles: dict[tuple[str, str], Counter] = {}
    for record in _uses(today):
        titles.setdefault(_what(record), Counter())[str(record.get("title") or "")] += record["seconds"]
    times = _times([today])
    lines = [f"{today} 활동 요약", "", f"모두 {_exactly(times.total())}"]
    for what, seconds in times.most_common():
        lines += ["", f"{_name(*what)}  {_exactly(seconds)}"]
        lines += [f"    {_exactly(part)}  {title}" for title, part in titles[what].most_common(10) if title]
    lines += ["", "", "지난 7일 합계", ""]
    week = _times(today - timedelta(days=back) for back in range(1, 8))
    lines += [f"{_name(*what)}  {_exactly(seconds)}" for what, seconds in week.most_common(20)] or ["없음"]
    return "\n".join(lines) + "\n"


def show(today: date) -> None:
    text = for_user(today)
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SUMMARY).write_text(text, encoding="utf-8")
    os.startfile(folder / SUMMARY)


def forget_old(today: date) -> None:
    """Delete the records whose time is over, and the summary, which may tell about such a day."""
    first = f"{today - timedelta(days=KEEP_DAYS)}"

    def is_old(file: Path) -> bool:
        if file.name == SUMMARY:
            return date.fromtimestamp(file.stat().st_mtime) < today
        return file.stem < first

    _delete(filter(is_old, _files()))


def delete_all() -> None:
    _delete(_files())


def _delete(files: Iterable[Path]) -> None:
    """Delete all that can be deleted, even when one of them is open in another program."""
    problem = None
    for file in files:
        try:
            file.unlink(missing_ok=True)
        except OSError as error:
            problem = error
    if problem:
        raise problem


def about(seconds: float) -> str:
    """To the nearest ten minutes."""
    return _spelled(max(10, round(seconds / 600) * 10))


def _exactly(seconds: float) -> str:
    return _spelled(max(1, round(seconds / 60))) if seconds else "0분"


def _spelled(minutes: int) -> str:
    hours, minutes = divmod(minutes, 60)
    return " ".join([f"{hours}시간"] * bool(hours) + [f"{minutes}분"] * bool(minutes))


def _name(app: str, kind: str) -> str:
    return f"{app[:APP_LETTERS]}({KINDS[kind]})" if kind in KINDS else app[:APP_LETTERS]


def _times(days: Iterable[date]) -> Counter:
    times = Counter()
    for day in days:
        for record in _uses(day):
            times[_what(record)] += record["seconds"]
    return times


def _what(record: dict) -> tuple[str, str]:
    return str(record.get("app")), str(record.get("kind"))


def _uses(day: date) -> list[dict]:
    return [record for record in _read(day) if isinstance(record.get("seconds"), int)]


def _read(day: date) -> list[dict]:
    try:
        lines = _file(day).read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    records = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:  # The PC may have gone off while it was written.
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def _folder() -> Path:
    return settings.HOME / "activity"


def _file(day: date) -> Path:
    return _folder() / f"{day}.jsonl"


def _files() -> list[Path]:
    return [*_folder().glob("????-??-??.jsonl"), *_folder().glob(SUMMARY)]
