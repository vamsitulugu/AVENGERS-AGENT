import datetime, importlib, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avengers_core as core
from team import life_tools as lt, orchestrator as orch


class Tmp(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self._old = core.DATA_DIR
        core.DATA_DIR = Path(self._d.name)

    def tearDown(self):
        core.DATA_DIR = self._old
        self._d.cleanup()


class TestCalcConvert(unittest.TestCase):
    def test_calc(self):
        self.assertEqual(lt.calc("2+3*4"), "2+3*4 = 14")
        self.assertIn("= 4", lt.calc("sqrt(16)"))
        self.assertIn("= 8", lt.calc("2^3"))
        self.assertTrue(lt.calc("1/0").startswith("ERROR"))

    def test_calc_rejects_code(self):
        for bad in ("__import__('os').system('dir')", "open('x')", "().__class__", "9**9999"):
            self.assertTrue(lt.calc(bad).startswith("ERROR"), bad)

    def test_convert(self):
        self.assertIn("= 1.60934 km", lt.convert_units("1", "mile", "km"))
        self.assertIn("= 212 F", lt.convert_units("100", "c", "f"))
        self.assertTrue(lt.convert_units("1", "kg", "m").startswith("ERROR"))


class TestLife(Tmp):
    def test_flashcards_box_logic(self):
        add, nxt, ans, stats = lt.make_flashcards(core)
        self.assertIn("#1", add("capital of France", "Paris", "geo"))
        self.assertIn("Question: capital of France", nxt())
        self.assertIn("box 2", ans("yes"))
        self.assertEqual(nxt(), "No flashcards due right now.")
        self.assertIn("1 cards", stats())
        self.assertIn("box 1", ans("no", "1"))
        self.assertTrue(ans("yes", "99").startswith("ERROR"))

    def test_exam_and_plan(self):
        add, lst, plan, grade = lt.make_exams(core)
        d = (datetime.date.today() + datetime.timedelta(days=8)).isoformat()
        self.assertIn("8 days", add("Physics", d, "optics, waves"))
        self.assertIn("Physics", lst())
        p = plan("physics", "3")
        self.assertIn("learn optics", p); self.assertIn("revise", p)
        self.assertTrue(add("Bad", "someday").startswith("ERROR"))
        self.assertTrue(plan("chemistry").startswith("ERROR"))

    def test_grade(self):
        grade = lt.make_exams(core)[3]
        self.assertIn("75.20%", grade("quiz 80 20, midterm 72 30"))
        self.assertIn("need 90.0%", grade("quiz 80 20, midterm 80 30", "85"))
        self.assertTrue(grade("quiz 80 120").startswith("ERROR"))
        self.assertTrue(grade("nonsense").startswith("ERROR"))

    def test_expenses_habits_journal(self):
        eadd, esum, hlog, hstat, jadd = lt.make_life(core)
        eadd("120", "food"); eadd("80", "food"); eadd("300", "books")
        s = esum("month")
        self.assertIn("500", s); self.assertIn("food: 200", s)
        self.assertTrue(eadd("abc").startswith("ERROR")); self.assertTrue(eadd("-5").startswith("ERROR"))
        self.assertIn("Streak: 1", hlog("Reading")); self.assertIn("Streak: 1", hlog("reading"))
        self.assertIn("reading: streak 1, done today", hstat())
        self.assertIn("saved", jadd("good day")); self.assertIn("good day", (core.DATA_DIR / "journal.md").read_text(encoding="utf-8"))

    def test_streak(self):
        t = datetime.date.today()
        days = {(t - datetime.timedelta(days=i)).isoformat() for i in (1, 2, 3)}
        self.assertEqual(lt._streak(days), 3)
        self.assertEqual(lt._streak({(t - datetime.timedelta(days=3)).isoformat()}), 0)

    def test_timer_validates(self):
        f = lt.make_timer(core)[0]
        self.assertTrue(f("abc").startswith("ERROR")); self.assertTrue(f("9999").startswith("ERROR"))


class TestInstall(unittest.TestCase):
    def test_tools_registered_and_roles_kept(self):
        for n in lt.SPEC:
            self.assertIn(n, core.TOOLS, n)
        self.assertIn("add_task", core.SPECIALISTS["CAPTAIN"]["tools"])        # old tools kept
        self.assertIn("flashcard_add", core.SPECIALISTS["CAPTAIN"]["tools"])
        self.assertIn("focus_timer", core.SPECIALISTS["SPIDER_MAN"]["tools"])
        self.assertIn("run_powershell", core.SPECIALISTS["IRON_MAN"]["tools"])
        self.assertNotIn("flashcard_add", core.SPECIALISTS["HULK"]["tools"])

    def test_routing(self):
        self.assertEqual(core.route_by_rules("make flashcards for biology"), "CAPTAIN")
        self.assertEqual(core.route_by_rules("when is my next exam"), "CAPTAIN")
        self.assertEqual(core.route_by_rules("start a 25 minute timer"), "SPIDER_MAN")
        self.assertEqual(core.route_by_rules("organize my downloads folder"), "IRON_MAN")   # old rule untouched
        self.assertEqual(core.route_by_rules("research python 3.13"), "BLACK_WIDOW")


class TestReplyIsToolText(unittest.TestCase):
    def test_new_action_tools_skip_the_model_summary(self):
        for n in ("expense_add", "flashcard_add", "exam_add", "focus_timer", "habit_log", "calc"):
            self.assertIn(n, core.SELF_EXPLAINING, n)

    def test_calc_is_not_for_logging(self):
        self.assertIn("ONLY", core.TOOLS["calc"][1]["function"]["description"])
        self.assertIn("never invent", core.SPECIALISTS["CAPTAIN"]["role"])


class TestOrchestrator(Tmp):
    def test_parse_plan(self):
        txt = 'Sure: [{"agent":"black widow","task":"research x"},{"agent":"EVIL","task":"y"},{"agent":"CAPTAIN"},"junk"]'
        self.assertEqual(orch.parse_plan(txt, set(orch.AGENTS)), [{"agent": "BLACK_WIDOW", "task": "research x"}])
        self.assertEqual(orch.parse_plan("no json", set(orch.AGENTS)), [])
        self.assertEqual(len(orch.parse_plan(str([{"agent": "HULK", "task": "t"}] * 9).replace("'", '"'), set(orch.AGENTS))), orch.MAX_STEPS)

    def test_verify(self):
        self.assertFalse(orch.verify_step([], "I did it!")[0])                       # claim without a tool = not verified
        self.assertFalse(orch.verify_step([("x", {}, False, "ERROR: boom")], "done")[0])
        self.assertTrue(orch.verify_step([("x", {}, True, "fine")], "done")[0])

    def _run(self, steps, fake, goal="g"):
        orig = orch.make_plan
        orch.make_plan = lambda c, g: (steps, "test")
        try:
            return orch.run_team(core, goal, [], run=fake)
        finally:
            orch.make_plan = orig

    def test_all_steps_pass_and_report_lists_files(self):
        seen = []

        def fake(label, task, log):
            seen.append(task)
            if label == "IRON_MAN":
                return "ok", [("write_file", {"path": "notes.txt", "content": "x"}, True, "Wrote notes.txt")]
            return "ok", [("research", {}, True, "FOUND 42")]
        ok, rep = self._run([{"agent": "BLACK_WIDOW", "task": "find"}, {"agent": "IRON_MAN", "task": "save"}], fake)
        self.assertTrue(ok)
        self.assertIn("FOUND 42", seen[1])                    # shared context reaches the next agent
        self.assertIn("Files changed: notes.txt", rep)
        self.assertIn("2 done, 0 failed, 0 not run", rep)

    def test_failure_stops_and_is_reported(self):
        calls = []

        def fake(label, task, log):
            calls.append(label)
            return "done", ([("close_app", {}, False, "DENIED by user")] if label == "HULK" else [("x", {}, True, "ok")])
        ok, rep = self._run([{"agent": "CAPTAIN", "task": "a"}, {"agent": "HULK", "task": "b"}, {"agent": "IRON_MAN", "task": "c"}], fake)
        self.assertFalse(ok); self.assertEqual(calls, ["CAPTAIN", "HULK"])
        self.assertIn("1 done, 1 failed, 1 not run", rep); self.assertIn("FAILED", rep)

    def test_users_own_steps_win_over_the_model(self):
        called = []
        orig = core.call_model
        core.call_model = lambda *a, **k: called.append(1) or {"content": "[]"}
        try:
            steps, how = orch.make_plan(core, "add an exam Physics on 2026-12-20 with topics optics, waves, then make a study plan for physics")
        finally:
            core.call_model = orig
        self.assertEqual(how, "your steps"); self.assertEqual(called, [])
        self.assertEqual([s["agent"] for s in steps], ["CAPTAIN", "CAPTAIN"])
        self.assertTrue(steps[0]["task"].startswith("add an exam") and "optics, waves" in steps[0]["task"])
        self.assertEqual(steps[1]["task"], "make a study plan for physics")

    def test_single_goal_falls_back_to_one_step_when_model_fails(self):
        orig = core.call_model
        def boom(*a, **k): raise RuntimeError("down")
        core.call_model = boom
        try:
            steps, how = orch.make_plan(core, "start a timer")
        finally:
            core.call_model = orig
        self.assertEqual((how, len(steps), steps[0]["agent"]), ("single step", 1, "SPIDER_MAN"))

    def test_report_shows_multiline_results(self):
        ok, rep = self._run([{"agent": "CAPTAIN", "task": "plan"}],
                            lambda l, t, g: ("ok", [("study_plan", {}, True, "Plan:\n" + "\n".join(f"Day {i}" for i in range(1, 21)))]))
        self.assertIn("Day 1", rep); self.assertIn("Day 10", rep); self.assertIn("more lines", rep)

    def test_claim_without_tool_fails(self):
        ok, rep = self._run([{"agent": "HULK", "task": "open it"}], lambda l, t, g: ("Opened it!", []))
        self.assertFalse(ok); self.assertIn("no tool ran", rep)

    def test_agent_exception_is_contained(self):
        def boom(l, t, g): raise RuntimeError("x")
        ok, rep = self._run([{"agent": "HULK", "task": "t"}], boom)
        self.assertFalse(ok); self.assertIn("FAILED", rep)


if __name__ == "__main__":
    unittest.main()
