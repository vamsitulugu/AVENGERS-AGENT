"""Tests for "learn this ... done, call it NAME ... do NAME". Tools, the clock and the sleeping are FAKES: nothing real is touched.
Run:  python -m unittest tests.test_teach -v"""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
from team import teach as th


class FakeCore:
    def __init__(self):
        self.DATA_DIR = Path(tempfile.mkdtemp())
        self.TOOLS = {n: None for n in th.TEACHABLE}
        self.SPECIALISTS = {"CAPTAIN": {"tools": []}}
        self.SELF_EXPLAINING, self.DISPLAY_TOOLS, self.BRAIN_GROUPS, self.BRAIN_KEYWORDS = set(), set(), {}, {}
        self.ran, self.asked, self.approve, self.cancel = [], [], True, False
        self.fail_on = None

    def execute_tool(self, label, name, args, rule=False):
        self.ran.append((label, name, dict(args), rule))
        if self.fail_on and name == self.fail_on:
            return "ERROR: I see no button called \"x\".", False
        return f"OK {name}", True

    def confirm(self, message):
        self.asked.append(message)
        return self.approve

    def cancelled(self):
        return self.cancel

    def _tool(self, *a):
        return {}


def make():
    core = FakeCore()
    sleeps = []
    t = th.Teacher(core, sleep=sleeps.append, stopped=lambda: False)
    th.TEACHER = t
    return t, core, sleeps


def teach(t, steps, name="attendance"):
    t.start()
    for lab, tool, args in steps:
        t.record(lab, tool, args, "ok", True)
    return t.save(name)


STEPS = [("HULK", "open_site", {"name": "college portal"}), ("HULK", "click_named", {"name": "Attendance"}),
         ("HULK", "click_named", {"name": "Mark present"})]


class LearnTests(unittest.TestCase):
    def test_full_lesson_and_replay(self):
        t, core, sleeps = make()
        self.assertIn("I am learning", t.start())
        for s in STEPS:
            self.assertTrue(t.record(*s[:2], s[2], "ok", True))
        out = t.save("Attendance")
        self.assertIn("Learned 'attendance': 3 steps", out)
        self.assertFalse(t.learning)
        reply = t.run("attendance")
        self.assertIn("Done, boss. Ran 'attendance': 3 steps", reply)
        self.assertEqual([(r[0], r[1], r[3]) for r in core.ran], [("HULK", "open_site", True), ("HULK", "click_named", True), ("HULK", "click_named", True)])
        self.assertEqual(core.ran[1][2], {"name": "Attendance"})
        self.assertEqual(sleeps, [th.SETTLE["open_site"], th.SETTLE["click_named"], th.SETTLE["click_named"]])
        self.assertIn("open the site college portal", core.asked[0])       # one question, lists every step

    def test_only_working_teachable_steps_are_kept(self):
        t, core, _ = make()
        t.start()
        self.assertFalse(t.record("HULK", "click_named", {"name": "x"}, "ERROR", False))      # failed
        self.assertFalse(t.record("HULK", "run_powershell", {"command": "dir"}, "ok", True))   # not teachable
        self.assertFalse(t.record("HULK", "window_look", {}, "ok", True))
        self.assertFalse(t.record("HULK", "click_named", {"name": 5}, "ok", True))             # odd arguments
        self.assertEqual(t.steps, [])

    def test_nothing_is_recorded_when_not_learning(self):
        t, core, _ = make()
        self.assertFalse(t.record("HULK", "open_app", {"name": "notepad"}, "ok", True))

    def test_background_mission_steps_are_not_recorded(self):
        core = FakeCore()
        t = th.Teacher(core, in_mission=lambda: True)
        t.start()
        self.assertFalse(t.record("HULK", "open_app", {"name": "notepad"}, "ok", True))

    def test_undo_show_cancel(self):
        t, core, _ = make()
        self.assertIn("not learning", t.undo())
        t.start()
        self.assertIn("no step to undo", t.undo())
        t.record("HULK", "open_app", {"name": "notepad"}, "ok", True)
        t.record("HULK", "click_named", {"name": "File"}, "ok", True)
        self.assertIn("2 steps", t.show())
        self.assertIn('Forgot the last step (click "File")', t.undo())
        self.assertEqual(len(t.steps), 1)
        self.assertIn("threw that lesson away", t.cancel())
        self.assertFalse(t.learning)

    def test_save_problems(self):
        t, core, _ = make()
        self.assertIn("not learning", t.save("x y"))
        t.start()
        self.assertIn("no steps", t.save("attendance"))
        t.record("HULK", "open_app", {"name": "notepad"}, "ok", True)
        for bad in ("a", "missions", "12345", "x" * 50):
            self.assertTrue(t.save(bad).startswith("ERROR"), bad)
        self.assertTrue(t.learning)                    # a refused name keeps the lesson

    def test_name_of_an_existing_routine_is_refused(self):
        t, core, _ = make()
        t.start()
        t.record("HULK", "open_app", {"name": "notepad"}, "ok", True)
        self.assertTrue(t.save("study setup").startswith("ERROR"))

    def test_same_name_replaces(self):
        t, core, _ = make()
        teach(t, STEPS)
        self.assertIn("replacing the old one", teach(t, STEPS[:1]))
        self.assertEqual(len(t.tasks()["attendance"]["steps"]), 1)

    def test_step_limit(self):
        t, core, _ = make()
        t.start()
        for i in range(th.MAX_STEPS + 5):
            t.record("HULK", "open_app", {"name": f"a{i}"}, "ok", True)
        self.assertEqual(len(t.steps), th.MAX_STEPS)

    def test_unfinished_lesson_expires(self):
        core = FakeCore()
        now = [1000.0]
        t = th.Teacher(core, clock=lambda: now[0])
        t.start()
        t.record("HULK", "open_app", {"name": "notepad"}, "ok", True)
        now[0] += th.LEARN_TIMEOUT + 1
        self.assertFalse(t.record("HULK", "open_app", {"name": "chrome"}, "ok", True))
        self.assertFalse(t.learning)


