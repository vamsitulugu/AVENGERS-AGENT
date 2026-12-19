"""A proactive Jarvis: it speaks up on its own, but ONLY with a suggestion you can answer yes or no to.

  "Battery is at 15%, want to save your work?"       yes -> presses Ctrl+S in the window you were working in (the usual safety rules apply)
  "Your Maths exam is tomorrow, start study setup?"  yes -> runs your "study setup" routine (or a 25 minute focus timer if you have none)
  "You've been coding for 3 hours, take a break?"    yes -> starts a 5 minute break timer

It only uses what AVENGERS already has: the battery, your saved exams (exams.json), the window you are working in, and your routines.
It never starts the conversation about anything else, never asks twice about the same thing soon, stays quiet while a hero is working or
talking, at night, and while the mouse and keyboard belong to a background mission.

  one suggestion at a time; no answer within 90 seconds counts as "no"
  "no" / "not now" -> the same suggestion is not repeated for a while
  "stop suggestions" / "start suggestions"      turn it off / on (remembered)
  "suggest something" / "any suggestions"       check right now (also the quickest way to try it)
  "suggestions status"                          what it is watching

Turn off completely with AVENGERS_PROACTIVE=0.
"""
import datetime
import json
import re
import sys
import threading
import time

POLL = 60                    # seconds between looks
MIN_GAP = 300                # at least this long between two suggestions
ANSWER_WAIT = 90             # an unanswered suggestion is dropped (and counts as "no") after this many seconds
BATTERY_LEVELS = (20, 10)    # ask once per level while unplugged
CODING_LIMIT = 3 * 3600      # continuous coding before the break question
CODING_GAP = 600             # this long away from coding resets the count
IDLE_LIMIT = 300             # no keyboard / mouse for this long: the time does not count
QUIET_FROM, QUIET_TO = 23, 7   # no questions at night (the battery one is still allowed)
CODING_PROCS = {"code", "code - insiders", "cursor", "pycharm", "pycharm64", "idea64", "studio64", "devenv", "sublime_text", "notepad++",
                "windowsterminal", "wt", "powershell", "pwsh", "cmd", "conhost", "atom", "vim", "gvim"}
FILE = "proactive.json"

_YES = re.compile(r"^\W*(?:(?:yes|yeah|yep|yup|sure|ok|okay|please|boss|captain)\W+)*"
                  r"(?:yes|yeah|yep|yup|sure|ok|okay|do it|go ahead|please do|do that|start it|save it|sounds good|why not|go for it)"
                  r"(?:\W+(?:please|boss|do it|go ahead|captain))*\W*$", re.I)
_NO = re.compile(r"^\W*(?:no|nope|nah|not now|later|maybe later|not yet|no thanks|no thank you|skip|skip it|dismiss|ignore|ignore it|leave it|never mind)"
                 r"(?:\W+(?:please|boss|thanks|thank you|now|captain))*\W*$", re.I)
_OFF = re.compile(r"^(?:please\s+)?(?:stop|turn off|disable|no more|quit)\s+(?:the\s+|your\s+|all\s+)?(?:proactive(?: mode)?|suggest(?:ions?|ing)(?: things)?|nudges?)$", re.I)
_ON = re.compile(r"^(?:please\s+)?(?:turn on|enable|start|allow|be)\s+(?:the\s+|your\s+)?(?:proactive(?: mode)?|suggest(?:ions?|ing)(?: things)?)$", re.I)
_NOW = re.compile(r"^(?:suggest something|any suggestions\??|do you have any suggestions\??|what do you suggest\??|check (?:on )?me)$", re.I)
_STATUS = re.compile(r"^(?:suggestions? status|proactive status|what are you watching\??|what do you watch\??)$", re.I)

_SAY = threading.Lock()
ON_ASK = None        # the window sets this: called with the question so it can keep the microphone open for the answer
BUSY_FN = None       # the window sets this: True while a hero is working or speaking
JARVIS = None
_started = False


# ------------------------------------------------------------------ the real world (every one of these is replaceable in tests)
def real_battery():
    try:
        import psutil
        b = psutil.sensors_battery()
        return (float(b.percent), bool(b.power_plugged)) if b else None
    except Exception:
        return None


