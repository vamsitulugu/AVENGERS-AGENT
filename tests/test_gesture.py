"""Tests for webcam hand control. Camera, hand model, mouse and keyboard are FAKES (synthetic hands made from geometry):
nothing real is touched. They check the LOGIC. How well the real model sees a real hand is checked on the laptop with `gesture preview`.
Run:  python -m unittest tests.test_gesture -v"""
import math
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
from team import gesture as gs

# ------------------------------------------------------------------ a synthetic hand (picture coordinates, y grows downward, palm size = scale)
_MCP = {"index": (-0.30, -0.95), "middle": (0.0, -1.0), "ring": (0.28, -0.92), "pinky": (0.52, -0.80)}
_IDX = {"index": 5, "middle": 9, "ring": 13, "pinky": 17}


def make_hand(index=False, middle=False, ring=False, pinky=False, pinch=None, wrist=(0.5, 0.7), scale=0.25):
    pts = [None] * 21
    pts[0] = (0.0, 0.0)
    pts[1], pts[2], pts[3], pts[4] = (-0.25, -0.25), (-0.45, -0.5), (-0.60, -0.70), (-0.70, -0.85)       # thumb tucked beside the palm
    for name, up in (("index", index), ("middle", middle), ("ring", ring), ("pinky", pinky)):
        mx, my = _MCP[name]
        i = _IDX[name]
        pts[i] = (mx, my)
        if up:
            pts[i + 1], pts[i + 2], pts[i + 3] = (mx, my - 0.45), (mx, my - 0.75), (mx, my - 1.0)
        else:
            pts[i + 1], pts[i + 2], pts[i + 3] = (mx, my - 0.35), (mx, my), (mx, my + 0.30)
    if pinch == "index":                    # index bent but reaching out, thumb tip touching it
        pts[6], pts[7], pts[8] = (-0.30, -1.40), (-0.30, -1.60), (-0.30, -1.65)
        pts[4] = (-0.27, -1.62)
        pts[3] = (-0.45, -1.2)
    if pinch == "middle":
        pts[10], pts[11], pts[12] = (0.0, -1.45), (0.0, -1.75), (0.0, -2.0)
        pts[4] = (-0.03, -1.95)
        pts[3] = (-0.4, -1.3)
    return [(wrist[0] + x * scale, wrist[1] + y * scale, 0.0) for (x, y) in pts]


POINT = dict(index=True)
PINCH = dict(index=True, pinch="index")
RCLICK = dict(index=True, pinch="middle", middle=True)
TWO = dict(index=True, middle=True)
THREE = dict(index=True, middle=True, ring=True)
PALM = dict(index=True, middle=True, ring=True, pinky=True)
FIST = dict()


class Act:
    """records what would have happened to the mouse and keyboard"""
    def __init__(self):
        self.log = []

    def size(self):
        return 1920, 1080

    def move(self, x, y):
        self.log.append(("move", x, y))

    def down(self):
        self.log.append(("down",))

    def up(self):
        self.log.append(("up",))

    def right_click(self):
        self.log.append(("rclick",))

    def scroll(self, n):
        self.log.append(("scroll", n))

    def hotkey(self, keys):
        self.log.append(("hotkey",) + tuple(keys))

    def media(self, name):
        self.log.append(("media", name))

    def volume(self, n):
        self.log.append(("volume", n))

    def beep(self, f):
        self.log.append(("beep", f))

    def kinds(self):
        return [e[0] for e in self.log]

    def of(self, kind):
        return [e for e in self.log if e[0] == kind]


def drive(tr, hand_fn, seconds, t0=0.0, fps=30):
    """feed the tracker `seconds` of frames. hand_fn(t_rel) -> landmarks | None"""
    n = int(seconds * fps)
    t = t0
    for i in range(n):
        t = t0 + i / fps
        tr.update(t, hand_fn(i / fps))
    return t0 + seconds


def unlocked(cfg=None):
    act = Act()
    tr = gs.Tracker(act, cfg, say=lambda s: None)
    tr.locked = False
    return tr, act


