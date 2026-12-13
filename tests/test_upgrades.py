"""Hosted writing and the once-a-day good morning briefing. No network, no microphone."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import avengers_core as core
from team import cloud_brain

MSGS = [{"role": "user", "content": "x"}]


class Writing(unittest.TestCase):
    def test_hosted_brain_writes_when_set_up(self):
        with mock.patch.object(cloud_brain, "enabled", lambda: True), \
                mock.patch.object(cloud_brain, "chat", lambda m: {"content": "hosted"}), \
                mock.patch.object(core, "BRAIN_ON", True):
            self.assertEqual(core._write_text(MSGS, 10)["content"], "hosted")

    def test_local_model_when_hosted_is_out(self):
        with mock.patch.object(cloud_brain, "enabled", lambda: True), mock.patch.object(cloud_brain, "chat", lambda m: None), \
                mock.patch.object(core, "call_model", lambda *a, **k: {"content": "local"}):
            self.assertEqual(core._write_text(MSGS, 10)["content"], "local")


class Morning(unittest.TestCase):
    def test_phrases(self):
        for s in ("Good morning.", "Hey, good morning boss", "good morning Tony"):
            self.assertTrue(core.is_good_morning(s), s)
        for s in ("good morning is a nice song", "in the morning", "set an alarm for morning"):
            self.assertFalse(core.is_good_morning(s), s)

    def test_only_once_a_day(self):
        brief = "Briefing for today\nTasks open: 2\n  #1 a\n  #2 b\nWater: 0 of 8 glasses"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "DATA_DIR", Path(d)), \
                mock.patch.object(core, "VOICE_ON", False), \
                mock.patch.dict(core.TOOLS, {"daily_briefing": (lambda: brief, {})}):
            self.assertTrue(core.morning_briefing("good morning", []))
            self.assertFalse(core.morning_briefing("good morning", []))

    def test_spoken_version_is_short(self):
        got = core._spoken_briefing("Tasks open: 2\n  #1 a\n  #2 b\nReminders: \n  #1 c\nWater: 0 of 8 glasses")
        self.assertEqual(got, "Tasks open: 2. Reminders: 1. Water: 0 of 8 glasses.")


if __name__ == "__main__":
    unittest.main()
