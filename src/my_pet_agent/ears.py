"""Microphone to text, entirely on this PC. Audio is never saved, and text is only handed to the app."""

import queue
import re
import threading
import traceback

import numpy as np
import sherpa_onnx
import sounddevice
from PySide6.QtCore import QObject, Signal

from my_pet_agent import models
from my_pet_agent.call import is_only_name, spoken_language
from my_pet_agent.settings import HOME

RATE = 16000
BLOCK = 512
PAUSE_SECONDS = 0.6  # Silence that ends a sentence.
# The detector cuts quiet edges off, so the recognizer also gets a little of the sound around the sentence.
BEFORE, AFTER = int(0.3 * RATE), int(0.5 * RATE)
HISTORY = 25 * RATE
NAME_BOOST = 3.0  # Measured on synthetic callers: the name was heard 48 of 50 times instead of 31.
SILENT_MICROPHONE_SECONDS = 5


class Listener:
    """Turns audio blocks into Korean ("ko") or Japanese ("ja") sentences, or both ("auto")."""

    def __init__(self, name: str, language: str, progress: models.Progress) -> None:
        self._korean = None if language == "ja" else _korean(name, progress)
        self._japanese = None if language == "ko" else _japanese(language, progress)
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(models.fetch_speech_detector())
        config.silero_vad.min_silence_duration = PAUSE_SECONDS
        config.silero_vad.min_speech_duration = 0.1
        config.silero_vad.window_size = BLOCK
        config.sample_rate = RATE
        self._detector = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        self.forget()

    def feed(self, block: np.ndarray, so_far: str) -> list[tuple[str, str]]:
        """Return the sentences that just ended, each with its language."""
        self._detector.accept_waveform(block)
        self._recent = np.concatenate([self._recent, block])[-HISTORY:]
        self._fed += len(block)
        heard = []
        while not self._detector.empty():
            sentence = self._detector.front
            start = sentence.start - (self._fed - len(self._recent))
            end = start + len(sentence.samples) + AFTER
            self._detector.pop()
            text, language = self.read(self._recent[max(0, start - BEFORE) : end], so_far)
            if text:
                heard.append((text, language))
        return heard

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

    def someone_is_speaking(self) -> bool:
        return self._detector.is_speech_detected()

    def forget(self) -> None:
        self._detector.reset()
        self._recent = np.zeros(0, dtype=np.float32)
        self._fed = 0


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

    def start(self, language: str, name: str) -> None:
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

    def _run(self, stopped: threading.Event, language: str, name: str) -> None:
        blocks: queue.Queue = queue.Queue()
        problem = "음성 인식 모델을 준비하지 못했습니다."
        try:
            listener = Listener(
                name, language, lambda *amounts: stopped.is_set() or self.loading.emit(*amounts)
            )
            if stopped.is_set():  # Turned off during the download.
                return
            problem = "마이크로 들을 수 없습니다."
            with sounddevice.InputStream(
                samplerate=RATE,
                channels=1,
                dtype="float32",
                blocksize=BLOCK,
                callback=lambda data, *_: blocks.put(data[:, 0].copy()),
            ):
                self.ready.emit()
                self._listen(listener, blocks, stopped)
        except queue.Empty:
            if not stopped.is_set():
                self.failed.emit("마이크 소리가 끊겼습니다.")
        except Exception as error:
            traceback.print_exc()
            if not stopped.is_set():
                self.failed.emit(f"{problem} {error}")

    def _listen(self, listener: Listener, blocks: queue.Queue, stopped: threading.Event) -> None:
        was_speaking = False
        while not stopped.is_set():
            block = blocks.get(timeout=SILENT_MICROPHONE_SECONDS)
            if self._covered.is_set():
                listener.forget()
                was_speaking = False
                continue
            sentences = listener.feed(block, self.language)
            speaking = listener.someone_is_speaking()
            if speaking and not was_speaking:
                self.speaking.emit()
            if was_speaking and not speaking and not sentences:
                self.quiet.emit()
            was_speaking = speaking
            for sentence in sentences:
                self.heard.emit(*sentence)