class GeometryTests(unittest.TestCase):
    def test_every_shape_is_named_right(self):
        for shape, name in ((POINT, "point"), (PINCH, "pinch"), (RCLICK, "rclick"), (TWO, "two"), (THREE, "three"), (PALM, "palm"), (FIST, "fist")):
            f = gs.features(make_hand(**shape))
            self.assertEqual(gs.classify(f, "none"), name, shape)

    def test_distance_from_the_camera_does_not_matter(self):
        for scale in (0.12, 0.25, 0.4):
            for shape, name in ((POINT, "point"), (PINCH, "pinch"), (PALM, "palm"), (FIST, "fist")):
                f = gs.features(make_hand(scale=scale, **shape))
                self.assertEqual(gs.classify(f, "none"), name, (scale, shape))

    def test_a_rotated_hand_is_still_read(self):
        def rot(lm, a):
            c, s = math.cos(a), math.sin(a)
            w = lm[0]
            return [(w[0] + (x - w[0]) * c - (y - w[1]) * s, w[1] + (x - w[0]) * s + (y - w[1]) * c, 0) for x, y, _ in lm]
        for a in (-0.5, 0.5):
            self.assertEqual(gs.classify(gs.features(rot(make_hand(**PALM), a)), "none"), "palm")
            self.assertEqual(gs.classify(gs.features(rot(make_hand(**FIST), a)), "none"), "fist")

    def test_a_fist_is_never_a_pinch(self):
        lm = make_hand()
        lm[4] = lm[8]                                   # thumb tip right on the curled index tip
        self.assertEqual(gs.classify(gs.features(lm), "none"), "fist")

    def test_pinch_has_a_gap_between_close_and_open(self):
        lm = make_hand(**PINCH)
        f = gs.features(lm)
        f["pinch_index"] = 0.40                         # between close (0.30) and open (0.50)
        self.assertEqual(gs.classify(f, "pinch"), "pinch")      # already pinched: stays
        self.assertNotEqual(gs.classify(f, "point"), "pinch")   # not pinched yet: does not start


class FilterTests(unittest.TestCase):
    def test_no_jitter_when_still_but_follows_fast_moves(self):
        import random
        random.seed(3)
        f = gs.OneEuro()
        out = [f(i / 30, 0.5 + random.uniform(-0.004, 0.004)) for i in range(120)]
        raw_jit = 0.004
        self.assertLess(max(abs(o - 0.5) for o in out[30:]), raw_jit * 0.7)
        g = gs.OneEuro()
        lag = []
        for i in range(60):
            t = i / 30
            x = 0.2 + 0.6 * (t / 2.0)                   # 0.3 per second: a quick hand move
            lag.append(x - g(t, x))
        self.assertLess(abs(lag[-1]), 0.03)             # follows within 3 percent of the picture

    def test_first_value_passes_straight_through(self):
        self.assertEqual(gs.OneEuro()(0.0, 0.7), 0.7)


