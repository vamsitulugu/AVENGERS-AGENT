"""Hand and finger control from the webcam (air mouse + gestures). Local only: no frame is saved or sent anywhere.

  say / type:  gesture mode on | gesture mode off | gesture status | gesture preview | gesture help
               gesture faster / slower              (cursor speed)      lock gestures / unlock gestures
  After "on" the hand control starts LOCKED. Hold an OPEN PALM still for 1 second to unlock (a short beep). Same again to lock.

  Gesture              Shape of the hand                              What it does
  ------------------   --------------------------------------------   ------------------------------------------
  Point                index finger up, other fingers curled          moves the mouse cursor (smoothed)
  Pinch                thumb tip touches index tip                    left button DOWN while pinched, UP when released
                                                                      (quick pinch = click, pinch and move = drag, two pinches = double click)
  Right click          thumb tip touches MIDDLE finger tip            right click
  Two fingers          index + middle up                              scroll: move the hand up / down (further = faster)
  Three fingers        index + middle + ring up                       volume: move the hand up / down
  Open palm swipe      all fingers open, fast move left / right       switch window (Alt+Tab / Alt+Shift+Tab)
                       fast move up / down                            Task View (Win+Tab) / show desktop (Win+D)
  Fist held 0.6 s      all fingers closed                             play / pause the music or video
  Open palm held 1 s   all fingers open, hand still                   lock / unlock

How it stays smooth and fast:
  - the camera is read in its own thread and only the NEWEST frame is processed (old frames are dropped, so there is no growing lag)
  - MediaPipe hand model (21 points per hand) runs on the CPU
  - a One-Euro filter on the cursor: nearly no jitter when the hand is still, almost no lag when it moves fast
  - the click lands where you were aiming: when a pinch starts, the cursor is put back to where it was 0.12 s earlier
  - the mouse is moved with the Windows API directly (SetCursorPos), not through a slow automation library
  - finger positions are judged against the size of your palm, so distance from the camera does not matter much

Safety:
  - starts locked; the camera starts only after you confirm; it stops with "gesture mode off", Emergency Stop or 5 minutes without a hand
  - if the hand leaves the picture the mouse button is released at once; after 60 s without a hand it locks again
  - it cannot click inside Windows admin (UAC) windows, and does nothing on a locked PC
  - mouse, keys and media keys only: it never types text and never runs commands

First use needs:   pip install mediapipe        (the hand model, about 8 MB, downloads once to the data folder)
Tuning: the thresholds are in <data>/gesture.json. "gesture preview" shows, above the hero's hologram screen, the hand skeleton and the numbers
  (pinch ratio, fingers) so you can see why a gesture was or was not seen. Turn the feature off with AVENGERS_GESTURE=0.
"""
import json
import math
import os
import re
import threading
import time
import urllib.request
from collections import deque

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
MODEL_NAME = "hand_landmarker.task"

DEFAULTS = {
    "gain": 1.0,                    # cursor speed (smaller active box = faster cursor)
    "box": [0.18, 0.12, 0.82, 0.72],  # part of the camera picture that maps to the whole screen (x0, y0, x1, y1)
    "pinch_close": 0.30,            # thumb-to-fingertip distance / palm size: below this = pinched
    "pinch_freeze": 0.60,           # while pointing, the cursor holds still once the thumb is this close to the index tip
    "pinch_open": 0.50,             # above this = released (the gap between the two stops flicker)
    "fist_tip_dist": 0.85,          # an index tip nearer than this to the palm centre means a closed fist, not a pinch
    "ext_ratio": 1.10,              # fingertip must be this much farther from the wrist than the middle joint
    "debounce": 0.05,               # seconds a new gesture must be steady before it counts
    "click_hold_px": 18,             # a pinch must move this many screen pixels before it becomes a drag (keeps clicks steady)
    "aim_rewind": 0.12,             # seconds the cursor is put back when a pinch starts
    "scroll_dead": 0.03, "scroll_speed": 50.0,
    "volume_dead": 0.04, "volume_speed": 14.0,
    "swipe_dist": 0.20, "swipe_speed": 1.1, "swipe_cooldown": 0.9,
    "fist_hold": 0.6, "palm_hold": 1.0, "palm_still": 0.04,
    "unlock_timeout": 60.0, "idle_off": 300.0,
    "swipe_mode": "windows",        # "windows" = Alt+Tab | "desktops" = Ctrl+Win+Left/Right
}

WRIST, THUMB_TIP, INDEX_MCP, INDEX_PIP, INDEX_TIP = 0, 4, 5, 6, 8
MIDDLE_MCP, MIDDLE_PIP, MIDDLE_TIP = 9, 10, 12
RING_MCP, RING_PIP, RING_TIP = 13, 14, 16
PINKY_MCP, PINKY_PIP, PINKY_TIP = 17, 18, 20
_FINGERS = {"index": (5, 6, 8), "middle": (9, 10, 12), "ring": (13, 14, 16), "pinky": (17, 18, 20)}

