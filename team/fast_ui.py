"""Phase 75: LIVE MODE - instant "click X".  ADDED; nothing replaced.  Turn off with AVENGERS_FAST_UI=0 (live watching only: AVENGERS_LIVE_INDEX=0).

Before: every "click the Pull requests link" first walked the WHOLE screen (up to 900 controls, one slow Windows call each): 1 to 5 seconds,
        and then the hero asked the model to phrase what he would say about it: more seconds.
Now:    * A background watcher keeps a fresh MAP of the buttons, links, tabs and menus of the window in front (re-read about every 2 s
          once the window has been still for a moment, never more than a third of the time, never for bank / system / AVENGERS windows).
          "click X" looks X up in that map in memory and clicks: no waiting for a walk.
        * Before a click the control is checked (is it still named X?).  If the page moved on, ONE fresh walk finds it again.
        * After every click the map is marked old and re-read as soon as the page settles.
        * All Windows UI calls run on ONE thread (Windows requires a control to be used on the thread that found it).
        * Short actions (click, switch tab, copy, go home, live mode) are spoken from what really happened at once, with no model call.
Say "live mode off" / "live mode on" / "live mode status".  Off = the map is only built when you ask (still cached for 1 second).
Nothing here sees passwords or bank windows, and it never clicks by itself: it only READS the names of controls.
"""
import os
import queue
import re
import sys
import threading
import time

WIN = sys.platform == "win32"
SETTLE = 0.4          # the window must be still this long before a background read
FAST_TOOLS = {"click_named", "click_here", "goto_tab", "go_home", "copy_url", "copy_named", "quick_key", "live_mode"}


# ------------------------------------------------------------------ one thread owns every UI Automation object
class UiaWorker:
    def __init__(self, init=None, tick=None, tick_every=0.5):
        self._q = queue.Queue()
        self._init, self._tick, self._every = init, tick, tick_every
        self._t = None
        self._lock = threading.Lock()
        self.thread_id = None

    def _loop(self):
        ctx = self._init() if self._init else None
        if ctx is not None:
            ctx.__enter__()
        self.thread_id = threading.get_ident()
        while True:
            try:
                fn, box, ev = self._q.get(timeout=self._every)
            except queue.Empty:
                if self._tick:
                    try:
                        self._tick()
                    except Exception:
                        pass   # a failed background read must never stop the worker
                continue
            try:
                box["r"] = fn()
            except BaseException as e:   # noqa
                box["e"] = e
            ev.set()

    def start(self):
        with self._lock:
            if self._t is None:
                self._t = threading.Thread(target=self._loop, daemon=True, name="avengers-uia")
                self._t.start()

    def run(self, fn, timeout=10):
        self.start()
        if threading.get_ident() == self.thread_id:
            return fn()
        box, ev = {}, threading.Event()
        self._q.put((fn, box, ev))
        if not ev.wait(timeout):
            raise TimeoutError("the screen reader did not answer in time")
        if "e" in box:
            raise box["e"]
        return box["r"]


