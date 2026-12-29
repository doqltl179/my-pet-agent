"""Sound to text, entirely on this PC. Audio is never saved, and text is only handed to the app.

`Ears` listens to the microphone and `PcEars` to what the PC plays. Both give sentences in the same way and
know nothing about what happens to them.
"""

import contextlib
import queue
import re
import threading
import traceback
from collections.abc import Callable

import numpy as np
import sherpa_onnx
import sounddevice
from PySide6.QtCore import QObject, Signal

from my_pet_agent import models, pc_sound
from my_pet_agent.call import is_only_name, spoken_language
from my_pet_agent.settings import HOME

RATE = 16000
BLOCK = 512
PAUSE_SECONDS = 0.6  # Silence that ends a sentence.
PC_PAUSE_SECONDS = 0.4  # A speaker in a video does not wait for anybody, so what the PC plays is cut sooner.
# Many do not pause at all, and with music it never gets quiet. So the PC's sound is also read while somebody
# is still speaking: first after so long, then again and again. It is cut where a sentence has ended.
FIRST_LOOK_SECONDS, NEXT_LOOK_SECONDS = 2.5, 1
GONE_ON_SECONDS = 0.7  # The recognizer always ends with a mark, so one that is newer than this means nothing.
COMMA_SECONDS, ANYWHERE_SECONDS = 4, 8
TWICE_SECONDS = 0.7  # Heard again after a cut between two words, or the first words after it often get lost.
# The detector cuts quiet edges off, so the recognizer also gets a little of the sound around the sentence.
BEFORE, AFTER = int(0.3 * RATE), int(0.5 * RATE)
HISTORY = 25 * RATE
NAME_BOOST = 3.0  # Measured on synthetic callers: the name was heard 48 of 50 times instead of 31.
SILENT_MICROPHONE_SECONDS = 5


class Sentences:
    """Cuts sound into sentences, still as sound."""

    def __init__(self, pause: float = PAUSE_SECONDS) -> None:
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(models.fetch_speech_detector())
        config.silero_vad.min_silence_duration = pause
        config.silero_vad.min_speech_duration = 0.1
        config.silero_vad.max_speech_duration = 20
        config.silero_vad.window_size = BLOCK
        config.sample_rate = RATE
        self._detector = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        self.forget()

    def feed(self, block: np.ndarray) -> list[np.ndarray]:
        """Return the sentences that just ended."""
        self._detector.accept_waveform(block)
        self._recent = np.concatenate([self._recent, block])[-HISTORY:]
        self._fed += len(block)
        if not self.someone_is_speaking():
            self._started = None
        elif self._started is None:
            self._started = self._detector.current_segment.start
        forgotten = self._fed - len(self._recent)
        ended = []
        while not self._detector.empty():
            sentence = self._detector.front
            start, end = sentence.start, sentence.start + len(sentence.samples)
            self._detector.pop()
            ended.append(self._recent[self._begin(start) - forgotten : end + AFTER - forgotten])
            self._read_to = end
        return ended

    def _begin(self, start: int) -> int:
        # After a short pause, the time before a sentence still holds the words that were read already.
        return max(start - BEFORE, self._read_to, self._fed - len(self._recent))

    def unfinished(self) -> np.ndarray:
        """What somebody is saying now, as far as it was not read yet."""
        begin = self._fed if self._started is None else self._begin(self._started)
        return self._recent[len(self._recent) - (self._fed - begin) :]

    def cut(self, samples: int) -> None:
        """So much of what is unfinished has been read."""
        self._read_to = self._begin(self._started) + samples

    def someone_is_speaking(self) -> bool:
        return self._detector.is_speech_detected()

    def forget(self) -> None:
        self._detector.reset()
        self._recent = np.zeros(0, dtype=np.float32)
        self._fed = self._read_to = 0
        self._started = None  # Where the one who is speaking now began.


class Listener:
    """Turns audio blocks into Korean ("ko") or Japanese ("ja") sentences, or both ("auto")."""

    def __init__(self, name: str, language: str, progress: models.Progress) -> None:
        self._korean = None if language == "ja" else _korean(name, progress)
        self._japanese = None if language == "ko" else _japanese(language, progress)
        self.sentences = Sentences()

    def hear(self, block: np.ndarray, so_far: str) -> list[tuple[str, str]]:
        """Return the sentences that just ended, written down, and their languages."""
        sentences = [self.read(sound, so_far) for sound in self.sentences.feed(block)]
        return [(text, language) for text, language in sentences if text]

    def read(self, sound: np.ndarray, so_far: str) -> tuple[str, str]:
        """Write one sentence down. `so_far` is the language of the conversation, for unclear sentences."""
        language = "ko"
        if self._japanese:
            result = _recognize(self._japanese, sound)
            # Its spaces fall in the middle of words, and it writes a short "うん" in Chinese.
            text = re.sub(r"\s+", "", result.text).replace("嗯", "うん")
            if not re.search(r"\w", text):  # It writes "." for a cough.
                text = ""
            if not self._korean:
                return text, "ja"
            language = spoken_language(result.lang.strip("<|>"), text, so_far)
            if language == "ja" or is_only_name(text):
                return text, language
        return _recognize(self._korean, sound).text.strip(), language