class ReplayTests(unittest.TestCase):
    def test_denied_runs_nothing(self):
        t, core, _ = make()
        teach(t, STEPS)
        core.approve = False
        self.assertTrue(t.run("attendance").startswith("DENIED"))
        self.assertEqual(core.ran, [])
        self.assertFalse(t.replaying)

    def test_stops_at_the_first_failed_step_and_says_which(self):
        t, core, _ = make()
        teach(t, STEPS)
        core.fail_on = "click_named"
        out = t.run("attendance")
        self.assertIn("stopped at step 2 of 3", out)
        self.assertIn('click "Attendance"', out)
        self.assertEqual(len(core.ran), 2)
        self.assertFalse(t.replaying)

    def test_cancel_and_emergency_stop(self):
        t, core, _ = make()
        teach(t, STEPS)
        core.cancel = True
        self.assertIn("I did 0 of 3", t.run("attendance"))
        core.cancel = False
        t._stopped_fn = lambda: True
        self.assertTrue(t.run("attendance").startswith("BLOCKED"))
        self.assertEqual(core.ran, [])

    def test_unknown_name_and_tampered_file(self):
        t, core, _ = make()
        self.assertIn("have not learned", t.run("nothing"))
        teach(t, STEPS)
        d = t.tasks()
        d["attendance"]["steps"].append({"who": "HULK", "tool": "run_powershell", "args": {"command": "format c:"}})
        t._store(d)
        self.assertIn("not allowed", t.run("attendance"))
        self.assertEqual(core.ran, [])

    def test_replay_is_not_recorded_into_a_new_lesson(self):
        t, core, _ = make()
        teach(t, STEPS)
        t.start()
        self.assertIn("learning right now", t.run("attendance"))

    def test_list_and_forget(self):
        t, core, _ = make()
        self.assertIn("not learned any", t.list())
        teach(t, STEPS)
        self.assertIn("attendance (3 steps)", t.list())
        self.assertEqual(t.forget("the attendance"), "Forgot 'attendance'.")
        self.assertTrue(t.forget("attendance").startswith("ERROR"))


