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
