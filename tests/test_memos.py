"""Memos: which words ask for one, what Claude wrote, and the file it becomes."""

from datetime import datetime

import pytest

from my_pet_agent import memos, settings


@pytest.mark.parametrize(
    "text",
    [
        "내일 우유 사는 거 메모해 줘",
        "방금 한 말 매무해 줘",  # As the recognizer once heard it.
        "모모야, 그거 적어 둬",
        "전화번호 받아 적어",
        "회의 내용 기록해 줘",
        "그 말 남겨 줘",
        "明日の予定をメモして",
        "それ、書いておいて",
    ],
)
def test_words_that_ask_for_a_memo(text):
    assert memos.asked_for(text)


@pytest.mark.parametrize("text", ["심심해", "내 사용 기록 볼 수 있어?", "모모야, 뭐 해?", "今日は何曜日？"])
def test_other_talk_asks_for_no_memo(text):
    assert not memos.asked_for(text)


@pytest.mark.parametrize(
    ("raw", "answer", "memo"),
    [
        ("응, 적어 뒀어! <memo>우유 2개\n달걀</memo>", "응, 적어 뒀어!", "우유 2개\n달걀"),
        ("うん！<メモ>牛乳</メモ>", "うん！", "牛乳"),
        ("응! <메모>우유</메모> 또 있어?", "응!   또 있어?", "우유"),
        ("응! <memo>우유</memo><memo>달걀</memo>", "응!", "우유\n달걀"),
        ("응! <memo>우유", "응!", "우유"),
        ("응! <memo> </memo>", "응!", ""),
        ("a < b, memo", "a < b, memo", ""),
    ],
)
def test_the_memo_is_taken_out_of_the_answer(raw, answer, memo):
    assert memos.split(raw) == (answer, memo)


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "HOME", tmp_path)
    monkeypatch.setattr(
        memos, "datetime", type("Clock", (), {"now": lambda: datetime(2026, 12, 27, 20, 5, 9)})
    )
    return tmp_path / "memos"


@pytest.mark.parametrize(
    ("memo", "name"),
    [
        ("우유 2개\n달걀", "2026-12-27 20-05-09 우유 2개.txt"),
        (r"..\..\C:\a/b*?<|>.bat", "2026-12-27 20-05-09 C a b bat.txt"),
        ("가" * 100, f"2026-12-27 20-05-09 {'가' * 30}.txt"),
        ("!!!", "2026-12-27 20-05-09 메모.txt"),
    ],
)
def test_a_memo_becomes_a_text_file_of_its_own(folder, memo, name):
    memos.save(memo)
    assert [file.name for file in folder.iterdir()] == [name]
    assert (folder / name).read_text(encoding="utf-8") == memo + "\n"


def test_a_memo_never_replaces_another(folder):
    file = memos.save("우유")
    file.write_text("내가 고친 메모", encoding="utf-8")
    with pytest.raises(OSError):
        memos.save("우유")
    assert file.read_text(encoding="utf-8") == "내가 고친 메모"
