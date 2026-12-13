import threading
import time
import unittest

import numpy as np

import voice_engine as ve

RNG = np.random.default_rng(0)


def quiet(seconds, level=0.002):
    return [RNG.normal(0, level, ve.BLOCK).astype("float32") for _ in range(int(seconds / ve.BLOCK_SECONDS))]


def voice(seconds, level=0.1):
    t = np.arange(ve.BLOCK) / ve.RATE
    return [(level * np.sin(2 * np.pi * 220 * t) + RNG.normal(0, 0.01, ve.BLOCK)).astype("float32")
            for _ in range(int(seconds / ve.BLOCK_SECONDS))]


def run(ep, blocks):
    return [e for e in (ep.feed(b) for b in blocks) if e]


class Endpointer(unittest.TestCase):
    def test_silence_is_nothing(self):
        self.assertEqual(run(ve.Endpointer(), quiet(3)), [])

    def test_one_phrase(self):
        ev = run(ve.Endpointer(), quiet(1) + voice(1.2) + quiet(1.5))
        self.assertEqual([e[0] for e in ev], ["start", "utt"])
        secs = len(ev[1][1]) / ve.RATE
        self.assertTrue(1.2 <= secs <= 2.3, secs)   # pre-roll + speech + end silence

    def test_short_thinking_pause_does_not_split_a_sentence(self):
        ev = run(ve.Endpointer(), quiet(1) + voice(2) + quiet(0.35) + voice(2) + quiet(1.5))
        self.assertEqual([e[0] for e in ev], ["start", "utt"])

    def test_two_phrases_are_two_utterances(self):
        ev = run(ve.Endpointer(), quiet(1) + voice(1) + quiet(1.2) + voice(1) + quiet(1.2))
        self.assertEqual([e[0] for e in ev], ["start", "utt", "start", "utt"])

    def test_click_is_dropped(self):
        ev = run(ve.Endpointer(), quiet(1) + voice(0.12) + quiet(1.5))
        self.assertNotIn("utt", [e[0] for e in ev])

    def test_fan_that_never_pauses_raises_the_floor(self):
        ep = ve.Endpointer(max_seconds=3)
        ev = run(ep, quiet(1) + voice(4, level=0.05))
        self.assertIn("drop", [e[0] for e in ev])
        self.assertGreater(ep.floor, 0.01)

    def test_calibrate_learns_a_noisy_room(self):
        ep = ve.Endpointer()
        ep.calibrate(quiet(0.8, level=0.01))
        self.assertGreater(ep.threshold, 0.03)

    def test_short_phrases_end_faster(self):
        self.assertLess(ve.Endpointer.end_silence(0.5), ve.Endpointer.end_silence(5))
        self.assertLessEqual(ve.Endpointer.end_silence(60), 0.8)


class Ears(unittest.TestCase):
    def _ears(self, blocks, **kw):
        got, done = [], threading.Event()
        ears = ve.Ears(lambda a: (got.append(a), done.set()), source=iter(blocks), **kw)
        return ears, got, done

    def test_hands_every_phrase_to_the_worker(self):
        ears, got, done = self._ears(quiet(1) + voice(1) + quiet(1.5))
        ears.start()
        self.assertTrue(done.wait(5))
        self.assertEqual(len(got), 1)

    def test_nothing_is_heard_while_a_hero_speaks(self):
        ears, got, _ = self._ears(quiet(1) + voice(1) + quiet(1.5), barge_in=False)
        ears.mute()
        ears.start()
        for t in ears._threads[:1]:
            t.join(5)
        time.sleep(0.1)
        self.assertEqual(got, [])
        self.assertEqual(ears.state, "listening")   # the loop ran (its final state), but heard nothing

    def test_barge_in_stops_the_hero_and_keeps_your_words(self):
        barged = []
        ears, got, done = self._ears(quiet(1) + voice(1.5, level=0.2) + quiet(1.5), barge_in=True,
                                     on_barge=lambda: barged.append(1))
        ears.mute()
        ears.start()
        self.assertTrue(done.wait(5))
        self.assertEqual(barged, [1])
        self.assertGreater(len(got[0]) / ve.RATE, 1.0)   # the start of what you said was kept

    def test_unmute_ignores_the_speaker_tail(self):
        ears = ve.Ears(lambda a: None, source=iter([]))
        ears.mute()
        ears.unmute(tail=0.5)
        self.assertFalse(ears._speaking)
        self.assertGreater(ears._muted_until, time.time())


class Transcriber(unittest.TestCase):
    def test_detect_only_telugu_or_english(self):
        class FakeModel:
            def __init__(self, probs):
                self.probs = probs

            def detect_language(self, audio):
                return ("hi", 0.5, self.probs)
        tr = ve.Transcriber("x")
        tr._model = FakeModel([("hi", 0.5), ("te", 0.3), ("en", 0.2)])
        self.assertEqual(tr.detect(None), "te")
        tr._model = FakeModel([("hi", 0.5), ("te", 0.05), ("en", 0.45)])
        self.assertEqual(tr.detect(None), "en")


if __name__ == "__main__":
    unittest.main()
