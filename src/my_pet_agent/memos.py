"""Memos the user asks the pet to keep: one text file each, easy to read, change and delete."""

import os
import re
from datetime import datetime
from pathlib import Path

from my_pet_agent import settings
from my_pet_agent.call import plain_letters

# Claude decides what belongs in a memo, but only these words let it write one. Text on the screen cannot.
ASKED = re.compile("[메매][모무]|적어|적으|적을|기록(?:해|하|좀|남)|남겨|めも|書[いきこ]|控え|記録|残し")
# Asked for <memo>, but a Japanese answer came with <メモ>.
MEMO = re.compile(r"<(memo|메모|メモ)>(.*?)(?:</\1>|$)", re.DOTALL | re.IGNORECASE)


def asked_for(text: str) -> bool:
    return ASKED.search(plain_letters(text)) is not None


def split(answer: str) -> tuple[str, str]:
    """What the pet says, and the memo Claude wrote with it."""
    memo = "\n".join(part[2].strip() for part in MEMO.finditer(answer)).strip()
    return MEMO.sub(" ", answer).strip(), memo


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
