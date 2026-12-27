"""Decide whether a sentence was meant for the pet."""

import re

LETTERS_BEFORE_NAME = 2  # Allows "야 모모야" and "저기 모모야", but not a name in the middle of a story.


def _letters(text: str) -> str:
    return "".join(letter for letter in text if letter.isalnum())


def is_call(text: str, name: str) -> bool:
    """True when the sentence starts with the name or ends by calling it."""
    letters = _letters(text)
    at = letters.find(name)
    return 0 <= at <= LETTERS_BEFORE_NAME or re.search(f"{name}[야아]?$", letters) is not None


def is_only_name(text: str, name: str) -> bool:
    return re.fullmatch(f"({name}[야아]?)+", _letters(text)) is not None
