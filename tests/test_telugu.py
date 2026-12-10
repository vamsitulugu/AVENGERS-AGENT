import unittest
from unittest import mock
from team import telugu as te


class Roman(unittest.TestCase):
    def test_everyday_words(self):
        for tel, roman in (("నమస్కారం", "namaskaram"), ("అలారం", "alaram"), ("పెట్టు", "pettu"), ("నేను", "nenu"),
                           ("సరే", "sare"), ("ఐదు", "aidu"), ("చేయి", "cheyi"), ("గంటలకు", "gantalaku")):
            self.assertEqual(te.romanize(tel), roman, tel)

    def test_english_and_digits_are_kept(self):
        self.assertEqual(te.romanize("gym అలారం 6 ౭"), "gym alaram 6 7")

    def test_detects_telugu(self):
        self.assertTrue(te.has_telugu("హల్క్"))
        self.assertFalse(te.has_telugu("open notepad"))


class Understand(unittest.TestCase):
    def test_english_passes_through_untouched(self):
        with mock.patch.object(te, "_translate", side_effect=AssertionError("no network for English")):
            self.assertEqual(te.to_english_command("Iron Man, list my reminders"), "Iron Man, list my reminders")

    def test_names_and_greetings(self):
        self.assertEqual(te.to_english_command("హే అవెంజర్స్"), "hey Avengers")
        self.assertEqual(te.to_english_command("హల్క్"), "Hulk")
        self.assertEqual(te.to_english_command("ఐరన్ మ్యాన్"), "Iron Man")

    def test_alarm_command_keeps_name_numbers_and_loanwords(self):
        seen = []

        def fake(text, sl, tl):
            seen.append((text, sl, tl))
            return "set gym alarm at 6 in the evening"
        with mock.patch.object(te, "_translate", fake):
            out = te.to_english_command("ఐరన్ మ్యాన్, జిమ్ అలారం ఆరింటికి సాయంత్రం పెట్టు")
        self.assertEqual(out, "Iron Man, set gym alarm at 6 in the evening")
        self.assertEqual(seen[0][1:], ("te", "en"))
        self.assertIn("gym alarm at 6 in the evening", seen[0][0])   # only the glue words reach the translator

    def test_numbers_and_oclock(self):
        t = te.apply_lexicon("రిమైండర్ రెండు తీసేయ్")
        self.assertIn("reminder 2", t)
        self.assertIn("5 o'clock", te.apply_lexicon("ఐదు గంటలకు"))

    def test_translation_failure_still_returns_something(self):
        with mock.patch.object(te, "_translate", return_value=None):
            self.assertIn("alarm", te.to_english_command("అలారం పెట్టు"))


class Confirm(unittest.TestCase):
    def test_yes_remove_needs_both(self):
        self.assertEqual(te.confirm_word("అవును తీసేయ్"), "yes, remove it")
        self.assertEqual(te.confirm_word("సరే డిలీట్ చేయి"), "yes, remove it")
        self.assertEqual(te.confirm_word("అవును"), "yes")        # a bare yes never removes anything
        self.assertEqual(te.confirm_word("వద్దు"), "no")
        self.assertEqual(te.confirm_word("వద్దు తీసేయ్"), "no")   # a no always wins
        self.assertIsNone(te.confirm_word("అలారం పెట్టు"))

    def test_spoken_yes_remove_becomes_the_english_confirmation(self):
        self.assertEqual(te.to_english_command("అవును తీసేయ్"), "yes, remove it")


class Reply(unittest.TestCase):
    def setUp(self):
        te._RENDER_CACHE.clear()

    def test_loanwords_stay_english_on_screen_and_telugu_in_voice(self):
        def fake(text, sl, tl):
            self.assertEqual((sl, tl), ("en", "te"))
            self.assertNotIn("reminder", text)          # protected from the translator
            return "సరే ZZ1ZZ, ZZ0ZZ సెట్ అయింది"
        with mock.patch.object(te, "_translate", fake):
            roman, voice = te.render("Boss, reminder set")
        self.assertIn("reminder", roman)
        self.assertIn("boss", roman)
        self.assertIn("రిమైండర్", voice)
        self.assertNotIn("ZZ", roman + voice)

    def test_mangled_marker_falls_back_to_plain_translation(self):
        calls = []

        def fake(text, sl, tl):
            calls.append(text)
            return "మార్కర్ పోయింది" if "ZZ" in text else "రిమైండర్ సెట్ అయింది"
        with mock.patch.object(te, "_translate", fake):
            roman, voice = te.render("reminder set")
        self.assertEqual(len(calls), 2)
        self.assertEqual(voice, "రిమైండర్ సెట్ అయింది")
        self.assertTrue(roman)

    def test_no_internet_gives_nothing(self):
        with mock.patch.object(te, "_translate", return_value=None):
            self.assertEqual(te.render("hello there"), (None, None))


class Hearing(unittest.TestCase):
    def test_falls_back_to_whisper_when_google_is_down(self):
        with mock.patch.object(te, "_google_stt", side_effect=OSError("offline")), \
                mock.patch.object(te, "_whisper_stt", return_value="హల్క్") as w:
            self.assertEqual(te.hear([0.0]), "హల్క్")
            w.assert_called_once()

    def test_google_only_mode_does_not_use_whisper(self):
        with mock.patch.dict("os.environ", {"AVENGERS_TELUGU_STT": "google"}), \
                mock.patch.object(te, "_google_stt", side_effect=OSError("offline")), \
                mock.patch.object(te, "_whisper_stt", side_effect=AssertionError("must not run")):
            self.assertEqual(te.hear([0.0]), "")

    def test_unclear_speech_is_not_retried_offline(self):
        with mock.patch.object(te, "_google_stt", return_value=""), \
                mock.patch.object(te, "_whisper_stt", side_effect=AssertionError("must not run")):
            self.assertEqual(te.hear([0.0]), "")


if __name__ == "__main__":
    unittest.main()
