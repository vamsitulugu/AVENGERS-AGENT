import datetime, shutil, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avengers_core as core
from team import fast_study as fs, daily_tools as dt, life_tools as lt


class Base(unittest.TestCase):
    def setUp(self):
        core.REMINDER_THREAD = False
        self._d = tempfile.TemporaryDirectory(); self._old = core.DATA_DIR; core.DATA_DIR = Path(self._d.name)
    def tearDown(self):
        core.DATA_DIR = self._old; self._d.cleanup()
    def run_cmd(self, text):
        out = []
        for label, name, args in fs.study_fast(text):
            self.assertNotEqual(label, "SAY", text)
            out.append(core.TOOLS[name][0](**args))
        return "\n".join(out)


class TestRules(unittest.TestCase):
    def one(self, t):
        r = fs.study_fast(t); return r[0] if r else None
    def test_routing(self):
        cases = {
            "set morning routine: wake up, exercise, breakfast": ("routine_set", {"routine": "morning", "items": "wake up, exercise, breakfast"}),
            "show my morning routine": ("routine_show", {"routine": "morning"}),
            "show routines": ("routine_show", {"routine": ""}),
            "done exercise": ("routine_tick", {"item": "exercise", "routine": ""}),
            "I did breakfast in my morning routine": ("routine_tick", {"item": "breakfast", "routine": "morning"}),
            "add milk, eggs to my shopping list": ("list_add", {"list_name": "shopping", "items": "milk, eggs"}),
            "show shopping list": ("list_show", {"list_name": "shopping"}),
            "what's on my packing list": ("list_show", {"list_name": "packing"}),
            "show my lists": ("list_show", {}),
            "remove milk from shopping list": ("list_remove", {"list_name": "shopping", "item": "milk"}),
            "clear shopping list": ("list_clear", {"list_name": "shopping"}),
            "I drank water": ("water_log", {"glasses": "1"}),
            "drank 2 glasses of water": ("water_log", {"glasses": "2"}),
            "drank a glass of water": ("water_log", {"glasses": "1"}),
            "log water 3": ("water_log", {"glasses": "3"}),
            "how much water today": ("water_today", {}),
            "set water goal 10": ("water_goal", {"glasses": "10"}),
            "I slept 7 hours": ("sleep_log", {"hours": "7"}),
            "slept 6.5": ("sleep_log", {"hours": "6.5"}),
            "show my sleep": ("sleep_summary", {}),
            "add medicine vitamin D at 8am": ("med_add", {"name": "vitamin D", "time": "8am"}),
            "I took vitamin D": ("med_taken", {"name": "vitamin d"}),
            "show medicines": ("med_today", {}),
            "I spent 120 on food": ("expense_add", {"amount": "120", "category": "food"}),
            "spent rs 1,500 for books": ("expense_add", {"amount": "1500", "category": "books"}),
            "show my expenses this month": ("expense_summary", {"period": "month"}),
            "expenses today": ("expense_summary", {"period": "today"}),
            "good morning": ("daily_briefing", {}),
            "brief me": ("daily_briefing", {}),
        }
        for text, (tool, args) in cases.items():
            r = self.one(text)
            self.assertIsNotNone(r, text); self.assertEqual((r[1], r[2]), (tool, args), text)

    def test_things_that_must_not_be_hijacked(self):
        for t in ("add a task to my list", "add buy milk to my task list", "mark task 3 done", "done task 2", "I took a break",
                  "write a poem about water", "what is the weather", "delete flashcard 3", "list reminders", "clear reminders list",
                  "done", "remove reminder 2"):
            r = self.one(t)
            self.assertTrue(r is None or r[1] in ("reminder_list", "flashcard_delete", "reminder_remove"), (t, r))

    def test_study_rules_still_work(self):
        self.assertEqual(self.one("quiz me")[1], "flashcard_next")
        self.assertEqual(self.one("I got it right")[1], "flashcard_answer")


