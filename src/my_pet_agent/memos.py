"""Memos the user asks the pet to keep: one text file each, easy to read, change and delete."""

import os
import re
from datetime import datetime
from pathlib import Path

from my_pet_agent import settings
from my_pet_agent.call import KUDASAI, PLEASE, plain_letters

# Claude decides what belongs in a memo, but only these requests let it write one. Text on the screen cannot,
# and neither can "메모리 오류", "적어도 세 개", "메모하지 마" or "何て書いてある？".
_MEMO = "[메매][모무]"
_KEEP = (
    f"(?:{PLEASE}|줬으면(?:해|좋겠)|주면(?:안돼|안될까|좋)|(?:둬|놔|놓아)(?!서|도|야)|둘래|두자|두세|놓자)"
)
# "적어도" and "めもしです" at the end of a sentence are how the recognizer heard "적어 둬" and "メモして".
KOREAN = (
    f"(?:(?:{_MEMO}(?:를|로|에|좀|하나|한번|다|만)*(?:해|남겨|적어|써)|기록(?:을|으?로|좀)*(?:해|남겨))(?:{_KEEP}|$)"
    f"|(?:적어|(?:말|글|내용|거|걸)(?:을|로|도|좀|다|그대로)*남겨){_KEEP}|받아적어$|적어도$"
    f"|{_MEMO}(?:를|로|에|좀|하나|한번)*(?:저장해|추가해|만들어|작성해){_KEEP}"
    f"|{_MEMO}(?:에{PLEASE}|좀$|(?:를|좀|하나)*(?:부탁|할래|하자|하고싶|할게있|할거있)))"
)
JAPANESE = (
    "(?:(?:めも(?:を|に|も|だけ)?(?:し|残し|とっ|取っ|書い|作っ|追加し|保存し)|めもっ|書い|書き[留と]め|控え|記録(?:を|に)?(?:し|残し))"
    f"(?:て(?:おいて)?|といて){KUDASAI}|めもを?(?:お願い|頼む|よろしく)|めもし[てで]す$)"
)
ASKED = re.compile(f"{KOREAN}|{JAPANESE}")
# Asked for <memo>, but a Japanese answer came with <メモ>.
_TAG = "(?:memo|메모|メモ)"
MEMO = re.compile(f"<{_TAG}>(.*?)(?:</{_TAG}>|$)", re.DOTALL | re.IGNORECASE)


def asked_for(text: str) -> bool:
    return any(map(ASKED.search, map(plain_letters, re.split("[.!?。！？、,]", text))))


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
