"""Closing the lab window must close the whole app. Run from the repo root:  python -m unittest tests.test_avengers_lab_lifecycle -v"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["AVENGERS_LAB_PORT"] = "18766"

import avengers_lab  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class LifeTests(unittest.TestCase):
    def make(self, window=False):
        self.clock, self.win = Clock(), [window]
        self.life = avengers_lab.Life(window_open=lambda: self.win[0], clock=self.clock)
        return self.life

    def test_healthy_window_keeps_running(self):
        life = self.make(window=True)
        for _ in range(100):
            self.clock.t += 3
            life.alive()
            self.assertIsNone(life.check())

    def test_goodbye_then_window_gone_quits_after_grace(self):
        life = self.make(window=False)
        life.alive()
        self.clock.t += 5
        life.goodbye()
        self.clock.t += 3
        self.assertIsNone(life.check())             # still inside the grace time
        self.clock.t += 6
        self.assertIn("closed", life.check())

    def test_refresh_comes_back_and_keeps_running(self):
        life = self.make(window=False)
        life.alive()
        life.goodbye()
        self.clock.t += 2
        life.alive()                                # the reloaded page says hello again
        self.clock.t += 60
        life.alive()
        self.assertIsNone(life.check())

    def test_goodbye_but_window_still_on_screen_keeps_running(self):
        life = self.make(window=True)               # e.g. a second lab window is still open
        life.alive()
        life.goodbye()
        self.clock.t += 30
        self.assertIsNone(life.check())

    def test_crashed_window_is_noticed_without_goodbye(self):
        life = self.make(window=False)
        life.alive()
        self.clock.t += 100
        self.assertIsNone(life.check())
        self.clock.t += 60
        self.assertIsNotNone(life.check())

    def test_minimised_window_keeps_running_even_if_page_sleeps(self):
        life = self.make(window=True)
        life.alive()
        self.clock.t += 3600
        self.assertIsNone(life.check())

    def test_window_that_never_opened(self):
        life = self.make(window=False)
        self.clock.t += 100
        self.assertIsNone(life.check())
        self.clock.t += 30
        self.assertIsNotNone(life.check())

    def test_page_actions_are_registered(self):
        self.assertEqual(avengers_lab.ACTIONS["alive"]({}), {"ok": True})
        self.assertIn("bye", avengers_lab.ACTIONS)


class StopSilencesEverything(unittest.TestCase):
    def test_backend_stop_stops_ears_and_voice(self):
        import types
        import avengers_voice
        import lab_backend
        from lab_bridge import LabState
        b = lab_backend.Backend(LabState(), modules=types.SimpleNamespace(core=types.SimpleNamespace(SPEAK_HOOK=None)))
        stopped = []
        b.ears = types.SimpleNamespace(stop=lambda: stopped.append("ears"))
        b.stop()
        self.assertEqual(stopped, ["ears"])
        self.assertIsNone(b.ears)
        self.assertTrue(avengers_voice._STOP.is_set())
        b._start_ears()                              # talk mode can no longer restart the mic after closing
        self.assertIsNone(b.ears)
        avengers_voice._STOP.clear()


if __name__ == "__main__":
    unittest.main()
