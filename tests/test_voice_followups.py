"""Regression tests for the 'works once, then ignores me' voice bug (talk mode follow-ups)."""
import unittest

import avengers_core as core
from team import mishear, tenglish


class FollowUps(unittest.TestCase):
    def test_or_not_tail_is_understood(self):
        q = "Is there a folder called OS on my desktop or not?"
        self.assertTrue(mishear.is_command(q))
        self.assertEqual(mishear.fix_misheard(q), "Is there a folder called OS on my desktop?")

    def test_or_not_only_stripped_at_the_end(self):
        t = "tell me whether or not it works today"
        self.assertEqual(mishear.fix_misheard(t), t)

    def test_looks_like_request(self):
        for s in ("Is there a file named test1 on my desktop", "what is the weather in Hyderabad",
                  "open the downloads folder please", "my shop is open today?"):
            self.assertTrue(mishear.looks_like_request(s), s)
        for s in ("yeah", "I think so", "the match was great yesterday", "hmm okay then"):
            self.assertFalse(mishear.looks_like_request(s), s)

    def test_harmless_no_inside_a_long_sentence_is_not_a_cancel(self):
        self.assertNotEqual(tenglish.understand("cheppu unda leda es aar no"), "no")

    def test_real_cancels_still_cancel(self):
        for s in ("no", "vaddu", "test1 file remove cheyyaddu", "cancel"):
            self.assertEqual(tenglish.understand(s), "no", s)

    def test_os_mishearing(self):
        self.assertEqual(tenglish.understand("desktop lo es aar folder unda leda"),
                         "check if there is any folder named os on my desktop")
        self.assertEqual(tenglish.understand("naa desktop lo o es ane folder undha"),
                         "check if there is any folder named os on my desktop")


if __name__ == "__main__":
    unittest.main()