class PointAndClickTests(unittest.TestCase):
    def test_pointing_moves_the_cursor_and_is_clamped(self):
        tr, act = unlocked()
        drive(tr, lambda t: make_hand(wrist=(0.5, 0.7), **POINT), 0.5)
        moves = act.of("move")
        self.assertTrue(moves)
        x, y = moves[-1][1:]
        self.assertTrue(0 <= x < 1920 and 0 <= y < 1080)
        far = []
        tr2, act2 = unlocked()
        drive(tr2, lambda t: make_hand(wrist=(0.95, 1.3), **POINT), 0.5)
        self.assertEqual(act2.of("move")[-1][1:], (1919, 1079))

    def test_moving_the_hand_right_moves_the_cursor_right(self):
        tr, act = unlocked()
        drive(tr, lambda t: make_hand(wrist=(0.35 + 0.3 * t, 0.7), **POINT), 1.0)
        xs = [m[1] for m in act.of("move")]
        self.assertGreater(xs[-1], xs[0] + 400)
        self.assertEqual(xs, sorted(xs))                # smooth and in one direction

    def test_a_pinch_presses_and_releases(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**POINT), 0.6)
        t = drive(tr, lambda t: make_hand(**PINCH), 0.4, t0=t)
        self.assertEqual(act.of("down"), [("down",)])
        self.assertEqual(act.of("up"), [])
        drive(tr, lambda t: make_hand(**POINT), 0.4, t0=t)
        self.assertEqual(act.of("up"), [("up",)])
        self.assertLess(act.kinds().index("down"), act.kinds().index("up"))

    def test_the_click_lands_where_you_aimed_not_where_the_fingers_closed(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(wrist=(0.40 + 0.1 * t, 0.7), **POINT), 1.0)        # still moving while about to click
        aim = act.of("move")[-1][1:]
        before = len(act.log)
        drive(tr, lambda t: make_hand(wrist=(0.50 + 0.1 * t, 0.7), **PINCH), 0.4, t0=t)
        i = act.kinds().index("down")
        last_before_down = [e for e in act.log[:i] if e[0] == "move"][-1][1:]
        self.assertLess(abs(last_before_down[0] - aim[0]), 160)          # rewound to a place the hand was a moment ago
        self.assertLess(last_before_down[0], 1919)

    def test_the_pointer_stays_on_the_target_while_the_fingers_close_and_hold(self):
        """closing thumb and finger lowers the fingertip a lot (here about 135 px on screen): the cursor must NOT follow that"""
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**POINT), 0.8)
        aim = act.of("move")[-1][1:]
        n = len(act.log)
        drive(tr, lambda t: make_hand(**PINCH), 1.0, t0=t)
        for e in act.log[n:]:
            if e[0] == "move":
                self.assertLess(math.hypot(e[1] - aim[0], e[2] - aim[1]), 25, e)

    def test_a_click_does_not_wobble_the_pointer(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**POINT), 0.6)
        n = len(act.log)
        drive(tr, lambda t: make_hand(wrist=(0.5 + 0.002 * math.sin(t * 40), 0.7), **PINCH), 0.5, t0=t)
        moved_after_down = [e for e in act.log[n:] if e[0] == "move" and act.log.index(e) > act.kinds().index("down")]
        self.assertEqual(moved_after_down, [])

    def test_pinch_and_move_drags(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**POINT), 0.6)
        drive(tr, lambda t: make_hand(wrist=(0.40 + 0.3 * t, 0.7), **PINCH), 1.0, t0=t)
        after = act.log[act.kinds().index("down"):]
        self.assertGreater(len([e for e in after if e[0] == "move"]), 3)

    def test_losing_the_hand_releases_the_button(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**PINCH), 0.5)
        tr.update(t + 0.1, None)
        self.assertEqual(act.of("up"), [("up",)])

    def test_right_click_fires_once(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**POINT), 0.4)
        t = drive(tr, lambda t: make_hand(**RCLICK), 1.0, t0=t)
        self.assertEqual(act.of("rclick"), [("rclick",)])
        self.assertEqual(act.of("down"), [])

    def test_a_flicker_of_one_frame_does_nothing(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**POINT), 0.4)
        tr.update(t + 0.033, make_hand(**PINCH))
        drive(tr, lambda t: make_hand(**POINT), 0.4, t0=t + 0.066)
        self.assertEqual(act.of("down"), [])


class ScrollVolumeTests(unittest.TestCase):
    def test_two_fingers_up_scrolls_up_and_down_scrolls_down(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(wrist=(0.5, 0.7), **TWO), 0.3)
        drive(tr, lambda t: make_hand(wrist=(0.5, 0.7 - 0.2 * min(t, 0.5)), **TWO), 1.5, t0=t)
        up = sum(e[1] for e in act.of("scroll"))
        self.assertGreater(up, 2)
        tr2, act2 = unlocked()
        t = drive(tr2, lambda t: make_hand(wrist=(0.5, 0.5), **TWO), 0.3)
        drive(tr2, lambda t: make_hand(wrist=(0.5, 0.5 + 0.2 * min(t, 0.5)), **TWO), 1.5, t0=t)
        self.assertLess(sum(e[1] for e in act2.of("scroll")), -2)

    def test_still_hand_does_not_scroll(self):
        tr, act = unlocked()
        drive(tr, lambda t: make_hand(**TWO), 2.0)
        self.assertEqual(act.of("scroll"), [])

    def test_farther_means_faster(self):
        def total(dist):
            tr, act = unlocked()
            t = drive(tr, lambda t: make_hand(wrist=(0.5, 0.7), **TWO), 0.3)
            drive(tr, lambda t: make_hand(wrist=(0.5, 0.7 - dist), **TWO), 1.0, t0=t)
            return sum(e[1] for e in act.of("scroll"))
        self.assertGreater(total(0.25), total(0.10))

    def test_three_fingers_change_the_volume(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(wrist=(0.5, 0.7), **THREE), 0.3)
        drive(tr, lambda t: make_hand(wrist=(0.5, 0.45), **THREE), 1.5, t0=t)
        self.assertGreater(sum(e[1] for e in act.of("volume")), 2)
        self.assertEqual(act.of("scroll"), [])


