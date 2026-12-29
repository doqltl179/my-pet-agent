"""Live translation: what is heard goes into a translator, and what comes out goes to a voice.

This only connects the three. Listening, translating and speaking know nothing about each other or about this,
so each of them can be used for something else, too.
"""

from PySide6.QtCore import QObject, Signal

from my_pet_agent.ears import Ears
from my_pet_agent.translator import Translator

LATE_LETTERS = 300  # About 20 seconds of speech. With more than this to tell, it has fallen behind.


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
        self._language = ""
        self._heard: list[str] = []
        self._told = 0  # How many of these were given to the translator.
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
        self.on, self._language = True, language
        self._ears.start()
        self._translator.start(language)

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
        text = " ".join(self._heard[self._told :])
        self._told = len(self._heard)
        self._translating = True
        self._translator.translate(text, late=len(text) > LATE_LETTERS)

    def _on_ready(self) -> None:
        if self.on:
            self.ready.emit()

    def _on_heard(self, text: str, language: str) -> None:
        if self.on and language != self._language:
            self._heard.append(text)
            self._go_on()

    def _on_translated(self, text: str) -> None:
        if self.on:
            self._translating, self._next = False, text
            self._go_on()

    def _on_failed(self, reason: str) -> None:
        if self.on:
            self.stop()
            self.failed.emit(reason)
