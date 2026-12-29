"""Lists that are kept for the user, each in one file on this PC."""

import contextlib
import json
import os
import re
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from my_pet_agent import settings

BRACKETS = re.compile(
    r"[\[\]<>]"
)  # In a list for Claude, what follows them would look like the user's words.


def clean(text: object, letters: int) -> str:
    text = " ".join(BRACKETS.sub(" ", str(text or "")).split())[:letters]
    return text.encode("utf-8", "replace").decode("utf-8")  # Half an emoji cannot be written to a file.


def describe_day(day: date, language: str = "ko") -> str:
    japanese, this_year = language == "ja", day.year == datetime.now().year
    if japanese:
        year = "" if this_year else f"{day.year}年"
        return f"{year}{day.month}月{day.day}日（{'月火水木金土日'[day.weekday()]}）"
    year = "" if this_year else f"{day.year}년 "
    return f"{year}{day.month}월 {day.day}일 ({'월화수목금토일'[day.weekday()]})"


class Kept(QObject):
    """The entries are dataclasses, and their `id` is the number Claude can name them by."""

    changed = Signal()
    NAME = ""  # Of the file.

    def __init__(self) -> None:
        super().__init__()
        self.lost = False  # The file could not be read.
        self._in_the_way = False  # And it is still there, so nothing can be saved yet.
        self._all = self._load()
        self._last_id = max((entry.id for entry in self._all), default=0)

    def _read(self, entry: dict):
        """Raises ValueError and the like for what cannot be understood."""
        raise NotImplementedError

    def _keep(self, entries: list) -> None:
        """Raises OSError when they cannot be saved. Then nothing changes."""
        self._save(entries)
        self._all = entries
        self.changed.emit()

    def _load(self) -> list:
        try:
            return [self._read(entry) for entry in json.loads(self._file().read_text(encoding="utf-8"))]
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
            broken = f"{self.NAME}-broken {datetime.now():%Y-%m-%d %H-%M-%S}.json"
            self._file().replace(self._file().with_name(broken))
        self._in_the_way = False

    def _save(self, entries: list) -> None:
        plain = [asdict(entry) for entry in entries]
        text = json.dumps(plain, ensure_ascii=False, indent=2, default=lambda day: day.isoformat())
        settings.HOME.mkdir(parents=True, exist_ok=True)
        if self._in_the_way:
            self._put_aside()
        new = self._file().with_suffix(".new")  # Never half a file, even when the PC turns off now.
        with new.open("w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        new.replace(self._file())

    def _file(self) -> Path:
        return settings.HOME / f"{self.NAME}.json"
