import datetime, shutil, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avengers_core as core
from team import fast_study as fs, study_tools as st

NOW = datetime.datetime(2026, 12, 10, 15, 40)


class TestFast(unittest.TestCase):
    def one(self, text):
        r = fs.study_fast(text)
        return r

    def test_reminder_at_and_relative(self):
        self.assertEqual(fs.parse_reminder("remind me to drink water at 7pm", NOW), ("drink water", "7pm", "once"))
        self.assertEqual(fs.parse_reminder("remind me to stretch in 10 minutes", NOW), ("stretch", "15:50", "once"))
        self.assertEqual(fs.parse_reminder("remind me to rest in 2 hours", NOW), ("rest", "17:40", "once"))
        self.assertEqual(fs.parse_reminder("remind me to revise every day at 6:30am", NOW), ("revise", "6:30am", "daily"))
        self.assertEqual(fs.parse_reminder("every day at 6:30am remind me to revise", NOW), ("revise", "6:30am", "daily"))

    def test_placeholder_or_missing_time_is_refused_not_guessed(self):
        for t in ("remind me to drink water at <a time 2 minutes from now>", "remind me to drink water", "remind me to x at 5"):
            r = self.one(t)
            self.assertEqual(r[0][0], "SAY", t)

    def test_list_remove_quiz_answer(self):
        self.assertEqual(self.one("list reminders"), [("CAPTAIN", "reminder_list", {})])
        self.assertEqual(self.one("Show my reminders")[0][1], "reminder_list")
        self.assertEqual(self.one("remove reminder 2"), [("CAPTAIN", "reminder_remove", {"reminder_id": "2"})])
        self.assertEqual(self.one("quiz me"), [("CAPTAIN", "flashcard_next", {"deck": ""})])
        self.assertEqual(self.one("I got it right"), [("CAPTAIN", "flashcard_answer", {"correct": "yes", "card_id": ""})])
        self.assertEqual(self.one("I got it wrong")[0][2]["correct"], "no")
        self.assertEqual(self.one("the answer was right for card 1")[0][2], {"correct": "yes", "card_id": "1"})
        self.assertEqual(self.one("add a flashcard: what is Ohm's law, V = IR"),
                         [("CAPTAIN", "flashcard_add", {"question": "what is Ohm's law", "answer": "V = IR", "deck": "general"})])
        self.assertIsNone(self.one("yes"))
        self.assertIsNone(self.one("what is the weather"))

    def test_docs_and_compound(self):
        r = self.one("make flashcards from <AIML handout for end sem preparation .pdf> and quiz me")
        self.assertEqual([x[1] for x in r], ["doc_flashcards", "flashcard_next"])
        self.assertEqual(r[0][2]["path"], "AIML handout for end sem preparation.pdf")
        self.assertEqual(r[0][2]["deck"], "aiml handout for end sem preparation")
        self.assertEqual(r[1][2], {"deck": "aiml handout for end sem preparation"})   # quiz the NEW deck, not old cards
        nxt = self.one("part 2")[0]
        self.assertEqual((nxt[1], nxt[2]["part"]), ("doc_flashcards", "2"))
        self.assertEqual(self.one("next part")[0][2]["part"], "3")
        self.assertEqual(self.one("summarize chapter3.pdf part 2")[0][2], {"path": "chapter3.pdf", "part": "2"})

    def test_pasted_lines_and_delete(self):
        r = self.one("make flashcards from notes.pdf and quiz me\npart 2")
        self.assertEqual([x[1] for x in r], ["doc_flashcards", "flashcard_next", "doc_flashcards"])
        self.assertEqual(r[2][2]["part"], "2"); self.assertEqual(r[2][2]["deck"], "notes")
        self.assertIsNone(self.one("quiz me\nwhat is the weather"))
        self.assertEqual(self.one("delete flashcard 3"), [("CAPTAIN", "flashcard_delete", {"card_id": "3"})])
        self.assertEqual(self.one("delete deck AIMLendsem")[0][2], {"deck": "aimlendsem"})

    def test_core_fast_command_uses_rules(self):
        self.assertEqual(core.fast_command("list reminders"), [("CAPTAIN", "reminder_list", {})])
        self.assertEqual(core.fast_command("please quiz me")[0][1], "flashcard_next")


class TestFuzzyFile(unittest.TestCase):
    def test_name_with_spaces_finds_underscore_file(self):
        home = Path(tempfile.mkdtemp())
        old = core.HOME
        core.HOME = home          # search only this temp folder, never the real home (fast, and independent of your files)
        try:
            (home / "Documents").mkdir()
            f = home / "Documents" / "AIML_handout_for_end_sem_preparation.pdf"; f.write_text("x")
            self.assertEqual(st.find_by_name(core, "<AIML handout for end sem preparation .pdf>"), [f])
            self.assertEqual(st.find_by_name(core, "AIML handout for end sem preparation.pdf"), [f])
            self.assertEqual(st.find_by_name(core, "nothing_like_this_xyz.pdf"), [])
        finally:
            core.HOME = old
            shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
