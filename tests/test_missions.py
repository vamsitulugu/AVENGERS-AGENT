"""Tests for background missions ("Avengers, assemble"). Everything real is a FAKE: no model, no mouse, no voice.
Run:  python -m unittest tests.test_missions -v"""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
from team import missions as ms


class FakeCore:
    """Just enough of avengers_core for missions.install()."""

    def __init__(self):
        self.events, self.spoken, self.asked = [], [], []
        self.VOICE_ON, self.LAST_OK = False, False
        self.CANCEL = threading.Event()
        self.TOOLS, self.DISPLAY_TOOLS, self.SELF_EXPLAINING = {}, set(), set()
        self.SPECIALISTS = {"CAPTAIN": {"tools": []}}
        self.BRAIN_GROUPS, self.BRAIN_KEYWORDS = {}, {}
        self.ran, self.script = [], {}
        self.approve = True

    # the four functions missions.py wraps
    def execute_tool(self, label, name, args, rule=False):
        self.ran.append((label, name))
        time.sleep(self.script.get("tool_sleep", 0))
        return "OK " + name, True

    def emit(self, kind, **info):
        self.events.append((kind, info))

    def cancelled(self):
        return self.CANCEL.is_set()

    def confirm(self, message):
        self.asked.append(message)
        return self.approve

    def _tool(self, name, desc, props, req):
        return {"name": name}

    def paint(self, text, code):
        return text

    def say(self, label, text):
        self.spoken.append((label, text))

    def run_specialist(self, label, task, chat_log):
        for tool in self.script.get(label, ["list_dir"]):
            result, ok = self.execute_tool(label, tool, {})
        if self.script.get("boom"):
            raise RuntimeError("boom")
        return f"{label} finished {task}", [(t, {}, True, "OK") for t in self.script.get(label, ["list_dir"])]


def fresh():
    """A new FakeCore with missions installed on it (and a clean manager)."""
    core = FakeCore()
    ms._CORE = None
    ms.MANAGER.items.clear()
    ms.MANAGER.next_id = 1
    ms.HANDS.owner, ms.HANDS.label = None, ""
    ms.install(core)
    return core


def wait_all(timeout=5):
    end = time.time() + timeout
    while ms.MANAGER.running() and time.time() < end:
        time.sleep(0.02)
    return not ms.MANAGER.running()


class ParseTests(unittest.TestCase):
    def test_two_heroes_with_while(self):
        jobs = ms.parse_jobs("Hulk, organize Downloads while Black Widow researches laptops under 60000")
        self.assertEqual([(j["agent"], j["task"]) for j in jobs],
                         [("HULK", "organize Downloads"), ("BLACK_WIDOW", "research laptops under 60000")])

    def test_assemble_with_and(self):
        jobs = ms.parse_jobs("Avengers assemble: Iron Man check my RAM and Spider-Man find my resume")
        self.assertEqual([j["agent"] for j in jobs], ["IRON_MAN", "SPIDER_MAN"])
        self.assertEqual(jobs[0]["task"], "check my RAM")

    def test_one_hero_needs_assemble_or_background(self):
        self.assertIsNone(ms.parse_jobs("Hulk open notepad"))
        self.assertEqual(ms.parse_jobs("Black Widow research the best phones in the background")[0]["task"], "research the best phones")
        self.assertEqual(ms.parse_jobs("assemble Hulk organize Downloads")[0]["agent"], "HULK")

    def test_normal_sentences_are_not_missions(self):
        for t in ("open notepad", "what is the time", "Hulk and Thor are friends", "tell me about the Hulk while I eat", ""):
            self.assertIsNone(ms.parse_jobs(t), t)

    def test_misspelled_names(self):
        self.assertEqual(ms.parse_jobs("captian america add a task buy milk in the background")[0]["agent"], "CAPTAIN")
        self.assertEqual(ms.parse_jobs("spidey check ram while natasha research phones")[1]["agent"], "BLACK_WIDOW")


class LockTests(unittest.TestCase):
    def test_one_owner_at_a_time(self):
        lock = ms.HandsLock()
        self.assertTrue(lock.acquire(1, "Hulk"))
        self.assertTrue(lock.acquire(1, "Hulk"))            # the owner may take it again
        self.assertFalse(lock.acquire(2, "Iron Man"))       # wait=0 never waits
        lock.release(2)                                      # not the owner: nothing happens
        self.assertEqual(lock.owner, 1)
        lock.release(1)
        self.assertTrue(lock.acquire(2, "Iron Man"))

    def test_waiter_is_told_and_gets_it_after_release(self):
        lock, told, got = ms.HandsLock(), [], []
        lock.acquire(1, "Hulk")
        t = threading.Thread(target=lambda: got.append(lock.acquire(2, "Iron Man", wait=3, on_wait=told.append)))
        t.start()
        time.sleep(0.4)
        lock.release(1)
        t.join(3)
        self.assertEqual((got, told), ([True], ["Hulk"]))

    def test_cancel_stops_the_wait(self):
        lock, flag = ms.HandsLock(), threading.Event()
        lock.acquire(1, "Hulk")
        t0 = time.time()
        threading.Timer(0.3, flag.set).start()
        self.assertFalse(lock.acquire(2, "x", wait=10, cancelled=flag.is_set))
        self.assertLess(time.time() - t0, 3)