class SwipeAndMediaTests(unittest.TestCase):
    def _palm_move(self, dx, dy, dur=0.25):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(wrist=(0.5, 0.7), **PALM), 0.4)
        drive(tr, lambda t: make_hand(wrist=(0.5 + dx * min(t / dur, 1), 0.7 + dy * min(t / dur, 1)), **PALM), 0.5, t0=t)
        return act

    def test_swipes(self):
        self.assertIn(("hotkey", "alt", "tab"), self._palm_move(0.30, 0).log)
        self.assertIn(("hotkey", "alt", "shift", "tab"), self._palm_move(-0.30, 0).log)
        self.assertIn(("hotkey", "win", "tab"), self._palm_move(0, -0.30).log)
        self.assertIn(("hotkey", "win", "d"), self._palm_move(0, 0.30).log)

    def test_a_slow_move_is_not_a_swipe(self):
        self.assertEqual(self._palm_move(0.30, 0, dur=1.2).of("hotkey"), [])

    def test_a_small_move_is_not_a_swipe(self):
        self.assertEqual(self._palm_move(0.08, 0).of("hotkey"), [])

    def test_a_diagonal_move_is_not_a_swipe(self):
        self.assertEqual(self._palm_move(0.25, 0.25).of("hotkey"), [])

    def test_one_swipe_fires_once(self):
        act = self._palm_move(0.30, 0)
        self.assertEqual(len(act.of("hotkey")), 1)

    def test_desktop_mode(self):
        tr, act = unlocked({"swipe_mode": "desktops"})
        t = drive(tr, lambda t: make_hand(wrist=(0.5, 0.7), **PALM), 0.4)
        drive(tr, lambda t: make_hand(wrist=(0.5 + 0.3 * min(t / 0.25, 1), 0.7), **PALM), 0.5, t0=t)
        self.assertIn(("hotkey", "ctrl", "win", "right"), act.log)

    def test_fist_held_plays_or_pauses_once(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**PALM), 0.3)
        t = drive(tr, lambda t: make_hand(**FIST), 2.0, t0=t)
        self.assertEqual(act.of("media"), [("media", "playpause")])
        t = drive(tr, lambda t: make_hand(**PALM), 0.3, t0=t)
        drive(tr, lambda t: make_hand(**FIST), 1.0, t0=t)
        self.assertEqual(len(act.of("media")), 2)

    def test_a_quick_fist_does_nothing(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**PALM), 0.3)
        drive(tr, lambda t: make_hand(**FIST), 0.3, t0=t)
        self.assertEqual(act.of("media"), [])


