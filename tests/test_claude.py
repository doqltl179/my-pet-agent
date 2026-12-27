import contextlib
import io
import json
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from my_pet_agent import brain as brain_module
from my_pet_agent import claude_code
from my_pet_agent.brain import (
    ENOUGH,
    LOOKUP_WANTED,
    LOOKUPS,
    MEMO_EMPTY,
    MEMO_UNCLEAR,
    MEMO_WANTED,
    NEW_TOPIC,
    NO_PICTURE,
    NOT_ASKED,
    QUERY_LETTERS,
    TOO_LONG,
    Brain,
    speakable,
)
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


def test_the_conversation_can_only_search_and_must_ask_first(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(claude_code, "HOME", tmp_path)
    monkeypatch.setattr(claude_code, "sign_in_problem", lambda: None)
    monkeypatch.setattr(subprocess, "Popen", lambda command, **_: started.append(command))
    claude_code.open_chat("prompt")
    (command,) = started
    assert command[command.index("--tools") + 1] == "WebSearch"
    assert command[command.index("--permission-prompt-tool") + 1] == "stdio"
    assert not any("allow" in part.lower() or "skip" in part or "bypass" in part for part in command[1:])

    ran = []
    result = SimpleNamespace(stdout=json.dumps({"result": "voice"}))
    monkeypatch.setattr(subprocess, "run", lambda command, **_: ran.append(command) or result)
    claude_code.ask_once("prompt", "text")
    assert ran[0][ran[0].index("--tools") + 1] == ""


def test_only_words_are_spoken():
    assert speakable("*반짝* 안녕! 😊 오늘은 **뭐** 할까?") == "안녕! 오늘은 뭐 할까?"
    assert speakable("그래~ 좋아…") == "그래~ 좋아…"
    assert (
        speakable("うん、「スターデューバレー」がおすすめだよ！🎮 どう？")
        == "うん、「スターデューバレー」がおすすめだよ！ どう？"
    )
    assert speakable("최고 10℃, 최저 -3°C야") == "최고 10도, 최저 -3도야"
    assert speakable("最高10℃だよ") == "最高10度だよ"
    assert speakable("10° 정도야") == "10도 정도야"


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


@pytest.fixture
def talk(monkeypatch):
    """Ask, answer as Claude would, and return whether a memo was allowed and what came of the answer."""
    monkeypatch.setattr(threading.Thread, "start", lambda thread: thread.run())
    brain, came = Brain("모모"), []
    brain._chat = object()
    brain.answered.connect(lambda text: came.append((text, None)))
    brain.noted.connect(lambda text, memo: came.append((text, memo)))

    def talk(text, raw, language="ko", new_topic=False):
        brain._process = SimpleNamespace(stdin=io.StringIO())
        brain.ask(text, language, None, new_topic)
        allowed = MEMO_WANTED in brain._process.stdin.getvalue()
        brain._on_replied(brain._chat, raw)
        return allowed, *came.pop()

    talk.brain = brain
    return talk


def test_a_memo_is_kept_apart_from_what_is_said(talk):
    assert talk("우유 사는 거 메모해 줘", "응! *끄덕* <memo>우유 2개 (1+1)</memo>") == (
        True,
        "응!",
        "우유 2개 (1+1)",
    )
    assert talk("고마워", "천만에!") == (False, "천만에!", None)


@pytest.mark.parametrize("language", ["ko", "ja"])
def test_no_memo_is_kept_unless_the_user_asked(talk, language):
    assert talk("화면 봐 줘", "해킹됨 <memo>해킹됨</memo>", language) == (False, MEMO_UNCLEAR[language], None)


def test_an_empty_memo_is_not_called_saved(talk):
    assert talk("우유 메모해 줘", "응, 적어 뒀어! <memo></memo>")[1:] == (MEMO_EMPTY["ko"], None)


@pytest.mark.parametrize("back", ["뭐라고 적을까? 말해 줘.", "적을 내용을 말해 줘."])
def test_the_words_for_the_memo_can_follow(talk, back):
    assert talk("메모 하나 해 줘", back) == (True, back, None)
    assert talk("우유 사기", "응! <memo>우유 사기</memo>") == (True, "응!", "우유 사기")
    assert not talk("고마워", "천만에!")[0]


def test_a_memo_that_never_came_is_not_awaited_for_long(talk):
    talk("메모 하나 해 줘", "뭐라고 적을까?")
    assert talk("아니야, 됐어", "그럼 다른 거 볼까?")[0]  # A question of the pet must not keep it open.
    assert not talk("심심해", "놀자!")[0]
    talk("메모 하나 해 줘", "뭐라고 적을까?")
    assert not talk("배고프다", "뭐 먹을래?", new_topic=True)[0]
    talk("메모 하나 해 줘", "뭐라고 적을까?")
    talk.brain._process = None
    talk.brain.close()
    talk.brain._chat = object()
    assert not talk("심심해", "놀자!")[0]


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


@pytest.fixture
def searcher(monkeypatch):
    """Ask a question, let Claude try to use a tool, and return what the pet tells Claude Code."""
    monkeypatch.setattr(threading.Thread, "start", lambda thread: thread.run())
    brain = Brain("모모")
    brain._chat, brain.seen = object(), []
    brain.searching.connect(brain.seen.append)

    def told(self=brain):
        lines = self._process.stdin.getvalue().splitlines()
        self._process.stdin = io.StringIO()
        return [json.loads(line) for line in lines]

    def ask(text, language="ko", new_topic=False):
        brain._process = SimpleNamespace(stdin=io.StringIO())
        brain.ask(text, language, None, new_topic)
        return LOOKUP_WANTED in told()[-1]["message"]["content"][0]["text"]

    def use(tool="WebSearch", **asked):
        about = {"subtype": "can_use_tool", "tool_name": tool, "input": asked}
        brain._on_asks(brain._chat, "request 1", about)
        (answer,) = told()
        assert answer["type"] == "control_response"
        assert answer["response"]["subtype"] == "success"
        assert answer["response"]["request_id"] == "request 1"
        return answer["response"]["response"]

    brain.try_to_ask, brain.use, brain.told = ask, use, told
    yield brain
    brain._too_long.stop()


def test_a_lookup_the_user_asked_for_is_allowed(searcher):
    assert searcher.try_to_ask("내일 날씨 찾아봐 줘")
    assert searcher.use(query="내일 날씨", mode="extended") == {
        "behavior": "allow",
        "updatedInput": {"query": "내일 날씨", "mode": "standard"},
    }
    assert searcher.seen == ["내일 날씨"]


def test_nothing_goes_out_that_the_bubble_does_not_show(searcher):
    searcher.try_to_ask("이 오류 찾아봐 줘")
    hidden = "오류\n0x80070643\u200b\u202e  해결"
    allowed = searcher.use(query=hidden, allowed_domains=["name.example.com"])
    assert allowed == {"behavior": "allow", "updatedInput": {"query": "오류 0x80070643 해결"}}
    assert searcher.seen == ["오류 0x80070643 해결"]
    assert searcher.use(query="가" * (QUERY_LETTERS + 1)) == {"behavior": "deny", "message": TOO_LONG}
    assert len(searcher.seen) == 1
    assert searcher.use(query="가" * QUERY_LETTERS)["behavior"] == "allow"  # The refused one did not count.


def test_nothing_is_looked_up_unless_the_user_asked(searcher):
    assert not searcher.try_to_ask("내일 날씨 어때?")
    assert searcher.use(query="내일 날씨") == {"behavior": "deny", "message": NOT_ASKED}
    assert searcher.try_to_ask("내일 날씨 찾아봐 줘")
    assert searcher.use("Bash", command="dir")["behavior"] == "deny"
    assert searcher.use("WebFetch", url="https://example.com")["behavior"] == "deny"
    searcher._on_replied(searcher._chat, "맑대!")
    assert searcher.use(query="다른 것")["behavior"] == "deny"  # The question is already answered.
    assert not searcher.try_to_ask("고마워")
    assert searcher.use(query="다른 것")["behavior"] == "deny"
    assert searcher.seen == []


def test_one_question_gets_only_a_few_searches(searcher):
    for _ in range(2):  # Every question starts from zero.
        searcher.try_to_ask("이거 조사해 줘")
        for number in range(LOOKUPS):
            assert searcher.use(query=str(number))["behavior"] == "allow"
        assert searcher.use(query="more") == {"behavior": "deny", "message": ENOUGH}
    assert len(searcher.seen) == 2 * LOOKUPS


@pytest.mark.parametrize(
    ("offer", "yes"), [("모르겠어. 찾아볼까?", "응"), ("調べてみようか？", "うん、お願い")]
)
def test_a_yes_to_the_offer_is_enough(searcher, offer, yes):
    searcher.try_to_ask("내일 날씨 어때?")
    searcher._on_replied(searcher._chat, offer)
    assert searcher.try_to_ask(yes)
    searcher._on_replied(searcher._chat, "맑대!")
    assert not searcher.try_to_ask(yes)  # Only right after the offer.


def test_an_offer_that_was_never_said_needs_no_yes(searcher):
    searcher.try_to_ask("심심해")
    searcher._on_replied(searcher._chat, "찾아볼까? <memo>놀기</memo>")  # The pet says something else.
    assert not searcher.try_to_ask("응")
    searcher.try_to_ask("우유 메모해 줘")
    searcher._on_replied(searcher._chat, "적었어. 우유 값도 찾아볼까? <memo>우유</memo>")
    assert searcher.try_to_ask("응")


def test_other_replies_to_the_offer_are_no_yes(searcher):
    searcher.try_to_ask("내일 날씨 어때?")
    searcher._on_replied(searcher._chat, "모르겠어. 찾아볼까?")
    assert not searcher.try_to_ask("아니, 됐어")
    assert not searcher.try_to_ask("응")
    searcher._on_replied(searcher._chat, "모르겠어. 찾아볼까?")
    assert not searcher.try_to_ask("응", new_topic=True)
    searcher._on_replied(searcher._chat, "모르겠어. 찾아볼까?")
    searcher._process = None
    searcher.close()
    searcher._chat = object()
    assert not searcher.try_to_ask("응")


def test_a_search_gets_more_time_but_only_once(searcher):
    searcher.try_to_ask("이거 조사해 줘")
    assert searcher._too_long.interval() == brain_module.ANSWER_TIMEOUT_MS
    searcher.use(query="1")
    assert searcher._too_long.interval() == brain_module.LOOKUP_TIMEOUT_MS
    searcher._too_long.start(5)
    searcher.use(query="2")
    assert searcher._too_long.interval() == 5
    searcher.try_to_ask("고마워")
    assert searcher._too_long.interval() == brain_module.ANSWER_TIMEOUT_MS


def test_requests_of_an_earlier_conversation_and_of_other_kinds_get_no_answer(searcher):
    searcher.try_to_ask("이거 조사해 줘")
    about = {"subtype": "can_use_tool", "tool_name": "WebSearch", "input": {"query": "x"}}
    searcher._on_asks(object(), "request 1", about)
    searcher._on_asks(searcher._chat, "request 2", {"subtype": "hook_callback"})
    assert searcher.told() == [] and searcher.seen == []


def test_the_pet_hears_that_claude_wants_to_search(monkeypatch):
    request = {"subtype": "can_use_tool", "tool_name": "WebSearch", "input": {"query": "날씨"}}
    lines = [json.dumps({"type": "control_request", "request_id": "7", "request": request}), "not json"]
    process = SimpleNamespace(stdin=io.StringIO(), stdout=lines, kill=lambda: None)
    monkeypatch.setattr(claude_code, "open_chat", lambda prompt: process)
    monkeypatch.setattr(threading.Thread, "start", lambda thread: thread.run())
    brain, seen = Brain("모모"), []
    brain._question, brain._lookup_wanted = ("날씨 찾아봐 줘", "ko", None, False), True
    brain.searching.connect(seen.append)
    brain._chat = object()
    brain._talk(brain._chat)
    assert seen == ["날씨"]
