"""The lab backend tells the 3D characters when a hero's voice is playing (so they can move their mouths), and still mutes the open mic."""
import unittest
from types import SimpleNamespace

import lab_backend
from lab_bridge import LabState


class Ears:
    def __init__(self):
        self.calls = []

    def mute(self):
        self.calls.append("mute")

    def unmute(self):
        self.calls.append("unmute")


class SpeakingFlag(unittest.TestCase):
    def setUp(self):
        self.core = SimpleNamespace(SPEAK_HOOK=None)
        self.b = lab_backend.Backend(LabState(), modules=SimpleNamespace(core=self.core))

    def test_flag_follows_the_hook_and_shows_in_the_snapshot(self):
        on, off = self.b._speak_hook()
        self.assertFalse(self.b.snapshot()["speaking"])
        seq = self.b.seq
        on()
        self.assertTrue(self.b.snapshot()["speaking"])
        self.assertGreater(self.b.seq, seq)  # the panel sees the change on its next poll
        off()
        self.assertFalse(self.b.snapshot()["speaking"])

    def test_open_mic_is_still_muted_while_a_hero_talks(self):
        self.b.ears = Ears()
        on, off = self.b._speak_hook()
        on()
        off()
        self.assertEqual(self.b.ears.calls, ["mute", "unmute"])

    def test_stopping_talk_mode_keeps_the_hook(self):
        self.b.ears = Ears()
        self.b._stop_ears()
        self.assertIsNotNone(self.core.SPEAK_HOOK)  # the characters keep working with talk mode off
        self.core.SPEAK_HOOK[0]()
        self.assertTrue(self.b.speaking)


if __name__ == "__main__":
    unittest.main()
