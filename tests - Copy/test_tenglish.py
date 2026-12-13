import time
import unittest
from unittest import mock

from team import telugu as te
from team import tenglish as tg


class Understand(unittest.TestCase):
    def setUp(self):
        tg.PENDING["alarm"] = None

    def test_the_way_boss_really_talks(self):
        for said, cmd in (
                ("hey avengers ahh test1 file remove cheyyu", "Hey Avengers, delete the file test1"),
                ("hey hulk nenu evening gym ki vellali ani anukuntunanu so koncham alarm pettu",
                 "Hulk, add gym alarm in the evening"),
                ("hey peater naa reminders anni cheepuu", "Spider-Man, list my reminders"),
                ("iron man task 12 complete cheyyi", "Iron Man, complete task 12"),
                ("hulk notepad open cheyyi", "Hulk, open notepad"),
                ("reminder 2 teseyyi", "remove reminder 2"),
                ("naa tasks chupinchu", "list my tasks"),
                ("hey avengers time enti", "Hey Avengers, what time is it"),
                ("hulk aarintiki udayam alarm pettu", "Hulk, add alarm at 6 in the morning")):
            self.assertEqual(tg.understand(said), cmd, said)

    def test_telugu_letters_too(self):
        self.assertEqual(tg.understand("హే హల్క్ జిమ్ అలారం సాయంత్రం ఆరింటికి పెట్టు"), "Hulk, add gym alarm at 6 in the evening")

    def test_plain_english_is_never_touched(self):
        for s in ("Iron Man, list my reminders", "hey avengers", "open notepad", "delete the file test1"):
            self.assertFalse(tg.is_tenglish(s), s)
        self.assertTrue(tg.is_tenglish("test1 file remove cheyyu"))

    def test_no_always_wins_and_yes_alone_never_deletes(self):
        self.assertEqual(tg.understand("vaddu"), "no")
        self.assertEqual(tg.understand("file delete cheyyaddu"), "no")
        self.assertEqual(tg.understand("avunu remove cheyyi"), "yes, remove it")
        self.assertEqual(tg.understand("avunu"), "yes")

    def test_alarm_without_time_waits_for_the_time(self):
        self.assertEqual(tg.understand("gym alarm pettu"), "add gym alarm")
        self.assertIsNotNone(tg.PENDING["alarm"])
        self.assertEqual(tg.understand("6 gantalaku sayantram"), "add gym alarm at 6 in the evening")
        self.assertIsNone(tg.PENDING["alarm"])

    def test_old_pending_alarm_expires(self):
        tg.understand("alarm pettu")
        tg.PENDING["alarm"]["time"] = time.time() - 120
        self.assertIsNone(tg.understand("6 gantalaku"))

    def test_morning_or_evening_answer(self):
        self.assertEqual(tg.understand("sayantram"), "in the evening")
        self.assertEqual(tg.understand("udayam"), "in the morning")

    def test_unknown_extra_request_is_not_dropped(self):
        self.assertIsNone(tg.understand("hulk naa mother ki phone chesi cheppu birthday wishes"))


class Reply(unittest.TestCase):
    def test_greeting_and_question(self):
        roman, voice = tg.reply("Hi boss, this is Iron Man. What can we do for you, boss?")
        self.assertEqual(roman, "Haa boss, nenu Iron Man ni. Cheppandi boss, memu mee kosam em cheyyali?")
        self.assertIn("ఐరన్ మ్యాన్", voice)
        self.assertFalse(te.has_telugu(roman))

    def test_on_it_says_wait(self):
        self.assertIn("koncham wait cheyyandi", tg.reply("Hey boss! On it.")[0].lower())

    def test_delete_question(self):
        roman, voice = tg.reply("Boss, is it okay to remove the file test1?")
        self.assertIn("'yes remove' ani cheppandi", roman)
        self.assertIn("test1", voice)

    def test_reminder_time_spoken_naturally_and_side_note_silent(self):
        roman, voice = tg.reply("Reminder #4 set: 'gym' today at 18:00. (Keep AVENGERS open so I can notify you.)")
        self.assertIn("18:00", roman)
        self.assertIn("avengers open lo unchandi", roman)
        self.assertIn("సాయంత్రం 6", voice)
        self.assertNotIn("అవెంజర్స్", voice)

    def test_asking_for_time_and_name_only(self):
        self.assertTrue(tg.reply("What time, boss? Say: 6 in the evening.")[0].startswith("Ye time ki"))
        self.assertIn("Hulk ikkade", tg.reply("Hulk here. What do you need?")[0])

    def test_unknown_line_goes_to_the_translator(self):
        self.assertIsNone(tg.reply("The capital of France is Paris."))
        self.assertIsNone(tg.reply(""))

    def test_roman_to_telugu(self):
        self.assertEqual(tg.roman_to_telugu("koncham wait cheyyandi"), "కొంచం వెయిట్ చెయ్యండి")
        self.assertEqual(tg.roman_to_telugu("sare boss"), "సరే బాస్")


class Core(unittest.TestCase):
    def setUp(self):
        tg.PENDING["alarm"] = None

    def test_core_understands_tenglish_and_leaves_english(self):
        import avengers_core as core
        with mock.patch.object(te, "_translate", side_effect=AssertionError("no network")):
            self.assertEqual(core.understand_tenglish("test1 file remove cheyyu"), "delete the file test1")
            self.assertEqual(core.understand_tenglish("open notepad"), "open notepad")

    def test_alarm_without_time_asks(self):
        import avengers_core as core
        core.understand_tenglish("gym alarm pettu")
        self.assertTrue(core._alarm_needs_time("add gym alarm"))
        self.assertFalse(core._alarm_needs_time("add gym alarm at 6"))

    def test_telugu_line_prefers_handwritten_tenglish(self):
        import avengers_core as core
        with mock.patch.object(te, "_translate", side_effect=AssertionError("no network")):
            roman, voice = core.telugu_line("Okay boss, I kept it.")
        self.assertEqual(roman, "Sare boss, alaane unchesaanu.")

    def test_unknown_line_falls_back_to_google(self):
        import avengers_core as core
        with mock.patch.object(te, "render", return_value=("x", "y")) as r:
            self.assertEqual(core.telugu_line("The capital of France is Paris."), ("x", "y"))
        r.assert_called_once()

    def test_mic_is_muted_while_a_hero_speaks(self):
        import avengers_core as core
        import avengers_voice
        events = []
        core.SPEAK_HOOK = (lambda: events.append("mute"), lambda: events.append("unmute"))
        try:
            with mock.patch.object(avengers_voice, "speak_as", lambda *a, **k: events.append("speak")):
                core.say("HULK", "Hulk ready.")
        finally:
            core.SPEAK_HOOK = None
        self.assertEqual(events, ["mute", "speak", "unmute"])


if __name__ == "__main__":
    unittest.main()
