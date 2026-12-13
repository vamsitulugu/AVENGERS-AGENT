"""Phase 11: talking to the agent while it works - stop, correction, yes/no to permission popups, echo guard.
The microphone, the models and the computer service are fakes. Run:  python -m unittest tests.test_lab_voice_control -v"""
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import avengers_core as core
import avengers_voice
import lab_backend
import voice_engine
from lab_bridge import LabState
from team import interrupt, voice_rules

LOW = "Click control 'Save' in window 'Notepad'"
RISKY = "Run command in ~:\n    pip install x"


class FakeClient:
    def __init__(self):
        self.calls = []

    def approve(self, rid, by="", wait=True):
        self.calls.append(("approve", rid))

    def reject(self, rid, by=""):
        self.calls.append(("reject", rid))

    def cancel(self, rid, by=""):
        self.calls.append(("cancel", rid))

    def stop(self):
        self.calls.append(("stop",))

    def resume(self):
        self.calls.append(("resume",))


def wait_for(fn, t=1.0):
    end = time.time() + t
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.01)
    return fn()


class Control(unittest.TestCase):
    def setUp(self):
        interrupt.CANCEL.clear()
        avengers_voice.SPOKEN.clear()
        self.client = FakeClient()
        m = SimpleNamespace(core=core, voice_engine=voice_engine, client=self.client, voice_rules=voice_rules)
        self.b = lab_backend.Backend(LabState(), modules=m)
        self.b.ready = True
        self.patches = [mock.patch.object(core, "say", lambda *a, **k: None), mock.patch.object(core, "log", lambda *a, **k: None)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        interrupt.CANCEL.clear()

    def ask(self, text):
        pid, ev, box = self.b._ask("confirm", text)
        return pid, ev, box

    # ---- permission popups by voice
    def test_yes_approves_a_low_risk_popup(self):
        pid, ev, box = self.ask(LOW)
        self.assertTrue(self.b._voice_control("yes"))
        self.assertTrue(ev.is_set())
        self.assertIs(box["ok"], True)

    def test_no_refuses_it(self):
        pid, ev, box = self.ask(LOW)
        self.assertTrue(self.b._voice_control("no"))
        self.assertIs(box["ok"], False)

    def test_risky_popup_cannot_be_approved_by_voice_but_can_be_refused(self):
        pid, ev, box = self.ask(RISKY)
        self.assertTrue(self.b._voice_control("yes, approve it"))   # handled: told to use the screen
        self.assertFalse(ev.is_set(), "a shell command must never be approved by voice")
        self.assertTrue(self.b._voice_control("no"))
        self.assertIs(box["ok"], False)

    def test_warning_text_is_never_low_risk(self):
        pid, ev, box = self.ask(LOW + "\n    Warning: deletes data")
        self.b._voice_control("yes")
        self.assertFalse(ev.is_set())

    def test_two_popups_need_the_screen(self):
        _, ev1, _ = self.ask(LOW)
        _, ev2, _ = self.ask("Press ctrl+s in Notepad")
        self.b._voice_control("yes")
        self.assertFalse(ev1.is_set() or ev2.is_set())

    def test_yes_with_nothing_waiting_does_nothing(self):
        self.assertFalse(self.b._voice_control("yes"))

    def test_approvals_card_item(self):
        self.b.approvals = {"online": True, "stopped": False, "running": [],
                            "pending": [{"id": "r7", "title": LOW, "warn": "", "affects": "", "agent": "x", "age": 1}]}
        self.assertTrue(self.b._voice_control("yes please"))
        self.assertTrue(wait_for(lambda: ("approve", "r7") in self.client.calls), self.client.calls)

    def test_approvals_card_item_with_a_warning_tag_is_not_voice_approvable(self):
        self.b.approvals = {"online": True, "stopped": False, "running": [],
                            "pending": [{"id": "r8", "title": LOW, "warn": "deletes data", "affects": "", "agent": "x", "age": 1}]}
        self.b._voice_control("yes")
        time.sleep(0.1)
        self.assertNotIn(("approve", "r8"), self.client.calls)

    # ---- stop / correction while busy
    def busy(self):
        self.b.busy = True
        self.b.awake_until = time.time() + 60
        self.b.jobs.put(("req", "later job"))
        self.b.jobs.put(("panels",))
        self.b.waiting_heard.append("queued sentence")

    def test_stop_cancels_the_job_and_empties_the_queue(self):
        self.busy()
        self.assertTrue(self.b._voice_control("stop"))
        self.assertTrue(interrupt.cancelled())
        self.assertEqual(self.b.waiting_heard, [])
        left = []
        while not self.b.jobs.empty():
            left.append(self.b.jobs.get_nowait())
        self.assertEqual(left, [("panels",)])         # the panel refresh survives, the real job does not

    def test_stop_works_during_a_long_job_without_the_wake_word(self):
        self.busy()
        self.b.awake_until = 0                          # the job has run longer than the awake window
        self.assertTrue(self.b._voice_control("And stop it."))
        self.assertTrue(interrupt.cancelled())

    def test_correction_from_a_stranger_is_still_ignored(self):
        self.busy()
        self.b.awake_until = 0
        self.assertFalse(self.b._voice_control("no, I meant open notepad"))
        self.assertFalse(interrupt.cancelled())

    def test_stop_after_the_job_finished_is_answered_not_dropped(self):
        self.b.awake_until = time.time() + 60
        from team import voice_rules
        voice_rules.PENDING = voice_rules.ALARM = None   # another test may have left a question open
        self.assertTrue(self.b._voice_control("And stop it."))
        self.assertFalse(interrupt.cancelled())

    def test_stop_with_the_wake_word_works_even_when_not_awake(self):
        self.busy()
        self.b.awake_until = 0
        self.assertTrue(self.b._voice_control("Hey Avengers, stop"))
        self.assertTrue(interrupt.cancelled())

    def test_correction_drops_the_job_and_runs_the_new_order(self):
        self.busy()
        self.assertTrue(self.b._voice_control("No, I meant open notepad"))
        self.assertTrue(interrupt.cancelled())
        jobs = []
        while not self.b.jobs.empty():
            jobs.append(self.b.jobs.get_nowait())
        self.assertIn(("req", "open notepad"), jobs)
        self.assertNotIn(("req", "later job"), jobs)

    def test_stop_while_a_question_is_open_refuses_it_and_drops_the_job(self):
        self.busy()
        pid, ev, box = self.ask(LOW)
        self.assertTrue(self.b._voice_control("stop"))
        self.assertIs(box["ok"], False)
        self.assertTrue(interrupt.cancelled())

    def test_emergency_stop_engages_the_kill_switch_but_never_resumes(self):
        self.b.approvals = {"online": True, "stopped": False, "pending": [], "running": [{"id": "c1", "text": "x"}]}
        self.assertTrue(self.b._voice_control("emergency stop"))
        self.assertTrue(wait_for(lambda: ("stop",) in self.client.calls), self.client.calls)
        self.assertNotIn(("resume",), self.client.calls)
        self.b.approvals["stopped"] = True
        self.client.calls.clear()
        self.b._voice_control("emergency stop")
        time.sleep(0.1)
        self.assertNotIn(("resume",), self.client.calls)

    # ---- the hero's own voice
    def test_a_heros_own_sentence_coming_back_is_dropped(self):
        avengers_voice.SPOKEN.append((time.time(), "Created and moved hello.txt successfully. Anything else you need?"))
        self.b.busy = True
        self.b.awake_until = time.time() + 60
        self.assertTrue(self.b._voice_control("created and moved hello.txt successfully"))
        self.assertFalse(interrupt.cancelled())
        self.assertTrue(self.b.jobs.empty())

    def test_ordinary_commands_pass_through_untouched(self):
        self.assertFalse(self.b._voice_control("open notepad"))
        self.b.busy = True
        self.b.awake_until = time.time() + 60
        self.assertFalse(self.b._voice_control("open chrome"))      # queued by the normal rules, not an interruption


class CoreStops(unittest.TestCase):
    def tearDown(self):
        interrupt.CANCEL.clear()

    def test_the_brain_loop_stops_before_asking_the_model_again(self):
        interrupt.CANCEL.set()
        with mock.patch.object(core, "brain_call", side_effect=AssertionError("the model must not be called after a stop")):
            reply, actions = core.run_brain("open notepad and type hello", [])
        self.assertIn("Stopped", reply)
        self.assertEqual(actions, [])

    def test_a_plan_stops_between_steps(self):
        interrupt.CANCEL.set()
        with mock.patch.object(core, "run_request", side_effect=AssertionError("no step may run")), \
                mock.patch.object(core, "emit", lambda *a, **k: None):
            self.assertFalse(core.plan_request("open notepad, then open calculator", []))


if __name__ == "__main__":
    unittest.main()
