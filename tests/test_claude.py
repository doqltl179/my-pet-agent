import contextlib
import io
import json
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from my_pet_agent import claude_code
from my_pet_agent.brain import NEW_TOPIC, NO_PICTURE, Brain, speakable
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


@pytest.mark.parametrize("new_topic", [False, True])
def test_claude_is_told_about_a_new_topic(new_topic, monkeypatch):
    _, question = sent(monkeypatch, "배고프다", "ko", None, new_topic)
    assert (NEW_TOPIC in question["message"]["content"][0]["text"]) == new_topic


@pytest.mark.parametrize("picture", [None, "cGljdHVyZQ=="])
def test_a_picture_goes_only_with_its_own_question(picture, monkeypatch):
    model, question = sent(monkeypatch, "화면에 이건 뭐야?", "ko", picture)
    wanted = claude_code.MODEL_FOR_PICTURES if picture else claude_code.MODEL
    assert model["request"] == {"subtype": "set_model", "model": wanted}
    *pictures, text = question["message"]["content"]
    assert [part["source"]["data"] for part in pictures] == ([picture] if picture else [])
    assert text["text"].endswith("] 화면에 이건 뭐야?")
    assert (NO_PICTURE in text["text"]) == (picture is None)


def test_a_picture_that_was_not_sent_yet_can_be_dropped(monkeypatch):
    brain = Brain("모모")
    brain._chat, process = object(), SimpleNamespace(stdin=io.StringIO())
    monkeypatch.setattr(threading.Thread, "start", lambda thread: thread.run())
    brain.ask("화면 봐 줘", "ko", "cGljdHVyZQ==", True)  # Claude Code is still starting.
    brain.forget_picture()
    brain._on_opened(brain._chat, process)
    brain._too_long.stop()
    assert f"{NEW_TOPIC}] 화면 봐 줘" in process.stdin.getvalue()
    assert "cGljdHVyZQ==" not in process.stdin.getvalue()


def test_closing_does_not_wait_for_a_picture_nobody_reads():
    deaf = [sys.executable, "-c", "import time; time.sleep(20)"]
    chat = subprocess.Popen(deaf, stdin=subprocess.PIPE, encoding="utf-8")

    def write():
        with contextlib.suppress(OSError, ValueError):
            chat.stdin.write("x" * 1_000_000)
            chat.stdin.flush()

    writer = threading.Thread(target=write, daemon=True)
    writer.start()
    writer.join(0.5)
    assert writer.is_alive()  # The pipe is full.
    began = time.monotonic()
    claude_code.close_chat(chat)
    assert time.monotonic() - began < 1
    chat.wait(5)
    writer.join(5)
    assert not writer.is_alive()
