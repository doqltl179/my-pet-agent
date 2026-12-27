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
        "내 화면 한번 봐 줄래?",
        "지금 화면 보여?",
        "화면에 뭐가 보이는지 말해 줘",
        "화면 보고 뭐가 틀렸는지 알려 줘",
        "화면 좀 읽어 줘",
        "スクリーン見て",
        "モモちゃん、画面を見て。",
        "画面見てくれる？",
        "画面が見える？",
        "画面を読んで",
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
        "화면이 너무 밝아",
        "화면이 안 보여",
        "画面が明るすぎる",
        "画面を見てたら疲れた",
        "ずっと画面を見ているよ",
        "映画を見て泣いた",
    ],
)
def test_other_talk_does_not_open_the_eyes(text):
    assert not eyes.asks_to_look(text)


@pytest.mark.parametrize(
    "text",
    ["화면 보지 마", "이제 화면 그만 봐", "화면 안 봐도 돼", "画面を見ないで", "もう画面は見なくていいよ"],
)
def test_the_user_can_close_the_eyes(text):
    assert eyes.asks_to_stop(text)
    assert not eyes.asks_to_look(text)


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
