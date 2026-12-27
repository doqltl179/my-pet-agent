"""What is made of a window's program and title. Only the last test asks the real Windows."""

import ctypes

import pytest

from my_pet_agent import senses
from my_pet_agent.senses import Seen

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


@pytest.fixture(autouse=True)
def games(monkeypatch):
    senses._is_game.cache_clear()
    monkeypatch.setattr(senses, "_games_windows_knows", lambda: {r"d:\games\some\some.exe"})
    yield
    senses._is_game.cache_clear()


@pytest.mark.parametrize(
    ("path", "title", "kind"),
    [
        (CHROME, "고양이 영상 - YouTube - Chrome", "youtube"),
        (CHROME, "(3) 고양이 영상 - YouTube - Google Chrome", "youtube"),
        (CHROME, "YouTube - Chrome", "youtube"),
        (EDGE, "고양이 영상 - YouTube 외 페이지 5개 - 개인 - Microsoft\u200b Edge", "youtube"),
        (EDGE, "Cats - YouTube and 5 more pages - Personal - Microsoft\u200b Edge", "youtube"),
        (r"C:\Firefox\firefox.exe", "Cats - YouTube — Mozilla Firefox", "youtube"),
        (CHROME, "YouTube Music - Chrome", "other"),  # Music in the background is not watching.
        (CHROME, "How YouTube works - Wikipedia - Chrome", "other"),
        (r"C:\Windows\notepad.exe", "메모 - YouTube - 메모장", "other"),
        (r"D:\Steam\steamapps\common\Some Game\Game.exe", "Some Game", "game"),
        (r"D:\Games\Some\Some.exe", "Some", "game"),
        (r"D:\Other\Other.exe", "Other", "other"),
    ],
)
def test_games_and_youtube_are_told_apart(path, title, kind):
    assert senses.seen(path, title).kind == kind


@pytest.mark.parametrize(
    ("title", "kept"),
    [
        ("(12) 새 글 - 카페", "새 글 - 카페"),
        ("⠂ 작업 중", "작업 중"),
        ("(주)회사 문서", "(주)회사 문서"),
        ("a\nb\u2028c", "a b c"),  # Each record is one line.
        ("반쪽 \ud83d", "반쪽"),  # Half an emoji cannot be written to a file.
        ("가" * 500, "가" * senses.TITLE_LETTERS),
        ("비밀 - [InPrivate] - Microsoft Edge", ""),
        ("고양이 - YouTube - [InPrivate] - Microsoft Edge", ""),
        ("비밀" * 2000 + " - [InPrivate] - Microsoft Edge", ""),
    ],
)
def test_titles_are_tidied_and_private_ones_dropped(title, kept):
    assert senses.seen(EDGE, title) == Seen("msedge", kept, "other")


@pytest.mark.parametrize("browser", ["chrome", "firefox", "whale", "Arc"])
def test_no_titles_from_browsers_whose_private_windows_look_like_others(browser):
    path = rf"C:\Apps\{browser}.exe"
    assert senses.seen(path, "비밀 - Chrome") == Seen(browser, "", "other")
    assert senses.seen(path, "시크릿 가든 OST - YouTube - Chrome") == Seen(browser, "", "youtube")


@pytest.mark.parametrize(
    ("users", "call"),
    [
        ([], False),
        ([r"C:\Zoom\Zoom.exe"], True),
        ([r"D:\Steam\steamapps\common\Some Game\Game.exe"], False),  # Some games hold it all the time.
        ([r"D:\Games\Some\Some.exe", r"C:\Zoom\Zoom.exe"], True),
        ([""], True),  # Windows does not say which program it is.
    ],
)
def test_other_programs_with_the_microphone_mean_a_call(users, call, monkeypatch):
    monkeypatch.setattr(senses.os, "getpid", lambda: 7)
    monkeypatch.setattr(senses, "_microphone_users", lambda: {7, *range(100, 100 + len(users))})
    monkeypatch.setattr(senses, "_program", lambda process: users[process - 100])
    assert senses.in_a_call() == call


def test_the_pet_stays_quiet_when_it_cannot_tell(monkeypatch):
    def fail():
        raise OSError

    monkeypatch.setattr(senses, "_microphone_users", fail)
    assert senses.in_a_call()


def test_windows_answers():
    """The shapes only: which programs run here is nobody's business."""
    ctypes.OleDLL("ole32").CoInitializeEx(None, 2)
    assert senses.seconds_without_input() >= 0
    assert isinstance(senses.screen_kept_on(), bool)
    assert 1 <= senses.notification_state() <= 7
    assert all(isinstance(user, int) for user in senses._microphone_users())
    assert senses._program(senses.os.getpid()).lower().endswith("python.exe")
    assert senses._program(0) == ""
    front = senses.in_front()
    assert front is None or front.app
