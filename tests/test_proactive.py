"""Tests for the proactive Jarvis. The battery, the window, the idle time, the clock and the tools are FAKES: nothing real is touched.
Run:  python -m unittest tests.test_proactive -v"""
import datetime
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
from team import proactive as pr


class FakeCore:
    def __init__(self, folder):
        self.DATA_DIR = Path(folder)
        self.VOICE_ON, self.LAST_OK, self.PENDING = False, False, None
        self.spoken, self.ran, self.events, self.toasts = [], [], [], []
        self.TOOLS = {"quick_key": None, "focus_timer": None, "flow_run": None}
        self.SPECIALISTS = {"CAPTAIN": {"tools": []}}
        self.SELF_EXPLAINING, self.DISPLAY_TOOLS, self.BRAIN_GROUPS, self.BRAIN_KEYWORDS = set(), set(), {}, {}
        self.result = ("done", True)

    def say(self, label, text):
        self.spoken.append((label, text))

    def emit(self, kind, **info):
        self.events.append((kind, info))

    def paint(self, t, c):
        return t

    def notify(self, title, msg):
        self.toasts.append(msg)

    def _tool_owner(self, name):
        return "HULK"

    def _tool(self, *a):
        return {}

    def execute_tool(self, label, name, args, rule=False):
        self.ran.append((label, name, args, rule))
        return self.result


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def make(battery=(80, True), proc="chrome", idle=0, hour=15, today=datetime.date(2026, 12, 19), exams=None):
    folder = tempfile.mkdtemp()
    core = FakeCore(folder)
    if exams is not None:
        (core.DATA_DIR / "exams.json").write_text(json.dumps(exams), encoding="utf-8")
    clock = Clock()
    box = {"battery": battery, "proc": proc, "idle": idle, "busy": False}
    j = pr.Jarvis(core, battery=lambda: box["battery"], active_proc=lambda: box["proc"], idle=lambda: box["idle"], clock=clock,
                  busy=lambda: box["busy"], now=lambda: datetime.datetime.combine(today, datetime.time(hour, 0)))
    pr.JARVIS = j
    return j, core, clock, box


class BatteryTests(unittest.TestCase):
    def test_low_battery_asks_once(self):
        j, core, clock, box = make(battery=(15, False))
        s = j.tick()
        self.assertEqual(s["text"], "Battery is at 15 percent, want to save your work?")
        self.assertTrue(any("save your work" in c[1]["text"] for c in core.events if c[0] == "chat"))
        self.assertEqual(j.tick(), None)               # still waiting for the answer: no second question
        j.answer("no")
        clock.t += 1000
        self.assertEqual(j.tick(), None)               # said no: not again for a while
        clock.t += 1000
        self.assertIsNotNone(j.tick())                 # but it may ask again once the waiting time (30 minutes) is over

    def test_charging_or_high_battery_is_silent(self):
        for b in ((15, True), (60, False), None):
            j, *_ = make(battery=b)
            self.assertIsNone(j.tick(), b)

    def test_yes_presses_ctrl_s_with_the_safety_rules(self):
        j, core, clock, box = make(battery=(12, False))
        j.tick()
        reply = j.answer("yes please")
        self.assertIn("Ctrl+S", reply)
        self.assertEqual(core.ran[0][1:], ("quick_key", {"keys": "ctrl+s", "what": "save your work"}, True))

    def test_failed_action_is_told_honestly(self):
        j, core, clock, box = make(battery=(12, False))
        core.result = ("ERROR: I do not see a normal window to work in.", False)
        j.tick()
        self.assertIn("could not", j.answer("yes"))

    def test_quiet_hours_still_allow_the_battery_but_not_the_rest(self):
        j, core, clock, box = make(battery=(8, False), hour=2)
        self.assertIsNotNone(j.tick())
        j, core, clock, box = make(hour=2, today=datetime.date(2026, 12, 19), exams=[{"subject": "Maths", "date": "2026-12-20", "topics": ""}])
        self.assertIsNone(j.tick())


