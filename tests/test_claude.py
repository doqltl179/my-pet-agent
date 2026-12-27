import io
import json
import subprocess
import threading
from types import SimpleNamespace

import pytest

from my_pet_agent import claude_code
from my_pet_agent.brain import NO_PICTURE, Brain, speakable
from my_pet_agent.claude_code import subscription_only


def test_api_keys_and_cloud_accounts_are_dropped():
    given = {"ANTHROPIC_API_KEY": "x", "Anthropic_Base_Url": "x", "CLAUDE_CODE_USE_BEDROCK": "1", "PATH": "p"}
    assert subscription_only(given) == {"PATH": "p"}


@pytest.mark.parametrize(
    "status",
    [
        json.dumps({"loggedIn": False, "authMethod": "none"}),
        json.dumps({"loggedIn": True, "authMethod": "console"}),
        json.dumps({"loggedIn": True, "authMethod": "api_key"}),
        "",
    ],
)
def test_nothing_is_sent_without_a_subscription(status, monkeypatch, tmp_path):
    ran = []

    def run(command, **_):
        ran.append(command[1:])
        return SimpleNamespace(stdout=status)

    monkeypatch.setattr(claude_code, "HOME", tmp_path)
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: name)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", run)
    with pytest.raises(RuntimeError):
        claude_code.open_chat("prompt")
    with pytest.raises(RuntimeError):
        claude_code.ask_once("prompt", "text")
    assert ran == [["auth", "status"], ["auth", "status"]]


def test_only_words_are_spoken():
    assert speakable("*반짝* 안녕! 😊 오늘은 **뭐** 할까?") == "안녕! 오늘은 뭐 할까?"
    assert speakable("그래~ 좋아…") == "그래~ 좋아…"
    assert (
        speakable("うん、「スターデューバレー」がおすすめだよ！🎮 どう？")
        == "うん、「スターデューバレー」がおすすめだよ！ どう？"
    )


def sent(monkeypatch, *question):
    brain = Brain("모모")
    brain._chat, brain._process = object(), SimpleNamespace(stdin=io.StringIO())
    monkeypatch.setattr(threading.Thread, "start", lambda thread: thread.run())
    brain.ask(*question)
    brain._too_long.stop()
    return map(json.loads, brain._process.stdin.getvalue().splitlines())


def test_small_talk_does_not_bring_up_the_screen(monkeypatch):
    _, question = sent(monkeypatch, "심심해", "ko")
    assert NO_PICTURE not in question["message"]["content"][0]["text"]


@pytest.mark.parametrize("picture", [None, "cGljdHVyZQ=="])
def test_a_picture_goes_only_with_its_own_question(picture, monkeypatch):
    model, question = sent(monkeypatch, "화면에 이건 뭐야?", "ko", picture)
    wanted = claude_code.MODEL_FOR_PICTURES if picture else claude_code.MODEL
    assert model["request"] == {"subtype": "set_model", "model": wanted}
    *pictures, text = question["message"]["content"]
    assert [part["source"]["data"] for part in pictures] == ([picture] if picture else [])
    assert text["text"].endswith("] 화면에 이건 뭐야?")
    assert (NO_PICTURE in text["text"]) == (picture is None)