class LockTests(unittest.TestCase):
    def test_starts_locked_and_ignores_everything_but_the_unlock_palm(self):
        act = Act()
        tr = gs.Tracker(act, say=lambda s: None)
        self.assertTrue(tr.locked)
        t = drive(tr, lambda t: make_hand(**POINT), 0.5)
        t = drive(tr, lambda t: make_hand(**PINCH), 0.5, t0=t)
        t = drive(tr, lambda t: make_hand(**FIST), 1.5, t0=t)
        drive(tr, lambda t: make_hand(wrist=(0.5 + 0.4 * min(t / 0.2, 1), 0.7), **PALM), 0.6, t0=t)
        self.assertEqual([k for k in act.kinds() if k != "beep"], [])

    def test_palm_held_still_unlocks_then_locks(self):
        act = Act()
        said = []
        tr = gs.Tracker(act, say=said.append)
        t = drive(tr, lambda t: make_hand(**PALM), 1.4)
        self.assertFalse(tr.locked)
        self.assertEqual(said, ["Hand control unlocked."])
        self.assertIn(("beep", 880), act.log)
        t = drive(tr, lambda t: make_hand(**PALM), 1.4, t0=t)                  # keep holding: no flip-flop
        self.assertFalse(tr.locked)
        t = drive(tr, lambda t: make_hand(**FIST), 0.3, t0=t)
        drive(tr, lambda t: make_hand(**PALM), 1.4, t0=t)
        self.assertTrue(tr.locked)

    def test_a_moving_palm_does_not_unlock(self):
        tr = gs.Tracker(Act(), say=lambda s: None)
        drive(tr, lambda t: make_hand(wrist=(0.4 + 0.1 * math.sin(t * 6), 0.7), **PALM), 3.0)
        self.assertTrue(tr.locked)

    def test_short_palm_does_not_unlock(self):
        tr = gs.Tracker(Act(), say=lambda s: None)
        drive(tr, lambda t: make_hand(**PALM), 0.6)
        self.assertTrue(tr.locked)

    def test_locks_itself_after_a_minute_without_a_hand(self):
        tr, act = unlocked()
        t = drive(tr, lambda t: make_hand(**POINT), 0.5)
        tr.update(t + 30, None)
        self.assertFalse(tr.locked)
        tr.update(t + 61, None)
        self.assertTrue(tr.locked)

    def test_locking_releases_a_held_button(self):
        tr, act = unlocked()
        drive(tr, lambda t: make_hand(**PINCH), 0.5)
        tr._set_locked(True, "x")
        self.assertEqual(act.of("up"), [("up",)])


class SpeedTests(unittest.TestCase):
    def test_a_frame_costs_far_less_than_a_millisecond(self):
        tr, act = unlocked()
        hand = make_hand(**POINT)
        start = time.perf_counter()
        for i in range(2000):
            tr.update(i / 30.0, hand)
        self.assertLess((time.perf_counter() - start) / 2000, 0.001)

    def test_gain_makes_the_cursor_move_further(self):
        def span(g):
            tr, act = unlocked({"gain": g})
            drive(tr, lambda t: make_hand(wrist=(0.45 + 0.1 * t, 0.7), **POINT), 1.0)
            xs = [m[1] for m in act.of("move")]
            return max(xs) - min(xs)
        self.assertGreater(span(2.0), span(1.0) * 1.4)


# ------------------------------------------------------------------ engine and commands
class FakeCam:
    def __init__(self, fail_open=False):
        if fail_open:
            raise RuntimeError("I cannot open the camera.")
        self.released = False
        self.i = 0

    def read(self):
        time.sleep(0.004)
        self.i += 1
        return True, self.i

    def release(self):
        self.released = True


class FakeDet:
    def __init__(self, hand=None):
        self.hand, self.closed = hand, False

    def __call__(self, frame, ts):
        return self.hand

    def close(self):
        self.closed = True


class EngineTests(unittest.TestCase):
    def test_runs_stops_and_releases_everything(self):
        cams, dets = [], []
        act = Act()
        tr = gs.Tracker(act, say=lambda s: None)
        tr.locked = False
        e = gs.Engine(tr, lambda: cams.append(FakeCam()) or cams[-1], lambda: dets.append(FakeDet(make_hand(**PINCH))) or dets[-1])
        e.start()
        time.sleep(0.5)
        self.assertTrue(e.running)
        self.assertGreater(tr.frames, 5)
        e.stop()
        self.assertFalse(e.running)
        self.assertTrue(cams[0].released and dets[0].closed)
        self.assertEqual(act.of("down"), [("down",)])
        self.assertEqual(act.of("up"), [("up",)])               # the button never stays pressed after stop

    def test_a_missing_camera_is_reported(self):
        tr = gs.Tracker(Act(), say=lambda s: None)
        e = gs.Engine(tr, lambda: FakeCam(fail_open=True), lambda: FakeDet())
        e.start()
        self.assertIn("cannot open the camera", e.error)
        self.assertFalse(e.running)

    def test_only_the_newest_frame_is_processed(self):
        seen = []
        slow = FakeDet()
        slow.__class__ = type("Slow", (FakeDet,), {"__call__": lambda s, f, ts: (seen.append(f), time.sleep(0.05), None)[2]})
        tr = gs.Tracker(Act(), say=lambda s: None)
        e = gs.Engine(tr, lambda: FakeCam(), lambda: slow)
        e.start()
        time.sleep(0.6)
        e.stop()
        # camera makes about 150 frames in 0.6 s, the slow detector can do about 12: it must SKIP old frames, not queue them
        self.assertLess(len(seen), 30)
        self.assertGreater(seen[-1], len(seen) * 3)

    def test_idle_off(self):
        tr = gs.Tracker(Act(), {"idle_off": 0.2}, say=lambda s: None)
        stopped = []
        hands = [make_hand(**POINT)]
        det = FakeDet(hands[0])
        e = gs.Engine(tr, lambda: FakeCam(), lambda: det, on_stop=stopped.append)
        e.start()
        time.sleep(0.15)
        det.hand = None
        time.sleep(0.7)
        self.assertFalse(e.running)
        self.assertTrue(any("5 minutes" in s for s in stopped))