class ExamTests(unittest.TestCase):
    EX = [{"subject": "Maths", "date": "2026-12-20", "topics": ""}, {"subject": "Physics", "date": "2026-12-25", "topics": ""}]

    def test_exam_tomorrow(self):
        j, core, clock, box = make(exams=self.EX)
        self.assertEqual(j.tick()["text"], "Your Maths exam is tomorrow, start study setup?")

    def test_no_exam_tomorrow_no_question(self):
        j, *_ = make(exams=self.EX, today=datetime.date(2026, 12, 10))
        self.assertIsNone(j.tick())
        j, *_ = make(exams=[])
        self.assertIsNone(j.tick())
        j, *_ = make()                                  # no exams.json at all
        self.assertIsNone(j.tick())

    def test_yes_with_no_saved_routine_starts_a_focus_timer(self):
        j, core, clock, box = make(exams=self.EX)
        from team import routines
        orig = (routines._load, routines.find_flow)
        routines._load, routines.find_flow = (lambda: {}), (lambda flows, name: None)
        try:
            j.tick()
            reply = j.answer("yeah do it")
        finally:
            routines._load, routines.find_flow = orig
        self.assertIn("Good luck", reply)
        self.assertEqual(core.ran[0][1], "focus_timer")

    def test_yes_with_the_saved_routine_runs_it(self):
        j, core, clock, box = make(exams=self.EX)
        from team import routines
        orig = (routines._load, routines.find_flow)
        routines._load, routines.find_flow = (lambda: {"study setup": {}}), (lambda flows, name: name if name in flows else None)
        try:
            j.tick()
            j.answer("yes")
        finally:
            routines._load, routines.find_flow = orig
        self.assertEqual(core.ran[0][1:3], ("flow_run", {"name": "study setup"}))

    def test_asked_only_once_a_day_even_if_ignored(self):
        j, core, clock, box = make(exams=self.EX)
        j.tick()
        clock.t += pr.ANSWER_WAIT + 1
        self.assertIsNone(j.tick())                     # the unanswered one is dropped...
        clock.t += 3600
        self.assertIsNone(j.tick())                     # ...and not repeated soon


class CodingTests(unittest.TestCase):
    def run_for(self, j, clock, minutes, step=60):
        for _ in range(int(minutes * 60 / step)):
            clock.t += step
            s = j.tick()
            if s:
                return s
        return None

    def test_three_hours_of_coding_asks_for_a_break(self):
        j, core, clock, box = make(proc="code")
        s = self.run_for(j, clock, 185)
        self.assertEqual(s["text"], "You've been coding for 3 hours, take a break?")

    def test_idle_time_does_not_count(self):
        j, core, clock, box = make(proc="code", idle=3600)
        self.assertIsNone(self.run_for(j, clock, 240))

    def test_not_coding_does_not_count_and_a_long_gap_resets(self):
        j, core, clock, box = make(proc="code")
        self.run_for(j, clock, 120)
        box["proc"] = "chrome"
        self.run_for(j, clock, 15)                      # longer than CODING_GAP: the count starts over
        box["proc"] = "code"
        self.assertIsNone(self.run_for(j, clock, 120))

    def test_short_break_in_browser_keeps_counting(self):
        j, core, clock, box = make(proc="code")
        self.run_for(j, clock, 100)
        box["proc"] = "chrome"
        self.run_for(j, clock, 5)
        box["proc"] = "code"
        self.assertIsNotNone(self.run_for(j, clock, 85))

    def test_yes_starts_a_break_timer_and_resets_the_count(self):
        j, core, clock, box = make(proc="code")
        self.run_for(j, clock, 185)
        reply = j.answer("sure")
        self.assertIn("Break timer", reply)
        self.assertEqual(core.ran[0][1:3], ("focus_timer", {"minutes": "5", "label": "Break"}))
        self.assertEqual(j.coding_secs, 0)


