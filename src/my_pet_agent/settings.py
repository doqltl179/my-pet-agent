"""The chosen voice and the voices the user made, kept in the user's home folder."""

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home() / ".my-pet-agent"
BUILT_IN = Path(__file__).parent / "voices"
DEFAULT_VOICE = "fluffy"

# Every voice clip says this line. The voice model needs the clip together with its exact words.
SAMPLE_LINE = "모모 왔어! 오늘 게임 진짜 오래 했네? 우리 잠깐만 쉬자, 응?"


@dataclass(frozen=True)
class VoiceClip:
    name: str
    wav: Path
    text: str


def voices() -> dict[str, VoiceClip]:
    found = {}
    for folder in (BUILT_IN, HOME / "voices"):
        for about in sorted(folder.glob("*/voice.json")):
            text = json.loads(about.read_text(encoding="utf-8"))["text"]
            found.setdefault(
                about.parent.name, VoiceClip(about.parent.name, about.with_name("voice.wav"), text)
            )
    return found


def chosen_voice() -> VoiceClip:
    known = voices()
    try:
        return known[json.loads((HOME / "settings.json").read_text(encoding="utf-8"))["voice"]]
    except (OSError, ValueError, KeyError, TypeError):
        return known[DEFAULT_VOICE]


def choose_voice(name: str) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "settings.json").write_text(json.dumps({"voice": name}, ensure_ascii=False), encoding="utf-8")


def save_voice(name: str, draft: Path, description: str) -> None:
    """Keep a designed clip under a new name. Raises ValueError with a message for the user."""
    if not re.fullmatch(r"\w[\w -]{0,29}", name) or name != name.strip():
        raise ValueError("이름은 글자와 숫자로 30자까지 쓸 수 있습니다.")
    if name in voices():
        raise ValueError("같은 이름의 목소리가 이미 있습니다.")
    folder = HOME / "voices" / name
    folder.mkdir(parents=True)
    shutil.copy(draft, folder / "voice.wav")
    about = {"text": SAMPLE_LINE, "description": description}
    (folder / "voice.json").write_text(json.dumps(about, ensure_ascii=False, indent=2), encoding="utf-8")
