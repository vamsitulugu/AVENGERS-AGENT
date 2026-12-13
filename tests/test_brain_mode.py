"""Brain mode: one agent, many steps, small tool sets that grow on request. The model is replaced by a scripted fake.
Run:  python -m unittest tests.test_brain_mode -v"""
import unittest
from unittest import mock

import avengers_core as core


def call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


def say(text):
    return {"role": "assistant", "content": text}


class Script:
    """A fake model that returns prepared answers in order and remembers which tools it was offered."""
    def __init__(self, *msgs):
        self.msgs, self.offered, self.seen = list(msgs), [], []

    def __call__(self, messages, tools=None, temp=0, opts=None, model=None):
        self.offered.append([t["function"]["name"] for t in (tools or [])])
        self.seen.append(messages)
        return self.msgs.pop(0)


class Brain(unittest.TestCase):
    def setUp(self):
        self.ran = []
        def fake_exec(label, name, args, rule=False):
            self.ran.append((label, name, args))
            return {"find_files": "C:\\Users\\v\\invoice_42.txt", "read_file": "Total: 5400 rupees",
                    "open_app": "Opened WhatsApp."}.get(name, "ERROR: nothing here" if name == "bad" else "ok"), name != "bad"
        self.p = mock.patch.object(core, "execute_tool", fake_exec)
        self.p.start()
        from team import cloud_brain   # a brain_api.json on the laptop must never make these tests call the internet
        self.p2 = mock.patch.object(cloud_brain, "config", lambda: None)
        self.p2.start()

    def tearDown(self):
        self.p2.stop()
        self.p.stop()

    def run_with(self, script, text="find my invoice file and read me the total"):
        with mock.patch.object(core, "call_model", script):
            return core.run_brain(text, [])

    def test_a_job_that_needs_several_tools_finishes(self):
        s = Script(call("find_files", pattern="invoice"), call("read_file", path="C:\\Users\\v\\invoice_42.txt"), say("The total is 5400 rupees."))
        reply, actions = self.run_with(s)
        self.assertEqual(reply, "The total is 5400 rupees.")
        self.assertEqual([a[0] for a in actions], ["find_files", "read_file"])
        self.assertTrue(all(a[2] for a in actions))

    def test_a_made_up_prefix_on_a_real_tool_name_is_mapped_to_the_real_tool(self):
        s = Script(call("repo_browser.find_files", pattern="invoice"), say("Found it."))
        reply, actions = self.run_with(s)
        self.assertEqual(self.ran[0][1], "find_files")
        self.assertTrue(actions[0][2])

    def test_it_starts_small_and_more_tools_loads_a_group(self):
        s = Script(call("more_tools", group="study"), call("flashcard_add", front="a", back="b"), say("Done."))
        text = "turn this into something I can revise"
        reply, actions = self.run_with(s, text)
        self.assertNotIn("flashcard_add", s.offered[0])
        self.assertIn("more_tools", s.offered[0])
        self.assertIn("flashcard_add", s.offered[1])
        self.assertEqual(actions[0][0], "flashcard_add")

    def test_a_tool_that_is_not_loaded_is_refused_with_a_hint(self):
        s = Script(call("flashcard_add", front="a", back="b"), say("I could not."))
        reply, actions = self.run_with(s, "open the app")
        self.assertFalse(actions[0][2])
        self.assertIn("more_tools", actions[0][3])
        self.assertEqual(self.ran, [])   # nothing ran

    def test_the_same_call_twice_is_stopped(self):
        s = Script(call("find_files", pattern="x"), call("find_files", pattern="x"), say("Not found."))
        reply, actions = self.run_with(s, "find the file x")
        self.assertIn("already made this exact call", actions[1][3])
        self.assertEqual(len(self.ran), 1)

    def test_rule_only_tools_are_never_offered_or_runnable(self):
        s = Script(call("ui_hotkey", keys="win+r"), say("no"))
        reply, actions = self.run_with(s, "open the run dialog")
        for offered in s.offered:
            for n in core.RULE_ONLY_TOOLS:
                self.assertNotIn(n, offered)
        self.assertFalse(actions[0][2])
        self.assertEqual(self.ran, [])

    def test_failures_get_one_think_differently_push_then_end_with_an_honest_explanation(self):
        # Phase 8: after 3 failures in a row the Brain is told to think WHY and change approach; after 5 it stops and explains.
        core.TOOLS.setdefault("bad", (lambda **k: "", {"type": "function", "function": {"name": "bad", "description": "", "parameters": {}}}))
        with mock.patch.object(core, "brain_tools", lambda t="", e=(): ["bad", "get_time"]):
            s = Script(*[call("bad", n=i) for i in range(1, 6)], say("The app is not installed and I could not open it."))
            reply, actions = self.run_with(s, "do the impossible")
        self.assertTrue(reply.startswith("Stopped: The app is not installed"))
        self.assertEqual(len(actions), 5)
        pushed = [m["content"] for m in s.seen[3] if m.get("role") == "user" and "completely different approach" in m.get("content", "")]
        self.assertEqual(len(pushed), 1)   # the push came once, after the third failure

    def test_a_different_approach_after_failures_can_still_win(self):
        core.TOOLS.setdefault("bad", (lambda **k: "", {"type": "function", "function": {"name": "bad", "description": "", "parameters": {}}}))
        with mock.patch.object(core, "brain_tools", lambda t="", e=(): ["bad", "get_time"]):
            s = Script(call("bad", n=1), call("bad", n=2), call("bad", n=3), call("get_time"), say("It is done."))
            reply, actions = self.run_with(s, "do the impossible")
        self.assertEqual(reply, "It is done.")
        self.assertEqual([a[2] for a in actions], [False, False, False, True])

    def test_it_gives_up_after_the_step_limit(self):
        with mock.patch.object(core, "BRAIN_STEPS", 3):
            s = Script(*[call("find_files", pattern=str(i)) for i in range(5)])
            reply, actions = self.run_with(s, "find the file loop")
        self.assertTrue(reply.startswith("Stopped: too many steps"))

    def test_plain_question_needs_no_tool(self):
        reply, actions = self.run_with(Script(say("Paris.")), "what is the capital of France?")
        self.assertEqual((reply, actions), ("Paris.", []))

    def test_tool_sets_follow_the_words(self):
        self.assertIn("flashcard_add", core.brain_tools("make flashcards"))
        self.assertIn("organize_apply", core.brain_tools("tidy my downloads"))
        self.assertNotIn("flashcard_add", core.brain_tools("open notepad"))
        self.assertLess(len(core.brain_tools("zzz qqq")), 30)
        self.assertFalse(set(core.brain_tools("press keys and type")) & core.RULE_ONLY_TOOLS)


