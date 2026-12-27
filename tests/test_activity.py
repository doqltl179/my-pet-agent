from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from my_pet_agent import activity, settings

TODAY = date(2030, 5, 20)
HOUR = 3600


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "HOME", tmp_path / "home")
    return tmp_path / "home"


def use(app, seconds, days_ago=0, kind="other", title="비밀 제목"):
    begun = datetime(2030, 5, 20, 14, 37) - timedelta(days=days_ago)
    activity.add(begun, [{"app": app, "kind": kind, "title": title, "seconds": seconds}])


def test_claude_gets_neither_titles_nor_times_of_day():
    use("Code", 2 * HOUR)
    use("Game", HOUR + 700, kind="game")
    use("chrome", 90 * 60, days_ago=2, kind="youtube")
    use("blender", 5 * HOUR, days_ago=20)
    use("Code", HOUR, days_ago=20)
    assert activity.for_claude(TODAY).splitlines() == [
        "오늘: Code 2시간, Game(게임) 1시간 10분",
        "지난 7일 합계: chrome(유튜브) 1시간 30분",
        "그 전에는 했지만 지난 7일 동안 안 한 것: blender 5시간",
    ]


def test_claude_gets_only_what_says_something():
    use("Code", 50 * 60)
    assert activity.for_claude(TODAY) == ""  # Too little to suggest anything.
    use("explorer", 60)
    use("가" * 100, HOUR)
    text = activity.for_claude(TODAY)
    assert "explorer" not in text
    assert "가" * activity.APP_LETTERS in text
    assert "가" * (activity.APP_LETTERS + 1) not in text
    for number in range(20):
        use(f"App{number}", 2 * HOUR)
    assert activity.for_claude(TODAY).splitlines()[0].count(",") == activity.APPS_FOR_CLAUDE - 1


def test_the_user_sees_the_titles_and_exact_times():
    use("Code", 61 * 60, title="보고서")
    use("Code", 60, title="")
    use("Code", 5 * HOUR, days_ago=1, title="어제 제목")
    text = activity.for_user(TODAY)
    assert "모두 1시간 2분" in text
    assert "    1시간 1분  보고서" in text
    assert "Code  5시간" in text
    assert "어제 제목" not in text


def test_a_day_without_records_can_be_shown():
    assert "모두 0분" in activity.for_user(TODAY)


def test_the_summary_opens_as_a_file(home, monkeypatch):
    opened = []
    monkeypatch.setattr(activity.os, "startfile", opened.append)
    use("Code", HOUR, title="보고서")
    activity.show(TODAY)
    assert opened == [home / "activity" / activity.SUMMARY]
    assert "보고서" in opened[0].read_text(encoding="utf-8")


def test_records_are_kept_for_30_days(home):
    for days_ago in (0, 30, 31, 400):
        use("Code", HOUR, days_ago=days_ago)
    folder = home / "activity"
    (folder / activity.SUMMARY).write_text("오래된 요약", encoding="utf-8")
    (folder / "9999-99-99.jsonl").write_text("", encoding="utf-8")  # Not a day, so it is not ours.
    activity.forget_old(TODAY)
    assert sorted(file.name for file in folder.iterdir()) == [
        "2030-04-20.jsonl",
        "2030-05-20.jsonl",
        "9999-99-99.jsonl",
    ]


def test_everything_can_be_deleted(home, monkeypatch):
    monkeypatch.setattr(activity.os, "startfile", lambda file: None)
    use("Code", HOUR)
    use("Code", HOUR, days_ago=5)
    activity.show(TODAY)
    (home / "activity" / "내 파일.txt").write_text("", encoding="utf-8")
    activity.delete_all()
    assert [file.name for file in (home / "activity").iterdir()] == ["내 파일.txt"]


def test_a_file_that_is_open_elsewhere_does_not_keep_the_others(home, monkeypatch):
    for days_ago in (40, 35, 31, 30):
        use("Code", HOUR, days_ago=days_ago)
    first, *_ = sorted((home / "activity").iterdir())
    delete = Path.unlink

    def unlink(file, **how):
        if file == first:
            raise PermissionError(13, "열려 있음")
        delete(file, **how)

    monkeypatch.setattr(Path, "unlink", unlink)
    with pytest.raises(PermissionError):
        activity.forget_old(TODAY)
    assert len(list((home / "activity").iterdir())) == 2
    with pytest.raises(PermissionError):
        activity.delete_all()
    assert list((home / "activity").iterdir()) == [first]


def test_nothing_happens_without_a_folder(home):
    activity.forget_old(TODAY)
    activity.delete_all()
    assert activity.spoken(TODAY) == []
    assert not home.exists()


def test_broken_lines_are_skipped(home):
    use("Code", 2 * HOUR)
    activity.add(datetime(2030, 5, 20, 9, 5), [{"said": "game"}])
    broken = '{"at": "11:0\n[]\n{"said": "game", "at": 5}\n{"app": "x", "seconds": "viel"}\n\xff\n'
    with (home / "activity" / "2030-05-20.jsonl").open("a", encoding="latin-1") as day:
        day.write(broken)
    assert activity.for_claude(TODAY).startswith("오늘: Code 2시간\n")
    assert activity.spoken(TODAY) == [datetime(2030, 5, 20, 9, 5)]


def test_the_pet_remembers_that_it_spoke_shortly_before_midnight():
    activity.add(datetime(2030, 5, 19, 23, 50), [{"said": "game"}])
    assert activity.spoken(TODAY) == [datetime(2030, 5, 19, 23, 50)]
