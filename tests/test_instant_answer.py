"""Phase 72: a spoken yes / no is cut early and read on the quick path while a question is waiting."""
import unittest
from unittest import mock

import numpy as np

import voice_engine as ve


def feed_until_end(ep, speech_blocks=15, quiet_blocks=40):
    loud, quiet = np.full(ve.BLOCK, 0.2, dtype="float32"), np.zeros(ve.BLOCK, dtype="float32")
    for _ in range(speech_blocks):
        ep.feed(loud)
    for i in range(1, quiet_blocks):
        out = ep.feed(quiet)
        if out and out[0] == "utt":
            return i * ve.BLOCK_SECONDS
    return None


class InstantAnswer(unittest.TestCase):
    def tearDown(self):
        ve.ANSWER_PENDING = None

    def test_short_answer_ends_sooner_while_a_question_waits(self):
        normal = feed_until_end(ve.Endpointer())
        ve.ANSWER_PENDING = lambda: True
        quick = feed_until_end(ve.Endpointer())
        self.assertIsNotNone(quick)
        self.assertLess(quick, normal)
        self.assertLessEqual(quick, 0.4)

    def test_quick_path_skips_language_detection(self):
        ve.ANSWER_PENDING = lambda: True
        t = ve.Transcriber("small")
        seg = mock.Mock(text=" yes", no_speech_prob=0.0, avg_logprob=-0.1, compression_ratio=1.0)
        model = mock.Mock()
        model.transcribe.return_value = ([seg], None)
        with mock.patch.object(t, "load", return_value=model), mock.patch.object(t, "detect") as detect:
            res = t.transcribe(np.zeros(16000, dtype="float32"))
        detect.assert_not_called()
        self.assertEqual(res.text, "yes")
        self.assertEqual(model.transcribe.call_args.kwargs["beam_size"], 1)
        self.assertEqual(model.transcribe.call_args.kwargs["language"], "en")

    def test_normal_speech_is_untouched(self):
        t = ve.Transcriber("small")
        seg = mock.Mock(text=" open chrome", no_speech_prob=0.0, avg_logprob=-0.1, compression_ratio=1.0)
        model = mock.Mock()
        model.transcribe.return_value = ([seg], None)
        with mock.patch.object(t, "load", return_value=model), mock.patch.object(t, "detect", return_value="en") as detect:
            t.transcribe(np.zeros(16000, dtype="float32"))
        detect.assert_called_once()


if __name__ == "__main__":
    unittest.main()
