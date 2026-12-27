"""When the pet may look at the screen, and the picture it takes."""

import base64

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import QApplication

from my_pet_agent import eyes


@pytest.mark.parametrize(
    "text",
    [
        "모모야, 화면 좀 봐 줘.",
        "화면 봐봐",
        "모모야, 화면 봐.",
        "내 화면 한번 봐 줄래?",
        "화면에 뭐가 보여?",
        "화면에 뭐가 보인 지 말해줘.",
        "화면 보고 뭐가 틀렸는지 알려 줘",
        "화면 좀 읽어 줘",
        "화면 봐 줘, 이거 끄는 버튼 어디야?",
        "スクリーン見て",
        "옆 모니터 봐 줘",
        "モニター見て",
        "モモちゃん、画面を見て。何を買えばいい？",
        "画面見てくれる？",
        "ねえ、モモちゃん画面を見て、これはどういう意味？",
        "画面を見て、これ翻訳して",
        "画面に何が見える？",
        "画面の字を読んで",
    ],
)
def test_a_clear_request_opens_the_eyes(text):
    assert eyes.asks_to_look(text)


@pytest.mark.parametrize(
    "text",
    [
        "오늘 뭐 먹을까?",
        "이것 좀 봐 줘",
        "화면 보호기 바꾸는 법 알아?",
        "화면 보고 있는데 심심해",
        "어제 화면 보고 놀랐어",
        "화면을 오래 봐서 눈이 아파",
        "아까 화면 봐 줘서 고마워",
        "큰 화면으로 보고 싶다",
        "하루 종일 화면만 봐",
        "내 화면 보여?",
        "아까 화면에 뭐가 보여서 놀랐어",
        "화면이 안 보여",
        "화면에서 알림 끄는 법 알려 줘",
        "画面が明るすぎる",
        "画面を見てたら疲れた",
        "画面を見て目が疲れた",
        "ずっと画面を見ているよ",
        "画面に何が見えるか分からなかった",
        "画面を見てもらえなかった",
        "画面を見てもらって助かった",
        "画面を見てないよ",
        "画面を見ていないよ",
        "映画を見て泣いた",
    ],
)
def test_other_talk_does_not_open_the_eyes(text):
    assert not eyes.asks_to_look(text)


@pytest.mark.parametrize(
    "text",
    [
        "화면 보지 마",
        "오른쪽 모니터는 됐어",
        "옆 모니터는 싫어",
        "もうモニターはいいよ",
        "이제 화면 그만 봐",
        "이제 그만 봐",
        "그만 좀 봐",
        "그만 쳐다봐",
        "화면 그만해",
        "화면 보기 그만해",
        "화면 보지 않으면 좋겠어",
        "보지 좀 마",
        "화면 읽지 마",
        "화면 이제 됐어",
        "보지 마",
        "화면 안 봐도 돼",
        "화면 봐 주지 마",
        "화면 보면 안 돼",
        "화면 꺼 줘",
        "画面を見ないで",
        "もう見ないで",
        "画面を読まないで",
        "見るのはもういい",
        "画面消して",
        "もう画面は見なくていいよ",
        "그만 좀 보자",
        "화면 보는 거 싫어",
        "見るのやめて",
        "画面は見ちゃだめ",
        "画面を見るな",
        "画面はもう見て欲しくない",
    ],
)
def test_the_user_can_close_the_eyes(text):
    assert eyes.asks_to_stop(text)
    assert eyes.refuses_to_show(text)
    assert not eyes.asks_to_look(text)


@pytest.mark.parametrize(
    "text",
    [
        "왼쪽 모니터 그만 보고 오른쪽 모니터 봐 줘",
        "오른쪽 모니터는 됐어, 왼쪽 모니터 봐 줘",
        "右のモニターはもういいよ、左のモニター見て",
    ],
)
def test_another_monitor_instead_is_not_a_no(text):
    assert eyes.asks_to_stop(text)
    assert not eyes.refuses_to_show(text)
    assert eyes.refuses_to_show(f"{text}. 아니다, 화면 보지 마")


@pytest.mark.parametrize(
    "text",
    [
        "보지 마. 내가 화면 봐 줘 하면 그때 봐",
        "화면 그만 봐. 화면 봐 줘라고 하면 그때 봐 줘",
        "옆 모니터 보지 마. 옆 모니터 봐 줘 하면 그때 봐",
        "見ないで。画面見て何が楽しいの",
        "화면 보지 마. 누가 화면 봐 줘",
    ],
)
def test_a_no_stays_when_looking_is_only_mentioned(text):
    assert eyes.refuses_to_show(text)


@pytest.mark.parametrize(
    "text",
    [
        "화면에서 알림 끄는 법 알려 줘",
        "화면 봐 줘, 이거 끄는 버튼 어디야?",
        "画面を見るなら何がいい？",
        "그만큼 큰 화면이야?",
        "画面を消してくれるボタンはどこ？",
    ],
)
def test_a_question_does_not_close_the_eyes(text):
    assert not eyes.asks_to_stop(text)


