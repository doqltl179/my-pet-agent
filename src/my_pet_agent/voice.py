"""The two GPU jobs: speaking with a voice clip, and designing a new clip from a description.

Both functions run in a process of their own (see worker.py) and report `(name, value)` events.
"""

import multiprocessing
import os
import queue
import threading
import traceback

STEPS_PER_LETTER = 6  # Korean needs about 2.5 model steps per syllable; more than this is a runaway clip.

# The voice designer follows English descriptions far better than Korean ones.
DESCRIBE = """Turn the user's wish for a character voice into an English instruction for a voice design model.
Write one to three plain sentences: who is speaking, then pitch, tone, pace and mood of the voice.
Keep everything the user asked for and add nothing that changes it. Answer with the instruction only."""


def speak(commands, events, wav: str, wav_text: str) -> None:
    """Say every text received. Events: ready, started, level (0 to 1), finished, failed."""
    try:
        model = _load("TALK")

        def chunks(text: str):
            limit = 40 + STEPS_PER_LETTER * len(text)
            for chunk, rate, _ in model.generate_voice_clone_streaming(
                text=text,
                language="Korean",
                ref_audio=wav,
                ref_text=wav_text,
                chunk_size=4,
                max_new_tokens=limit,
            ):
                yield chunk, rate

        for _ in chunks("준비됐어."):  # The first run prepares the model and is slow, so nobody hears it.
            pass
        events.put(("ready", None))
        while (text := commands.get()) is not None:
            _play(chunks(text), events)
            events.put(("finished", None))
    except Exception as error:
        traceback.print_exc()
        events.put(("failed", _explain(error)))


def design(commands, events, description: str, line: str, out: str) -> None:
    """Write a clip of `line` in the described voice to `out`. Events: done, failed."""
    try:
        import numpy as np
        import soundfile

        from my_pet_agent.claude_code import ask_once

        description = ask_once(DESCRIBE, description)
        model = _load("DESIGN")
        clips, rate = model.generate_voice_design(
            text=line,
            instruct=description,
            language="Korean",
            max_new_tokens=40 + STEPS_PER_LETTER * len(line),
        )
        clip = np.asarray(clips[0], dtype=np.float32).reshape(-1)
        soundfile.write(out, clip / max(np.abs(clip).max(), 1e-6) * 0.89, rate)
        events.put(("done", None))
    except Exception as error:
        traceback.print_exc()
        events.put(("failed", _explain(error)))


def _load(which: str):
    import torch

    threading.Thread(target=_end_with_app, daemon=True).start()
    if not torch.cuda.is_available():
        raise RuntimeError("NVIDIA 그래픽카드를 찾지 못했습니다.")
    from faster_qwen3_tts import FasterQwen3TTS

    from my_pet_agent import models

    return FasterQwen3TTS.from_pretrained(str(models.fetch(getattr(models, which))))


def _end_with_app() -> None:
    """Give the graphics memory back even when the app was killed."""
    multiprocessing.parent_process().join()
    os._exit(0)


def _explain(error: Exception) -> str:
    if type(error).__name__ == "OutOfMemoryError":
        return "그래픽 메모리가 부족합니다."
    return str(error).splitlines()[0][:200] if str(error) else type(error).__name__


def _play(chunks, events) -> None:
    """Play chunks while later ones are still being made."""
    import numpy as np
    import sounddevice

    waiting: queue.Queue = queue.Queue()
    problems = []

    def write() -> None:
        try:
            first, rate = waiting.get()
            if first is None:
                return
            piece = rate // 20
            with sounddevice.OutputStream(
                samplerate=rate, channels=1, dtype="float32", latency=0.15
            ) as speaker:
                events.put(("started", None))
                chunk = first
                while chunk is not None:
                    for at in range(0, len(chunk), piece):
                        part = chunk[at : at + piece]
                        speaker.write(part.reshape(-1, 1))
                        events.put(("level", min(1.0, float(np.sqrt(np.mean(part**2))) * 6)))
                    chunk, _ = waiting.get()
        except Exception as error:
            problems.append(error)

    player = threading.Thread(target=write)
    player.start()
    try:
        for chunk, rate in chunks:
            waiting.put((np.asarray(chunk, dtype=np.float32).reshape(-1), rate))
    finally:
        waiting.put((None, 0))
        player.join()
    if problems:
        raise problems[0]