class TestTools(Base):
    def test_routine_flow_and_streak(self):
        self.run_cmd("set morning routine: wake up, exercise, breakfast")
        self.assertIn("0/3", self.run_cmd("show my morning routine"))
        self.assertIn("2 left", self.run_cmd("done exercise"))
        self.assertTrue(self.run_cmd("tick exercise").startswith("Ticked"))     # ticking twice is harmless
        self.run_cmd("done wake up")
        out = self.run_cmd("done breakfast")
        self.assertIn("complete, streak 1", out)
        self.assertIn("3/3", self.run_cmd("show routines"))
        self.assertTrue(core.TOOLS["routine_tick"][0]("dancing").startswith("ERROR"))
        y = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        log = lt._load(core, "routine_log.json", {}); log[y] = {"morning": ["wake up", "exercise", "breakfast"]}; lt._save(core, "routine_log.json", log)
        self.assertIn("streak 2", self.run_cmd("show my morning routine"))

    def test_streak_helper(self):
        t = datetime.date(2026, 12, 10)
        days = {(t - datetime.timedelta(days=i)).isoformat() for i in (1, 2, 3)}   # today not done yet: streak still alive
        self.assertEqual(dt.streak_of(days, t), 3)
        self.assertEqual(dt.streak_of({(t - datetime.timedelta(days=3)).isoformat()}, t), 0)

    def test_lists(self):
        self.assertIn("Added 2", self.run_cmd("add milk, eggs to my shopping list"))
        self.assertIn("1 already there", self.run_cmd("add Milk and bread to shopping list"))
        out = self.run_cmd("show shopping list"); self.assertIn("- bread", out); self.assertIn("(3)", out)
        self.assertIn("Removed 1", self.run_cmd("remove milk from shopping list"))
        self.assertIn("shopping (2)", self.run_cmd("show my lists"))
        self.assertTrue(self.run_cmd("clear shopping list").startswith("Cleared"))
        self.assertTrue(core.TOOLS["list_show"][0]("nothing").startswith("ERROR"))

    def test_water_and_sleep(self):
        self.assertIn("1 of 8", self.run_cmd("I drank water"))
        self.assertIn("3 of 8", self.run_cmd("drank 2 glasses of water"))
        self.run_cmd("set water goal 3"); self.assertIn("Goal reached", self.run_cmd("how much water today"))
        self.assertTrue(core.TOOLS["water_log"][0]("99").startswith("ERROR"))
        self.assertIn("7 hours", self.run_cmd("I slept 7 hours")); self.assertIn("average 7.0", self.run_cmd("show my sleep"))
        self.assertTrue(core.TOOLS["sleep_log"][0]("30").startswith("ERROR"))

    def test_medicine_makes_a_real_daily_reminder(self):
        out = self.run_cmd("add medicine vitamin D at 8am"); self.assertIn("08:00", out)
        self.assertIn("take vitamin d", core.TOOLS["reminder_list"][0]())
        self.assertIn("[ ] vitamin d", self.run_cmd("show medicines"))
        self.assertIn("taken today", self.run_cmd("I took vitamin D"))
        self.assertIn("[x] vitamin d", self.run_cmd("show medicines"))
        self.assertTrue(self.run_cmd("I took magic beans").startswith("ERROR"))
        self.assertIn("Removed", self.run_cmd("remove medicine vitamin d"))
        self.assertEqual(core.TOOLS["reminder_list"][0](), "No reminders.")
        self.assertTrue(core.TOOLS["med_add"][0]("x", "soonish").startswith("ERROR"))

    def test_expenses_by_rule(self):
        self.assertIn("Logged 120 under 'food'", self.run_cmd("I spent 120 on food"))
        self.assertIn("120", self.run_cmd("show my expenses this month"))

    def test_briefing_pulls_everything(self):
        core.TOOLS["add_task"][0]("buy milk")
        self.run_cmd("remind me to rest in 30 minutes")
        self.run_cmd("set night routine: brush teeth, sleep"); self.run_cmd("drank 2 glasses of water")
        b = self.run_cmd("good morning")
        for want in ("Briefing for", "Tasks open: 1", "buy milk", "rest", "night 0/2", "Water: 2 of 8", "Spending today: nothing"):
            self.assertIn(want, b)


if __name__ == "__main__":
    unittest.main()