# ------------------------------------------------------------------ the map of the window in front
class ControlIndex:
    def __init__(self, walker, foreground, allowed=lambda title: True, ttl_live=4.0, ttl_off=1.0, warm_every=2.0, clock=time.time):
        self.walker, self.foreground, self.allowed, self.clock = walker, foreground, allowed, clock
        self.ttl_live, self.ttl_off, self.warm_every = ttl_live, ttl_off, warm_every
        self.live = True
        self.entry = None
        self.dirty = False
        self.names = {}            # id(control) -> (name, kind, ordinal among controls with the same name and kind)
        self.seen, self.seen_at, self.next_ok = (None, ""), 0.0, 0.0
        self.stats = {"hits": 0, "walks": 0}

    def _walk(self, hwnd, title):
        t0 = self.clock()
        items = self.walker(hwnd)
        took = self.clock() - t0
        count, names = {}, {}
        for n, k, c in items:
            ordinal = count.get((n, k), 0)
            count[(n, k)] = ordinal + 1
            names[id(c)] = (n, k, ordinal)
        self.names = names
        self.entry = {"hwnd": hwnd, "title": title, "at": self.clock(), "items": items}
        self.dirty = False
        self.next_ok = self.clock() + max(self.warm_every, 3 * took)   # the background never uses more than a third of the time
        self.stats["walks"] += 1
        return items

    def get(self):
        hwnd, title = self.foreground()
        e, ttl = self.entry, (self.ttl_live if self.live else self.ttl_off)
        if e and not self.dirty and e["hwnd"] == hwnd and e["title"] == title and self.clock() - e["at"] < ttl:
            self.stats["hits"] += 1
            return e["items"]
        return self._walk(hwnd, title)

    def refresh(self):
        hwnd, title = self.foreground()
        return self._walk(hwnd, title)

    def invalidate(self):
        self.dirty = True

    def warm(self):
        """Called by the worker when it is idle."""
        if not self.live:
            return False
        hwnd, title = self.foreground()
        now = self.clock()
        if (hwnd, title) != self.seen:
            self.seen, self.seen_at = (hwnd, title), now
            return False
        if now - self.seen_at < SETTLE or not hwnd or not title or not self.allowed(title):
            return False
        e = self.entry
        fresh = e and e["hwnd"] == hwnd and e["title"] == title and not self.dirty and now - e["at"] < self.warm_every
        if fresh or now < self.next_ok:
            return False
        try:
            self._walk(hwnd, title)
            return True
        except Exception:
            self.next_ok = now + 5
            return False

    def same_control(self, c, wanted):
        """(is the control still the one we mapped, name) - a control whose name changed means the page moved on."""
        exp = self.names.get(id(c))
        if not exp:
            return True, ""
        try:
            now = re.sub(r"\s+", " ", str(c.Name or "")).strip()
        except Exception:
            return False, exp[0]
        a, b = now[:60].lower(), exp[0][:60].lower()
        return (a == b or a.startswith(b) or b.startswith(a)), exp[0]

    def find_again(self, c):
        """The same control after a fresh read (same name and kind, same place among equals), or None."""
        exp = self.names.get(id(c))
        if not exp:
            return None
        items = self.refresh()
        same = [x for x in items if x[0] == exp[0] and x[1] == exp[1]]
        return same[min(exp[2], len(same) - 1)][2] if same else None


# ------------------------------------------------------------------ wire the map into the click tools of Phase 70/71/74
def patch_env(env_cls, worker, index):
    """Make Env.controls / click_control / text_of use the map and the one UI thread.  Returns a function that undoes it (for tests)."""
    old = (env_cls.controls, env_cls.click_control, env_cls.text_of)
    o_controls, o_click, o_text = old

    def controls(self):
        try:
            return worker.run(index.get, 12)
        except TimeoutError:
            raise
        except Exception:
            return o_controls(self)   # the map failed: read the screen the old, slower way

    def click_control(self, c):
        def go():
            target = c
            ok, _ = index.same_control(c, None)
            if not ok:
                target = index.find_again(c)
                if target is None:
                    raise RuntimeError("that control is gone: the page changed")
            o_click(self, target)
            index.invalidate()
        worker.run(go, 12)

    def text_of(self, c):
        return worker.run(lambda: o_text(self, c), 8)

    env_cls.controls, env_cls.click_control, env_cls.text_of = controls, click_control, text_of

    def undo():
        env_cls.controls, env_cls.click_control, env_cls.text_of = old
    return undo


# ------------------------------------------------------------------ Windows pieces
def _walker(hwnd):
    import uiautomation as auto
    from computer_service import ui
    root = auto.ControlFromHandle(int(hwnd))
    out = []
    for _, c in ui.walk_page(root, 9, 900):
        d = ui.describe_control(c)
        if d["name"].strip():
            out.append((d["name"].strip(), d["type"], c))
    return out


def _foreground():
    import ctypes
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    n = u.GetWindowTextLengthW(h)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, buf, n + 1)
    return int(h), buf.value


def _init_com():
    import uiautomation as auto
    return auto.UIAutomationInitializerInThread()


def _allowed(title):
    try:
        from team.agent_loop import is_bank
        from computer_service import policy
        t = str(title or "")
        return not (is_bank(t) or policy.window_blocked(t) or "avengers" in t.lower())
    except Exception:
        return False