def real_active_proc():
    try:
        from team import desk_hands, screen_mind
        w = screen_mind.pick_window(desk_hands.list_top_windows(), screen_mind._is_min)
        return (w or {}).get("proc", "") or ""
    except Exception:
        return ""


def real_idle_seconds():
    try:
        import ctypes

        class LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        info = LII()
        info.cbSize = ctypes.sizeof(info)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return max(0.0, (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0)
    except Exception:
        pass
    return 0.0


def _hours(secs):
    h = secs / 3600.0
    return f"{h:.0f} hours" if abs(h - round(h)) < 0.15 else f"{h:.1f} hours"


class Jarvis:
    def __init__(self, core, battery=real_battery, active_proc=real_active_proc, idle=real_idle_seconds, clock=time.time,
                 busy=None, now=datetime.datetime.now, say_lock=None):
        self.core, self.battery, self.active_proc, self.idle, self.clock, self.now = core, battery, active_proc, idle, clock, now
        self.busy = busy or (lambda: bool(BUSY_FN and BUSY_FN()))
        self.say_lock = say_lock or _SAY
        self.lock = threading.RLock()
        self.pending = None            # {"s": suggestion, "at": time}
        self.last_offer = 0.0
        self.coding_secs, self.last_tick, self.last_coding = 0.0, 0.0, 0.0
        self.snooze = {}
        self.on = True
        self._load()

    # ---------------------------------------------------------------- saved settings
    def _file(self):
        return self.core.DATA_DIR / FILE

    def _load(self):
        try:
            d = json.loads(self._file().read_text(encoding="utf-8"))
            self.on = bool(d.get("on", True))
            self.snooze = {k: float(v) for k, v in (d.get("snooze") or {}).items() if float(v) > self.clock()}
        except Exception:
            pass

    def _save(self):
        try:
            self.core.DATA_DIR.mkdir(parents=True, exist_ok=True)
            self._file().write_text(json.dumps({"on": self.on, "snooze": self.snooze}), encoding="utf-8")
        except Exception:
            pass

    def set_on(self, on):
        with self.lock:
            self.on = bool(on)
            if not on:
                self.pending = None
            self._save()

    def _snooze(self, key, seconds):
        self.snooze[key] = self.clock() + seconds
        self._save()

    def _snoozed(self, key):
        return self.snooze.get(key, 0) > self.clock()

    # ---------------------------------------------------------------- what it watches
    def track(self):
        """Count continuous coding time from the window you are working in. Time with no keyboard or mouse does not count."""
        now = self.clock()
        dt = min(max(now - self.last_tick, 0.0), 2 * POLL) if self.last_tick else 0.0
        self.last_tick = now
        try:
            proc = str(self.active_proc() or "").lower()
            idle = float(self.idle())
        except Exception:
            proc, idle = "", 0.0
        if proc in CODING_PROCS and idle < IDLE_LIMIT:
            self.coding_secs += dt
            self.last_coding = now
        elif self.last_coding and now - self.last_coding > CODING_GAP:
            self.coding_secs, self.last_coding = 0.0, 0.0

    def _exams(self):
        try:
            return json.loads((self.core.DATA_DIR / "exams.json").read_text(encoding="utf-8"))
        except Exception:
            return []

    def _study_action(self):
        try:
            from team import routines
            if routines.find_flow(routines._load(), "study setup") and "flow_run" in self.core.TOOLS:
                return "flow_run", {"name": "study setup"}, "study setup"
        except Exception:
            pass
        return "focus_timer", {"minutes": "25", "label": "Study session"}, "a 25 minute focus timer"

    def candidates(self):
        """Every suggestion that makes sense right now, most important first."""
        out = []
        b = self.battery()
        if b and not b[1]:
            pct = int(round(b[0]))
            for level in BATTERY_LEVELS:
                if pct <= level:
                    out.append({"key": f"battery:{level}", "text": f"Battery is at {pct} percent, want to save your work?", "tool": "quick_key",
                                "args": {"keys": "ctrl+s", "what": "save your work"}, "yes_snooze": 7200, "no_snooze": 1800, "urgent": True,
                                "done": "I pressed Ctrl+S in your window. Plug in the charger soon."})
                    break
        today = self.now().date()
        for e in sorted(self._exams(), key=lambda x: str(x.get("date", ""))):
            try:
                if datetime.date.fromisoformat(str(e["date"])) - today == datetime.timedelta(days=1):
                    tool, args, what = self._study_action()
                    out.append({"key": f"exam:{e['subject']}:{e['date']}", "text": f"Your {e['subject']} exam is tomorrow, start study setup?",
                                "tool": tool, "args": args, "yes_snooze": 86400, "no_snooze": 6 * 3600, "done": f"Started {what}. Good luck, boss."})
            except Exception:
                continue
        if self.coding_secs >= CODING_LIMIT:
            out.append({"key": "coding:break", "text": f"You've been coding for {_hours(self.coding_secs)}, take a break?", "tool": "focus_timer",
                        "args": {"minutes": "5", "label": "Break"}, "yes_snooze": 3600, "no_snooze": 3600, "reset_coding": True,
                        "done": "Break timer started for 5 minutes. Stretch and drink some water."})
        return out

    # ---------------------------------------------------------------- speaking up
    def _quiet_hours(self):
        h = self.now().hour
        return h >= QUIET_FROM or h < QUIET_TO

    def tick(self, force=False):
        """One look. Returns the suggestion it made (or None). force=True ("suggest something") ignores the waiting times."""
        with self.lock:
            self.track()
            if not self.on and not force:
                return None
            if self.pending:
                if self.clock() - self.pending["at"] > ANSWER_WAIT:
                    self._drop("no answer")
                else:
                    return None
            if not force and (self.busy() or self.clock() - self.last_offer < MIN_GAP):
                return None
            for s in self.candidates():
                if self._snoozed(s["key"]) and not force:
                    continue
                if self._quiet_hours() and not s.get("urgent") and not force:
                    continue
                return self.offer(s)
            return None

    def offer(self, s):
        self.pending = {"s": s, "at": self.clock()}
        self.last_offer = self.clock()
        self._snooze(s["key"], max(s.get("no_snooze", 1800), 600))     # if it is ignored it will not come straight back
        self._announce(s["text"])
        if ON_ASK:
            try:
                ON_ASK(s["text"])
            except Exception:
                pass
        return s

    def _drop(self, why):
        self.pending = None

    def _announce(self, text):
        core = self.core
        try:
            core.emit("chat", label="CAPTAIN", k="bot", text=f"[suggestion] {text}")
        except Exception:
            pass
        try:
            print(core.paint("\n[Captain America] (suggestion)", "94") + "\n  " + text + "   (say yes or no)")
        except Exception:
            pass
        if getattr(core, "VOICE_ON", False):
            with self.say_lock:
                try:
                    core.say("CAPTAIN", text)
                except Exception:
                    pass
        else:
            try:
                core.notify("AVENGERS", text)
            except Exception:
                pass

    # ---------------------------------------------------------------- your answer
    def answer(self, text):
        """-> reply text when `text` answered the waiting suggestion, else None (and nothing is consumed)."""
        with self.lock:
            if not self.pending:
                return None
            if self.clock() - self.pending["at"] > ANSWER_WAIT:
                self._drop("no answer")
                return None
            t = str(text or "").strip()
            pend = getattr(self.core, "PENDING", None)    # an organize preview that was asked LATER owns the next "yes"
            try:
                if pend and float(pend[3]) > self.pending["at"] and _YES.match(t):
                    return None
            except Exception:
                pass
            s = self.pending["s"]
            if _NO.match(t):
                self.pending = None
                self._snooze(s["key"], s.get("no_snooze", 1800))
                return "Okay boss, I will not ask again for a while."
            if not _YES.match(t):
                return None
            self.pending = None
            self._snooze(s["key"], s.get("yes_snooze", 3600))
        if s.get("reset_coding"):
            self.coding_secs, self.last_coding = 0.0, 0.0
        tool = s["tool"]
        if tool not in self.core.TOOLS:
            return f"Okay boss. I cannot do that myself on this setup, so please do it yourself: {s['text']}"
        label = self.core._tool_owner(tool)
        result, ok = self.core.execute_tool(label, tool, dict(s["args"]), rule=True)
        first = (str(result).strip().splitlines() or [""])[0][:160]
        return s["done"] if ok else f"I could not do that: {first}"

    def status(self):
        b = self.battery()
        bits = [f"Suggestions are {'ON' if self.on else 'OFF'}."]
        bits.append(f"Battery: {int(round(b[0]))} percent, {'charging' if b[1] else 'on battery'}." if b else "Battery: no battery found.")
        bits.append(f"Coding time in a row: {int(self.coding_secs // 60)} minutes (I ask after {int(CODING_LIMIT // 3600)} hours).")
        tomorrow = [e["subject"] for e in self._exams() if str(e.get("date")) == str(self.now().date() + datetime.timedelta(days=1))]
        bits.append("Exam tomorrow: " + (", ".join(tomorrow) if tomorrow else "none") + ".")
        if self.pending:
            bits.append(f"Waiting for your answer: {self.pending['s']['text']}")
        return " ".join(bits)


# ------------------------------------------------------------------ voice / typed rules (called by run_request before anything else)
def _reply(core, text, user_text, chat_log):
    print(core.paint("\n[Captain America] (suggestion)", "94") + "\n  " + text)
    if getattr(core, "VOICE_ON", False):
        with _SAY:
            try:
                core.say("CAPTAIN", text if len(text) < 160 else text[:160])
            except Exception:
                pass
    if chat_log is not None:
        chat_log.append((str(user_text), text))
    core.LAST_OK = True
    core.emit("idle")


def handle(text, chat_log=None):
    """True = this was about suggestions (an answer, an on/off switch, a status question) and it has been dealt with."""
    j = JARVIS
    if j is None:
        return False
    t = re.sub(r"^(?:(?:please|hey|ok|okay)\W+)+", "", str(text or "").strip(), flags=re.I).rstrip(".!? ")
    reply = None
    if _OFF.match(t):
        j.set_on(False)
        reply = "Okay boss, no more suggestions. Say: start suggestions, to turn them back on."
    elif _ON.match(t):
        j.set_on(True)
        reply = "Suggestions are on. I will only ask yes or no questions, and not often."
    elif _STATUS.match(t):
        reply = j.status()
    elif _NOW.match(t):
        s = j.tick(force=True) if not j.pending else j.pending["s"]
        if s is None:
            reply = "Nothing to suggest right now, boss. " + j.status()
        else:
            j.core.LAST_OK = True      # the question itself was just announced
            j.core.emit("idle")
            return True
    else:
        a = j.answer(t)
        if a is None:
            return False
        reply = a
    _reply(j.core, reply, text, chat_log)
    return True


# ------------------------------------------------------------------ the background look
def _loop(j):
    while True:
        time.sleep(POLL)
        try:
            j.tick()
        except Exception:
            pass


def start(core=None):
    """Start the background look (once). The window calls this when the agents are ready."""
    global _started
    import os
    if _started or os.environ.get("AVENGERS_PROACTIVE", "1") == "0" or JARVIS is None:
        return False
    _started = True
    threading.Thread(target=_loop, args=(JARVIS,), daemon=True, name="proactive").start()
    return True


# ------------------------------------------------------------------ tools + registration
def proactive_set(state: str = "on") -> str:
    on = str(state).strip().lower() not in ("off", "false", "no", "0", "stop")
    JARVIS.set_on(on)
    return "Suggestions are on." if on else "Suggestions are off."


def proactive_status() -> str:
    return JARVIS.status()


S = {"type": "string"}
SPEC = {
    "proactive_set": (proactive_set, "Turn the proactive yes/no suggestions on or off. state = on or off.", {"state": S}, ["state"]),
    "proactive_status": (proactive_status, "Say what the proactive suggestions are watching (battery, coding time, exams) and whether they are on.", {}, []),
}


def install(core):
    global JARVIS
    if JARVIS is None or JARVIS.core is not core:
        JARVIS = Jarvis(core)
    for name, (func, desc, props, req) in SPEC.items():
        core.TOOLS[name] = (func, core._tool(name, desc, props, req))
        if name not in core.SPECIALISTS["CAPTAIN"]["tools"]:
            core.SPECIALISTS["CAPTAIN"]["tools"].append(name)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["suggestions"] = list(SPEC)
        core.BRAIN_KEYWORDS["suggestions"] = r"\b(suggestions?|proactive|nudges?)\b"