class AnyListener(Listener):
    """Turns audio blocks into English, Japanese, Chinese, Cantonese or Korean sentences.

    It does not wait for a pause: a sentence also comes when the speaker has gone on to the next one.
    """

    def __init__(self, progress: models.Progress) -> None:
        self._recognizer = _japanese("auto", progress)  # The model for Japanese knows all of these.
        self.sentences = Sentences(PC_PAUSE_SECONDS)
        self._looked_at = 0  # How long the unfinished sound was when it was read last.

    def hear(self, block: np.ndarray, so_far: str) -> list[tuple[str, str]]:
        heard = super().hear(block, so_far)
        sound = self.sentences.unfinished()
        if len(sound) < self._looked_at:  # That one has been cut or has ended.
            self._looked_at = 0
        if len(sound) < max(FIRST_LOOK_SECONDS * RATE, self._looked_at + NEXT_LOOK_SECONDS * RATE):
            return heard
        self._looked_at = len(sound)
        result = _recognize(self._recognizer, sound)
        words, seconds = first_sentences(result.tokens, result.timestamps, len(sound) / RATE)
        self.sentences.cut(int(seconds * RATE))
        text, language = self._written(words, result.lang)
        return [*heard, (text, language)] if text else heard

    def read(self, sound: np.ndarray, _so_far: str) -> tuple[str, str]:
        result = _recognize(self._recognizer, sound)
        return self._written(result.text, result.lang)

    @staticmethod
    def _written(text: str, language: str) -> tuple[str, str]:
        return text.strip() if re.search(r"\w", text) else "", language.strip("<|>")


def first_sentences(words: list[str], times: list[float], seconds: float) -> tuple[str, float]:
    """The sentences that are over in what somebody is still saying, and when the last of them ended.

    `times` tells when each word or mark began. While no sentence is over, this is "" and 0.
    """
    over = seconds - GONE_ON_SECONDS
    old = [time for time in times if time <= over]
    marks = {at: words[at].strip() for at in range(len(old)) if not _inside(words, at)}
    ends = [at for at, mark in marks.items() if mark in tuple(".?!。？！")]
    if not ends and seconds >= COMMA_SECONDS:  # But "So today," is not worth a part of its own.
        ends = [at for at, mark in marks.items() if mark in tuple(",、，") and 2 * old[at] > COMMA_SECONDS]
    if ends:
        return "".join(words[: ends[-1] + 1]), old[ends[-1]]
    if seconds < ANYWHERE_SECONDS:
        return "", 0
    if not old:
        return "", over
    # Nobody tells when a word ends. The longest time from one to the next is the best guess for a pause.
    old.append(over)
    late = [at for at in range(1, len(old)) if 2 * old[at] > ANYWHERE_SECONDS]
    after = max(
        [at for at in late if at == len(words) or not _inside(words, at)] or late,
        key=lambda at: old[at] - old[at - 1],
    )
    return "".join(words[:after]), old[after] - TWICE_SECONDS


def _inside(words: list[str], at: int) -> bool:
    """Whether this belongs to the word before it, like the point of "3.5", "example.com" and "Dr."."""
    if words[at] in (".", ","):
        before, after = "".join(words[: at + 1]), "".join(words[at + 1 : at + 2])
        if re.search(r"\b(?:[MD]rs?|Ms|[A-Z])\.$", before):
            return True
        return re.search(r"\d[.,]\d|\w\.[a-z]", before[-2:] + after) is not None
    return re.match(r"[a-z0-9']", words[at]) is not None


def _korean(name: str, progress: models.Progress) -> sherpa_onnx.OfflineRecognizer:
    folder = models.fetch(models.HEAR, models.HEAR_FILES, progress)
    encoder, decoder, joiner, tokens = (str(folder / file) for file in models.HEAR_FILES)
    # The recognizer needs piece scores to split the name. Equal scores split it the same way.
    pieces = HOME / "pieces.vocab"
    lines = (folder / "tokens.txt").read_text(encoding="utf-8").splitlines()
    HOME.mkdir(parents=True, exist_ok=True)
    pieces.write_text("".join(f"{line.rsplit(' ', 1)[0]}\t-1\n" for line in lines), encoding="utf-8")
    names = HOME / "names.txt"
    ends_in_consonant = (ord(name[-1]) - ord("가")) % 28 > 0
    names.write_text(f"{name}{'아' if ends_in_consonant else '야'}\n{name}\n", encoding="utf-8")
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=encoder,
        decoder=decoder,
        joiner=joiner,
        tokens=tokens,
        num_threads=2,
        decoding_method="modified_beam_search",
        hotwords_file=str(names),
        hotwords_score=NAME_BOOST,
        modeling_unit="bpe",
        # This one path is opened with the system code page; a wrong encoding would end the whole app.
        bpe_vocab=str(pieces).encode("mbcs"),
    )


