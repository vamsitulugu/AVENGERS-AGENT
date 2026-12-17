"""Phase 67 tests: the general action loop. Runs anywhere: windows, clicks, keys and the Brain are small FAKES. Nothing real is touched.
Run:  python -m unittest tests.test_agent_loop -v"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
from team import agent_loop as al
from team.messaging_plus import Node


class FakeCore:
    def __init__(self):
        self.asked, self.approve, self.TOOLS = [], True, {}

    def confirm(self, message):
        self.asked.append(message)
        return self.approve


class FakeUI:
    """One window. A click on a control may change the screen (next page of nodes)."""

    def __init__(self, pages, title="Chat - Chrome"):
        self.pages, self.page, self.title = pages, 0, title
        self.log, self.hwnd, self.value_text = [], 7, None

    def windows(self): return [{"hwnd": self.hwnd, "title": self.title, "proc": "chrome"}]
    def foreground(self): return {"hwnd": self.hwnd, "title": self.title, "proc": "chrome"}
    def focus(self, hwnd): self.log.append("focus")
    def tree(self, hwnd): return self.pages[min(self.page, len(self.pages) - 1)]

    def click(self, node):
        self.log.append(f"click:{node.name}")
        if self.page < len(self.pages) - 1:
            self.page += 1

    def focus_node(self, node): self.log.append(f"focus_node:{node.name}")
    def paste(self, text): self.log.append(f"paste:{text}"); self.value_text = text
    def value(self, node): return self.value_text

    def hotkey(self, keys):
        self.log.append(f"key:{keys}")
        if self.page < len(self.pages) - 1:
            self.page += 1

    def scroll(self, d): self.log.append(f"scroll:{d}")


def scripted(*actions):
    it = iter(actions)
    return lambda *a: json.dumps(next(it))


def run(ui, actions, core=None):
    core = core or FakeCore()
    do_task, quick = al.make_tools(core, ui=ui, decide=scripted(*actions), sleep=lambda s: None)
    return do_task, quick, core


def page(*pairs):
    return [Node(t, n, id=n) for t, n in pairs]


class PureLogic(unittest.TestCase):
    def test_parse_drops_bad_numbers_and_verbs(self):
        self.assertIsNone(al.parse_action('{"do":"click","n":9}', 3))
        self.assertIsNone(al.parse_action('{"do":"format_disk"}', 3))
        self.assertIsNone(al.parse_action("no json", 3))
        self.assertEqual(al.parse_action('x {"do":"click","n":2} y', 3), {"do": "click", "n": 2})
        self.assertIsNone(al.parse_action('{"do":"type","n":1,"text":"  "}', 3))
        self.assertIsNone(al.parse_action('{"do":"press","keys":"ctrl+;;"}', 3))

    def test_observe_numbers_only_named_controls(self):
        lines, idx, text = al.observe(page(("Button", "Inbox"), ("Button", ""), ("Edit", ""), ("Text", "Hello there")))
        self.assertEqual(len(idx), 2)
        self.assertIn("1. Button: Inbox", lines)
        self.assertIn("(unnamed box)", lines[1])
        self.assertEqual(text, "Hello there")

    def test_fast_phrases(self):
        self.assertEqual(al.loop_fast("next reel")[2]["keys"], "down")
        self.assertEqual(al.loop_fast("please skip this video")[2]["keys"], "down")
        self.assertEqual(al.loop_fast("previous reel")[2]["keys"], "up")
        self.assertEqual(al.loop_fast("do this on my screen: open my messages")[1:], ("do_task", {"goal": "open my messages"}))
        self.assertEqual(al.loop_fast("control my laptop to open gmail")[1], "do_task")
        self.assertIsNone(al.loop_fast("what is the next reel about"))
        self.assertIsNone(al.loop_fast("hello there"))


    def test_voice_variants_of_next_reel_take_the_fast_path(self):
        for said in ("Scroll next reel.", "Next wheel.", "next real", "swipe up", "scroll to the next one", "play next video", "Skip this reel please"):
            call = al.loop_fast(said)
            self.assertEqual(call and call[2]["keys"], "down", said)
        for said in ("previous reel", "go back to the previous reel", "last wheel", "scroll previous one"):
            call = al.loop_fast(said)
            self.assertEqual(call and call[2]["keys"], "up", said)

    def test_normal_talk_is_not_hijacked(self):
        for said in ("next", "back", "what is the next train", "go back", "last night I slept late", "play some music", "open the next meeting notes"):
            self.assertIsNone(al.loop_fast(said), said)

    def test_bank_titles(self):
        self.assertTrue(al.is_bank("SBI Net Banking - Chrome"))
        self.assertFalse(al.is_bank("Inbox - Gmail"))


class LoopBehaviour(unittest.TestCase):
    def test_done_report_comes_from_what_happened(self):
        ui = FakeUI([page(("Button", "Messages")), page(("Button", "Compose"))])
        do_task, _, _ = run(ui, [{"do": "click", "n": 1}, {"do": "done", "say": "Messages are open"}])
        out = do_task("open my messages")
        self.assertTrue(out.startswith("Done"))
        self.assertIn('clicked "Messages"', out)
        self.assertEqual(ui.log.count("click:Messages"), 1)

    def test_risky_click_needs_approval_and_denial_stops(self):
        ui = FakeUI([page(("Button", "Delete all"))])
        core = FakeCore()
        core.approve = False
        do_task, _, _ = run(ui, [{"do": "click", "n": 1}], core)
        out = do_task("clean up")
        self.assertTrue(out.startswith("DENIED"))
        self.assertNotIn("click:Delete all", ui.log)
        self.assertIn("Delete all", core.asked[0])

    def test_enter_after_typing_in_message_box_asks_first(self):
        ui = FakeUI([page(("Edit", "Type a message")), page(("Edit", "Type a message"), ("Button", "x"))])
        core = FakeCore()
        core.approve = False
        do_task, _, _ = run(ui, [{"do": "type", "n": 1, "text": "hi bro"}, {"do": "press", "keys": "enter"}], core)
        out = do_task("message bro hi bro")
        self.assertTrue(out.startswith("DENIED"))
        self.assertNotIn("key:enter", ui.log)
        self.assertIn("hi bro", core.asked[0])

    def test_secret_fields_are_never_typed(self):
        ui = FakeUI([page(("Edit", "Password"))])
        do_task, _, _ = run(ui, [{"do": "type", "n": 1, "text": "hunter2"}])
        out = do_task("log me in")
        self.assertTrue(out.startswith("BLOCKED"))
        self.assertFalse([l for l in ui.log if l.startswith("paste")])

    def test_bank_window_is_never_read(self):
        ui = FakeUI([page(("Button", "Pay"))], title="HDFC Net Banking - Chrome")
        called = []
        do_task, _, _ = run(ui, [{"do": "done", "say": "x"}])
        ui.tree = lambda h: called.append(1) or []
        self.assertTrue(do_task("check balance").startswith("BLOCKED"))
        self.assertEqual(called, [])

    def test_window_change_stops_before_acting(self):
        ui = FakeUI([page(("Button", "Next"))])
        core = FakeCore()
        seq = iter([7, 7, 7, 9, 9, 9, 9])
        ui.foreground = lambda: {"hwnd": next(seq), "title": "Chat - Chrome", "proc": "chrome"}
        do_task, _, _ = run(ui, [{"do": "click", "n": 1}] * 3, core)
        out = do_task("go")
        self.assertTrue(out.startswith("NOT CONFIRMED"))
        self.assertNotIn("click:Next", ui.log)

    def test_unchanged_screen_twice_stops(self):
        ui = FakeUI([page(("Button", "Nothing"))])
        ui.click = lambda node: ui.log.append("click")
        do_task, _, _ = run(ui, [{"do": "click", "n": 1}] * 6)
        out = do_task("go")
        self.assertIn("did not change", out)
        self.assertLessEqual(ui.log.count("click"), 3)

    def test_step_limit(self):
        pages = [page(("Button", f"B{i}")) for i in range(40)]
        ui = FakeUI(pages)
        do_task, _, _ = run(ui, [{"do": "click", "n": 1}] * 40)
        self.assertIn(f"all {al.MAX_STEPS} steps", do_task("go"))

    def test_stop_word_stops_the_loop(self):
        from team import interrupt
        ui = FakeUI([page(("Button", "A"))])
        do_task, _, _ = run(ui, [{"do": "click", "n": 1}])
        interrupt.CANCEL.set()
        try:
            self.assertTrue(do_task("go").startswith("STOPPED"))
        finally:
            interrupt.CANCEL.clear()

    def test_quick_key_presses_down(self):
        ui = FakeUI([page(("Button", "A"))])
        _, quick, _ = run(ui, [])
        self.assertTrue(quick("down", "next reel").startswith("Pressed"))
        self.assertIn("key:down", ui.log)


if __name__ == "__main__":
    unittest.main()


class QuickKeyErrors(unittest.TestCase):
    def test_key_press_failure_names_the_reason(self):
        ui = FakeUI([[]])
        def boom(keys): raise RuntimeError("pyautogui blocked")
        ui.hotkey = boom
        _do, quick = al.make_tools(FakeCore(), ui=ui, sleep=lambda s: None)
        out = quick("down", "next reel")
        self.assertTrue(out.startswith("ERROR"))
        self.assertIn("pyautogui blocked", out)
