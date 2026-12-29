"""The tool that asks the real Claude. Here a made-up one answers, so nothing is asked."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from measure_prompt import KINDS, ROOT, Case, Pet, kind_of, report, stored_cases, try_out

from my_pet_agent import brain


def test_every_stored_case_can_be_counted():
    cases = stored_cases()
    assert {case.expect for case in cases} == set(KINDS) - {"other", "nothing"}
    assert len(set(cases)) == len(cases)
    assert {(case.monitors, case.picture) for case in cases} == {(1, False), (1, True), (2, False), (2, True)}


@pytest.fixture
def claude(monkeypatch, tmp_path):
    """The pet, with a Claude Code that writes these `events`. `opened` holds where each one started."""
    claude = SimpleNamespace(events=[], opened=[], heard=[])

    def start(command, cwd, **_):
        claude.opened.append((Path(cwd), Path(command[command.index("--system-prompt-file") + 1])))
        lines = map(json.dumps, claude.events)
        stdin = SimpleNamespace(write=claude.heard.append, flush=lambda: None, close=lambda: None)
        return SimpleNamespace(stdin=stdin, stdout=lines, kill=lambda: None, wait=lambda: 0)

    signed_in = json.dumps({"loggedIn": True, "authMethod": "claude.ai"})
    monkeypatch.setattr(shutil, "which", lambda name: name)
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=signed_in))
    monkeypatch.setattr(subprocess, "Popen", start)
    claude.pet = Pet("지금", ROOT / "src", tmp_path / "home")
    return claude


def test_the_running_pet_and_other_tests_are_left_alone(claude, tmp_path):
    claude.events = [{"type": "result", "result": "안녕!"}]
    for _ in range(2):
        try_out(claude.pet, Case("안녕", "talk"), ["notes"])
    folders = [folder for folder, _ in claude.opened]
    assert len(set(folders)) == 2  # Nobody writes the prompt while another one reads it.
    for folder, prompt in claude.opened:
        assert tmp_path in folder.parents
        assert prompt.parent == folder
    assert sys.modules["my_pet_agent.brain"] is brain is not claude.pet.brain


def test_the_pet_sees_the_monitors_it_asks_for(claude):
    said = ["<look>", "<look>2</look>", "등불 축제가 열린대."]
    claude.events = [{"type": "result", "result": answer} for answer in said]
    case = Case("이 패치 노트 뭐래?", "read", monitors=2)
    assert try_out(claude.pet, case, ["notepad", "notes"]) == ("read", said[-1])
    questions = [json.loads(line) for line in "".join(claude.heard).splitlines()]
    contents = [line["message"]["content"] for line in questions if line["type"] == "user"]
    pictures = [part["source"]["data"] for content in contents for part in content if part["type"] == "image"]
    assert pictures == ["notepad", "notes"]
    texts = [content[-1]["text"] for content in contents]
    assert [brain.NO_OTHERS in text for text in texts] == [False, False, True]
    assert [f"{brain.REMINDERS}: 없음" in text for text in texts] == [True, False, False]  # As Brain does.


def test_a_monitor_is_not_shown_twice(claude):
    said = ["<look>1</look>", "등불 축제가 열린대. <look>"]
    claude.events = [{"type": "result", "result": answer} for answer in said]
    case = Case("이 패치 노트 뭐래?", "read", monitors=2, picture=True)
    assert try_out(claude.pet, case, ["notepad", "notes"]) == ("read", said[-1])
    assert brain.NO_OTHERS in claude.heard[-1]


def test_the_first_reply_counts_when_the_pet_should_look(claude):
    claude.events = [{"type": "result", "result": "<look>"}]
    assert try_out(claude.pet, Case("이거 왜 안 되지?", "look"), ["notes"]) == ("look", "<look>")
    assert try_out(claude.pet, Case("고마워", "talk"), ["notes"]) == ("look", "<look>")


@pytest.mark.parametrize("on", [True, False])
def test_the_pet_knows_whether_it_translates(claude, on):
    claude.events = [{"type": "result", "result": "응! <translate>off</translate>"}]
    did, _ = try_out(claude.pet, Case("모모야, 이제 됐어", "stop", translating=on), ["notes"])
    assert did == "stop" and (brain.TRANSLATING[on] in "".join(claude.heard))


def test_the_pet_knows_what_it_was_saying(claude):
    claude.events = [{"type": "result", "result": "<hush>"}]
    case = Case("아 됐어", "hush", over="옛날 옛적에")
    assert try_out(claude.pet, case, ["notes"]) == ("hush", "<hush>")
    note = json.dumps(brain.OVER.format("옛날 옛적에"), ensure_ascii=False)[1:-1]
    assert note in claude.heard[-1]


def test_a_search_counts_without_being_made(claude):
    asks = {"subtype": "can_use_tool", "tool_name": "WebSearch", "input": {"query": "날씨"}}
    claude.events = [{"type": "control_request", "request_id": "1", "request": asks}]
    assert try_out(claude.pet, Case("내일 비 와?", "search"), ["notes"]) == ("search", "")
    assert "control_response" not in "".join(claude.heard)


@pytest.mark.parametrize(
    ("said", "did"),
    [
        ("응, 적어 뒀어! <memo>우유 사기</memo>", "memo"),
        ("うん！<メモ>牛乳を買う</メモ>", "memo"),
        ('알려 줄게! <remind>{"when": "+10m"}</remind>', "remind"),
        ("<memo>우유</memo><remind>{}</remind>", "other"),
        ("잘 자! <sleep>", "other"),
        ("응! <translate>on</translate>", "translate"),
        ("응! <translate>", "translate"),
        ("그만할게! <translate> off </translate>", "stop"),
        ("켰어! <record>on</record>", "record"),
        ("껐어! <record>off</record>", "unrecord"),
        ("안 볼게! <look>off</look>", "look_away"),
        ("<hush>", "hush"),
        ("<go_on>", "go_on"),
        ("이제 꼬리에 방울을 달 수 있어!", "news"),
        ("수달이 새로 생겼대.", "read"),
        ("レベルが上がったね！", "talk"),
        ("천만에!", "talk"),
        (" 😊 ", "nothing"),
    ],
)
def test_what_the_pet_did_is_told_from_its_words(said, did):
    assert kind_of(said, True) == did


def test_questions_without_an_answer_are_not_counted():
    case = Case("고마워", "talk")
    results = [("지금", case, "talk", "뭘!"), ("지금", case, "search", ""), ("지금", case, None, "한도 초과")]
    told = report(["지금"], [case], results)
    assert "| 모두 | 1/2 |" in told
    assert f'"고마워" (대답만 함) → {KINDS["search"]} 1번' in told
    assert "1번: 한도 초과" in told
