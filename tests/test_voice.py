import queue
import time
from types import SimpleNamespace

import numpy as np
import pytest
import sounddevice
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
    silence = clip[-voice.QUIET_STEPS :]  # The end of the clip is silent.
    whole, _ = decode({"audio_codes": torch.cat([clip, speech, silence]).unsqueeze(0)})

    pieces = [sound for sound, _ in voice._sound(decode, clip, speech.split(voice.STEPS_AT_ONCE))]

    assert [len(piece) for piece in pieces] == [40] * 27 + [20] + [40]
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


@pytest.mark.parametrize("start", [0.05, 0.1, 0.3])
def test_a_long_answer_stays_as_loud_as_it_starts(start):
    fading = [start * 10 ** (-second / 20) for second in range(12)]  # 1 dB less every second.
    before = np.concatenate([piece for piece, _ in talk(*fading)])
    after, sound = evened(talk(*fading))
    assert before.dtype == sound.dtype == np.float32
    assert len(sound) == len(before)
    assert min(after) > start * 10 ** (-1.5 / 20)
    assert max(after) < start * 1.05


@pytest.mark.parametrize("loudness", [0.03, 0.1, 0.3])
def test_a_steady_voice_is_not_changed(loudness):
    pieces = talk(*[loudness] * 3)
    np.testing.assert_allclose(evened(pieces)[1], np.concatenate([piece for piece, _ in pieces]), rtol=1e-3)


def test_a_quiet_first_word_does_not_make_the_answer_quiet():
    quiet_start = [
        (piece * (0.3 if at < 1 else 1), RATE) for at, (piece, _) in enumerate(talk(0.1, 0.1, 0.1))
    ]
    assert evened(quiet_start)[0][-1] > 0.08


def test_silence_at_the_start_does_not_matter():
    np.testing.assert_allclose(evened(talk(0.001, 0, 0.2, 0.2, 0.2))[0], [0.001, 0, 0.2, 0.2, 0.2], rtol=0.03)


def test_pauses_and_whispers_are_not_blown_up():
    levels = [0.1, 0.012, 0.012, 0.012, 0.1, 0]
    np.testing.assert_allclose(evened(talk(*levels))[0], levels, rtol=0.01)
    quiet, _ = evened(talk(*(0.1 * 10 ** (-second * 2 / 20) for second in range(14))))
    assert quiet[-1] < 0.1 * 10 ** (-26 / 20) * 4.4


def test_the_loudness_changes_without_jumps():
    pieces = [
        (np.full(PIECE, loudness, np.float32), RATE) for loudness in [0.1] * 4 + [0.03, 0.03, 0.1, 0.3, 0.2]
    ]
    gains = np.concatenate(
        [after / before for (after, _), (before, _) in zip(voice._even(iter(pieces)), pieces, strict=True)]
    )
    assert gains.max() > 1.2 and gains.min() < 0.8
    assert np.abs(np.diff(gains)).max() < 0.001