_SAY = threading.Lock()
GEST = None


# ================================================================== geometry (pure functions: easy to test)
def _d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def features(lm, cfg=DEFAULTS):
    """21 landmarks [(x, y, z) in 0..1 picture coordinates] -> measurements that do not depend on how far the hand is from the camera."""
    palm = max(_d(lm[WRIST], lm[MIDDLE_MCP]), 1e-6)
    ratio = cfg["ext_ratio"]
    ext = {}
    for name, (mcp, pip, tip) in _FINGERS.items():
        tw, pw, mw = _d(lm[tip], lm[WRIST]), _d(lm[pip], lm[WRIST]), _d(lm[mcp], lm[WRIST])
        ext[name] = tw > pw * ratio and tw > mw * 1.15
    cx = sum(lm[i][0] for i in (0, 5, 9, 13, 17)) / 5.0
    cy = sum(lm[i][1] for i in (0, 5, 9, 13, 17)) / 5.0
    return {
        "palm": palm, "ext": ext, "center": (cx, cy),
        "pinch_index": _d(lm[THUMB_TIP], lm[INDEX_TIP]) / palm,
        "pinch_middle": _d(lm[THUMB_TIP], lm[MIDDLE_TIP]) / palm,
        "index_far": _d(lm[INDEX_TIP], (cx, cy)) / palm,
        "middle_far": _d(lm[MIDDLE_TIP], (cx, cy)) / palm,
        "tip": (lm[INDEX_TIP][0], lm[INDEX_TIP][1]),
        "mid": ((lm[THUMB_TIP][0] + lm[INDEX_TIP][0]) / 2.0, (lm[THUMB_TIP][1] + lm[INDEX_TIP][1]) / 2.0),
    }


def classify(f, prev, cfg=DEFAULTS):
    """-> gesture name: pinch | rclick | point | two | three | palm | fist | none.   `prev` is last frame's name (pinch needs hysteresis)."""
    close, opn = cfg["pinch_close"], cfg["pinch_open"]
    e = f["ext"]
    pi, pm = f["pinch_index"], f["pinch_middle"]
    ci = pi < (opn if prev == "pinch" else close) and (prev == "pinch" or f["index_far"] >= cfg["fist_tip_dist"])
    cm = pm < (opn if prev == "rclick" else close) and (prev == "rclick" or f["middle_far"] >= cfg["fist_tip_dist"])
    if ci and cm:                       # the thumb is near both fingertips: the nearer one wins
        return "pinch" if pi <= pm else "rclick"
    if ci:
        return "pinch"
    if cm:
        return "rclick"
    n = (e["index"], e["middle"], e["ring"], e["pinky"])
    if n == (True, False, False, False):
        return "point"
    if n == (True, True, False, False):
        return "two"
    if n == (True, True, True, False):
        return "three"
    if all(n):
        return "palm"
    if not any(n):
        return "fist"
    return "none"


class OneEuro:
    """One-Euro filter: strong smoothing when the signal moves slowly (no jitter), little smoothing when it moves fast (no lag)."""
    def __init__(self, min_cutoff=1.5, beta=8.0, dcutoff=1.0):
        self.min_cutoff, self.beta, self.dcutoff = min_cutoff, beta, dcutoff
        self.t = self.x = self.dx = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, t, x):
        if self.t is None:
            self.t, self.x, self.dx = t, x, 0.0
            return x
        dt = max(t - self.t, 1e-3)
        dx = (x - self.x) / dt
        ad = self._alpha(self.dcutoff, dt)
        self.dx = ad * dx + (1 - ad) * self.dx
        a = self._alpha(self.min_cutoff + self.beta * abs(self.dx), dt)
        self.x = a * x + (1 - a) * self.x
        self.t = t
        return self.x

    def reset(self):
        self.t = self.x = self.dx = None


class Filter2D:
    def __init__(self):
        self.fx, self.fy = OneEuro(), OneEuro()

    def __call__(self, t, p):
        return self.fx(t, p[0]), self.fy(t, p[1])

    def reset(self):
        self.fx.reset()
        self.fy.reset()