def _japanese(language: str, progress: models.Progress) -> sherpa_onnx.OfflineRecognizer:
    """This one also tells Korean and Japanese apart, unless it only has to know Japanese."""
    folder = models.fetch(models.HEAR_JAPANESE, models.HEAR_JAPANESE_FILES, progress)
    model, tokens = (str(folder / file) for file in models.HEAR_JAPANESE_FILES)
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=model, tokens=tokens, num_threads=2, use_itn=True, language=language.replace("auto", "")
    )


def _recognize(recognizer: sherpa_onnx.OfflineRecognizer, sound: np.ndarray):
    stream = recognizer.create_stream()
    stream.accept_waveform(RATE, sound)
    recognizer.decode_stream(stream)
    return stream.result


class Ears(QObject):
    """Listens to the microphone."""

    CANNOT = "마이크로 들을 수 없습니다."
    LOST = "마이크 소리가 끊겼습니다."

    loading = Signal(float, float)  # Bytes downloaded and bytes in all.
    ready = Signal()
    speaking = Signal()
    quiet = Signal()  # The sound that began with `speaking` had no words in it.
    heard = Signal(str, str)  # A sentence and its language.
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.language = "ko"  # Of the conversation so far.
        self._covered = threading.Event()
        self._stopped = threading.Event()

    def start(self, language: str = "auto", name: str = "") -> None:
        """Listen for "ko", "ja", or "auto" for both. In Korean, listen carefully for the name."""
        if language != "auto":
            self.language = language
        self._stopped = threading.Event()
        threading.Thread(target=self._run, args=(self._stopped, language, name), daemon=True).start()

    def stop(self) -> None:
        self._stopped.set()

    def cover(self) -> None:
        """Ignore the microphone, for example while the pet itself is talking."""
        self._covered.set()

    def uncover(self) -> None:
        self._covered.clear()

    def _listener(self, language: str, name: str, progress: models.Progress) -> Listener:
        return Listener(name, language, progress)

    def _open(self, put: Callable[[np.ndarray], None]) -> contextlib.AbstractContextManager:
        """Give `put` the sound for as long as the context lasts."""
        return sounddevice.InputStream(
            samplerate=RATE,
            channels=1,
            dtype="float32",
            blocksize=BLOCK,
            callback=lambda data, *_: put(data[:, 0].copy()),
        )

    def _run(self, stopped: threading.Event, language: str, name: str) -> None:
        blocks: queue.Queue = queue.Queue()
        problem = "음성 인식 모델을 준비하지 못했습니다."
        try:
            listener = self._listener(
                language, name, lambda *amounts: stopped.is_set() or self.loading.emit(*amounts)
            )
            if stopped.is_set():  # Turned off during the download.
                return
            problem = self.CANNOT
            with self._open(blocks.put):
                self.ready.emit()
                self._listen(listener, blocks, stopped)
        except queue.Empty:
            if not stopped.is_set():
                self.failed.emit(self.LOST)
        except Exception as error:
            traceback.print_exc()
            if not stopped.is_set():
                self.failed.emit(f"{problem} {error}")

    def _listen(self, listener: Listener, blocks: queue.Queue, stopped: threading.Event) -> None:
        was_speaking = False
        while not stopped.is_set():
            block = blocks.get(timeout=SILENT_MICROPHONE_SECONDS)
            if self._covered.is_set():
                listener.sentences.forget()
                was_speaking = False
                continue
            sentences = listener.hear(block, self.language)
            speaking = listener.sentences.someone_is_speaking()
            if speaking and not was_speaking:
                self.speaking.emit()
            if was_speaking and not speaking and not sentences:
                self.quiet.emit()
            was_speaking = speaking
            for sentence in sentences:
                self.heard.emit(*sentence)


class PcEars(Ears):
    """Listens to what this PC plays, without the pet's own voice. The microphone is not part of it."""

    CANNOT = "PC에서 나오는 소리를 들을 수 없습니다."
    LOST = "PC에서 나오는 소리가 끊겼습니다."

    def _listener(self, language: str, name: str, progress: models.Progress) -> AnyListener:
        return AnyListener(progress)

    def _open(self, put: Callable[[np.ndarray], None]) -> contextlib.AbstractContextManager:
        return pc_sound.listen(put, RATE)
