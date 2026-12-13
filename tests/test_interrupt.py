"""Phase 11: what a spoken sentence means while a job runs, and the echo text guard.
Run:  python -m unittest tests.test_interrupt -v"""
import time
import unittest

from team import interrupt as I


class Classify(unittest.TestCase):
    def test_stop_phrases_only_while_busy_or_speaking(self):
        for t in ("stop", "Stop that.", "cancel", "wait", "hold on", "never mind", "stop it please", "that's wrong", "stop doing that"):
            self.assertEqual(I.classify(t, busy=True)[0], "stop", t)
            self.assertEqual(I.classify(t, speaking=True)[0], "stop", t)
            self.assertEqual(I.classify(t)[0], None, "idle: " + t)

    def test_correction_runs_the_new_sentence(self):
        k, rest = I.classify("No, I meant open notepad", busy=True)
        self.assertEqual((k, rest), ("correct", "open notepad"))
        k, rest = I.classify("wait, actually open chrome instead", busy=True)
        self.assertEqual(k, "correct")
        self.assertIn("open chrome", rest)
        self.assertEqual(I.classify("no", busy=True)[0], None)            # a bare "no" with nothing pending means nothing
        self.assertEqual(I.classify("open chrome", busy=True)[0], None)   # an ordinary order is queued, not an interruption

    def test_yes_no_need_a_waiting_question(self):
        self.assertEqual(I.classify("yes", pending_voice_ok=1)[0], "approve")
        self.assertEqual(I.classify("Yeah, go ahead", pending_voice_ok=1)[0], "approve")
        self.assertEqual(I.classify("no", pending_voice_ok=1)[0], "deny")
        self.assertEqual(I.classify("yes", busy=True)[0], None)           # nothing is waiting: "yes" is just a word
        self.assertEqual(I.classify("yes but not the file", pending_voice_ok=1)[0], None)
        self.assertEqual(I.classify("maybe", pending_voice_ok=1)[0], None)

    def test_risky_question_can_be_refused_by_voice_but_never_approved(self):
        self.assertEqual(I.classify("yes", pending=1)[0], None)
        self.assertEqual(I.classify("approve it", pending=1)[0], None)
        self.assertEqual(I.classify("no", pending=1)[0], "deny")
        self.assertEqual(I.classify("deny", pending=1)[0], "deny")

    def test_emergency_stop_works_any_time(self):
        for t in ("emergency stop", "stop everything", "Kill switch"):
            self.assertEqual(I.classify(t)[0], "emergency", t)
        self.assertNotEqual(I.classify("please explain what an emergency stop button does on a lift in detail")[0], "emergency")

    def test_stop_listening_keeps_its_own_rule(self):
        self.assertEqual(I.classify("stop listening", busy=True), (None, None))
        self.assertEqual(I.classify("that's all", speaking=True), (None, None))


class EchoText(unittest.TestCase):
    LINES = [(100.0, "Created and moved hello.txt successfully. Anything else you need?")]

    def test_own_voice_is_recognised(self):
        for heard in ("Created and moved hello.txt successfully", "moved hello.txt successfully anything else",
                      "hey boss created and moved hello dot txt successfully"):
            self.assertTrue(I.is_echo(heard, self.LINES, now=105.0), heard)

    def test_real_commands_are_not_echo(self):
        for heard in ("open notepad please", "move it to my desktop", "what is the weather today"):
            self.assertFalse(I.is_echo(heard, self.LINES, now=105.0), heard)

    def test_short_phrases_and_old_lines_are_never_text_echo(self):
        self.assertFalse(I.is_echo("yes", [(100.0, "say yes or no")], now=101.0))
        self.assertFalse(I.is_echo("Created and moved hello.txt successfully", self.LINES, now=200.0))   # 100 s later

    def test_cancel_flag(self):
        I.CANCEL.clear()
        self.assertFalse(I.cancelled())
        I.CANCEL.set()
        self.assertTrue(I.cancelled())
        I.CANCEL.clear()


if __name__ == "__main__":
    unittest.main()
