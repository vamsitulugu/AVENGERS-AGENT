import tempfile, unittest
from pathlib import Path
from unittest import mock
from team import voice_rules as vr


class VoiceRules(unittest.TestCase):
    def setUp(self):
        vr.PENDING = vr.ALARM = None
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "old stuff").mkdir()
        self.removed = []
        for name, new in (("roots", lambda: [self.dir]), ("recycle", self.removed.append), ("_stopped", lambda: False)):
            p = mock.patch.object(vr, name, new)
            p.start()
            self.addCleanup(p.stop)

    def test_alarm_asks_morning_or_evening(self):
        self.assertEqual(vr.handle("please add gym timing for me at 5 o'clock and set an alarm")[0], "SAY")
        self.assertEqual(vr.handle("evening"), ("ALARM", ("gym", "5pm", "once")))

    def test_other_commands_pass_through(self):
        for s in ("add task call Ravi", "delete task 3", "remove reminder 1", "delete flashcard 3"):
            self.assertIsNone(vr.handle(s), s)

    def test_delete_needs_a_clear_yes(self):
        vr.handle("can you please delete the folder old stuff")
        vr.handle("what time is it")
        self.assertEqual(self.removed, [])
        vr.handle("Yes, you can remove that.")
        self.assertEqual(self.removed, [self.dir / "old stuff"])

    def test_natural_yes_phrases_remove_it(self):
        for phrase in ("yes", "Remove it.", "yes do it", "okay go ahead"):
            self.removed.clear()
            vr.handle("can you please delete the folder old stuff")
            vr.handle(phrase)
            self.assertEqual(self.removed, [self.dir / "old stuff"], phrase)
            (self.dir / "old stuff").mkdir(exist_ok=True)

    def test_no_or_other_speech_keeps_it(self):
        for answer in ("no",):
            vr.handle("delete old stuff folder")
            vr.handle(answer)
            vr.handle("yes remove it")
        self.assertEqual(self.removed, [])

    def test_stop_blocks_delete(self):
        with mock.patch.object(vr, "_stopped", lambda: True):
            vr.handle("delete old stuff folder")
            vr.handle("yes remove it")
        self.assertEqual(self.removed, [])

    def test_spoken_variants_find_the_folder(self):
        (self.dir / "test1").mkdir()
        for said in ("delete the folder test1 in my " + self.dir.name, "test one folder delete", "delete the folder test one"):
            vr.PENDING = None
            out = vr.handle(said)
        self.assertIn("test1", out[1])
        self.assertIsNotNone(vr.PENDING)

    def test_unclear_delete_never_reaches_the_model(self):
        self.assertEqual(vr.handle("test one on desktop, delete it now please")[0], "SAY")
        self.assertEqual(self.removed, [])

    def test_noise_does_not_cancel(self):
        vr.handle("delete old stuff folder")
        vr.handle("Beep.")
        vr.handle("Yes, you can remove that folder.")
        self.assertEqual(self.removed, [self.dir / "old stuff"])

    def test_long_spoken_phrases(self):
        for said in ("Please, could you please delete the folder which is named with the old stuff?",
                     "Hey kid, can you please delete the folder old stuff?"):
            vr.PENDING = None
            vr.handle(said)
            self.assertIsNotNone(vr.PENDING, said)

    def test_dont_delete_never_asks(self):
        vr.handle("do not delete the folder old stuff")
        self.assertIsNone(vr.PENDING)
