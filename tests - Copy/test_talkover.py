"""Talking while a hero speaks, with a canceller that never learns the room (or is off). Simulated sound, no hardware."""
import unittest

import numpy as np

import voice_engine as V
from tests.test_echo_canceller import speechlike, room

B = V.BLOCK


def drive(leak, user_from, aec):
    rng = np.random.default_rng(3)
    n = 14 * 16000
    ref = speechlike(rng, n)
    echo = np.convolve(ref, room(rng))[:n] * leak
    user = np.zeros(n, np.float32)
    if user_from:
        user[int(user_from * 16000):int((user_from + 2.5) * 16000)] = speechlike(rng, int(2.5 * 16000), 0.35) * 1.5
    mic = (echo + user + rng.standard_normal(n) * 0.002).astype(np.float32)
    at, i = [], [0]
    ears = V.Ears(lambda a: None, on_barge=lambda: at.append(i[0] * V.BLOCK_SECONDS), source=iter(()))
    ears.aec_on = aec
    ears.aec_ready = lambda: False          # the canceller never gets good enough on this machine

    def source():
        for _ in range(20):
            yield (rng.standard_normal(B) * 0.002).astype(np.float32)
        ears.mute()
        ears.feed_reference(ref, 16000)
        for k in range(n // B):
            i[0] = k
            yield mic[k * B:(k + 1) * B]
    ears.source = source()
    ears._run.set()
    ears._listen_loop()
    return at


class TalkOver(unittest.TestCase):
    def test_hero_alone_never_interrupts_himself(self):
        for leak in (0.02, 0.3, 1.0):
            for aec in (True, False):
                self.assertEqual(drive(leak, 0, aec), [], (leak, aec))

    def test_you_interrupt_him(self):
        for leak in (0.02, 0.3):
            for aec in (True, False):
                at = drive(leak, 6.0, aec)
                self.assertTrue(at and 6.0 <= at[0] <= 7.5, (leak, aec, at))


if __name__ == "__main__":
    unittest.main()
