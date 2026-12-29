"""The two GPU jobs: speaking with a voice clip, and designing a new clip from a description.

Both functions run in a process of their own (see worker.py) and report `(name, value)` events.
"""

import itertools
import multiprocessing
import os
import queue
import threading
import traceback

from my_pet_agent import models
from my_pet_agent.call import is_japanese

STEPS_AT_ONCE = 4  # About a third of a second of speech; the first piece decides how fast an answer starts.
# Each layer of the sound decoder looks back 72 steps. With too few steps the pieces crackle at the joins:
# 25 did and 100 did not, measured with the real model, which the tests do not run.
EARLIER_STEPS = 100
# The model stops right after the last sound, and the speaker drops up to 30 ms when it closes. A wireless
# headset may drop more. So a third of a second of silence follows every answer.
QUIET_STEPS = 4
STEPS_PER_LETTER = 6  # Korean needs about 2.5 model steps per syllable; more than this is a runaway clip.

HUSH = ""  # Sent in place of a text, it ends what is being said and drops what still waits.

START_SECONDS = 1.0  # An answer stays as loud as its first second of speech.
LOUDNESS_SECONDS = 1.0  # Two thirds of a change are made up for after this much speech.
MOST_GAIN = 4.0
LOUDEST = 0.95  # Sound above 1 is cut off, and that crackles.
DROP_SECONDS = 0.01  # A loud piece is turned down this fast: a sudden step would click.
SILENCE = 0.005

# The voice designer follows English descriptions far better than Korean ones.
DESCRIBE = """Turn the user's wish for a character voice into an English instruction for a voice design model.
Write one to three plain sentences: who is speaking, then pitch, tone, pace and mood of the voice.
Keep everything the user asked for and add nothing that changes it. Answer with the instruction only."""


def speak(commands, events, wav: str, wav_text: str) -> None:
    """Say every text received. Events: loading, ready, started, level (0 to 1), finished, failed.

    Every text gets its own "finished", also when a HUSH kept it from being said.
    """
    try:
        model = _load(models.TALK, events)

        for _ in _say(
            model, "준비됐어.", wav, wav_text
        ):  # The first run prepares the model and is slow, so nobody hears it.
            pass
        events.put(("ready", None))
        orders = _Orders(commands)
        while (text := orders.next()) is not None:
            _play(_even(_say(model, text, wav, wav_text)), events, orders.hushed)
    except Exception as error:
        traceback.print_exc()
        events.put(("failed", _explain(error)))


class _Orders:
    """The texts to say. They are read while the pet still speaks, so a HUSH works at once."""

    def __init__(self, commands) -> None:
        self._texts: queue.Queue = queue.Queue()
        self._hushes = self._hushes_before = 0  # So far, and when the current text came.
        threading.Thread(target=self._read, args=(commands,), daemon=True).start()

    def _read(self, commands) -> None:
        text = HUSH
        while text is not None:
            text = commands.get()
            if text == HUSH:
                self._hushes += 1
            else:
                self._texts.put((text, self._hushes))

    def next(self) -> str | None:
        text, self._hushes_before = self._texts.get()
        return text

    def hushed(self) -> bool:
        return self._hushes > self._hushes_before


def design(commands, events, description: str, line: str, out: str) -> None:
    """Write a clip of `line` in the described voice to `out`. Events: loading, done, failed."""
    try:
        import numpy as np
        import soundfile

        from my_pet_agent.claude_code import ask_once

        description = ask_once(DESCRIBE, description)
        model = _load(models.DESIGN, events)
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


def _load(which: tuple[str, str], events):
    import torch

    threading.Thread(target=_end_with_app, daemon=True).start()
    if not torch.cuda.is_available():
        raise RuntimeError("NVIDIA 그래픽카드를 찾지 못했습니다.")
    from faster_qwen3_tts import FasterQwen3TTS

    folder = models.fetch(which, None, lambda done, total: events.put(("loading", (done, total))))
    return FasterQwen3TTS.from_pretrained(str(folder))


def _end_with_app() -> None:
    """Give the graphics memory back even when the app was killed."""
    multiprocessing.parent_process().join()
    os._exit(0)


def _explain(error: Exception) -> str:
    if type(error).__name__ == "OutOfMemoryError":
        return "그래픽 메모리가 부족합니다."
    return str(error).splitlines()[0][:200] if str(error) else type(error).__name__


