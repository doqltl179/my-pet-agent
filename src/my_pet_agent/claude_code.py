"""Claude Code with the account the user chose: their subscription, or an API key of their own."""

import contextlib
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

from my_pet_agent import settings
from my_pet_agent.settings import HOME

MODEL = "haiku"
MODEL_FOR_PICTURES = "sonnet"  # Haiku misread Korean screens when it had to answer in Japanese.
MISSING = "Claude Code가 없어서 대답을 못 해. 설치하고 로그인한 뒤 나를 다시 켜 줘."
SIGN_IN_HELP = "터미널에서 claude auth login 으로 로그인한 뒤 다시 불러 줘."
NOT_THE_PLAN = "구독이 아닌 API 키로 연결돼서 멈췄어."
KEY = "ANTHROPIC_API_KEY"  # The only place a key comes from. The pet neither asks for it nor stores it.
BACK = "아니면 설정에서 Claude 구독으로 바꿔 줘."
NO_KEY = f"API 키를 찾지 못했어. 환경 변수 {KEY}에 넣고 나를 다시 켜 줘. 방법은 README에 있어. {BACK}"
KEY_REFUSED = f"API 키가 맞지 않대. 환경 변수 {KEY}에 다시 넣고 나를 다시 켜 줘. {BACK}"
NO_CREDITS = f"API 크레딧이 모자라대. Claude Console에서 채워 줘. {BACK}"


def subscription_only(environment) -> dict[str, str]:
    """Drop every variable that would send the request to an API key or a cloud account, not the plan."""
    return {
        key: value
        for key, value in environment.items()
        if not key.upper().startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_"))
    }


def _environment(own_key: bool) -> dict[str, str]:
    chosen = subscription_only(os.environ)
    if own_key:
        chosen[KEY] = os.environ.get(KEY, "")  # Claude Code uses a key before any sign-in.
    # Otherwise it sums up every answer for itself, and tells only then, 2 seconds later, that it is done.
    # This switch is not documented. When it stops working, answers are slow again and nothing else happens.
    chosen["CLAUDE_CODE_CLASSIFIER_SUMMARY"] = "0"
    return chosen


def sign_in_problem(own_key: bool) -> str | None:
    """What to tell the user when their API key, or otherwise their subscription, cannot be used."""
    if shutil.which("claude") is None:
        return MISSING
    if own_key:
        return None if os.environ.get(KEY, "").strip() else NO_KEY
    try:
        about = json.loads(
            subprocess.run([shutil.which("claude"), "auth", "status"], **_quiet(30, own_key)).stdout
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return f"Claude 로그인을 확인하지 못했어. {SIGN_IN_HELP}"
    if not about.get("loggedIn"):
        return f"Claude에 로그인되어 있지 않아. {SIGN_IN_HELP}"
    if about.get("authMethod") != "claude.ai":
        return f"구독이 아닌 계정으로 로그인되어 있어. {SIGN_IN_HELP}"
    return None


def open_chat(prompt: str, own_key: bool) -> subprocess.Popen:
    """Start a conversation that takes and gives one JSON message per line.

    Raises RuntimeError with a message for the user when the account cannot be used.
    """
    command = _command(prompt, "chat", own_key, "WebSearch")
    command += ["--permission-prompt-tool", "stdio"]  # It asks here before every search.
    return _open(command, own_key)


def open_translation(prompt: str, own_key: bool) -> subprocess.Popen:
    """The same, but it has no tools and answers sooner."""
    return _open(_command(prompt, "translation", own_key, effort="low"), own_key)


def _open(command: list[str], own_key: bool) -> subprocess.Popen:
    return subprocess.Popen(
        [
            *command,
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
        ],
        cwd=HOME,
        env=_environment(own_key),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        encoding="utf-8",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def close_chat(chat: subprocess.Popen) -> None:
    """End a conversation without waiting for it."""
    chat.kill()
    threading.Thread(target=_close_input, args=(chat,), daemon=True).start()


def _close_input(chat: subprocess.Popen) -> None:
    """This ends a Claude Code that runs behind a .cmd launcher, but first waits for a picture on its way."""
    with contextlib.suppress(OSError, ValueError):
        chat.stdin.close()


def problem_in(event: dict, own_key: bool) -> str | None:
    """What to tell the user when this message of a conversation says that something is wrong."""
    if event.get("type") == "system" and event.get("apiKeySource", "none") != "none" and not own_key:
        return NOT_THE_PLAN
    if event.get("type") == "result" and event.get("is_error"):
        failed = f"Claude가 대답하지 못했어. {event.get('result') or ''}".strip()
        return (own_key and key_problem(event)) or failed
    return None


def key_problem(result: dict) -> str | None:
    """What to tell the user when an error in place of an answer is about their API key."""
    said = (result.get("result") or "").lower()
    if result.get("api_error_status") == 401 or "invalid api key" in said:
        return KEY_REFUSED
    return NO_CREDITS if "credit balance" in said else None


def ask_once(prompt: str, text: str) -> str:
    own_key = settings.is_on("api_key")
    command = [*_command(prompt, "once", own_key), "--output-format", "json"]
    done = subprocess.run(command, input=text, **_quiet(60, own_key))
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise RuntimeError("Claude가 대답하지 않았습니다.") from None
    if answer.get("is_error"):
        failed = f"Claude가 대답하지 못했습니다. {answer.get('result') or ''}".strip()
        raise RuntimeError((own_key and key_problem(answer)) or failed)
    return answer["result"].strip()


def _command(prompt: str, use: str, own_key: bool, tools: str = "", effort: str = "medium") -> list[str]:
    if problem := sign_in_problem(
        own_key
    ):  # Checked before every start, because another sign-in may be billed.
        raise RuntimeError(problem)
    HOME.mkdir(parents=True, exist_ok=True)
    file: Path = HOME / f"prompt-{use}.txt"
    file.write_text(prompt, encoding="utf-8")
    return [
        *(
            shutil.which("claude"),
            "-p",
            "--model",
            MODEL,
            "--effort",
            effort,  # At "low" the pet often says aloud what it only thinks.
            "--system-prompt-file",
            str(file),
        ),
        *("--setting-sources", "", "--no-session-persistence"),
        *("--tools", tools, "--strict-mcp-config", "--disable-slash-commands"),
    ]


def _quiet(timeout: int, own_key: bool) -> dict:
    return {
        "env": _environment(own_key),
        "capture_output": True,
        "encoding": "utf-8",
        "creationflags": subprocess.CREATE_NO_WINDOW,
        "timeout": timeout,
    }
