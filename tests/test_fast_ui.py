"""Phase 75: live control map and the one UI thread."""
import threading
import unittest

from team import fast_ui as fu


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class Ctl:
    def __init__(self, name):
        self.Name = name


class Setup(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.fg = (1, "GitHub - Google Chrome")
        self.page = [("Pull requests", "Hyperlink", Ctl("Pull requests")), ("Issues", "Hyperlink", Ctl("Issues")), ("Run", "Button", Ctl("Run")), ("Run", "Button", Ctl("Run"))]
        self.walks = 0

        def walker(hwnd):
            self.walks += 1
            return [(n, k, Ctl(c.Name)) for n, k, c in self.page]   # fresh COM-like objects every walk
        self.index = fu.ControlIndex(walker, lambda: self.fg, clock=self.clock)


class Index(Setup):
    def test_second_lookup_is_from_memory(self):
        self.index.get()
        self.index.get()
        self.assertEqual(self.walks, 1)
        self.assertEqual(self.index.stats["hits"], 1)

    def test_new_window_or_title_reads_again(self):
        self.index.get()
        self.fg = (1, "Issues - Google Chrome")
        self.index.get()
        self.fg = (2, "Notepad")
        self.index.get()
        self.assertEqual(self.walks, 3)

    def test_old_map_is_read_again(self):
        self.index.get()
        self.clock.t += 5
        self.index.get()
        self.assertEqual(self.walks, 2)
        self.index.live = False
        self.clock.t += 1.5
        self.index.get()
        self.assertEqual(self.walks, 3)

    def test_after_a_click_the_map_is_old(self):
        self.index.get()
        self.index.invalidate()
        self.index.get()
        self.assertEqual(self.walks, 2)

    def test_background_waits_until_the_window_is_still_then_reads_once(self):
        self.assertFalse(self.index.warm())      # first sight of this window
        self.clock.t += 0.1
        self.assertFalse(self.index.warm())      # not still yet
        self.clock.t += 0.5
        self.assertTrue(self.index.warm())       # still: read it
        self.assertFalse(self.index.warm())      # fresh: nothing to do
        self.assertEqual(self.walks, 1)
        self.clock.t += 2.5
        self.assertTrue(self.index.warm())       # old: read again
        self.assertEqual(self.walks, 2)

    def test_background_never_reads_bank_or_avengers_windows(self):
        self.index.allowed = lambda t: "bank" not in t.lower()
        self.fg = (3, "My Bank - Google Chrome")
        self.index.warm()
        self.clock.t += 1
        self.assertFalse(self.index.warm())
        self.assertEqual(self.walks, 0)

    def test_live_off_means_no_background_reads(self):
        self.index.live = False
        self.index.warm()
        self.clock.t += 1
        self.assertFalse(self.index.warm())
        self.assertEqual(self.walks, 0)

    def test_background_slows_down_after_a_slow_read(self):
        orig = self.index.walker

        def slow(hwnd):
            self.clock.t += 2.0
            return orig(hwnd)
        self.index.walker = slow
        self.index.warm()
        self.clock.t += 1
        self.assertTrue(self.index.warm())
        self.clock.t += 3
        self.assertFalse(self.index.warm())      # a 2 s read: the next one waits 6 s
        self.clock.t += 4
        self.assertTrue(self.index.warm())

    def test_stale_control_is_found_again_by_name_and_place(self):
        items = self.index.get()
        second_run = items[3][2]
        second_run.Name = "Something else"       # the page moved on
        ok, _ = self.index.same_control(second_run, None)
        self.assertFalse(ok)
        again = self.index.find_again(second_run)
        self.assertEqual(again.Name, "Run")
        self.assertIsNot(again, second_run)
        self.assertEqual(self.walks, 2)

    def test_long_names_still_match(self):
        long_name = "Pull request number one hundred and twenty three with a very long title indeed"
        self.page = [(long_name[:80], "Hyperlink", Ctl(long_name))]
        c = self.index.get()[0][2]
        self.assertTrue(self.index.same_control(c, None)[0])


class Worker(unittest.TestCase):
    def test_everything_runs_on_one_thread_and_idle_ticks_run_there_too(self):
        seen, ticks = [], []
        w = fu.UiaWorker(tick=lambda: ticks.append(threading.get_ident()), tick_every=0.02)
        w.run(lambda: seen.append(threading.get_ident()))
        w.run(lambda: seen.append(threading.get_ident()))
        import time
        time.sleep(0.15)
        self.assertEqual(len(set(seen)), 1)
        self.assertNotEqual(seen[0], threading.get_ident())
        self.assertTrue(ticks and set(ticks) == set(seen))

    def test_errors_come_back_to_the_caller(self):
        w = fu.UiaWorker()
        with self.assertRaises(ValueError):
            w.run(lambda: (_ for _ in ()).throw(ValueError("x")))

    def test_a_failing_tick_does_not_stop_the_worker(self):
        w = fu.UiaWorker(tick=lambda: 1 / 0, tick_every=0.01)
        import time
        time.sleep(0.05)
        self.assertEqual(w.run(lambda: 7), 7)

    def test_calling_from_the_worker_itself_does_not_deadlock(self):
        w = fu.UiaWorker()
        self.assertEqual(w.run(lambda: w.run(lambda: 5)), 5)


class FakeEnv:
    def __init__(self):
        self.clicked = []

    def controls(self):
        return [("slow", "Button", None)]

    def click_control(self, c):
        self.clicked.append(c.Name)

    def text_of(self, c):
        return c.Name


class Patch(Setup):
    def test_env_uses_the_map_and_clicks_on_the_ui_thread(self):
        worker = fu.UiaWorker()
        undo = fu.patch_env(FakeEnv, worker, self.index)
        try:
            env = FakeEnv()
            items = env.controls()
            self.assertEqual([i[0] for i in items], ["Pull requests", "Issues", "Run", "Run"])
            env.controls()
            self.assertEqual(self.walks, 1)
            env.click_control(items[0][2])
            self.assertEqual(env.clicked, ["Pull requests"])
            env.controls()
            self.assertEqual(self.walks, 2)      # the click made the map old
            self.assertEqual(env.text_of(items[1][2]), "Issues")
        finally:
            undo()
        self.assertEqual(FakeEnv().controls(), [("slow", "Button", None)])

    def test_a_stale_click_is_redirected_to_the_fresh_control(self):
        worker = fu.UiaWorker()
        self.addCleanup(fu.patch_env(FakeEnv, worker, self.index))
        env = FakeEnv()
        stale = env.controls()[1][2]
        stale.Name = "Gone"
        env.click_control(stale)
        self.assertEqual(env.clicked, ["Issues"])

    def test_a_control_that_is_gone_is_an_error_not_a_wrong_click(self):
        worker = fu.UiaWorker()
        self.addCleanup(fu.patch_env(FakeEnv, worker, self.index))
        env = FakeEnv()
        c = env.controls()[1][2]
        c.Name = "Gone"
        self.page = [("Other", "Button", Ctl("Other"))]
        with self.assertRaises(RuntimeError):
            env.click_control(c)
        self.assertEqual(env.clicked, [])


class Words(unittest.TestCase):
    def test_live_mode_phrases(self):
        self.assertEqual(fu.live_fast("live mode on")[0][2], {"state": "on"})
        self.assertEqual(fu.live_fast("turn on live mode")[0][2], {"state": "on"})
        self.assertEqual(fu.live_fast("start watching my screen")[0][2], {"state": "on"})
        self.assertEqual(fu.live_fast("live mode off")[0][2], {"state": "off"})
        self.assertEqual(fu.live_fast("turn off live mode")[0][2], {"state": "off"})
        self.assertEqual(fu.live_fast("stop watching my screen")[0][2], {"state": "off"})
        self.assertEqual(fu.live_fast("live mode status")[0][2], {"state": "status"})
        self.assertIsNone(fu.live_fast("open github"))
        self.assertIsNone(fu.live_fast("what is live music"))

    def test_fast_line_has_no_follow_up_question_and_names_failures(self):
        brief = lambda t: str(t)[:100]
        self.assertEqual(fu.fast_line("Clicked \"Run\" in GitHub.", True, brief), "Clicked \"Run\" in GitHub.")
        self.assertTrue(fu.fast_line("ERROR: I see no button called \"x\".", False, brief).startswith("Sorry boss. I see no button"))


if __name__ == "__main__":
    unittest.main()