# ================================================================== what the hand does (the tracker is pure: time and landmarks in, actions out)
class Tracker:
    """Feed it update(t, landmarks_or_None) for every camera frame. It calls the actuator (mouse / keys). Nothing here touches Windows."""

    def __init__(self, act, cfg=None, say=None):
        self.act = act
        self.cfg = dict(DEFAULTS, **(cfg or {}))
        self._say = say or (lambda text: None)
        self.locked = True
        self.gesture = "none"
        self.last_seen = None
        self.last_action = ""
        self.frames = 0
        self.metrics = {}
        self._reset_motion()

    # ---- helpers
    def _reset_motion(self):
        self._filt = Filter2D()
        self._hist = deque()                 # (t, x, y) of the pointer, for the aim rewind
        self._chist = deque()                # (t, cx, cy) of the palm centre, for swipes and holds
        self._cand, self._cand_t = "none", 0.0
        self._down = False
        self._anchor = None
        self._acc = 0.0
        self._acc_t = None
        self._palm_t = None
        self._palm_done = False
        self._fist_t = None
        self._fist_done = False
        self._swipe_t = -1e9
        self._rclick_t = -1e9
        self._last_px = None
        self._pinch_t, self._pinch_origin, self._pinch_free = 0.0, None, False
        self._pinch_off = (0.0, 0.0)

    def _do(self, text):
        self.last_action = text

    def _screen(self, p):
        x0, y0, x1, y1 = self.cfg["box"]
        g = max(0.3, float(self.cfg["gain"]))
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        hw, hh = (x1 - x0) / 2.0 / g, (y1 - y0) / 2.0 / g
        nx = min(1.0, max(0.0, (p[0] - (cx - hw)) / (2 * hw)))
        ny = min(1.0, max(0.0, (p[1] - (cy - hh)) / (2 * hh)))
        W, H = self.act.size()
        return int(round(nx * (W - 1))), int(round(ny * (H - 1)))

    def _move_to(self, p):
        px = self._screen(p)
        if self._last_px is None or abs(px[0] - self._last_px[0]) + abs(px[1] - self._last_px[1]) >= 2:
            self.act.move(*px)
            self._last_px = px

    def release_all(self):
        if self._down:
            self.act.up()
            self._down = False
        self._acc = 0.0

    # ---- the frame loop
    def update(self, t, lm):
        self.frames += 1
        if lm is None:
            self._lost(t)
            return self.gesture
        self.last_seen = t
        f = features(lm, self.cfg)
        self.metrics = {"pinch": round(f["pinch_index"], 2), "rpinch": round(f["pinch_middle"], 2),
                        "fingers": "".join(k[0] for k, v in f["ext"].items() if v) or "-"}
        raw = classify(f, self.gesture, self.cfg)
        g = self._debounce(t, raw)
        cx, cy = f["center"]
        self._chist.append((t, cx, cy))
        while self._chist and t - self._chist[0][0] > 1.6:
            self._chist.popleft()
        if g != self.gesture:
            self._leave(self.gesture)
            self.gesture = g
            self._enter(t, g, f)
        self._palm_lock(t, g)
        if not self.locked:
            self._run(t, g, f)
        return self.gesture

    def _debounce(self, t, raw):
        if raw == self.gesture:
            self._cand, self._cand_t = raw, t
            return raw
        if raw != self._cand:
            self._cand, self._cand_t = raw, t
        wait = 0.0 if self.gesture == "pinch" and raw != "pinch" else self.cfg["debounce"]
        return raw if t - self._cand_t >= wait else self.gesture

    def _lost(self, t):
        if self.gesture != "none":
            self._leave(self.gesture)
            self.gesture = "none"
        self.release_all()
        self._cand, self._cand_t = "none", t
        self._palm_t = None
        self._filt.reset()
        self._last_px = None
        if not self.locked and self.last_seen is not None and t - self.last_seen >= self.cfg["unlock_timeout"]:
            self._set_locked(True, "Hand control locked: no hand for a minute.")

    def _set_locked(self, locked, text):
        self.locked = locked
        self.release_all()
        self.act.beep(440 if locked else 880)
        self._say(text)
        self._do(text)

    def _leave(self, g):
        if g == "pinch" and self._down:
            self.act.up()
            self._down = False
            self._do("left button up")
        if g in ("two", "three"):
            self._anchor, self._acc, self._acc_t = None, 0.0, None
        if g == "fist":
            self._fist_t, self._fist_done = None, False
        if g == "palm":
            self._palm_t, self._palm_done = None, False

    def _enter(self, t, g, f):
        if g == "pinch" and not self.locked:
            # put the cursor where the fingertip was a moment BEFORE the fingers closed, so the click lands where you aimed
            self._pinch_off = (0.0, 0.0)
            if self._hist and t - self._hist[-1][0] <= 0.25:            # only if the hand was pointing a moment ago
                past = [h for h in self._hist if h[0] <= t - self.cfg["aim_rewind"]]
                src = past[-1] if past else self._hist[0]
                self._move_to((src[1], src[2]))
                # closing the fingers moves the fingertip; remember by how much, so the pointer keeps the aimed spot and
                # only follows the hand's movement from here on
                self._pinch_off = (f["mid"][0] - src[1], f["mid"][1] - src[2])
                self._filt.reset()
            self.act.down()
            self._down = True
            self._pinch_t, self._pinch_origin, self._pinch_free = t, self._last_px, False
            self._do("left button down")
        elif g == "rclick" and not self.locked and t - self._rclick_t > 0.5:
            self._rclick_t = t
            self.act.right_click()
            self._do("right click")
        elif g in ("two", "three"):
            self._anchor, self._acc, self._acc_t = f["center"][1], 0.0, t
        elif g == "fist":
            self._fist_t, self._fist_done = t, False
        elif g == "palm":
            self._palm_t, self._palm_done = t, False

    # ---- palm held still = lock / unlock (works while locked too)
    def _palm_lock(self, t, g):
        if g != "palm" or self._palm_t is None or self._palm_done:
            return
        if t - self._palm_t < self.cfg["palm_hold"]:
            return
        win = [(x, y) for (tt, x, y) in self._chist if tt >= self._palm_t]
        if win and (max(p[0] for p in win) - min(p[0] for p in win) < self.cfg["palm_still"] and
                    max(p[1] for p in win) - min(p[1] for p in win) < self.cfg["palm_still"]):
            self._palm_done = True
            if self.locked:
                self._set_locked(False, "Hand control unlocked.")
            else:
                self._set_locked(True, "Hand control locked.")
        else:
            self._palm_t = t                  # the hand was moving: start counting again

    # ---- gestures that act while held
    def _run(self, t, g, f):
        c = self.cfg
        if g == "point":
            # while the thumb is closing in for a click the fingertip drops: hold the pointer instead of following it down
            if self._cand == "point" and f["pinch_index"] >= c["pinch_freeze"]:
                p = self._filt(t, f["tip"])
                self._remember(t, p)
                self._move_to(p)
        elif g == "pinch":
            p = self._filt(t, (f["mid"][0] - self._pinch_off[0], f["mid"][1] - self._pinch_off[1]))
            if not self._pinch_free:           # a click must not wobble: the pointer stays put until you really start to drag
                px, o = self._screen(p), self._pinch_origin
                if o is None or (t - self._pinch_t >= 0.15 and math.hypot(px[0] - o[0], px[1] - o[1]) > self.cfg["click_hold_px"]):
                    self._pinch_free = True
            if self._pinch_free:
                self._move_to(p)
        elif g in ("two", "three") and self._anchor is not None:
            dy = self._anchor - f["center"][1]            # hand up = positive
            dead = c["scroll_dead"] if g == "two" else c["volume_dead"]
            speed = c["scroll_speed"] if g == "two" else c["volume_speed"]
            dt = max(0.0, t - (self._acc_t or t))
            self._acc_t = t
            if abs(dy) > dead:
                self._acc += (abs(dy) - dead) * speed * dt * (1 if dy > 0 else -1)
                whole = int(self._acc)
                if whole:
                    self._acc -= whole
                    if g == "two":
                        self.act.scroll(whole)
                        self._do("scroll")
                    else:
                        self.act.volume(whole)
                        self._do("volume")
            else:
                self._acc = 0.0
        elif g == "fist":
            if self._fist_t is not None and not self._fist_done and t - self._fist_t >= c["fist_hold"]:
                self._fist_done = True
                self.act.media("playpause")
                self._do("play / pause")
        elif g == "palm":
            self._swipe(t)
        if g not in ("point", "pinch"):
            self._filt.reset()
            self._hist.clear()

    def _remember(self, t, p):
        self._hist.append((t, p[0], p[1]))
        while self._hist and t - self._hist[0][0] > 0.6:
            self._hist.popleft()

    def _swipe(self, t):
        c = self.cfg
        if t - self._swipe_t < c["swipe_cooldown"] or len(self._chist) < 3:
            return
        recent = [h for h in self._chist if t - h[0] <= 0.3]
        if len(recent) < 3:
            return
        t0, x0, y0 = recent[0]
        dx, dy = recent[-1][1] - x0, recent[-1][2] - y0
        vx = vy = 0.0                       # fastest movement over any 0.1 s inside the window (a swipe is a quick flick)
        for i, (ti, xi, yi) in enumerate(recent):
            for tj, xj, yj in recent[i + 1:]:
                if tj - ti >= 0.1:
                    vx, vy = max(vx, abs(xj - xi) / (tj - ti)), max(vy, abs(yj - yi) / (tj - ti))
                    break
        if abs(dx) >= abs(dy) * 1.6 and abs(dx) >= c["swipe_dist"] and vx >= c["swipe_speed"]:
            right = dx > 0
            self._swipe_t = t
            if c["swipe_mode"] == "desktops":
                self.act.hotkey(("ctrl", "win", "right" if right else "left"))
            else:
                self.act.hotkey(("alt", "tab") if right else ("alt", "shift", "tab"))
            self._do("swipe right: next window" if right else "swipe left: previous window")
        elif abs(dy) >= abs(dx) * 1.6 and abs(dy) >= c["swipe_dist"] and vy >= c["swipe_speed"]:
            self._swipe_t = t
            if dy < 0:
                self.act.hotkey(("win", "tab"))
                self._do("swipe up: task view")
            else:
                self.act.hotkey(("win", "d"))
                self._do("swipe down: show desktop")