@pytest.mark.parametrize(
    "text",
    [
        "옆 모니터 봐 줘",
        "다른 화면에 뭐 있어?",
        "오른쪽 모니터에 있는 거 읽어 줘",
        "왼쪽에 있는 화면 봐 줘",
        "두 번째 화면 봐 봐",
        "2번 모니터 봐 줘",
        "메인 모니터 봐 줘",
        "隣のモニター見て",
        "右側の画面には何がある？",
        "もう一つのモニターを見て",
        "サブモニター見て",
        "2番目の画面見て",
        "둘째 모니터 봐 줘",
        "2번째 모니터에 뭐 있어?",
        "모니터 2 봐 줘",
        "저쪽 모니터 봐 줘",
        "오른쪽 디스플레이 봐 줘",
        "二つ目のモニター見て",
        "2枚目のモニターには何がある？",
        "右のほうの画面見て",
    ],
)
def test_the_user_can_say_which_monitor_to_look_at(text):
    assert eyes.names_a_monitor(text)


@pytest.mark.parametrize(
    "text",
    [
        "화면 봐 줘",
        "모니터 봐 줘",
        "오른쪽에 이거 뭐야?",
        "자주 화면이 꺼져",
        "모니터 2개 쓰는데 이거 왜 이래?",
        "모니터 27인치 어때?",
        "画面見て",
        "横にあるのは何？",
    ],
)
def test_most_words_leave_the_monitor_open(text):
    assert not eyes.names_a_monitor(text)


class FakeScreen:
    def __init__(self, picture=None, area=(0, 0, 2560, 1440), scale=1.0):
        self.picture, self.area, self.scale = picture, QRect(*area), scale

    def grabWindow(self, window):
        return self.picture

    def geometry(self):
        return self.area

    def devicePixelRatio(self):
        return self.scale


def plug_in(monkeypatch, *screens):
    """The first one is the main monitor, but Qt lists it last."""
    monkeypatch.setattr(QGuiApplication, "primaryScreen", lambda: screens[0])
    monkeypatch.setattr(QGuiApplication, "screens", lambda: list(reversed(screens)))


def test_claude_is_told_where_the_monitors_are(monkeypatch):
    plug_in(monkeypatch, FakeScreen())
    assert (eyes.for_claude(), eyes.for_claude(0)) == ("", "")
    right, left = FakeScreen(area=(2560, 200, 1920, 1080)), FakeScreen(area=(-1080, -300, 1080, 1920))
    plug_in(monkeypatch, FakeScreen(), right, left)
    assert eyes.for_claude() == "1번 메인, 2번 왼쪽, 3번 오른쪽"
    assert eyes.for_claude(2) == "1번 메인, 2번 왼쪽, 3번 오른쪽, 그림은 3번"
    assert [eyes.side(number, "ja") for number in range(4)] == ["メイン", "左", "右", "メイン"]


@pytest.mark.parametrize(
    ("corner", "place"), [((1500, -1080), "위쪽"), ((-300, 1440), "아래쪽"), ((2560, 0), "오른쪽")]
)
def test_a_scaled_monitor_is_found_on_the_right_side(monkeypatch, corner, place):
    main = FakeScreen(area=(0, 0, 1280, 720), scale=2.0)  # Qt makes the size smaller, but not the corners.
    plug_in(monkeypatch, main, FakeScreen(area=(*corner, 1920, 1080)))
    assert eyes.side(1, "ko") == place


@pytest.mark.parametrize(
    ("corner", "size", "place"),
    [
        ((2560, 0), (1920, 1080), "오른쪽"),
        ((-1920, 0), (1920, 1080), "왼쪽"),
        ((0, 1600), (1920, 1080), "아래쪽"),
        ((300, -1080), (1920, 1080), "위쪽"),
    ],
)
def test_rounded_sizes_do_not_move_a_monitor(monkeypatch, corner, size, place):
    main = FakeScreen(area=(0, 0, 1707, 1067), scale=1.5)  # 2560 x 1600, and one pixel more when scaled back.
    plug_in(monkeypatch, main, FakeScreen(area=(*corner, *size)))
    assert eyes.side(1, "ko") == place


def test_the_picture_is_small_enough_and_keeps_its_shape(monkeypatch):
    QApplication.instance() or QApplication([])
    seen = QPixmap(2560, 1440)
    seen.fill(Qt.GlobalColor.red)
    other = QPixmap(1080, 1920)
    other.fill(Qt.GlobalColor.blue)
    plug_in(monkeypatch, FakeScreen(seen), FakeScreen(other, (2560, 0, 1080, 1920)))
    image = QImage.fromData(base64.b64decode(eyes.picture()), "JPG")
    assert image.size().toTuple() == (1568, 882)
    assert image.pixelColor(700, 400).red() > 240
    image = QImage.fromData(base64.b64decode(eyes.picture(1)), "JPG")
    assert image.size().toTuple() == (882, 1568)
    assert image.pixelColor(400, 700).blue() > 240


def test_a_screen_that_cannot_be_read_gives_no_picture(monkeypatch):
    QApplication.instance() or QApplication([])
    plug_in(monkeypatch, FakeScreen(QPixmap()))
    assert eyes.picture() is None


def test_there_is_always_a_screen_to_look_at():
    QApplication.instance() or QApplication([])
    assert eyes.monitors()[0] in QGuiApplication.screens()
