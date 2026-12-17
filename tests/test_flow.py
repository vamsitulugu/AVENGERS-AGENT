"""Phase 70 tests: instant workflow. Windows, keys, clipboard and mouse are small FAKES; nothing real is touched.
Run:  python -m unittest tests.test_flow -v"""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
import avengers_core as core
from team import flow


class FakeCore:
    def __init__(self): self.asked, self.approve, self.TOOLS = [], True, {}
    def confirm(self, m): self.asked.append(m); return self.approve


class FakeEnv:
    sleep = staticmethod(lambda s: None)
    def __init__(self, title="GitHub - Google Chrome", url="https://github.com/vamsitulugu/AVENGERS-AGENT/pulls", under=("Run", "Button")):
        self.title, self.url, self.under_ = title, url, under
        self.log, self.clip, self.last_hotkey = [], "old clipboard", None
    def foreground(self): return self.title
    def hotkey(self, *k):
        self.log.append("+".join(k))
        if k == ("ctrl", "c"):
            self.clip = self.url
    def press(self, k): self.log.append(k)
    def clip_get(self): return self.clip
    def clip_set(self, t): self.clip = t
    def pointer(self): return (10, 20)
    def under(self, x, y): return self.under_
    def click_at(self, x, y): self.log.append(f"click@{x},{y}")
    items = []
    def controls(self): return self.items
    def click_control(self, c): self.log.append(f"ctl:{c}")
    def text_of(self, c): return {"code1": "print('hi')"}.get(c, str(c))


def tools(env, core_=None):
    flow.WIN = True   # the fakes stand in for Windows
    return flow.make_tools(core_ or FakeCore(), env=env, sleep=lambda s: None)


class Rules(unittest.TestCase):
    def setUp(self):
        flow.STATE["target"] = ""

    def base(self, text):
        return core.fast_command.__wrapped__(text) if hasattr(core.fast_command, "__wrapped__") else _plain(text)

    def test_your_example_sentence_by_sentence(self):
        flow.note("open_site", {"name": "github"}, True)
        self.assertEqual(flow.clause_flow("go to that tab"), ("HULK", "window_do", {"action": "focus", "target": "github"}))
        self.assertEqual(flow.clause_flow("click that button")[1], "click_here")
        self.assertEqual(flow.clause_flow("go back to home page")[1], "go_home")
        self.assertEqual(flow.clause_flow("copy that to my clipboard"), ("IRON_MAN", "edit_do", {"action": "copy"}))
        self.assertEqual(flow.clause_flow("paste that here"), ("IRON_MAN", "edit_do", {"action": "paste"}))

    def test_that_needs_something_to_mean(self):
        self.assertIsNone(flow.clause_flow("go to that tab"))   # nothing opened yet: no guess

    def test_chain_in_one_sentence(self):
        flow.note("open_site", {"name": "github"}, True)
        calls = flow.flow_fast("copy that and then open chrome and paste it", lambda c: [("HULK", "open_app", {"name": "chrome"})] if "chrome" in c else None)
        self.assertEqual([c[1] for c in calls], ["edit_do", "open_app", "edit_do"])

    def test_part_not_understood_means_nothing_runs_here(self):
        self.assertIsNone(flow.flow_fast("copy that and then do my taxes", lambda c: None))

    def test_dictation_and_typing_are_never_interpreted(self):
        self.assertIsNone(flow.flow_fast("copy that", lambda c: None, dictating=True))
        self.assertIsNone(flow.flow_fast("type paste it and copy that", lambda c: None))

    def test_ordinary_single_clause_is_left_alone(self):
        self.assertIsNone(flow.flow_fast("open github", lambda c: [("HULK", "open_site", {"name": "github"})]))

    def test_open_a_new_tab_and_paste(self):
        calls = flow.flow_fast("open a new tab and paste", lambda c: None)
        self.assertEqual([c[2].get("action") for c in calls], ["new_tab", "paste"])