# ================================================================== Windows mouse / keys (ctypes, no extra packages)
class WinActuator:
    VK = {"alt": 0x12, "shift": 0x10, "ctrl": 0x11, "win": 0x5B, "tab": 0x09, "d": 0x44, "left": 0x25, "right": 0x27,
          "playpause": 0xB3, "volup": 0xAF, "voldown": 0xAE}
    EXT = {"win", "left", "right"}

    def __init__(self):
        import ctypes
        self.u = ctypes.windll.user32
        self._wh = None

    def size(self):
        return self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)

    def move(self, x, y):
        self.u.SetCursorPos(int(x), int(y))

    def down(self):
        self.u.mouse_event(0x0002, 0, 0, 0, 0)

    def up(self):
        self.u.mouse_event(0x0004, 0, 0, 0, 0)

    def right_click(self):
        self.u.mouse_event(0x0008, 0, 0, 0, 0)
        self.u.mouse_event(0x0010, 0, 0, 0, 0)

    def scroll(self, notches):
        self.u.mouse_event(0x0800, 0, 0, int(notches) * 120, 0)

    def _key(self, name, up):
        flags = (1 if name in self.EXT else 0) | (2 if up else 0)
        self.u.keybd_event(self.VK[name], 0, flags, 0)

    def hotkey(self, names):
        for n in names:
            self._key(n, False)
        for n in reversed(names):
            self._key(n, True)

    def media(self, name):
        self._key(name, False)
        self._key(name, True)

    def volume(self, notches):
        key = "volup" if notches > 0 else "voldown"
        for _ in range(min(abs(int(notches)), 10)):
            self.media(key)

    def beep(self, freq):
        try:
            import winsound
            threading.Thread(target=winsound.Beep, args=(int(freq), 70), daemon=True).start()
        except Exception:
            pass


