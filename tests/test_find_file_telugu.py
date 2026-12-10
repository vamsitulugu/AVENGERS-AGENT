import unittest

import avengers_core as core
from team import tenglish
from team.mishear import is_command


class FindFileTelugu(unittest.TestCase):
    def test_roman_telugu_question(self):
        self.assertEqual(tenglish.understand("test1 ane file undha naa desktop lo"),
                         "check if there is any file named test1 on my desktop")

    def test_with_hero_name(self):
        self.assertEqual(tenglish.understand("hey avengers test1 ane file undha naa desktop lo"),
                         "Hey Avengers, check if there is any file named test1 on my desktop")

    def test_telugu_letters(self):
        out = tenglish.understand("టెస్ట్1 అనే ఫైల్ ఉందా నా డెస్క్\u200cటాప్ లో")
        self.assertEqual(out, "check if there is any file named test1 on my desktop")

    def test_spoken_number_in_name(self):
        self.assertEqual(core._file_numbers("Is there any test one file on my desktop?"),
                         "Is there any test1 file on my desktop?")
        self.assertEqual(core._file_numbers("check if there is any file named test one"),
                         "check if there is any file named test1")

    def test_english_forms_run_find_files(self):
        for s in ("Is there any test1 file on my desktop?", "check if there is any file named test1 on the desktop",
                  "find test1"):
            calls = core.fast_command(s)
            self.assertEqual(calls[0][1], "find_files", s)
            self.assertEqual(calls[0][2]["pattern"], "test1", s)

    def test_talk_mode_accepts_it(self):
        self.assertTrue(is_command("Is there any test one file on my desktop?"))

    def test_chatter_still_ignored(self):
        self.assertFalse(is_command("hello there how are you"))
        self.assertIsNone(core.fast_command("is there any hope"))

    def test_delete_still_works(self):
        self.assertEqual(tenglish.understand("hey avengers ahh test1 file remove cheyyu"),
                         "Hey Avengers, delete the file test1")

class FindFileTeluguVerbs(unittest.TestCase):
    """Telugu find / show verbs, Telugu-letter spellings, and the open-vs-delete safety rule."""

    def test_find_verbs(self):
        for s in ("naa desktop lo test1 file vethuku", "test1 file chupinchu", "test1 file naku kanipinchatledu"):
            self.assertIn("named test1", tenglish.understand(s), s)

    def test_telugu_letters_find(self):
        self.assertEqual(tenglish.understand("\u0c1f\u0c46\u0c38\u0c4d\u0c1f\u0c4d1 \u0c2b\u0c48\u0c32\u0c4d \u0c35\u0c46\u0c24\u0c41\u0c15\u0c41"),
                         "check if there is any file named test1")

    def test_open_is_never_delete(self):
        self.assertNotIn("delete", tenglish.understand("ee folder open cheyyi") or "")

    def test_delete_still_deletes(self):
        self.assertEqual(tenglish.understand("test1 file remove cheyyu"), "delete the file test1")
        self.assertEqual(tenglish.understand("test1 file teseyyi"), "delete the file test1")

    def test_plain_list_is_not_a_search(self):
        self.assertEqual(tenglish.understand("tasks chupinchu"), "list my tasks")


if __name__ == "__main__":
    unittest.main()