class ParseTests(unittest.TestCase):
    def test_commands(self):
        for t, k in (("gesture mode on", "on"), ("start gesture control", "on"), ("turn on hand control", "on"), ("air mouse on", "on"),
                     ("gesture mode", "on"), ("gesture mode off", "off"), ("stop gesture control", "off"), ("turn off the air mouse", "off"),
                     ("gesture status", "status"), ("gesture help", "help"), ("what gestures can you do", "help"),
                     ("gesture preview", "preview"), ("gesture faster", "speed"), ("slow down", None), ("unlock gestures", "lock")):
            p = gs.parse(t)
            self.assertEqual(p[0] if p else None, k, t)

    def test_ordinary_sentences_are_left_alone(self):
        for t in ("open notepad", "give me a hand", "turn on the lights", "hand me the file", "play music", "what is the mouse speed in windows settings please"):
            self.assertIsNone(gs.parse(t), t)


class FakeCore:
    def __init__(self, folder, yes=True):
        self.DATA_DIR = Path(folder)
        self.VOICE_ON, self.LAST_OK, self.said, self.events, self.asked = False, False, [], [], []
        self.TOOLS, self.SPECIALISTS = {}, {"CAPTAIN": {"tools": []}}
        self.SELF_EXPLAINING, self.DISPLAY_TOOLS, self.BRAIN_GROUPS, self.BRAIN_KEYWORDS = set(), set(), {}, {}
        self.yes = yes

    def confirm(self, q):
        self.asked.append(q)
        return self.yes

    def say(self, label, text):
        self.said.append(text)

    def emit(self, kind, **kw):
        self.events.append(kind)

    def _tool(self, *a):
        return {}


def make_gc(yes=True, cam=None, det=None):
    core = FakeCore(tempfile.mkdtemp(), yes)
    said = []
    gc = gs.GestureControl(core, actuator=Act(), cam_factory=cam or (lambda: FakeCam()), det_factory=det or (lambda: FakeDet()),
                           say=said.append)
    return gc, core, said