# ================================================================== camera + hand model
class RealCamera:
    def __init__(self, index=0):
        import cv2
        self.cv2 = cv2
        self.cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(index)
        if not self.cap.isOpened():
            raise RuntimeError("I cannot open the camera. Close other apps that use it and check Windows camera privacy settings.")
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))     # compressed stream: higher frame rate, less lag
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.cap.set(cv2.CAP_PROP_FPS, 60)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def read(self):
        ok, f = self.cap.read()
        return (ok, self.cv2.flip(f, 1)) if ok else (False, None)       # mirrored: your right hand moves right on screen

    def release(self):
        self.cap.release()


def ensure_model(folder):
    """The hand model file: downloaded once (about 8 MB) from Google's MediaPipe model store."""
    p = os.path.join(str(folder), MODEL_NAME)
    if os.path.isfile(p) and os.path.getsize(p) > 1_000_000:
        return p
    os.makedirs(str(folder), exist_ok=True)
    tmp = p + ".part"
    try:
        urllib.request.urlretrieve(MODEL_URL, tmp)
        if os.path.getsize(tmp) < 1_000_000:
            raise RuntimeError("the downloaded model file is too small")
        os.replace(tmp, p)
    except Exception as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise RuntimeError(f"I could not download the hand model ({type(e).__name__}). Check the internet, then try again.")
    return p


class RealDetector:
    def __init__(self, model_path):
        try:
            import cv2
            import mediapipe as mp
            from mediapipe.tasks import python as mpp
            from mediapipe.tasks.python import vision
        except ImportError:
            raise RuntimeError("hand control needs a free package: run  pip install mediapipe  then try again.")
        self.cv2, self.mp = cv2, mp
        opts = vision.HandLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=model_path), running_mode=vision.RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.6, min_tracking_confidence=0.5)
        self.lm = vision.HandLandmarker.create_from_options(opts)
        self._last_ts = 0

    def __call__(self, frame_bgr, ts_ms):
        import numpy as np
        ts_ms = max(int(ts_ms), self._last_ts + 1)          # MediaPipe needs strictly rising time stamps
        self._last_ts = ts_ms
        rgb = np.ascontiguousarray(self.cv2.cvtColor(frame_bgr, self.cv2.COLOR_BGR2RGB))
        res = self.lm.detect_for_video(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb), ts_ms)
        if not res.hand_landmarks:
            return None
        return [(p.x, p.y, p.z) for p in res.hand_landmarks[0]]

    def close(self):
        try:
            self.lm.close()
        except Exception:
            pass


