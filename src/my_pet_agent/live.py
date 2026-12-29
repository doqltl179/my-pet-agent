"""Live translation: what is heard goes into a translator, and what comes out goes to a voice.

This only connects the three. Listening, translating and speaking know nothing about each other or about this,
so each of them can be used for something else, too.
"""

import re

from PySide6.QtCore import QObject, Signal

from my_pet_agent.ears import Ears
from my_pet_agent.translator import Translator

LATE_LETTERS = 200  # About 13 seconds of English. With more than this to tell, it has fallen behind.
LONG_LETTERS = "[ぁ-ヿ一-鿿가-힣]"  # Saying one of these takes about as long as two English letters.


class LiveTranslation(QObject):
    """Writes down what it hears all the time, and tells it part by part, always from where it stopped."""

    loading = Signal(float, float)  # Bytes downloaded and bytes in all.
    ready = Signal()  # It hears now.
    say = Signal(str)  # The next part. Nothing more comes until `said`.
    failed = Signal(str)  # It has stopped, and this is why.

    def __init__(self, ears: Ears, translator: Translator) -> None:
        super().__init__()
        self._ears, self._translator = ears, translator
        self.on = False
        self.language = ""  # Everything is told in this one.
        self._heard: list[tuple[str, str]] = []  # Texts and their languages.
        self._told = 0  # How many of these were given to the translator.
        self._part = 0  # How many of these before the part that is translated now, or waits to be said.
        self._next = ""  # Translated and not said yet.
        self._translating = self._waiting = False
        ears.loading.connect(self.loading)
        ears.ready.connect(self._on_ready)
        ears.heard.connect(self._on_heard)
        ears.failed.connect(self._on_failed)
        translator.translated.connect(self._on_translated)
        translator.failed.connect(self._on_failed)

    def start(self, language: str) -> None:
        """Tell everything in this language. What is in this language already is left out."""
        self.stop()
        self.on, self.language = True, language
        self._ears.start()
        self._translator.start(language)

    def turn_to(self, language: str) -> None:
        """Tell in this language what was not said yet. The ears need not start again."""
        left = self._heard[self._part if self._translating or self._next else self._told :]
        self._heard, self._told = [heard for heard in left if heard[1] != language], 0
        self.language, self._translating, self._next = language, False, ""
        self._translator.start(language)
        self._go_on()

    def stop(self) -> None:
        self._ears.stop()
        self._translator.stop()
        self.on = self._translating = self._waiting = False
        self._heard, self._told, self._next = [], 0, ""

    def wait(self) -> None:
        """Go on listening, but say nothing until `said`, for example while the voice says something else."""
        self._waiting = True

    def said(self) -> None:
        """The part has been said, so the next one may come."""
        self._waiting = False
        self._go_on()

    def _go_on(self) -> None:
        if self._next and not self._waiting:
            self._waiting, text, self._next = True, self._next, ""
            self.say.emit(text)
        if not self.on or self._translating or self._next or self._told == len(self._heard):
            return
        text = " ".join(heard for heard, _ in self._heard[self._told :])
        self._part, self._told = self._told, len(self._heard)
        self._translating = True
        letters = len(text) + len(re.findall(LONG_LETTERS, text))
        self._translator.translate(text, late=letters > LATE_LETTERS)

    def _on_ready(self) -> None:
        if self.on:
            self.ready.emit()

    def _on_heard(self, text: str, language: str) -> None:
        if self.on and language != self.language:
            self._heard.append((text, language))
            self._go_on()

    def _on_translated(self, text: str) -> None:
        if self.on:
            self._translating, self._next = False, text
            self._go_on()

    def _on_failed(self, reason: str) -> None:
        if self.on:
            self.stop()
            self.failed.emit(reason)