class ControlTests(unittest.TestCase):
    def test_on_asks_first_and_starts_locked(self):
        gc, core, said = make_gc()
        msg = gc.on()
        self.assertEqual(len(core.asked), 1)
        self.assertIn("LOCKED", msg)
        self.assertTrue(gc.tracker.locked)
        self.assertIn("on", gc.status())
        self.assertIn("off", gc.off())
        self.assertIn("off", gc.status().lower())
        self.assertFalse(gc.engine)

    def test_denied_keeps_the_camera_off(self):
        gc, core, said = make_gc(yes=False)
        self.assertIn("DENIED", gc.on())
        self.assertIsNone(gc.engine)

    def test_camera_error_is_said_plainly(self):
        gc, core, said = make_gc(cam=lambda: FakeCam(fail_open=True))
        self.assertIn("I could not start hand control: I cannot open the camera", gc.on())

    def test_speed_is_remembered_and_clamped(self):
        gc, core, said = make_gc()
        gc.on()
        for _ in range(10):
            gc.speed("faster")
        self.assertLessEqual(gc.load_cfg()["gain"], 3.0)
        self.assertEqual(gc.tracker.cfg["gain"], gc.load_cfg()["gain"])
        for _ in range(20):
            gc.speed("slower")
        self.assertGreaterEqual(gc.load_cfg()["gain"], 0.5)
        gc.off()

    def test_preview_while_off_starts_the_camera_and_does_not_claim_a_window(self):
        gc, core, said = make_gc()
        msg = gc.set_preview("")
        self.assertEqual(len(core.asked), 1)
        self.assertTrue(gc.engine.running and gc.engine.preview)
        self.assertIn("appears above the hologram screen", msg)
        self.assertIn("off", gc.set_preview("off"))
        self.assertFalse(gc.engine.preview)
        gc.off()

    def test_preview_while_denied_stays_off(self):
        gc, core, said = make_gc(yes=False)
        self.assertIn("DENIED", gc.set_preview("on"))
        self.assertIsNone(gc.engine)

    def test_a_window_error_is_said_not_hidden(self):
        gc, core, said = make_gc()
        gc.on()
        import types
        broken = types.SimpleNamespace(imshow=lambda *a: (_ for _ in ()).throw(RuntimeError("not implemented")))
        real = sys.modules.get("cv2")
        class Fr:
            shape = (480, 640, 3)
            def copy(self): return self
        sys.modules["cv2"] = broken
        try:
            gc.engine._show(Fr(), None)
        finally:
            if real is not None:
                sys.modules["cv2"] = real
            else:
                del sys.modules["cv2"]
        self.assertTrue(any("could not be drawn" in s for s in said))
        self.assertFalse(gc.engine.preview)
        gc.off()

    def test_lock_command(self):
        gc, core, said = make_gc()
        gc.on()
        gc.lock("unlock")
        self.assertFalse(gc.tracker.locked)
        gc.lock("lock")
        self.assertTrue(gc.tracker.locked)
        gc.off()

    def test_face_scan_borrows_the_camera_and_gives_it_back(self):
        cams = []
        gc, core, said = make_gc(cam=lambda: cams.append(FakeCam()) or cams[-1])
        gc.on()
        resume = gc.pause_for_camera()
        self.assertTrue(cams[0].released)
        self.assertIsNone(gc.engine)
        resume()
        self.assertTrue(gc.engine.running)
        self.assertEqual(len(cams), 2)
        gc.off()

    def test_pause_when_off_is_harmless(self):
        gc, core, said = make_gc()
        gc.pause_for_camera()()
        self.assertIsNone(gc.engine)

    def test_handle_end_to_end(self):
        core = FakeCore(tempfile.mkdtemp())
        gs.GEST = None
        gs.install(core)
        gs.GEST._act = Act()
        gs.GEST._cam = lambda: FakeCam()
        gs.GEST._det = lambda: FakeDet()
        gs.GEST._say_fn = lambda t: None
        try:
            log = []
            self.assertFalse(gs.handle("open notepad", log))
            self.assertTrue(gs.handle("gesture mode on", log))
            self.assertIn("Hand control is on", log[0][1])
            self.assertTrue(core.LAST_OK)
            self.assertTrue(gs.handle("gesture help", log))
            self.assertIn("Point", log[1][1])
            gs.emergency_stop()
            self.assertIsNone(gs.GEST.engine)
            self.assertTrue(gs.handle("gesture mode off", log))
            self.assertIn("already off", log[2][1])
            self.assertIn("gesture_mode", core.TOOLS)
        finally:
            gs.GEST.shutdown()
            gs.GEST = None


class ModelTests(unittest.TestCase):
    def test_existing_model_is_reused_without_the_internet(self):
        d = tempfile.mkdtemp()
        p = Path(d) / gs.MODEL_NAME
        p.write_bytes(b"x" * 2_000_000)
        self.assertEqual(gs.ensure_model(d), str(p))

    def test_failed_download_gives_a_plain_message_and_no_half_file(self):
        d = tempfile.mkdtemp()
        old = gs.urllib.request.urlretrieve
        gs.urllib.request.urlretrieve = lambda u, p: (_ for _ in ()).throw(OSError("offline"))
        try:
            with self.assertRaises(RuntimeError) as cm:
                gs.ensure_model(d)
            self.assertIn("could not download the hand model", str(cm.exception))
            self.assertEqual(os.listdir(d), [])
        finally:
            gs.urllib.request.urlretrieve = old


if __name__ == "__main__":
    unittest.main()