class MannersTests(unittest.TestCase):
    def test_silent_while_a_hero_is_busy(self):
        j, core, clock, box = make(battery=(10, False))
        box["busy"] = True
        self.assertIsNone(j.tick())
        box["busy"] = False
        self.assertIsNotNone(j.tick())

    def test_minimum_gap_between_two_questions(self):
        j, core, clock, box = make(battery=(8, False), exams=[{"subject": "Maths", "date": "2026-12-20", "topics": ""}])
        first = j.tick()
        j.answer("no")
        self.assertIsNone(j.tick())                     # the next one waits MIN_GAP
        clock.t += pr.MIN_GAP + 1
        second = j.tick()
        self.assertNotEqual(first["key"], second["key"])

    def test_unrelated_sentences_are_not_taken_and_stay_pending(self):
        j, core, clock, box = make(battery=(12, False))
        j.tick()
        for t in ("open notepad", "what time is it", "yes I want a pizza", "no way that is real"):
            self.assertIsNone(j.answer(t), t)
        self.assertIsNotNone(j.pending)
        self.assertEqual(core.ran, [])

    def test_a_late_yes_does_nothing(self):
        j, core, clock, box = make(battery=(12, False))
        j.tick()
        clock.t += pr.ANSWER_WAIT + 5
        self.assertIsNone(j.answer("yes"))
        self.assertEqual(core.ran, [])

    def test_yes_with_nothing_waiting_is_left_to_the_other_rules(self):
        j, core, clock, box = make()
        self.assertIsNone(j.answer("yes"))
        self.assertFalse(pr.handle("yes", []))

    def test_a_newer_organize_preview_owns_the_yes(self):
        j, core, clock, box = make(battery=(12, False))
        j.tick()
        clock.t += 10
        core.PENDING = ("IRON_MAN", "organize_apply", {}, clock.t)
        self.assertIsNone(j.answer("yes"))

    def test_speaks_when_voice_is_on_and_toasts_when_it_is_not(self):
        j, core, clock, box = make(battery=(12, False))
        core.VOICE_ON = True
        j.tick()
        self.assertEqual(core.spoken[0][0], "CAPTAIN")
        j, core, clock, box = make(battery=(12, False))
        j.tick()
        self.assertEqual(len(core.toasts), 1)

    def test_on_ask_hook_keeps_the_mic_open(self):
        asked = []
        pr.ON_ASK = asked.append
        try:
            j, *_ = make(battery=(12, False))
            j.tick()
        finally:
            pr.ON_ASK = None
        self.assertEqual(len(asked), 1)


class CommandTests(unittest.TestCase):
    def test_off_on_and_it_is_remembered(self):
        j, core, clock, box = make(battery=(12, False))
        self.assertTrue(pr.handle("stop suggestions", []))
        self.assertIsNone(j.tick())
        again = pr.Jarvis(core, battery=lambda: (12, False), active_proc=lambda: "", idle=lambda: 0, clock=clock, busy=lambda: False,
                          now=lambda: datetime.datetime(2026, 12, 19, 15, 0))
        self.assertFalse(again.on)
        self.assertTrue(pr.handle("start suggestions", []))
        self.assertIsNotNone(j.tick())

    def test_suggest_something_checks_now_even_when_snoozed(self):
        j, core, clock, box = make(battery=(12, False))
        j.tick()
        j.answer("no")
        self.assertTrue(pr.handle("suggest something", []))
        self.assertIsNotNone(j.pending)

    def test_suggest_something_with_nothing_to_say(self):
        j, core, clock, box = make()
        out = []
        self.assertTrue(pr.handle("any suggestions", out))
        self.assertIn("Nothing to suggest", out[0][1])

    def test_status(self):
        j, core, clock, box = make(battery=(55, False), exams=[{"subject": "Maths", "date": "2026-12-20", "topics": ""}])
        out = []
        pr.handle("suggestions status", out)
        self.assertIn("Battery: 55 percent, on battery", out[0][1])
        self.assertIn("Exam tomorrow: Maths", out[0][1])

    def test_answers_through_handle_and_chat_log(self):
        j, core, clock, box = make(battery=(12, False))
        j.tick()
        log = []
        self.assertTrue(pr.handle("yes", log))
        self.assertIn("Ctrl+S", log[0][1])
        self.assertTrue(core.LAST_OK)

    def test_normal_requests_pass_through(self):
        make()
        for t in ("open notepad", "stop", "what is the time", "stop the music"):
            self.assertFalse(pr.handle(t, []), t)

    def test_install_registers_tools(self):
        core = FakeCore(tempfile.mkdtemp())
        pr.JARVIS = None
        pr.install(core)
        self.assertIn("proactive_set", core.TOOLS)
        self.assertIn("proactive_status", core.SPECIALISTS["CAPTAIN"]["tools"])
        self.assertIn("Suggestions are off", pr.proactive_set("off"))
        self.assertFalse(pr.JARVIS.on)


class RealCoreTests(unittest.TestCase):
    def test_core_loads_it(self):
        import avengers_core as core
        self.assertIn("proactive_status", core.TOOLS)
        from team import proactive
        self.assertFalse(proactive._started)             # importing the agents never starts a background thread


if __name__ == "__main__":
    unittest.main()