_BONES = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14),
          (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17))


# ================================================================== the engine: camera thread + detection loop
class Engine:
    """cam_factory() -> object with read() and release();  det_factory() -> callable(frame, ts_ms) -> landmarks | None, with close()."""

    def __init__(self, tracker, cam_factory, det_factory, preview=False, on_stop=None, clock=time.perf_counter, on_notice=None):
        self.tracker, self.cam_factory, self.det_factory = tracker, cam_factory, det_factory
        self.preview, self.on_stop, self.clock, self.on_notice = preview, on_stop, clock, on_notice
        self.error = ""
        self.fps = 0.0
        self.running = False
        self._stop = threading.Event()
        self._new = threading.Event()
        self._latest = None
        self._thread = None
        self.jpeg, self._sent = None, 0.0     # newest hand view picture, kept in memory only
        self._cap = None

    def start(self):
        if self.running:
            return
        self.error = ""
        self._stop.clear()
        self.running = True
        started = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(started,), daemon=True, name="gesture")
        self._thread.start()
        started.wait(20)

    def stop(self):
        self._stop.set()
        self._new.set()
        t = self._thread
        if t and t is not threading.current_thread():
            t.join(3)
        self.running = False

    def _reader(self):
        fails = 0
        while not self._stop.is_set():
            try:
                ok, fr = self._cap.read()
            except Exception:
                ok, fr = False, None
            if ok:
                fails = 0
                self._latest = (fr, self.clock())
                self._new.set()
            else:
                fails += 1
                if fails > 100:
                    self.error = "the camera stopped giving pictures."
                    self._stop.set()
                    self._new.set()
                    return
                time.sleep(0.01)

    def _run(self, started):
        det = None
        reader = None
        try:
            try:
                self._cap = self.cam_factory()
                det = self.det_factory()
            except Exception as e:
                self.error = str(e)
                return
            started.set()
            reader = threading.Thread(target=self._reader, daemon=True, name="gesture-camera")
            reader.start()
            n, t_fps = 0, self.clock()
            while not self._stop.is_set():
                if not self._new.wait(0.5):
                    continue
                self._new.clear()
                if self._stop.is_set() or self._latest is None:
                    continue
                frame, t = self._latest
                lm = det(frame, int(t * 1000))
                self.tracker.update(t, lm)
                n += 1
                if t - t_fps >= 1.0:
                    self.fps, n, t_fps = n / (t - t_fps), 0, t
                if self.preview:
                    self._show(frame, lm)
                ls = self.tracker.last_seen
                if ls is not None and t - ls >= self.tracker.cfg["idle_off"]:
                    self.error = "no hand for 5 minutes, so hand control switched itself off."
                    break
        finally:
            self.running = False
            started.set()
            self._stop.set()
            if reader:
                reader.join(1)
            self.tracker.release_all()
            for obj, fn in ((self._cap, "release"), (det, "close")):
                try:
                    if obj:
                        getattr(obj, fn)()
                except Exception:
                    pass
            self.jpeg = None
            self._cap = None
            self.running = False
            if self.on_stop:
                try:
                    self.on_stop(self.error)
                except Exception:
                    pass

    def _show(self, frame, lm):
        try:
            import cv2
            img = frame.copy()
            h, w = img.shape[:2]
            if lm:
                pts = [(int(p[0] * w), int(p[1] * h)) for p in lm]
                for a, b in _BONES:
                    cv2.line(img, pts[a], pts[b], (80, 220, 80), 2)
                for p in pts:
                    cv2.circle(img, p, 3, (0, 120, 255), -1)
            tr = self.tracker
            lines = [("LOCKED (palm 1 s to unlock)" if tr.locked else "ACTIVE") + f"   {self.fps:.0f} fps",
                     f"gesture: {tr.gesture}   pinch {tr.metrics.get('pinch', '-')}  fingers {tr.metrics.get('fingers', '-')}",
                     tr.last_action]
            for i, s in enumerate(lines):
                cv2.putText(img, s, (10, 24 + 24 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            now = time.monotonic()
            if now - self._sent >= 0.066:       # about 15 pictures a second is enough for the lab screen
                small = cv2.resize(img, (480, int(480 * h / w)))
                ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ok:
                    self.jpeg, self._sent = buf.tobytes(), now
        except Exception as e:
            self.preview = False
            if self.on_notice:
                try:
                    self.on_notice(f"The hand view could not be drawn ({type(e).__name__}: {e}). Hand control keeps working without it.")
                except Exception:
                    pass


# ================================================================== the part the heroes talk to
_N = r"(?:hand\s+gestures?|gestures?|hand|air[\s-]?mouse)"
_MC = r"(?:\s+(?:control|mode))?"
_ON = re.compile(r"^(?:please\s+)?(?:(?:start|turn on|enable|begin|activate|switch on)\s+)(?:the\s+|my\s+)?" + _N + _MC + r"$"
                 r"|^" + _N + r"\s+(?:control|mode)$"
                 r"|^(?:hand\s+gestures?|gestures?|air[\s-]?mouse)" + _MC + r"\s+on$|^hand\s+(?:control|mode)\s+on$", re.I)
_OFF = re.compile(r"^(?:please\s+)?(?:(?:stop|turn off|disable|end|switch off|quit|exit)\s+)(?:the\s+|my\s+)?" + _N + _MC + r"$"
                  r"|^" + _N + _MC + r"\s+off$", re.I)
_STATUS = re.compile(r"^" + _N + r"(?:\s+control)?\s+status$|^is\s+" + _N + r"\s+(?:control\s+)?on\??$", re.I)
_PREVIEW = re.compile(r"^(?:gesture|hand)\s+(?:preview|view|debug)(?:\s+(?P<s>on|off))?$|^show\s+(?:the\s+)?hand\s+view$", re.I)
_HELP = re.compile(r"^(?:gestures?\s+help|what gestures (?:can you|do you) (?:do|know|understand)|how (?:do i|to) use (?:hand|gesture) control|list gestures)$", re.I)
_SPEED = re.compile(r"^(?:gesture|hand|air[\s-]?mouse|cursor)\s+(?P<s>faster|slower|speed up|slow down)$", re.I)
_LOCK = re.compile(r"^(?P<s>lock|unlock)\s+(?:the\s+)?(?:gestures?|hand control|gesture control)$", re.I)

HELP = ("Point: move the mouse. Pinch thumb and index: click, hold to drag. Thumb and middle finger: right click. "
        "Two fingers up and down: scroll. Three fingers up and down: volume. Open palm, swipe sideways: switch window. "
        "Fist for a moment: play or pause. Open palm held still for one second: lock or unlock.")


def parse(text):
    s = re.sub(r"^(?:(?:hey|ok|okay|please|avengers|captain|boss)\W+)+", "", re.sub(r"\s+", " ", str(text or "")).strip(), flags=re.I).rstrip(".!? ,")
    if not s or len(s.split()) > 7:
        return None
    for kind, rx in (("off", _OFF), ("help", _HELP), ("status", _STATUS), ("lock", _LOCK), ("speed", _SPEED), ("preview", _PREVIEW), ("on", _ON)):
        m = rx.match(s)
        if m:
            arg = (m.groupdict().get("s") or "").lower() if m.groupdict() else ""
            return kind, arg
    return None


class GestureControl:
    def __init__(self, core, actuator=None, cam_factory=None, det_factory=None, say=None, confirm=None, folder=None):
        self.core = core
        self._act, self._cam, self._det, self._say_fn, self._confirm = actuator, cam_factory, det_factory, say, confirm
        self.folder = folder
        self.tracker = None
        self.engine = None
        self.preview = False
        self._resume_after_camera = False

    # ---- plumbing
    def _dir(self):
        return self.folder or getattr(self.core, "DATA_DIR")

    def say(self, text):
        if self._say_fn:
            return self._say_fn(text)
        try:
            print("\n[Captain America] (hand control)\n  " + text)
            if getattr(self.core, "VOICE_ON", False):
                with _SAY:
                    self.core.say("CAPTAIN", text if len(text) < 180 else text[:180])
        except Exception:
            pass

    def load_cfg(self):
        try:
            return json.loads((self._dir() / "gesture.json").read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_cfg(self, **kw):
        cfg = self.load_cfg()
        cfg.update(kw)
        try:
            d = self._dir()
            d.mkdir(parents=True, exist_ok=True)
            (d / "gesture.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _build(self):
        act = self._act or WinActuator()
        self.tracker = Tracker(act, self.load_cfg(), say=self._notice)
        cam = self._cam or (lambda: RealCamera(int(os.environ.get("AVENGERS_CAMERA", "0") or 0)))
        det = self._det or (lambda: RealDetector(ensure_model(self._dir() / "models")))
        self.engine = Engine(self.tracker, cam, det, preview=self.preview, on_stop=self._stopped, on_notice=self.say)

    def _notice(self, text):
        try:
            show = getattr(self.core, "note", None)
            (show or print)(text)
        except Exception:
            pass

    def _stopped(self, why):
        if why and not self._resume_after_camera:
            self.say("Hand control stopped: " + why)

    # ---- commands
    def on(self):
        if self.engine and self.engine.running:
            return "Hand control is already on. " + ("It is locked: hold an open palm still for a second to unlock." if self.tracker.locked else "It is unlocked.")
        ok = self._confirm("Turn the camera on for hand control? It stays on until you say: gesture mode off.") if self._confirm else \
            self.core.confirm("Turn the camera on for hand control? It stays on until you say: gesture mode off.")
        if not ok:
            return "DENIED: the camera stays off."
        self._build()
        self.engine.start()
        if self.engine.error:
            err = self.engine.error
            self.engine = None
            return "I could not start hand control: " + err
        return "Hand control is on, and LOCKED. Hold an open palm still for one second to unlock. Say: gesture help, for the list."

    def off(self):
        if not (self.engine and self.engine.running):
            return "Hand control is already off."
        self.engine.stop()
        self.engine = None
        return "Hand control is off and the camera is released."

    def status(self):
        if not (self.engine and self.engine.running):
            return "Hand control is off. Say: gesture mode on."
        t = self.tracker
        return (f"Hand control is on, {'LOCKED' if t.locked else 'unlocked'}, {self.engine.fps:.0f} frames per second. "
                f"Last seen gesture: {t.gesture}. Last action: {t.last_action or 'none yet'}.")

    def set_preview(self, arg):
        self.preview = (arg != "off") if arg else not self.preview
        running = bool(self.engine and self.engine.running)
        if running:
            self.engine.preview = self.preview
        if self.preview and not running:       # the window shows the camera picture, so the camera has to be on
            return self.on() + " The hand view appears above the hologram screen."
        return "Hand view is " + ("on, above the hologram screen." if self.preview else "off.")

    def speed(self, arg):
        up = arg in ("faster", "speed up")
        gain = max(0.5, min(3.0, float(self.load_cfg().get("gain", 1.0)) * (1.25 if up else 0.8)))
        self.save_cfg(gain=round(gain, 3))
        if self.tracker:
            self.tracker.cfg["gain"] = gain
        return f"Cursor speed is now {gain:.2f}."

    def lock(self, arg):
        if not (self.tracker and self.engine and self.engine.running):
            return "Hand control is off."
        self.tracker._set_locked(arg == "lock", "Hand control " + ("locked." if arg == "lock" else "unlocked."))
        return "Hand control " + ("locked." if arg == "lock" else "unlocked.")

    def pause_for_camera(self):
        """Face scan needs the camera: let go of it now, give back a function that starts hand control again afterwards."""
        was = bool(self.engine and self.engine.running)
        if was:
            self._resume_after_camera = True
            self.engine.stop()
            self.engine = None

        def resume():
            self._resume_after_camera = False
            if was:
                try:
                    self._build()
                    self.engine.start()
                except Exception:
                    pass
        return resume

    def shutdown(self):
        if self.engine:
            self.engine.stop()


def handle(text, chat_log=None):
    g = GEST
    if g is None:
        return False
    p = parse(text)
    if not p:
        return False
    kind, arg = p
    reply = {"on": g.on, "off": g.off, "status": g.status, "help": lambda: HELP}.get(kind, None)
    reply = reply() if reply else (g.set_preview(arg) if kind == "preview" else g.speed(arg) if kind == "speed" else g.lock(arg))
    g.say(reply)
    core = g.core
    if chat_log is not None:
        chat_log.append((str(text), reply))
    try:
        core.LAST_OK = True
        core.emit("idle")
    except Exception:
        pass
    return True


def view_jpeg():
    """Newest hand view picture for the lab, or None when the view or the camera is off."""
    e = GEST.engine if GEST else None
    return e.jpeg if e and e.running and e.preview else None


def pause_for_camera():
    return GEST.pause_for_camera() if GEST else (lambda: None)


def emergency_stop():
    if GEST and GEST.engine and GEST.engine.running:
        GEST.engine.stop()
        GEST.engine = None


def gesture_mode(state: str = "on") -> str:
    return GEST.off() if str(state).strip().lower() in ("off", "false", "no", "0", "stop") else GEST.on()


def gesture_status() -> str:
    return GEST.status()


S = {"type": "string"}
SPEC = {
    "gesture_mode": (gesture_mode, "Turn webcam hand control (air mouse and gestures) on or off. state = on or off. It asks before the camera starts.", {"state": S}, ["state"]),
    "gesture_status": (gesture_status, "Say whether hand control is on, locked, and what it last did.", {}, []),
}


def install(core):
    global GEST
    if GEST is None or GEST.core is not core:
        GEST = GestureControl(core)
        import atexit
        atexit.register(GEST.shutdown)
    for name, (func, desc, props, req) in SPEC.items():
        core.TOOLS[name] = (func, core._tool(name, desc, props, req))
        if name not in core.SPECIALISTS["CAPTAIN"]["tools"]:
            core.SPECIALISTS["CAPTAIN"]["tools"].append(name)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["gesture"] = list(SPEC)
        core.BRAIN_KEYWORDS["gesture"] = r"\b(gestures?|air[\s-]?mouse|hand control)\b"
