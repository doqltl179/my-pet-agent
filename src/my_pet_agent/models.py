"""Where each speech model comes from. Everything is downloaded once and then used from disk."""

import hashlib
import urllib.request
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
SPEECH_DETECTOR_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx"
SPEECH_DETECTOR_SHA256 = "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"


def fetch(model: tuple[str, str], files: list[str] | None = None) -> Path:
    """Return the local folder of a pinned Hugging Face model, downloading it when it is missing."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    repo, revision = model
    try:
        return Path(snapshot_download(repo, revision=revision, allow_patterns=files, local_files_only=True))
    except LocalEntryNotFoundError:
        return Path(snapshot_download(repo, revision=revision, allow_patterns=files))


def fetch_speech_detector() -> Path:
    path = HOME / "silero_vad.onnx"
    if not path.exists():
        with urllib.request.urlopen(SPEECH_DETECTOR_URL, timeout=30) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != SPEECH_DETECTOR_SHA256:
            raise RuntimeError("내려받은 음성 감지 모델이 예상한 파일과 다릅니다.")
        HOME.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return path