class Tools(unittest.TestCase):
    def test_click_here_clicks_under_the_pointer(self):
        env = FakeEnv()
        click_here = tools(env)[0]
        self.assertIn("Clicked", click_here())
        self.assertIn("click@10,20", env.log)

    def test_click_here_asks_before_send_and_denial_stops(self):
        env, c = FakeEnv(under=("Send message", "Button")), FakeCore()
        c.approve = False
        out = tools(env, c)[0]()
        self.assertTrue(out.startswith("DENIED"))
        self.assertEqual(env.log, [])
        self.assertEqual(len(c.asked), 1)

    def test_click_here_never_clicks_secret_boxes_or_bank_windows(self):
        self.assertTrue(tools(FakeEnv(under=("Password", "Edit")))[0]().startswith("BLOCKED"))
        self.assertTrue(tools(FakeEnv(title="HDFC NetBanking - Google Chrome"))[0]().startswith("BLOCKED"))

    def test_go_home_goes_to_the_site_home_and_restores_clipboard(self):
        env = FakeEnv()
        out = tools(env)[1]()
        self.assertIn("https://github.com/", out)
        self.assertIn("enter", env.log)
        self.assertEqual(env.clip, "old clipboard")

    def test_go_home_outside_a_browser_does_nothing(self):
        env = FakeEnv(title="Untitled - Notepad")
        self.assertTrue(tools(env)[1]().startswith("ERROR"))
        self.assertEqual(env.log, [])

    def test_copy_url_leaves_the_link_on_the_clipboard(self):
        env = FakeEnv()
        out = tools(env)[2]()
        self.assertIn("github.com", out)
        self.assertEqual(env.clip, env.url)

    def test_settle_waits_only_until_the_window_changes(self):
        waits, titles = [], iter(["A", "A", "B"])
        flow.WIN = True
        total = flow.settle("A", sleep=waits.append, title=lambda: next(titles))
        self.assertLess(total, 0.6)


class Named(unittest.TestCase):
    ITEMS = [("GitHub", "TabItem", "tab-gh"), ("Claude", "TabItem", "tab-cl"), ("Run", "Button", "btn-run"),
             ("Run workflow", "Button", "btn-rw"), ("Send message", "Button", "btn-send"), ("Docs", "Hyperlink", "lnk-docs"),
             ("Password", "Edit", "pw"), ("code", "Edit", "code1")]

    def env(self, **kw):
        e = FakeEnv(**kw); e.items = list(self.ITEMS); return e

    def test_you_say_the_name_and_it_is_understood(self):
        self.assertEqual(flow.clause_flow("go to github tab"), ("IRON_MAN", "goto_tab", {"name": "github"}))
        self.assertEqual(flow.clause_flow("switch to the claude tab"), ("IRON_MAN", "goto_tab", {"name": "claude"}))
        self.assertEqual(flow.clause_flow("click run button"), ("IRON_MAN", "click_named", {"name": "run", "kind": "button"}))
        self.assertEqual(flow.clause_flow("click on the docs link"), ("IRON_MAN", "click_named", {"name": "docs", "kind": "link"}))
        self.assertEqual(flow.clause_flow("copy the code"), ("IRON_MAN", "copy_named", {"name": "code"}))
        self.assertIsNone(flow.clause_flow("go to next tab and"))   # not a name
        self.assertIsNone(flow.clause_flow("press enter"))           # a key, not a button
        self.assertEqual(flow.clause_flow("go to the next tab")[2], {"action": "next_tab"})

    def test_goto_tab_clicks_the_matching_tab(self):
        env = self.env(); out = tools(env)[3]("github")
        self.assertIn("Switched", out); self.assertIn("ctl:tab-gh", env.log)

    def test_goto_tab_falls_back_to_other_windows(self):
        c = FakeCore(); c.TOOLS["window_do"] = (lambda **kw: "Brought notes to the front.", None)
        out = tools(self.env(), c)[3]("notes")
        self.assertEqual(out, "Brought notes to the front.")

    def test_click_named_prefers_the_exact_name(self):
        env = self.env(); out = tools(env)[4]("run", "button")
        self.assertIn("Clicked", out); self.assertIn("ctl:btn-run", env.log)

    def test_click_named_partial_name_and_ambiguity(self):
        env = self.env(); tools(env)[4]("run workflow", "button")
        self.assertIn("ctl:btn-rw", env.log)
        e2 = FakeEnv(); e2.items = [("Save draft", "Button", "a"), ("Save as", "Button", "b")]
        self.assertTrue(tools(e2)[4]("save", "button").startswith("ERROR"))
        self.assertEqual(e2.log, [])

    def test_click_named_asks_before_send_and_never_touches_secrets(self):
        env, c = self.env(), FakeCore(); c.approve = False
        self.assertTrue(tools(env, c)[4]("send message", "button").startswith("DENIED"))
        self.assertEqual(env.log, [])
        self.assertTrue(tools(self.env())[4]("password", "")[:7] == "BLOCKED")

    def test_copy_named_copies_the_text(self):
        env = self.env(); out = tools(env)[5]("code")
        self.assertIn("Copied", out); self.assertEqual(env.clip, "print('hi')")

    def test_copy_named_refuses_secret_boxes(self):
        self.assertTrue(tools(self.env())[5]("password").startswith("BLOCKED"))


def _plain(text):
    return None


if __name__ == "__main__":
    unittest.main()
