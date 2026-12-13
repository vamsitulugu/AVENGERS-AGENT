"""Phase 11: the echo canceller on simulated room echo, and talking over a hero through the real Ears loop.
No hardware. Run:  python -m unittest tests.test_echo_canceller -v"""
import unittest

import numpy as np

import voice_engine as V

B = V.BLOCK


def speechlike(rng, n, level=0.2):
    x = np.zeros(n, np.float32)
    i = 0
    while i < n:
        ln, gap = int(rng.uniform(0.2, 0.8) * 16000), int(rng.uniform(0.05, 0.2) * 16000)
        seg = np.convolve(rng.standard_normal(ln).astype(np.float32), np.ones(8) / 8, "same")
        m = max(0, min(ln, n - i))
        x[i:i + m] = seg[:m] * level
        i += ln + gap
    return x


def room(rng, delay=1920, taps=4000):
    h = np.zeros(taps, np.float32)
    h[delay] = 0.6
    for k in range(delay, taps, 7):
        h[k] += rng.standard_normal() * 0.15 * np.exp(-(k - delay) / 1200)
    return h


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))) + 1e-12)


class Canceller(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(1)
        self.n = 12 * 16000
        self.ref = speechlike(self.rng, self.n)
        self.echo = np.convolve(self.ref, room(self.rng))[:self.n]
        self.noise = self.rng.standard_normal(self.n).astype(np.float32) * 0.002

    def run_aec(self, mic):
        aec, out = V.EchoCanceller(), np.zeros(self.n, np.float32)
        for i in range(0, self.n - B + 1, B):
            out[i:i + B] = aec.process(mic[i:i + B], self.ref[i:i + B])
        return aec, out

    def test_removes_the_hero_voice_from_the_mic(self):
        mic = self.echo + self.noise
        aec, out = self.run_aec(mic)
        late = slice(6 * 16000, 12 * 16000)
        erle = 20 * np.log10(rms(mic[late]) / rms(out[late]))
        self.assertGreater(erle, 20, f"echo reduction {erle:.1f} dB")
        self.assertTrue(aec._conv)
        self.assertEqual(aec.frozen, 0, "pure echo must never look like double talk")

    def test_your_voice_survives_and_the_filter_is_not_damaged(self):
        user = np.zeros(self.n, np.float32)
        user[8 * 16000:10 * 16000] = speechlike(self.rng, 2 * 16000) * 1.5
        mic = self.echo + user + self.noise
        aec, out = self.run_aec(mic)
        talk = slice(8 * 16000, 10 * 16000)
        self.assertGreater(np.corrcoef(out[talk], user[talk])[0, 1], 0.9)
        after = slice(10 * 16000, 12 * 16000)
        erle = 20 * np.log10(rms(mic[after]) / rms(out[after]))
        self.assertGreater(erle, 15, f"filter recovered only {erle:.1f} dB after double talk")

    def test_silence_in_means_the_mic_passes_through(self):
        aec = V.EchoCanceller()
        mic = self.rng.standard_normal(B).astype(np.float32) * 0.01
        np.testing.assert_allclose(aec.process(mic, np.zeros(B, np.float32)), mic, atol=1e-6)


class TalkOverAHero(unittest.TestCase):
    """The real Ears listening loop, driven by a generator that plays the part of the room."""

    def drive(self, user_from):
        rng = np.random.default_rng(3)
        n = 14 * 16000
        ref = speechlike(rng, n)
        echo = np.convolve(ref, room(rng))[:n]
        noise = rng.standard_normal(n).astype(np.float32) * 0.002
        user = np.zeros(n, np.float32)
        if user_from:
            user[int(user_from * 16000):int((user_from + 2.5) * 16000)] = speechlike(rng, int(2.5 * 16000), 0.35) * 1.5
        mic = echo + user + noise
        events, barged_at = [], []
        holder = {}

        def on_barge():
            barged_at.append(holder["i"] * V.BLOCK_SECONDS)
            holder["ears"].unmute()          # what really happens: the hero stops, the speak hook calls unmute()

        ears = V.Ears(lambda a: None, on_barge=on_barge, source=iter(()))
        holder["ears"] = ears

        def source():
            for _ in range(20):
                yield noise[:B] * 1.0
            ears.mute()
            ears.feed_reference(ref, 16000)
            for i in range(n // B - 1):
                holder["i"] = i
                yield mic[i * B:(i + 1) * B]
            for _ in range(40):              # you stop; a moment of room tone so the endpointer can close the phrase
                yield noise[:B]
        ears.source = source()
        ears._run.set()
        ears._listen_loop()
        return ears, barged_at

    def test_no_false_barge_on_the_heros_own_voice(self):
        ears, barged = self.drive(user_from=None)
        self.assertEqual(barged, [])
        self.assertTrue(ears.aec_ready())

    def test_talking_over_the_hero_stops_him_and_keeps_your_words(self):
        ears, barged = self.drive(user_from=8.0)
        self.assertEqual(len(barged), 1, barged)
        self.assertTrue(8.0 <= barged[0] <= 9.0, f"barged at {barged[0]:.2f}s")
        utt = ears._utts.get_nowait()                     # your sentence reached the transcriber
        self.assertGreater(len(utt) / 16000, 1.5)

    def test_off_switch(self):
        import os
        os.environ["AVENGERS_AEC"] = "0"
        try:
            ears = V.Ears(lambda a: None, source=iter(()))
            ears.feed_reference(np.ones(100, np.float32), 16000)
            self.assertFalse(ears.aec_ready())
            blk = np.ones(B, np.float32)
            self.assertIs(ears._clean(blk), blk)
        finally:
            del os.environ["AVENGERS_AEC"]


if __name__ == "__main__":
    unittest.main()
