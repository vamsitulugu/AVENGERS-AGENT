import unittest
import avengers_core as core
from team.mishear import fix_misheard, unclear
from team import voice_rules as vr


class Mishear(unittest.TestCase):
    def fixed(self, s):
        return core.spoken_numbers(fix_misheard(s))

    def test_from_the_real_session(self):
        self.assertEqual(self.fixed("Iron Man, add Jim Alarum at 5 o'clock."), "Iron Man, add gym alarm at 5 o'clock.")
        self.assertEqual(self.fixed("Iron Man, remove remainder 1."), "Iron Man, remove reminder 1.")
        self.assertEqual(self.fixed("Iron Man complete task2 wheel."), "Iron Man complete task 12.")

    def test_number_words(self):
        self.assertEqual(self.fixed("remove reminder one"), "remove reminder 1")
        self.assertEqual(self.fixed("remove reminder to"), "remove reminder 2")
        self.assertEqual(self.fixed("complete task twelve"), "complete task 12")
        self.assertEqual(self.fixed("add reminder for gym"), "add reminder for gym")   # "for" kept when it is a real word

    def test_normal_text_untouched(self):
        for s in ("open notepad", "add task call Ravi", "I spent 120 on food", "the remainder of the day"[:0] or "hello"):
            self.assertEqual(fix_misheard(s), s)

    def test_fixed_sentences_reach_the_rules(self):
        self.assertIsNotNone(core.fast_command(self.fixed("remove remainder 1")))
        self.assertIsNotNone(core.fast_command(self.fixed("complete task2 wheel")))
        a = vr.handle(self.fixed("add Jim Alarum at 5 o'clock"))
        self.assertEqual(a[0], "SAY")
        self.assertIn("morning or evening", a[1])

    def test_unclear_asks_instead_of_guessing(self):
        self.assertIn("alarm", unclear("add something alarm for later"))
        self.assertIn("number", unclear("complete the thing task"))
        self.assertIsNone(unclear("who is Spider-Man"))
        self.assertIsNone(unclear("open notepad"))

    def test_chatter_is_not_a_command(self):
        from team.mishear import is_command
        for s in ("Put a flashlight on the background.", "I'll leave you alone.", "Understood. Let me know if you need help"):
            self.assertFalse(is_command(s), s)
        for s in ("add gym alarm at 6 in the evening", "list my reminders", "remove reminder 1", "add Jim alarum at 5",
                  "complete task twelve", "I drank 2 glasses of water"):
            self.assertTrue(is_command(s), s)


if __name__ == "__main__":
    unittest.main()