def _say(model, text: str, wav: str, wav_text: str):
    """Yield the sound of `text` while it is being made.

    The library can do this too, but its decoder gets only 25 earlier steps after the first two seconds.
    """
    import torch
    from faster_qwen3_tts.streaming import fast_generate_streaming

    with torch.inference_mode():
        parts, talker, config, embeds, mask, trailing, padding, clip = model._prepare_generation(
            text=text,
            language="Japanese" if is_japanese(text) else "Korean",
            ref_audio=wav,
            ref_text=wav_text,
        )
    steps = fast_generate_streaming(
        talker,
        embeds,
        mask,
        trailing,
        padding,
        config,
        model.predictor_graph,
        model.talker_graph,
        max_new_tokens=40 + STEPS_PER_LETTER * len(text),
        chunk_size=STEPS_AT_ONCE,
    )
    yield from _sound(parts.speech_tokenizer.decode, clip, (codes for codes, _ in steps))


def _sound(decode, clip, pieces):
    """Turn each piece of codes into the sound that follows the pieces before it, starting after `clip`.

    The library puts half a second of silence after the clip. Its codes also let the last sound fade.
    """
    import numpy as np
    import torch

    codes = clip
    for piece in itertools.chain(pieces, [clip[-QUIET_STEPS:]]):
        codes = torch.cat([codes.to(piece.device), piece])[-(EARLIER_STEPS + len(piece)) :]
        with torch.inference_mode():
            sounds, rate = decode({"audio_codes": codes.unsqueeze(0)})
        sound = np.asarray(sounds[0], dtype=np.float32).reshape(-1)
        yield sound[-(len(sound) // len(codes) * len(piece)) :], rate


def _even(chunks):
    """Keep speech as loud as it starts. The longer the model talks, the quieter it gets: 10 dB in 13 seconds.

    Loudness is the root mean square of speech without its pauses.
    """
    import numpy as np

    wanted = loudness = heard = 0.0
    gain = 1.0
    for chunk, rate in chunks:
        frame = rate // 20
        frames = chunk[: len(chunk) // frame * frame].reshape(-1, frame)
        power = np.mean(frames**2, axis=1)
        speech = power[power > max(SILENCE, 0.15 * loudness) ** 2]
        seconds = len(speech) * frame / rate
        if seconds:
            starts = heard < START_SECONDS
            heard += seconds
            follow = seconds / heard if starts else 1 - np.exp(-seconds / LOUDNESS_SECONDS)
            loudness = np.sqrt(loudness**2 + follow * (np.mean(speech) - loudness**2))
            if starts:
                wanted = loudness
        if len(chunk):
            most = LOUDEST / max(np.abs(chunk).max(), SILENCE)
            drop = np.interp(np.arange(len(chunk)), [0, rate * DROP_SECONDS], [gain, most])
            wish = min(wanted / loudness, MOST_GAIN) if loudness else 1.0
            gains = np.minimum(np.linspace(gain, wish, len(chunk)), drop)
            gain = gains[-1]
            chunk = np.clip(chunk * gains, -1, 1).astype(np.float32)
        yield chunk, rate


def _play(chunks, events, hushed=lambda: False) -> None:
    """Play chunks while later ones are still being made, but no more of them once `hushed` says so."""
    import numpy as np
    import sounddevice

    waiting: queue.Queue = queue.Queue()
    problems = []

    def write() -> None:
        try:
            first, rate = waiting.get()
            if first is None:
                if not problems:  # Hushed before the first sound.
                    events.put(("finished", None))
                return
            piece = rate // 20
            with sounddevice.OutputStream(
                samplerate=rate, channels=1, dtype="float32", latency=0.15
            ) as speaker:
                events.put(("started", None))
                chunk = first
                while chunk is not None and not hushed():
                    for at in range(0, len(chunk), piece):
                        if hushed():
                            break
                        part = chunk[at : at + piece]
                        speaker.write(part.reshape(-1, 1))
                        events.put(("level", min(1.0, float(np.sqrt(np.mean(part**2))) * 6)))
                    chunk, _ = waiting.get()
                if not problems:
                    events.put(("finished", None))  # Only silence is left, and the user may answer already.
        except Exception as error:
            problems.append(error)

    player = threading.Thread(target=write)
    player.start()
    try:
        for chunk, rate in chunks if not hushed() else ():
            if hushed():
                break
            waiting.put((chunk, rate))
    except Exception as error:
        problems.append(error)
    finally:
        waiting.put((None, 0))
        player.join()
    if problems:
        raise problems[0]
