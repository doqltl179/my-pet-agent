"""Decide in which language a sentence was spoken, and whether it was meant for the pet."""

import re
from difflib import SequenceMatcher

from my_pet_agent import settings

KATAKANA_TO_HIRAGANA = {ord(letter): ord(letter) - 0x60 for letter in map(chr, range(0x30A1, 0x30F7))}
# Shorter sentences sound alike in both languages: "모모!" and "モモ！", or "응" and "うん".
TELLING_LETTERS = 5
# Measured with the pet's own voice, written down by the recognizers: a loud one shared 79% or more with the
# text. Shorter sentences of a user can share as much by chance.
ECHO_LETTERS, ECHO_SHARE = 10, 0.75
# How a request ends after its verb ("봐 줘", "見てくれる？"), but not thanks, refusals or stories.
PLEASE = "(?:줘(?!서|도|야)|줄래|줄수있|주세|주라)"
KUDASAI = (
    "(?:$|[ねよ]$|くれ(?:$|る|ない(?!で|から)|ます|ません)|ください|下さい"
    "|もらえ(?:$|る|ます|ない$)|もらっても?いい|ちょうだい|ほしい|欲しい|みて)"
)


# A request to stop has only these words in any order, and one that means it. No word may be readable as two
# others: a long sentence would then take forever, and the whole pet would stand still.
_KOREAN_WORDS = (
    "(?:이제|실시간|[번통]역(?:하는거|[을은])?|잠깐만?|좀|야|말|멈[춰추]어?(?:봐|도돼)?|그만|중지|정지|스[톱탑]"
    "|꺼|끝|됐어|안해도돼|하자|할래|하고|해(?:봐|도돼)?|둬|줘|줄래|주세요|라|요)+"
)
_KOREAN_STOP = "멈[춰추]|그만|중지|정지|스[톱탑]|[번통]역.*(?:꺼|끝|됐어|안해도돼)"
_JAPANESE_STOP = (
    "(?:もう|翻訳|通訳|を|は|ちょっと)*"
    "(?:(?:[止と]め|[止と]まっ|やめ|辞め|すとっぷ)(?:して|て|よう|ろ)?|(?<=翻訳|通訳)(?:終わり|おわり|いい))"
    "(?:ください|下さい|ちょうだい|くれる?|いい)?[よね]*"
)


def is_japanese(text: str) -> bool:
    return len(re.findall("[ぁ-ヿ一-鿿]", text)) > len(re.findall("[가-힣]", text))


def spoken_language(guess: str, text: str, so_far: str) -> str:
    """Correct the recognizer's guess ("ko", "ja" or another language) for a sentence in a conversation."""
    letters = plain_letters(text)
    if guess == "ko" or re.search("[가-힣]", letters) or re.fullmatch(f"(?:{_japanese}や)+", letters):
        return "ko"
    if guess == "ja" and (len(letters) >= TELLING_LETTERS or letters.startswith("ねえ")):
        return "ja"
    return so_far


def plain_letters(text: str) -> str:
    """Only letters and digits, katakana as hiragana, and the name in one spelling."""
    letters = _letters(text)
    if _japanese == "もも":  # The recognizer may write it as "peach", "peach too" or in English.
        letters = re.sub("^((?:ねえ)*)(?:桃も?(?![がをの太])|momo)", r"\1もも", letters)
    return letters


def _letters(text: str) -> str:
    return "".join(letter for letter in text.lower() if letter.isalnum()).translate(KATAKANA_TO_HIRAGANA)


def answer_to(names: dict[str, str]) -> None:
    """From now on these are the pet's names, one for each language."""
    global _japanese, _call_at_the_start, _call
    korean, _japanese = _letters(names["ko"]), _letters(names["ja"])
    # Two letters may come first ("야 모모야", "저기 모모야"), but not a name in the middle of a story.
    # "もも" needs a clear start, because it also appears by chance ("でももう遅いよ").
    _call_at_the_start = f"(?:.{{0,2}}(?:{korean}|{_japanese}ちゃん)|(?:ねえ)*{_japanese})"
    _call = f"(?:{korean}[야아]?|{_japanese}(?:ちゃん|や)?)"


answer_to(settings.NAMES)


def is_call(text: str) -> bool:
    """True when the sentence starts with the name or ends by calling it."""
    letters = plain_letters(text)
    return re.match(_call_at_the_start, letters) is not None or re.search(f"{_call}$", letters) is not None


def is_only_name(text: str) -> bool:
    return re.fullmatch(f"(?:{_call}|ねえ(?={_call}))+", plain_letters(text)) is not None


def says_name(text: str) -> bool:
    """True when the name is anywhere in it."""
    return re.search(_call, plain_letters(text)) is not None


def is_echo(text: str, said: str) -> bool:
    """True when a sentence is surely only what the pet was saying itself, heard out of the speakers.

    A user may repeat some of its words, or say as little as "응" right behind them. So this rather misses an
    echo.
    """
    heard = _letters(text)
    same = SequenceMatcher(None, _letters(said), heard, autojunk=False).get_matching_blocks()
    same = [part for part in same if part.size > 1]
    if len(heard) < ECHO_LETTERS or not same:
        return False
    ends_alike = same[-1].b + same[-1].size == len(heard)
    return ends_alike and sum(part.size for part in same) >= ECHO_SHARE * len(heard)


def asks_to_stop(text: str) -> bool:
    """True when somebody only says "stop" or "stop translating". Everything else is not about this."""
    letters = after_the_call(re.sub(f"{_call}$", "", plain_letters(text)))
    if re.fullmatch(_KOREAN_WORDS, letters):
        return re.search(_KOREAN_STOP, letters) is not None
    return re.fullmatch(f"(?:{_JAPANESE_STOP})+", letters) is not None


def after_the_call(text: str) -> str:
    """The plain letters of a sentence without a call at its start."""
    return re.sub(f"^{_call_at_the_start}[야아]?", "", plain_letters(text))
