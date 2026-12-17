"""Phase 68 tests: more of what you say is understood by instant rules (no model). Run:  python -m unittest tests.test_speed_rules -v"""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
import avengers_core as core
from team.mishear import fix_misheard


class SpeedRules(unittest.TestCase):
    def names(self, text):
        calls = core.fast_command(fix_misheard(text))
        return calls and [(c[1], str(c[2].get("name") or c[2].get("who")).lower()) for c in calls]

    def test_open_two_things_in_one_sentence(self):
        self.assertEqual(self.names("open instagram and chrome"), [("open_site", "instagram"), ("open_app", "chrome")])
        self.assertEqual(len(core.fast_command("open chrome, notepad and whatsapp")), 3)

    def test_misheard_chrome_and_chat(self):
        self.assertEqual(self.names("Open Instagram and Macroom"), [("open_site", "instagram"), ("open_app", "chrome")])
        self.assertEqual(self.names("Open Licki chart"), [("whatsapp_open_chat", "licki")])

    def test_chart_words_are_left_alone(self):
        self.assertEqual(fix_misheard("open sales chart"), "open sales chart")
        self.assertEqual(fix_misheard("open pie chart"), "open pie chart")

    def test_typing_is_never_split_into_apps(self):
        calls = core.fast_command("type hello and chrome")
        self.assertFalse(calls and any(c[1] == "open_app" for c in calls))


if __name__ == "__main__":
    unittest.main()


class ChatQuestionsSkipTheRouter(unittest.TestCase):
    def test_general_questions_are_chat_without_a_model(self):
        import avengers_core as core
        for q in ("what is the capital of Peru", "who is the president of France", "how many days are in a year"):
            self.assertEqual(core.route(q), ("CHAT", "rule"), q)

    def test_computer_and_live_questions_are_not_swallowed(self):
        import avengers_core as core
        for q in ("what is on my screen", "what is the weather today", "what files are in downloads",
                  "what is my battery", "who won the match today", "what is the latest news"):
            self.assertNotEqual(core.route_by_rules(q), "CHAT", q)
