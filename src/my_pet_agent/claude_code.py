"""The Claude Code the user signed in to. Requests use their subscription, never an API key."""

import contextlib
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

from my_pet_agent.settings import HOME

MODEL = "haiku"
MODEL_FOR_PICTURES = "sonnet"  # Haiku misread Korean screens when it had to answer in Japanese.
MISSING = "Claude Code가 없어서 대답을 못 해. 설치하고 로그인한 뒤 나를 다시 켜 줘."
SIGN_IN_HELP = "터미널에서 claude auth login 으로 로그인한 뒤 다시 불러 줘."


def subscription_only(environment) -> dict[str, str]:
    """Drop every variable that would send the request to an API key or a cloud account, not the plan."""
    return {
        key: value
        for key, value in environment.items()
        if not key.upper().startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_"))
    }


def sign_in_problem() -> str | None:
    """What to tell the user when Claude Code is not signed in with a subscription."""
    if shutil.which("claude") is None:
        return MISSING
    try:
        about = json.loads(subprocess.run([shutil.which("claude"), "auth", "status"], **_quiet(30)).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return f"Claude 로그인을 확인하지 못했어. {SIGN_IN_HELP}"
    if not about.get("loggedIn"):
        return f"Claude에 로그인되어 있지 않아. {SIGN_IN_HELP}"
    if about.get("authMethod") != "claude.ai":
        return f"구독이 아닌 계정으로 로그인되어 있어. {SIGN_IN_HELP}"
    return None


def open_chat(prompt: str) -> subprocess.Popen:
    """Start a conversation that takes and gives one JSON message per line.

    Raises RuntimeError with a message for the user when there is no subscription to use.
    """
    return subprocess.Popen(
        [
            *_command(prompt, "chat", "WebSearch"),
            *("--permission-prompt-tool", "stdio"),  # It asks here before every search.
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
        ],
        cwd=HOME,
        env=subscription_only(os.environ),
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


def ask_once(prompt: str, text: str) -> str:
    done = subprocess.run([*_command(prompt, "once"), "--output-format", "json"], input=text, **_quiet(60))
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise RuntimeError("Claude가 대답하지 않았습니다.") from None
    if answer.get("is_error"):
        raise RuntimeError(f"Claude가 대답하지 못했습니다. {answer.get('result') or ''}".strip())
    return answer["result"].strip()


def _command(prompt: str, use: str, tools: str = "") -> list[str]:
    if problem := sign_in_problem():  # Checked before every start, because another sign-in may be billed.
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
            "medium",  # At "low" it often says aloud what it only thinks.
            "--system-prompt-file",
            str(file),
        ),
        *("--setting-sources", "", "--no-session-persistence"),
        *("--tools", tools, "--strict-mcp-config", "--disable-slash-commands"),
    ]


def _quiet(timeout: int) -> dict:
    return {
        "env": subscription_only(os.environ),
        "capture_output": True,
        "encoding": "utf-8",
        "creationflags": subprocess.CREATE_NO_WINDOW,
        "timeout": timeout,
    }