@pytest.mark.parametrize("quiet_start", [RATE // 50, 0])
def test_a_loud_word_after_quiet_ones_is_turned_down_without_a_click(quiet_start):
    pieces = [np.full(PIECE, loudness, np.float32) for loudness in [0.2] * 4 + [0.05] * 20 + [0.6] * 4]
    pieces[24][:quiet_start] = 0.05
    pieces[15][PIECE // 2] = 0.8  # A click of the tongue: only this piece is turned down.
    evened = [after for after, _ in voice._even((piece, RATE) for piece in pieces)]
    gains = np.concatenate([after / before for after, before in zip(evened, pieces, strict=True)])
    assert gains.max() > 3.5  # So the loud word must be turned down.
    loud = np.concatenate(evened[24:])
    assert loud.max() <= 1 and loud[RATE // 100 :].max() <= 0.951
    if quiet_start:  # Otherwise the first moment is cut off at 1, which hides the gain.
        assert np.abs(np.diff(gains)).max() < 0.02


@pytest.mark.filterwarnings("error")
def test_a_silent_piece_stays_silent():
    evened = [after for after, _ in voice._even(iter([(np.zeros(PIECE, np.float32), RATE)] * 2))]
    assert not np.any(evened)


@pytest.mark.parametrize("samples", [0, 1, 1199, 1201])
def test_a_tiny_last_piece_is_fine(samples):
    last = np.full(samples, 0.1, np.float32)
    ((sound, rate),) = voice._even(iter([(last, RATE)]))
    np.testing.assert_allclose(sound, last)


@pytest.fixture
def speaker(monkeypatch):
    """What was written, and at the end the events the pet knew of when the speaker closed."""
    happened = []

    class Speaker:
        def __init__(self, **_):
            pass

        def __enter__(self):
            return self

        def write(self, part):
            happened.append(len(part))

        def __exit__(self, *_):
            happened.append([events.get_nowait()[0] for _ in range(events.qsize())])

    events = queue.Queue()
    monkeypatch.setattr(sounddevice, "OutputStream", Speaker)
    return SimpleNamespace(events=events, happened=happened)


def test_the_end_of_an_answer_is_told_once_when_all_of_it_is_on_its_way(speaker):
    voice._play(iter(talk(0.1)), speaker.events)
    assert sum(speaker.happened[:-1]) == RATE
    told = speaker.happened[-1]  # Closing takes time, and the user may answer.
    assert told[-2:] == ["level", "finished"]
    assert told.count("finished") == 1
    assert speaker.events.empty()


def test_an_answer_that_breaks_off_is_not_finished(speaker):
    def broken():
        yield talk(0.1)[0]
        raise MemoryError("그래픽 메모리 부족")

    with pytest.raises(MemoryError):
        voice._play(broken(), speaker.events)
    assert "finished" not in speaker.happened[-1]  # The pet shows the whole answer when it hears "failed".


def test_every_answer_is_evened_from_the_start(monkeypatch):
    commands, events, played = queue.Queue(), queue.Queue(), []
    monkeypatch.setattr(voice, "_load", lambda *_: None)
    monkeypatch.setattr(voice, "_say", lambda model, text, wav, wav_text: iter(talk(0.3, 0.2, 0.1)))
    monkeypatch.setattr(voice, "_play", lambda chunks, *_: played.append([chunk for chunk, _ in chunks]))
    for text in ("하나", "둘", None):
        commands.put(text)
    voice.speak(commands, events, "clip.wav", "말")
    first, second = (np.concatenate(chunks) for chunks in played)
    assert [events.get_nowait()[0] for _ in range(events.qsize())] == ["ready"]
    np.testing.assert_array_equal(first, second)
    np.testing.assert_array_equal(first, evened(talk(0.3, 0.2, 0.1))[1])


def spoken(monkeypatch, commands, chunks):
    """Let the voice follow the orders until they end, and return its events."""
    monkeypatch.setattr(voice, "_load", lambda *_: None)
    monkeypatch.setattr(voice, "_say", lambda model, text, wav, wav_text: chunks(text))
    events = queue.Queue()
    voice.speak(commands, events, "clip.wav", "말")
    return [name for name, _ in (events.get_nowait() for _ in range(events.qsize())) if name != "level"]


def test_it_stops_in_the_middle_of_an_answer(monkeypatch, speaker):
    commands, made, played = queue.Queue(), [], []
    answer = talk(*[0.1] * 100)

    def chunks(text):
        for chunk in answer if text in ("하나", "둘") else ():  # The first run is not heard.
            made.append(text)
            yield chunk
            time.sleep(0.01)

    def write(_, part):
        played.append(part)
        if len(played) == 3:
            commands.put(voice.HUSH)
            commands.put(None)
            time.sleep(0.2)  # The order comes from another process.

    monkeypatch.setattr(sounddevice.OutputStream, "write", write)
    commands.put("하나")
    commands.put("둘")  # It waits, and is dropped, too.
    assert spoken(monkeypatch, commands, chunks) == ["ready", "started", "finished", "finished"]
    assert len(played) == 3
    assert "둘" not in made and len(made) < len(answer) / 2  # Nothing more is made, either.


def test_a_hush_is_only_for_what_came_before_it(monkeypatch, speaker):
    def chunks(text):
        time.sleep(0.2)  # So the hush comes before the first sound.
        return iter(talk(0.1))

    commands = queue.Queue()
    for text in (voice.HUSH, "하나", voice.HUSH, voice.HUSH, "둘", None):
        commands.put(text)
    assert spoken(monkeypatch, commands, chunks) == ["ready", "finished", "started", "finished"]
    assert sum(part for part in speaker.happened if isinstance(part, int)) == RATE
