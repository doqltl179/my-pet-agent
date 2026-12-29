"""Where each speech model comes from. Everything is downloaded once and then used from disk."""

import hashlib
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

from my_pet_agent.settings import HOME

TALK = ("Qwen/Qwen3-TTS-12Hz-0.6B-Base", "5d83992436eae1d760afd27aff78a71d676296fc")
DESIGN = ("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", "5ecdb67327fd37bb2e042aab12ff7391903235d3")
HEAR = ("k2-fsa/sherpa-onnx-zipformer-korean-2024-06-24", "4eecf29bd7799383116985ee57ec79239dbab8b4")
HEAR_FILES = [
    "encoder-epoch-99-avg-1.int8.onnx",
    "decoder-epoch-99-avg-1.onnx",
    "joiner-epoch-99-avg-1.int8.onnx",
    "tokens.txt",
]
# This one also tells which language it heard.
HEAR_JAPANESE = (
    "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17",
    "2365baeacb507f821a0c8120fcee3d484dba7a07",
)
HEAR_JAPANESE_FILES = ["model.int8.onnx", "tokens.txt"]
SPEECH_DETECTOR_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx"
SPEECH_DETECTOR_SHA256 = "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"


REPORT_SECONDS = 0.5
_detector = threading.Lock()  # The microphone and the sound of the PC may both be waiting for it.

Progress = Callable[[float, float], None]  # Bytes downloaded and bytes in all.


def fetch(model: tuple[str, str], files: list[str] | None, progress: Progress) -> Path:
    """Return the local folder of a pinned Hugging Face model, downloading it when it is missing."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    repo, revision = model
    try:
        return Path(snapshot_download(repo, revision=revision, allow_patterns=files, local_files_only=True))
    except LocalEntryNotFoundError:
        parts = snapshot_download(repo, revision=revision, allow_patterns=files, dry_run=True)
        total = sum(part.file_size for part in parts if part.will_download)
        report = _reporting(progress, total)
        return Path(snapshot_download(repo, revision=revision, allow_patterns=files, tqdm_class=report))


def _reporting(progress: Progress, total: int) -> type:
    """A progress bar for huggingface_hub that draws nothing and reports to `progress` instead."""
    from huggingface_hub.utils import tqdm

    lock = threading.Lock()
    most, reported = 0, 0.0

    class Report(tqdm):
        def __init__(self, *args, **options) -> None:
            self._counts_bytes = options.get("unit") == "B"  # Another bar counts files.
            self._bytes = 0
            super().__init__(*args, **options | {"disable": True})

        def update(self, n: float | None = 1) -> None:
            nonlocal most, reported
            if not self._counts_bytes:
                return
            with lock:  # The files are downloaded at the same time.
                self._bytes += n or 0
                done = min(total, max(most, self._bytes))  # One bar counts the network, one the disk.
                if done == most:
                    return
                most = done
                now = time.monotonic()
                if most < total and now - reported < REPORT_SECONDS:
                    return
                reported = now
                progress(most, total)

    return Report


def amount(done: float, total: float) -> str:
    size, unit = (1e9, "GB") if total >= 1e9 else (1e6, "MB")
    return f"{total / size:.1f}{unit} 중 {done / size:.1f}{unit}"


def fetch_speech_detector() -> Path:
    path = HOME / "silero_vad.onnx"
    with _detector:
        if not path.exists():
            with urllib.request.urlopen(SPEECH_DETECTOR_URL, timeout=30) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != SPEECH_DETECTOR_SHA256:
                raise RuntimeError("내려받은 음성 감지 모델이 예상한 파일과 다릅니다.")
            HOME.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return path
