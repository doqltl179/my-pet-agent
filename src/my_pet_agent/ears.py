"""Microphone to text, entirely on this PC. Audio is never saved, and text is only handed to the app."""

import queue
import threading
import traceback

import numpy as np
import sherpa_onnx
import sounddevice
from PySide6.QtCore import QObject, Signal

from my_pet_agent import models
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
    """Turns audio blocks into sentences, with a bias toward hearing the pet's name."""

    def __init__(self, name: str, progress: models.Progress) -> None:
        folder = models.fetch(models.HEAR, models.HEAR_FILES, progress)
        encoder, decoder, joiner, tokens = (str(folder / file) for file in models.HEAR_FILES)
        # The recognizer needs piece scores to split the name. Equal scores split it the same way.
        pieces = HOME / "pieces.vocab"
        lines = (folder / "tokens.txt").read_text(encoding="utf-8").splitlines()
        HOME.mkdir(parents=True, exist_ok=True)
        pieces.write_text("".join(f"{line.rsplit(' ', 1)[0]}\t-1\n" for line in lines), encoding="utf-8")
        names = HOME / "names.txt"
        names.write_text(f"{name}야\n{name}\n", encoding="utf-8")
        self._recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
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
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(models.fetch_speech_detector())
        config.silero_vad.min_silence_duration = PAUSE_SECONDS
        config.silero_vad.min_speech_duration = 0.1
        config.silero_vad.window_size = BLOCK
        config.sample_rate = RATE
        self._detector = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        self.forget()

    def feed(self, block: np.ndarray) -> list[str]:
        self._detector.accept_waveform(block)
        self._recent = np.concatenate([self._recent, block])[-HISTORY:]
        self._fed += len(block)
        heard = []
        while not self._detector.empty():
            sentence = self._detector.front
            start = sentence.start - (self._fed - len(self._recent))
            end = start + len(sentence.samples) + AFTER
            self._detector.pop()
            stream = self._recognizer.create_stream()
            stream.accept_waveform(RATE, self._recent[max(0, start - BEFORE) : end])
            self._recognizer.decode_stream(stream)
            if text := stream.result.text.strip():
                heard.append(text)
        return heard

    def someone_is_speaking(self) -> bool:
        return self._detector.is_speech_detected()

    def forget(self) -> None:
        self._detector.reset()
        self._recent = np.zeros(0, dtype=np.float32)
        self._fed = 0


class Ears(QObject):
    loading = Signal(float, float)  # Bytes downloaded and bytes in all.
    ready = Signal()
    speaking = Signal()
    quiet = Signal()  # The sound that began with `speaking` had no words in it.
    heard = Signal(str)
    failed = Signal(str)

    def __init__(self, name: str) -> None:
        super().__init__()
        self._name = name
        self._covered = threading.Event()
        self._stopped = threading.Event()

    def start(self) -> None:
        self._stopped = threading.Event()
        threading.Thread(target=self._run, args=(self._stopped,), daemon=True).start()

    def stop(self) -> None:
        self._stopped.set()

    def cover(self) -> None:
        """Ignore the microphone, for example while the pet itself is talking."""
        self._covered.set()

    def uncover(self) -> None:
        self._covered.clear()

    def _run(self, stopped: threading.Event) -> None:
        blocks: queue.Queue = queue.Queue()
        problem = "음성 인식 모델을 준비하지 못했습니다."
        try:
            listener = Listener(self._name, lambda *amounts: stopped.is_set() or self.loading.emit(*amounts))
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
            sentences = listener.feed(block)
            speaking = listener.someone_is_speaking()
            if speaking and not was_speaking:
                self.speaking.emit()
            if was_speaking and not speaking and not sentences:
                self.quiet.emit()
            was_speaking = speaking
            for sentence in sentences:
                self.heard.emit(sentence)
