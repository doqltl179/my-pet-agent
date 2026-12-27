"""Memos the pet keeps for the user: one text file each, easy to read, change and delete."""

import os
import re
from datetime import datetime
from pathlib import Path

from my_pet_agent import settings

# Asked for <memo>, but a Japanese answer came with <メモ>.
_TAG = "(?:memo|메모|メモ)"
MEMO = re.compile(f"<{_TAG}>(.*?)(?:</{_TAG}>|$)", re.DOTALL | re.IGNORECASE)


def split(answer: str) -> tuple[str, str | None]:
    """What the pet says, and the memo Claude wrote with it: None without one, "" when it is empty."""
    parts = MEMO.findall(answer)
    memo = "\n".join(part.strip() for part in parts).strip() if parts else None
    # Half an emoji cannot be written to a file.
    return MEMO.sub(" ", answer).strip(), memo and memo.encode("utf-8", "replace").decode("utf-8")


def save(memo: str) -> Path:
    folder = _folder()
    title = " ".join(re.sub(r"[^\w-]+", " ", memo.splitlines()[0])[:30].split())
    file = folder / f"{datetime.now():%Y-%m-%d %H-%M-%S} {title or '메모'}.txt"
    with file.open("x", encoding="utf-8") as new:  # Never writes over another memo.
        new.write(memo + "\n")
    return file


def show() -> None:
    os.startfile(_folder())


def _folder() -> Path:
    folder = settings.HOME / "memos"
    folder.mkdir(parents=True, exist_ok=True)
    return folder
