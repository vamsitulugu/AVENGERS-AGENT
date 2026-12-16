"""The log of phrases that waited for a model."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avengers_core as core
from team import slow_log


class TestSlowLog(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_private_parts_are_hidden(self):
        for said in ("send ravi a mail saying the secret plan", "tell ravi the secret plan", "my password is secret",
                     "call 98765 43210", "mail secret@example.com"):
            out = slow_log.mask(said)
            self.assertNotIn("secret", out, said)
            self.assertNotIn("98765", out, said)

    def test_repeats_are_grouped_and_slowest_comes_first(self):
        slow_log.record(self.dir, "Open my study stuff", True, 4)
        slow_log.record(self.dir, "open my study stuff.", True, 6)
        slow_log.record(self.dir, "why is the sky blue", False, 3)
        rows = slow_log.summary(self.dir)
        self.assertEqual((rows[0][0], rows[0][1], rows[0][2]), (2, 5.0, True))
        self.assertEqual(len(rows), 2)

    def test_a_request_that_reaches_the_brain_is_logged(self):
        with mock.patch.object(core, "DATA_DIR", self.dir), mock.patch.object(core, "BRAIN_ON", True), \
             mock.patch.object(core, "run_brain", return_value=("done", [])), mock.patch.object(core, "present"), \
             mock.patch.object(core, "fast_command", return_value=None), \
             mock.patch.object(core, "route", return_value=("CAPTAIN", "model")):
            core.run_request("organise the zorblat files", [])
        self.assertEqual([(r[2], r[3]) for r in slow_log.summary(self.dir)], [(True, "organise the zorblat files")])


if __name__ == "__main__":
    unittest.main()