class MissionTests(unittest.TestCase):
    def test_install_registers_tools(self):
        core = fresh()
        for name in ("mission_start", "mission_status", "mission_cancel"):
            self.assertIn(name, core.TOOLS)
            self.assertIn(name, core.SPECIALISTS["CAPTAIN"]["tools"])
        self.assertIn("missions", core.BRAIN_GROUPS)

    def test_install_twice_does_not_double_wrap(self):
        core = fresh()
        wrapped = core.execute_tool
        ms.install(core)
        self.assertIs(core.execute_tool, wrapped)

    def test_two_heroes_run_and_finish(self):
        core = fresh()
        core.script = {"HULK": ["list_dir"], "BLACK_WIDOW": ["web_search"]}
        self.assertTrue(ms.handle("Hulk organize Downloads while Black Widow researches laptops", []))
        self.assertTrue(wait_all())
        states = {m.agent: m.state for m in ms.MANAGER.items}
        self.assertEqual(states, {"HULK": "done", "BLACK_WIDOW": "done"})
        self.assertTrue(core.LAST_OK)
        self.assertTrue(any(k == "mission" and i["state"] == "done" for k, i in core.events))

    def test_hero_speaks_when_voice_is_on(self):
        core = fresh()
        core.VOICE_ON = True
        ms.handle("Hulk organize Downloads while Iron Man check my RAM", [])
        self.assertTrue(wait_all())
        time.sleep(0.2)
        labels = {l for l, _ in core.spoken}
        self.assertTrue({"HULK", "IRON_MAN", "CAPTAIN"} <= labels)

    def test_failed_tool_is_reported_as_failed(self):
        core = fresh()
        core.run_specialist = lambda label, task, log: ("done!", [("open_app", {}, False, "ERROR: no such app")])
        ms.handle("assemble Hulk open foo", [])
        self.assertTrue(wait_all())
        m = ms.MANAGER.items[0]
        self.assertEqual(m.state, "failed")
        self.assertIn("open_app", m.reason)

    def test_crash_becomes_failed_not_a_dead_thread(self):
        core = fresh()
        core.script = {"boom": True}
        ms.handle("assemble Hulk open foo", [])
        self.assertTrue(wait_all())
        self.assertEqual(ms.MANAGER.items[0].state, "failed")

    def test_max_running(self):
        core = fresh()
        gate = threading.Event()
        core.run_specialist = lambda label, task, log: (gate.wait(5), (f"{label} ok", [("list_dir", {}, True, "ok")]))[1]
        for _ in range(ms.MAX_RUNNING):
            self.assertIsNotNone(ms.MANAGER.add("HULK", "x"))
            ms.MANAGER.items[-1].state = "running"
        started, refused = ms.start([{"agent": "HULK", "task": "one more"}])
        self.assertEqual((started, refused), ([], 1))
        gate.set()

    def test_status_and_cancel_phrases(self):
        core = fresh()
        self.assertIn("No missions yet", ms.status_text())
        self.assertTrue(ms.handle("missions", []))
        gate = threading.Event()

        def slow(label, task, log):
            while not core.cancelled():
                time.sleep(0.02)
            return "Stopped, boss. I dropped that job.", []
        core.run_specialist = slow
        ms.handle("Hulk organize Downloads while Iron Man check my RAM", [])
        time.sleep(0.2)
        self.assertEqual(len(ms.MANAGER.running()), 2)
        # cancel only Hulk: the wrapped cancelled() is per mission
        self.assertTrue(ms.handle("cancel Hulk's mission", []))
        time.sleep(0.4)
        self.assertEqual([m.agent for m in ms.MANAGER.running()], ["IRON_MAN"])
        self.assertEqual([m.state for m in ms.MANAGER.items if m.agent == "HULK"], ["cancelled"])
        self.assertTrue(ms.handle("cancel missions", []))
        self.assertTrue(wait_all())
        gate.set()

    def test_non_mission_text_is_not_taken(self):
        fresh()
        self.assertFalse(ms.handle("open notepad", []))
        self.assertFalse(ms.handle("Hulk open notepad", []))