class PhraseTests(unittest.TestCase):
    def test_start_phrases(self):
        make()
        for s in ("learn this", "Learn this.", "watch me", "let me teach you something", "start learning", "please learn this"):
            self.assertEqual(th.teach_fast(s)[1], "learn_start", s)

    def test_finish_phrases_only_while_learning(self):
        t, *_ = make()
        for s in ("done, call it attendance", "call it attendance", "save it as attendance"):
            self.assertIsNone(th.teach_fast(s), s)
        t.start()
        for s, n in (("done, call it attendance", "attendance"), ("Okay done. Call it mark attendance", "mark attendance"),
                     ("save it as attendance", "attendance"), ("that's it, call it gym", "gym")):
            self.assertEqual(th.teach_fast(s), ("CAPTAIN", "learn_save", {"name": n}), s)
        self.assertEqual(th.teach_fast("done")[2], {"name": ""})
        self.assertEqual(th.teach_fast("cancel learning")[1], "learn_cancel")
        self.assertEqual(th.teach_fast("undo that step")[1], "learn_undo")
        self.assertEqual(th.teach_fast("what have you learned so far")[1], "learn_show")

    def test_run_only_when_the_task_exists(self):
        t, core, _ = make()
        self.assertIsNone(th.teach_fast("do attendance"))
        self.assertIsNone(th.teach_fast("do my homework"))
        teach(t, STEPS)
        for s in ("do attendance", "run attendance", "do my attendance", "repeat the attendance task", "please do attendance again"):
            call = th.teach_fast(s)
            self.assertEqual(call[1], "learn_run", s)
            self.assertEqual(th.norm(call[2]["name"]), "attendance", s)
        self.assertIsNone(th.teach_fast("open notepad"))
        self.assertIsNone(th.teach_fast("do something else"))

    def test_list_and_forget_phrases(self):
        t, core, _ = make()
        self.assertEqual(th.teach_fast("what have you learned")[1], "learn_list")
        self.assertIsNone(th.teach_fast("forget the attendance lesson"))        # nothing learned by that name
        teach(t, STEPS)
        self.assertEqual(th.teach_fast("forget the attendance lesson")[1], "learn_forget")
        self.assertEqual(th.teach_fast("forget what you learned about attendance")[1], "learn_forget")
        self.assertIsNone(th.teach_fast("forget the milk"))                      # Captain's memory rule keeps that one


class InstallTests(unittest.TestCase):
    def test_install_wraps_once_and_records_real_tool_calls(self):
        core = FakeCore()
        th.TEACHER = None
        th.install(core)
        th.install(core)
        wrapped = core.execute_tool
        self.assertTrue(getattr(wrapped, "_teach_wrapped", False))
        for n in th.SPEC:
            self.assertIn(n, core.TOOLS)
        th.learn_start()
        core.execute_tool("HULK", "open_site", {"name": "college portal"})
        core.fail_on = "click_named"
        core.execute_tool("HULK", "click_named", {"name": "nope"})
        self.assertEqual([s["tool"] for s in th.TEACHER.steps], ["open_site"])

    def test_tool_wrappers_ask_for_a_name(self):
        make()
        self.assertIn("Say the name", th.learn_save(""))


class RealCoreTests(unittest.TestCase):
    def test_core_routes_and_registers(self):
        import avengers_core as core
        self.assertIn("learn_run", core.TOOLS)
        calls = core.fast_command("learn this")
        self.assertEqual((calls[0][1]), "learn_start")
        self.assertNotEqual((core.fast_command("do attendance") or [("", "")])[0][1], "learn_run")
        self.assertTrue(getattr(core.execute_tool, "_teach_wrapped", False))


if __name__ == "__main__":
    unittest.main()
