import unittest

import avengers_core as core
from team import interrupt
from team.mishear import looks_like_request


class Stop(unittest.TestCase):
    def test_natural_stop_sentences(self):
        for s in ("And stop it.", "Stop.", "Okay, stop it now.", "Stop, stop!", "Can you stop?",
                  "No stop", "Please stop talking.", "So cancel that", "Stop writing"):
            self.assertEqual(interrupt.classify(s, busy=True)[0], "stop", s)

    def test_not_a_stop(self):
        for s in ("open the stop watch", "how do I stop a python loop", "no", "and then close it"):
            self.assertNotEqual(interrupt.classify(s, busy=True)[0], "stop", s)


class FollowUps(unittest.TestCase):
    def test_follow_ups_are_requests(self):
        for s in ("close notepad", "and save it", "now type hello world", "I want you to open chrome"):
            self.assertTrue(looks_like_request(s), s)

    def test_chatter_is_not(self):
        for s in ("that was nice", "I think so", "and then he left"):
            self.assertFalse(looks_like_request(s), s)


class Writing(unittest.TestCase):
    def test_write_something_composes(self):
        got = core.parse_compose("open notepad and write something about Avengers movie")
        self.assertEqual(got, (6, "Avengers movie"))

    def test_exact_typing_still_exact(self):
        self.assertIsNone(core.parse_compose("open notepad and write hello avengers"))


if __name__ == "__main__":
    unittest.main()
