"""Decide in which language a sentence was spoken, and whether it was meant for the pet."""

import re

NAME = "모모"
NAME_IN_JAPANESE = "もも"

# Two letters may come first: "야 모모야" and "저기 모모야", but not a name in the middle of a story.
# "もも" needs a clear start, because it also appears by chance: "でももう遅いよ" and "これももらっていい？".
CALL_AT_THE_START = f"(?:.{{0,2}}(?:{NAME}|{NAME_IN_JAPANESE}ちゃん)|(?:ねえ)*{NAME_IN_JAPANESE})"
CALL = f"(?:{NAME}[야아]?|{NAME_IN_JAPANESE}(?:ちゃん|や)?)"
KATAKANA_TO_HIRAGANA = {ord(letter): ord(letter) - 0x60 for letter in map(chr, range(0x30A1, 0x30F7))}
# Shorter sentences sound alike in both languages: "모모!" and "モモ！", or "응" and "うん".
TELLING_LETTERS = 5
# How a request ends after its verb ("봐 줘", "見てくれる？"), but not thanks, refusals or stories.
PLEASE = "(?:줘(?!서|도|야)|줄래|줄수있|주세|주라)"
KUDASAI = (
    "(?:$|[ねよ]$|くれ(?:$|る|ない(?!で|から)|ます|ません)|ください|下さい"
    "|もらえ(?:$|る|ます|ない$)|もらっても?いい|ちょうだい|ほしい|欲しい|みて)"
)


def is_japanese(text: str) -> bool:
    return len(re.findall("[ぁ-ヿ一-鿿]", text)) > len(re.findall("[가-힣]", text))


def spoken_language(guess: str, text: str, so_far: str) -> str:
    """Correct the recognizer's guess ("ko", "ja" or another language) for a sentence in a conversation."""
    letters = plain_letters(text)
    if guess == "ko" or re.search("[가-힣]", letters) or re.fullmatch(f"(?:{NAME_IN_JAPANESE}や)+", letters):
        return "ko"
    if guess == "ja" and (len(letters) >= TELLING_LETTERS or letters.startswith("ねえ")):
        return "ja"
    return so_far


def plain_letters(text: str) -> str:
    """Only letters and digits, katakana as hiragana, and the name in one spelling."""
    letters = "".join(letter for letter in text.lower() if letter.isalnum()).translate(KATAKANA_TO_HIRAGANA)
    # The recognizer may write the name as "peach", "peach too" or in English.
    return re.sub("^((?:ねえ)*)(?:桃も?(?![がをの太])|momo)", rf"\1{NAME_IN_JAPANESE}", letters)


def is_call(text: str) -> bool:
    """True when the sentence starts with the name or ends by calling it."""
    letters = plain_letters(text)
    return re.match(CALL_AT_THE_START, letters) is not None or re.search(f"{CALL}$", letters) is not None


def is_only_name(text: str) -> bool:
    return re.fullmatch(f"(?:{CALL}|ねえ(?={CALL}))+", plain_letters(text)) is not None
