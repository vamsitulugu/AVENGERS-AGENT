"""Routines tests: one phrase runs several steps. Runs anywhere (Windows parts are faked).
Run:  python -m unittest tests.test_routines -v"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
import avengers_core as core
from team import routines as rt


class RoutineBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._env, os.environ["AVENGERS_DATA"] = os.environ.get("AVENGERS_DATA"), str(self.tmp)
        self.asked, self.answer, self.ran = [], True, []
        self._hook, core.CONFIRM_HOOK = core.CONFIRM_HOOK, lambda m: (self.asked.append(m), self.answer)[1]
        self._exec = core.execute_tool
        core.execute_tool = lambda label, name, args, rule=False: (self.ran.append((label, name, dict(args))), ("ok " + name, True))[1]
        self.wins = [{"hwnd": 1, "title": "Untitled - Notepad", "proc": "notepad"}, {"hwnd": 2, "title": "AVENGERS LAB", "proc": "chrome"},
                     {"hwnd": 3, "title": "Docs - Google Chrome", "proc": "chrome"}, {"hwnd": 4, "title": "Program Manager", "proc": "explorer"}]
        self.closed = []
        self.tools = dict(zip(rt.ORDER, rt.make_tools(
            core, windows_fn=lambda: list(self.wins), closer=lambda h: (self.closed.append(h), self._gone(h)),
            sleep=lambda s: None, stopped=lambda: False)))

    def _gone(self, h):
        self.wins = [w for w in self.wins if w["hwnd"] != h]

    def tearDown(self):
        core.CONFIRM_HOOK, core.execute_tool = self._hook, self._exec
        os.environ["AVENGERS_DATA"] = self._env
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestParsing(RoutineBase):
    def test_plain_words_become_steps(self):
        s = rt.parse_steps("open chrome, notepad and set volume to 30, then a 25 minute timer for revision", core)
        self.assertEqual([(x["tool"], x["args"]) for x in s], [
            ("open_app", {"name": "chrome"}), ("open_app", {"name": "notepad"}), ("volume_set", {"percent": "30"}),
            ("focus_timer", {"minutes": "25", "label": "Revision"})])

    def test_sites_folders_close_mute_theme(self):
        s = rt.parse_steps("open youtube, close notepad, mute, dark mode, close everything", core)
        self.assertEqual([x["tool"] for x in s], ["open_site", "close_target", "volume_set", "pc_do", "close_everything"])

    def test_unknown_step_is_refused_not_guessed(self):
        with self.assertRaises(ValueError):
            rt.parse_steps("open chrome, make me a sandwich", core)
        with self.assertRaises(ValueError):
            rt.parse_steps("volume 300", core)

    def test_dangerous_steps_cannot_be_saved(self):
        for bad in ("run powershell Remove-Item", "shut down the laptop", "delete my downloads folder"):
            with self.assertRaises(ValueError):
                rt.parse_steps(bad, core)
        self.assertFalse(rt._valid({"tool": "run_powershell", "args": {"command": "x"}}))
        self.assertFalse(rt._valid({"tool": "power_do", "args": {"action": "shutdown"}}))
        self.assertFalse(rt._valid({"tool": "pc_do", "args": {"action": "empty_recycle_bin"}}))


class TestPhrases(RoutineBase):
    def call(self, text):
        return rt.routines_fast(text)

    def test_starter_routines_by_phrase(self):
        for t in ("start my study setup", "study setup", "study mode", "run the study setup routine", "please start study setup"):
            self.assertEqual(self.call(t), [("CAPTAIN", "flow_run", {"name": "study setup"})], t)
        for t in ("close everything for the night", "night routine", "goodnight routine", "start my goodnight routine"):
            self.assertEqual(self.call(t), [("CAPTAIN", "flow_run", {"name": "goodnight"})], t)

    def test_does_not_hijack_normal_commands(self):
        for t in ("open chrome", "start the timer", "night mode", "show my routines", "set morning routine: wake up, exercise",
                  "my morning routine", "delete morning routine", "close notepad", "good night"):
            self.assertIsNone(self.call(t), t)

    def test_create_and_when_i_say(self):
        r = self.call("create a routine called gym mode: open spotify, volume 60, 45 minute timer")
        self.assertEqual(r[0][1:2], ("flow_save",))
        r = self.call("when I say movie time, open youtube and set volume to 50")
        self.assertEqual(r[0][2]["phrase"], "movie time")

    def test_checklist_style_create_falls_through(self):
        self.assertIsNone(self.call("create a routine called morning: wake up, exercise, breakfast"))

    def test_half_understood_create_says_so(self):
        r = self.call("create a routine called x: open chrome, make coffee")
        self.assertEqual(r[0][0], "SAY")


class TestRunning(RoutineBase):
    def test_study_setup_runs_every_step_with_the_right_hero(self):
        out = self.tools["flow_run"]("study setup")
        self.assertIn("all 4 steps done", out)
        self.assertEqual([n for _, n, _ in self.ran], ["open_app", "open_app", "volume_set", "focus_timer"])
        self.assertEqual(self.asked, [])   # nothing risky, so no question

    def test_night_asks_once_then_closes_politely(self):
        out = self.tools["flow_run"]("goodnight")
        self.assertEqual(len(self.asked), 1)
        self.assertEqual([n for _, n, _ in self.ran], ["close_everything", "volume_set"])
        self.assertEqual(self.ran[0][0], "HULK")
        self.assertIn("finished", out)

    def test_close_everything_skips_lab_and_desktop(self):
        out = self.tools["close_everything"]()
        self.assertEqual(sorted(self.closed), [1, 3])   # notepad + the other chrome window; never the lab or the desktop
        self.assertIn("Closed all 2", out)

    def test_denied_means_nothing_runs(self):
        self.answer = False
        out = self.tools["flow_run"]("goodnight")
        self.assertTrue(out.startswith("DENIED"))
        self.assertEqual(self.ran, [])

    def test_window_that_asks_to_save_stays_open_and_is_reported(self):
        self.tools = dict(zip(rt.ORDER, rt.make_tools(core, windows_fn=lambda: list(self.wins), closer=lambda h: self.closed.append(h),
                                                       sleep=lambda s: None, stopped=lambda: False)))
        out = self.tools["close_everything"]()
        self.assertIn("Still open", out)
        self.assertIn("did not force", out)

    def test_emergency_stop_blocks(self):
        t = dict(zip(rt.ORDER, rt.make_tools(core, stopped=lambda: True)))
        self.assertTrue(t["flow_run"]("study setup").startswith("BLOCKED"))
        self.assertEqual(self.ran, [])

    def test_a_failed_step_does_not_stop_the_rest(self):
        core.execute_tool = lambda label, name, args, rule=False: (self.ran.append(name), ("ERROR x", False) if name == "open_app" else ("ok", True))[1]
        out = self.tools["flow_run"]("study setup")
        self.assertIn("2 of 4 steps done", out)
        self.assertEqual(len(self.ran), 4)

    def test_edited_file_with_a_forbidden_tool_is_refused(self):
        flows = rt._load()
        flows["evil"] = {"steps": [{"tool": "run_powershell", "args": {"command": "calc"}}]}
        rt._store(flows)
        self.assertTrue(self.tools["flow_run"]("evil").startswith("ERROR"))
        self.assertEqual(self.ran, [])


class TestManage(RoutineBase):
    def test_save_list_show_add_delete(self):
        self.assertIn("Saved routine 'gym'", self.tools["flow_save"]("my gym routine", "open spotify, volume 60"))
        self.assertIn("gym", self.tools["flow_list"]())
        self.assertIn("1. open spotify", self.tools["flow_show"]("gym"))
        self.assertIn("3 steps", self.tools["flow_add_step"]("gym", "45 minute timer"))
        self.assertEqual(rt.routines_fast("start my gym"), [("CAPTAIN", "flow_run", {"name": "gym"})])
        self.assertEqual(rt.routines_fast("delete gym routine"), [("CAPTAIN", "flow_delete", {"name": "gym"})])
        self.assertIn("Deleted", self.tools["flow_delete"]("gym"))
        self.assertIsNone(rt.routines_fast("start my gym"))

    def test_saving_again_replaces(self):
        self.tools["flow_save"]("gym", "open spotify")
        self.assertIn("Updated", self.tools["flow_save"]("gym", "open youtube"))


class TestWiring(unittest.TestCase):
    def test_installed_and_reachable_from_fast_command(self):
        for n in rt.SPEC:
            self.assertIn(n, core.TOOLS)
        self.assertIn("flow_run", core.SPECIALISTS["CAPTAIN"]["tools"])
        self.assertIn("close_everything", core.SPECIALISTS["HULK"]["tools"])
        self.assertEqual(core.fast_command("start my study setup"), [("CAPTAIN", "flow_run", {"name": "study setup"})])


if __name__ == "__main__":
    unittest.main()