class Routing(unittest.TestCase):
    """Only a command that NO strict rule understood goes to the Brain."""
    def run_req(self, text, route_result, brain_on=True):
        seen = []
        with mock.patch.object(core, "route", lambda t: route_result), mock.patch.object(core, "BRAIN_ON", brain_on), \
                mock.patch.object(core, "respond_brain", lambda how, t, log: seen.append(("brain", how))), \
                mock.patch.object(core, "respond", lambda label, how, t, log: seen.append(("hero", label))):
            core.run_request(text, [])
        return seen

    def test_unknown_command_goes_to_the_brain(self):
        self.assertEqual(self.run_req("organise the pictures from my trip by year", ("IRON_MAN", "model"))[0][0], "brain")

    def test_rule_routed_command_keeps_its_hero(self):
        self.assertEqual(self.run_req("research the best laptop bags", ("BLACK_WIDOW", "rule")), [("hero", "BLACK_WIDOW")])

    def test_chat_stays_chat_and_switch_off_works(self):
        self.assertEqual(self.run_req("tell me a joke about cats", ("CHAT", "model")), [("hero", "CHAT")])
        self.assertEqual(self.run_req("organise the pictures from my trip by year", ("IRON_MAN", "model"), brain_on=False), [("hero", "IRON_MAN")])


if __name__ == "__main__":
    unittest.main()
