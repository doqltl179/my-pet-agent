import queue

import numpy as np
import torch

from my_pet_agent import voice

LOOKS_BACK = 72  # Steps one layer of the real sound decoder looks back.
SAMPLES = 10


def decode(request):
    """Like the real decoder: every step sounds different when the steps before it are missing."""
    codes = request["audio_codes"][0, :, 0].double()
    steps = [codes[max(0, at - LOOKS_BACK) : at + 1].sum().item() for at in range(len(codes))]
    return [np.repeat(steps, SAMPLES)], 24000


def test_pieces_fit_together_like_one_sound():
    clip = torch.arange(1, 114).reshape(-1, 1)
    speech = torch.arange(200, 310).reshape(-1, 1)
    whole, _ = decode({"audio_codes": torch.cat([clip, speech]).unsqueeze(0)})

    pieces = [sound for sound, _ in voice._sound(decode, clip, speech.split(voice.STEPS_AT_ONCE))]

    assert [len(piece) for piece in pieces] == [40] * 27 + [20]
    np.testing.assert_array_equal(np.concatenate(pieces), whole[0][len(clip) * SAMPLES :])


RATE = 24000
PIECE = RATE * voice.STEPS_AT_ONCE * 2 // 25  # The model makes 12.5 steps a second.


def talk(*loudnesses):
    """A second of a steady voice for each root mean square, in the pieces the model makes."""
    at = np.arange(RATE * len(loudnesses)) / RATE
    sound = np.sin(2 * np.pi * 300 * at) * np.repeat(loudnesses, RATE) * np.sqrt(2)
    return [(piece, RATE) for piece in np.split(sound.astype(np.float32), range(PIECE, len(sound), PIECE))]


def evened(pieces):
    """The loudness of every second, and the whole sound."""
    sound = np.concatenate([piece for piece, _ in voice._even(iter(pieces))])
    return [np.sqrt(np.mean(second**2)) for second in sound.reshape(-1, RATE)], sound


def test_a_long_answer_stays_as_loud_as_it_starts():
    fading = [voice.LOUDNESS * 10 ** (-second / 20) for second in range(12)]  # 1 dB less every second.
    before = np.concatenate([piece for piece, _ in talk(*fading)])
    after, sound = evened(talk(*fading))
    assert before.dtype == sound.dtype == np.float32
    assert len(sound) == len(before)
    assert min(after) > voice.LOUDNESS * 10 ** (-1.5 / 20)
    assert max(after) < voice.LOUDNESS * 1.05


def test_a_steady_voice_is_not_changed():
    pieces = talk(*[voice.LOUDNESS] * 3)
    np.testing.assert_allclose(evened(pieces)[1], np.concatenate([piece for piece, _ in pieces]), rtol=1e-3)


def test_pauses_and_whispers_are_not_blown_up():
    after, _ = evened(talk(voice.LOUDNESS, 0.001, 0.001, 0.001, voice.LOUDNESS, 0))
    np.testing.assert_allclose(after, [voice.LOUDNESS, 0.001, 0.001, 0.001, voice.LOUDNESS, 0], rtol=0.01)
    quiet, _ = evened(talk(*(voice.LOUDNESS * 10 ** (-second * 2 / 20) for second in range(14))))
    assert quiet[-1] < voice.LOUDNESS * 10 ** (-26 / 20) * 4.4


def test_the_loudness_changes_without_jumps():
    pieces = [(np.full(PIECE, loudness, np.float32), RATE) for loudness in (0.1, 0.05, 0.03, 0.1, 0.3, 0.1)]
    gains = np.concatenate(
        [after / before for (after, _), (before, _) in zip(voice._even(iter(pieces)), pieces, strict=True)]
    )
    assert gains.max() > 1.2 and gains.min() < 0.8
    assert np.abs(np.diff(gains)).max() < 0.001


def test_a_loud_voice_is_turned_down():
    after, _ = evened(talk(0.3, 0.3, 0.3, 0.3))
    assert after[-1] < 0.11


def test_every_answer_is_evened_from_the_start(monkeypatch):
    commands, events, played = queue.Queue(), queue.Queue(), []
    monkeypatch.setattr(voice, "_load", lambda *_: None)
    monkeypatch.setattr(voice, "_say", lambda model, text, wav, wav_text: iter(talk(0.3, 0.3, 0.3)))
    monkeypatch.setattr(voice, "_play", lambda chunks, events: played.append([chunk for chunk, _ in chunks]))
    for text in ("하나", "둘", None):
        commands.put(text)
    voice.speak(commands, events, "clip.wav", "말")
    first, second = (np.concatenate(chunks) for chunks in played)
    assert [events.get_nowait()[0] for _ in range(events.qsize())] == ["ready", "finished", "finished"]
    np.testing.assert_array_equal(first, second)
    np.testing.assert_array_equal(first, evened(talk(0.3, 0.3, 0.3))[1])