LIVE_ON = re.compile(r"^\W*(?:please\s+)?(?:turn\s+on|switch\s+on|start|enable|go\s+to)?\s*(?:the\s+)?(?:live\s+mode|live\s+view|live\s+screen|watch(?:ing)?\s+my\s+screen)\s*(on)?\W*$", re.I)
LIVE_OFF = re.compile(r"^\W*(?:please\s+)?(?:turn\s+off|switch\s+off|stop|disable|end|exit)\s+(?:the\s+)?(?:live\s+mode|live\s+view|live\s+screen|watch(?:ing)?\s+my\s+screen)\W*$|"
                      r"^\W*(?:live\s+mode|live\s+view)\s+off\W*$", re.I)
LIVE_STATUS = re.compile(r"^\W*(?:live\s+mode\s+status|is\s+live\s+mode\s+on|what\s+is\s+live\s+mode)\W*$", re.I)


def live_fast(text):
    t = str(text or "").strip()
    if LIVE_OFF.match(t):
        return [("HULK", "live_mode", {"state": "off"})]
    if LIVE_STATUS.match(t):
        return [("HULK", "live_mode", {"state": "status"})]
    if LIVE_ON.match(t):
        return [("HULK", "live_mode", {"state": "on"})]
    return None


def fast_line(result, ok, brief):
    """What the hero says after a quick action: what really happened, at once."""
    text = brief(result) if brief else str(result)[:160]
    if ok:
        return text
    return "Sorry boss. " + re.sub(r"^(ERROR|DENIED|BLOCKED)\W*", "", text)


S = {"type": "string"}


def install(core):
    if os.environ.get("AVENGERS_FAST_UI", "1") == "0":
        return
    from team import flow
    state = {"index": None, "worker": None}

    def live_mode(state_word: str = "status") -> str:
        idx = state["index"]
        if idx is None:
            return "ERROR: live mode works on Windows only."
        w = str(state_word or "status").lower()
        if w == "on":
            idx.live = True
            return "Live mode is on. I keep a fresh map of the buttons and links on your screen, so clicks are instant."
        if w == "off":
            idx.live = False
            return "Live mode is off. I only read the screen when you ask."
        return f"Live mode is {'on' if idx.live else 'off'}. The screen map was read {idx.stats['walks']} times and used {idx.stats['hits']} times without waiting."

    def live_mode_tool(state: str = "status") -> str:
        return live_mode(state)

    if WIN:
        index = ControlIndex(_walker, _foreground, _allowed)
        index.live = os.environ.get("AVENGERS_LIVE_INDEX", "1") != "0"
        worker = UiaWorker(init=_init_com, tick=index.warm, tick_every=0.35)
        state["index"], state["worker"] = index, worker
        patch_env(flow.Env, worker, index)
        worker.start()
    core.TOOLS["live_mode"] = (live_mode_tool, core._tool("live_mode", "Turn live screen watching on or off, or say its status. state = on, off or status. With it on, 'click X' is instant.",
                                                           {"state": S}, []))
    for hero in ("HULK", "IRON_MAN"):
        if hero in core.SPECIALISTS and "live_mode" not in core.SPECIALISTS[hero]["tools"]:
            core.SPECIALISTS[hero]["tools"].append("live_mode")
    core.SELF_EXPLAINING.add("live_mode")
    core.DISPLAY_TOOLS.add("live_mode")

    original = core.fast_command

    def fast_command(text):
        try:
            calls = live_fast(text)
            if calls and calls[0][1] in core.TOOLS:
                return calls
        except Exception as e:
            print(f"  [live mode rules skipped: {e}]")
        return original(text)
    core.fast_command = fast_command

    try:
        import avengers_voice as av
        persona = av.persona_line

        def persona_line(label, user_text, result, ok, call_model, acked=False, tools=()):
            if tools and all(t in FAST_TOOLS for t in tools):
                return fast_line(result, ok, av.brief)    # no model call: say what happened, now
            return persona(label, user_text, result, ok, call_model, acked=acked, tools=tools)
        av.persona_line = persona_line
    except Exception:
        pass