class SharingTests(unittest.TestCase):
    def test_hands_tools_of_two_missions_never_overlap(self):
        core = fresh()
        inside, worst = [0], [0]
        lock = threading.Lock()
        real = core.execute_tool.__wrapped__ if hasattr(core.execute_tool, "__wrapped__") else None
        core.script["tool_sleep"] = 0.15

        def run(label, task, log):
            for _ in range(2):
                core.execute_tool(label, "click_here", {})
            return f"{label} ok", [("click_here", {}, True, "OK")] * 2
        core.run_specialist = run
        orig = core.__class__.execute_tool

        def tracked(label, name, args, rule=False):
            with lock:
                inside[0] += 1
                worst[0] = max(worst[0], inside[0])
            try:
                return orig(core, label, name, args, rule)
            finally:
                with lock:
                    inside[0] -= 1
        # put the tracker UNDER the wrapper that install() built
        ms._CORE = None
        core.execute_tool = tracked
        ms.install(core)
        ms.handle("Hulk organize Downloads while Iron Man check my RAM", [])
        self.assertTrue(wait_all(10))
        self.assertEqual(worst[0], 1)
        self.assertEqual({m.state for m in ms.MANAGER.items}, {"done"})

    def test_you_are_told_when_a_hero_has_the_hands(self):
        core = fresh()
        ms.HANDS.acquire(99, "Hulk")
        result, ok = core.execute_tool("HULK", "type_text", {"text": "hi"})
        self.assertFalse(ok)
        self.assertIn("Hulk", result)
        ms.HANDS.release(99)
        self.assertTrue(core.execute_tool("HULK", "type_text", {"text": "hi"})[1])
        self.assertIsNone(ms.HANDS.owner)      # your own call lets go again

    def test_file_tools_are_serialised_and_other_tools_are_free(self):
        core = fresh()
        ms.HANDS.acquire(99, "Hulk")
        self.assertTrue(core.execute_tool("HULK", "get_time", {})[1])      # not a hands tool: runs while Hulk holds the mouse
        self.assertTrue(core.execute_tool("IRON_MAN", "write_file", {})[1])
        ms.HANDS.release(99)

    def test_approval_questions_name_the_hero_and_come_one_at_a_time(self):
        core = fresh()
        order, ok = [], []

        def run(label, task, log):
            ok.append(core.confirm("Delete old.txt?"))
            return f"{label} ok", [("delete_target", {}, True, "OK")]
        core.run_specialist = run
        ms.handle("Hulk organize Downloads while Iron Man check my RAM", [])
        self.assertTrue(wait_all())
        self.assertEqual(sorted(core.asked), ["[Mission: Hulk] Delete old.txt?", "[Mission: Iron Man] Delete old.txt?"])
        # your own question is left alone
        core.confirm("plain?")
        self.assertEqual(core.asked[-1], "plain?")

    def test_mission_events_do_not_end_your_request(self):
        core = fresh()
        done = threading.Event()

        def run(label, task, log):
            core.emit("idle")
            core.emit("route", label=label)
            core.emit("thinking", label=label)
            return f"{label} ok", [("list_dir", {}, True, "OK")]
        core.run_specialist = run
        ms.handle("Hulk organize Downloads while Iron Man check my RAM", [])
        self.assertTrue(wait_all())
        kinds = [k for k, _ in core.events]
        # the handle() call itself emits one "idle"; the missions must add none
        self.assertEqual(kinds.count("idle"), 1)
        self.assertNotIn("route", kinds)
        self.assertTrue(all(i.get("mission") for k, i in core.events if k == "thinking"))


class LabTests(unittest.TestCase):
    def test_lab_state_shows_missions_and_keeps_the_spotlight(self):
        import lab_bridge
        s = lab_bridge.LabState()
        s.apply("route", {"label": "CAPTAIN"})
        s.apply("mission", {"id": 1, "label": "HULK", "hero": "Hulk", "task": "organize Downloads", "state": "running", "detail": ""})
        s.apply("thinking", {"label": "HULK", "mission": 1})
        snap = s.snapshot()
        self.assertEqual(snap["active"], "CAPTAIN")
        self.assertEqual(snap["missions"][0]["hero"], "Hulk")
        s.apply("mission", {"id": 1, "label": "HULK", "hero": "Hulk", "task": "organize Downloads", "state": "done", "detail": "ok"})
        self.assertEqual(s.snapshot()["missions"][0]["state"], "done")

    def test_old_finished_missions_are_dropped(self):
        import lab_bridge
        s = lab_bridge.LabState()
        for i in range(1, 15):
            s.apply("mission", {"id": i, "label": "HULK", "hero": "Hulk", "task": "t", "state": "done"})
        self.assertLessEqual(len(s.snapshot()["missions"]), 8)


if __name__ == "__main__":
    unittest.main()
