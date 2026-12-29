"""The user's choices and the voices the user made, kept in the user's home folder."""

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home() / ".my-pet-agent"
BUILT_IN = Path(__file__).parent / "voices"
DEFAULT_VOICE = "fluffy"
NAMES = {"ko": "모모", "ja": "モモ"}
# One letter would come up all the time, and the recognizers never write other kinds of letters.
NAME_LETTERS = {"ko": "[가-힣]{2,6}", "ja": "[ぁ-ゖァ-ヶ一-鿿][ぁ-ゖァ-ヶー一-鿿々]{1,7}"}
NAME_RULES = {"ko": "한국어 이름은 한글 2~6글자", "ja": "일본어 이름은 가나나 한자 2~8글자"}
LANGUAGES = {"auto": "부르는 말에 맞추기", "ko": "한국어만", "ja": "일본어만"}
# Nothing is recorded or remembered, and no API key is used, until the user turns it on.
SWITCHES = {"record": False, "record_titles": True, "speak_first": True, "api_key": False, "remember": False}
HOURS = {"game": 3, "youtube": 2}  # Without a break, before the pet says that it is too long.
MOST_HOURS = 12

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
    return _choice("voice", voices(), DEFAULT_VOICE)


def choose_voice(name: str) -> None:
    _choose("voice", name)


def language() -> str:
    """The language to talk in: "ko", "ja", or "auto" for the one the pet is called in."""
    return _choice("language", {key: key for key in LANGUAGES}, "auto")


def choose_language(key: str) -> None:
    _choose("language", key)


def names() -> dict[str, str]:
    """What the pet is called in each language."""
    chosen = {key: _choices().get(f"name_{key}") for key in NAMES}
    return {key: chosen[key] if _is_name(key, chosen[key]) else name for key, name in NAMES.items()}


def choose_name(key: str, name: str) -> None:
    """Raises ValueError with a message for the user when the pet could not be called by this name."""
    if key == "ja":  # A way to call it, not a part of its name.
        name = re.sub("(?<=..)ちゃん$", "", name)
    if not _is_name(key, name):
        raise ValueError(f"{NAME_RULES[key]}로 적어 주세요. 그 전까지는 그대로 '{names()[key]}'입니다.")
    _choose(f"name_{key}", name)


def is_on(switch: str) -> bool:
    chosen = _choices().get(switch)
    return chosen if isinstance(chosen, bool) else SWITCHES[switch]


def agreed_to_record() -> bool:
    """Whether the user has read what is recorded and turned it on, even if it is off again."""
    return "record" in _choices()


def turn(switch: str, on: bool) -> None:
    _choose(switch, on)


def hours(kind: str) -> int:
    chosen = _choices().get(f"hours_{kind}")
    return chosen if type(chosen) is int and 1 <= chosen <= MOST_HOURS else HOURS[kind]


def choose_hours(kind: str, chosen: int) -> None:
    _choose(f"hours_{kind}", chosen)


def _is_name(key: str, name: object) -> bool:
    return isinstance(name, str) and re.fullmatch(NAME_LETTERS[key], name) is not None


def _choices() -> dict:
    try:
        return dict(json.loads((HOME / "settings.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return {}


def _choice(about: str, known: dict, default: str):
    chosen = _choices().get(about)
    return known[chosen if isinstance(chosen, str) and chosen in known else default]


def _choose(about: str, chosen: str | bool | int) -> None:
    choices = json.dumps(_choices() | {about: chosen}, ensure_ascii=False)
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "settings.json").write_text(choices, encoding="utf-8")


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
