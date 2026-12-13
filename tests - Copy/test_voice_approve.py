"""Voice approval of low-risk permission questions. The microphone is replaced by a fake listener.
Run:  python -m unittest tests.test_voice_approve -v"""
import unittest
from unittest import mock

import avengers_core as core


class VoiceApprove(unittest.TestCase):
    def setUp(self):
        self.say = mock.patch.object(core, "say", lambda *a, **k: None)
        self.say.start()
        self.asked = []

    def tearDown(self):
        self.say.stop()

    def ask(self, msg, heard):
        return core.voice_confirm(msg, listen=lambda: heard)

    def test_yes_and_no_by_voice_for_low_risk(self):
        click = "Click control 'Save' in window 'Notepad'"
        for yes in ("yes", "Yeah.", "okay please", "go ahead", "approve"):
            self.assertIs(self.ask(click, yes), True, yes)
        for no in ("no", "Nope.", "cancel", "don't", "never mind"):
            self.assertIs(self.ask(click, no), False, no)

    def test_unclear_or_silent_is_never_a_yes(self):
        click = "Click control 'Save' in window 'Notepad'"
        for heard in ("", "maybe", "yes but not the file", "I think so", "uh", "no wait yes"):
            self.assertIsNone(self.ask(click, heard), heard)

    def test_risky_or_unlisted_requests_stay_on_the_keyboard(self):
        for msg in ("Run command in ~:\n    pip install x", "Write 20 characters (OVERWRITE existing file): C:\\a.txt",
                    "Move C:\\a -> C:\\b", "Close ALL windows of chrome (chrome.exe)? Unsaved work may be lost.",
                    "Click control 'Delete' in window 'Photos'\n    Warning: deletes data",
                    "Press ctrl+w in Chrome\n    Warning: closes the current tab or window"):
            heard = []
            self.assertIsNone(core.voice_confirm(msg, listen=lambda: heard.append(1) or "yes"), msg)
            self.assertEqual(heard, [], "must not even listen: " + msg)

    def test_a_broken_microphone_falls_back_to_the_keyboard(self):
        def boom(): raise RuntimeError("no mic")
        self.assertIsNone(core.voice_confirm("Press ctrl+s in Notepad", listen=boom))

    def test_switch_off(self):
        with mock.patch.object(core, "VOICE_APPROVE", False):
            self.assertIsNone(self.ask("Press ctrl+s in Notepad", "yes"))

    def test_confirm_uses_voice_only_in_voice_mode(self):
        with mock.patch.object(core, "VOICE_ON", True), mock.patch.object(core, "CONFIRM_HOOK", None), \
                mock.patch.object(core, "voice_confirm", lambda m: True):
            self.assertTrue(core.confirm("Press ctrl+s in Notepad"))
        with mock.patch.object(core, "VOICE_ON", False), mock.patch.object(core, "CONFIRM_HOOK", None), \
                mock.patch("builtins.input", lambda *a: "n"), mock.patch.object(core, "voice_confirm", lambda m: True):
            self.assertFalse(core.confirm("Press ctrl+s in Notepad"))   # not in voice mode: keyboard, voice_confirm never asked


if __name__ == "__main__":
    unittest.main()
