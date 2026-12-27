"""When the pet may look at the screen, and the picture it takes."""

import base64

import pytest
from PySide6.QtCore import Qt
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
        "화면에 있는 장보기 목록 메모해 줘",
        "이 화면의 전화번호만 적어 줘",
        "화면 보고 주소 메모 좀 남겨 줘",
        "화면에 있는 전화번호 적어 둬",
        "화면 내용 메모해 줘",
        "화면에서 전화번호 메모해 줘",
        "화면 속 주소 적어 줘",
        "화면에 나와 있는 번호 적어 줘",
        "スクリーン見て",
        "モモちゃん、画面を見て。何を買えばいい？",
        "画面見てくれる？",
        "ねえ、モモちゃん画面を見て、これはどういう意味？",
        "画面を見て、これ翻訳して",
        "画面に何が見える？",
        "画面の字を読んで",
        "画面の予定をメモして",
        "画面に出てる番号をメモしといて",
        "画面をメモして",
        "画面を見て、電話番号を書いておいて",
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
        "화면에 붙은 메모 떼 줘",
        "화면에 메모해 둔 거 어디 갔지?",
        "우유 사는 거 메모해 줘",
        "화면에 메모해 줘",
        "내일 병원 가는 거 화면에 적어 줘",
        "화면 보고 있으면 눈 아프니까 안약 사라고 메모해 줘",
        "화면 보고 있었는데 엄마가 우유 사 오래, 적어 줘",
        "화면에 금 간 거 수리 맡기기 메모해 줘",
        "화면의 밝기 낮추기 메모해 줘",
        "이 화면의 수리 날짜 메모해 줘",
        "화면에 있는 거 말고 우유 사는 거 메모해 줘",
        "화면에 있는 거 빼고 우유만 메모해 줘",
        "화면에 나온 번호는 벌써 적어 놓아서 괜찮아",
        "화면에서 눈 떼라고 메모해 줘",
        "화면에 나온 사람이 배우라고 메모 좀 적어 줘",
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
        "画面にメモを貼った",
        "明日の予定を画面に書いて",
        "画面の掃除をメモして",
        "画面にメモを残して",
        "画面から離れて休むってメモして",
        "画面を見て疲れたってメモして",
    ],
)
def test_other_talk_does_not_open_the_eyes(text):
    assert not eyes.asks_to_look(text)


@pytest.mark.parametrize(
    "text",
    [
        "화면 보지 마",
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
        "見るのやめて",
        "画面は見ちゃだめ",
        "画面を見るな",
        "画面はもう見て欲しくない",
    ],
)
def test_the_user_can_close_the_eyes(text):
    assert eyes.asks_to_stop(text)
    assert not eyes.asks_to_look(text)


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


class FakeScreen:
    def __init__(self, picture):
        self.picture = picture

    def grabWindow(self, window):
        return self.picture


def test_the_picture_is_small_enough_and_keeps_its_shape(monkeypatch):
    QApplication.instance() or QApplication([])
    seen = QPixmap(2560, 1440)
    seen.fill(Qt.GlobalColor.red)
    monkeypatch.setattr(eyes, "_active_screen", lambda: FakeScreen(seen))
    image = QImage.fromData(base64.b64decode(eyes.picture()), "JPG")
    assert image.size().toTuple() == (1568, 882)
    assert image.pixelColor(700, 400).red() > 240


def test_a_screen_that_cannot_be_read_gives_no_picture(monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(eyes, "_active_screen", lambda: FakeScreen(QPixmap()))
    assert eyes.picture() is None


def test_there_is_always_a_screen_to_look_at():
    QApplication.instance() or QApplication([])
    assert eyes._active_screen() in QGuiApplication.screens()
