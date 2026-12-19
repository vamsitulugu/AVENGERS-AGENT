"""Teach it by doing: "learn this" ... "done, call it attendance" ... later "do attendance".

  you:  learn this
  you:  open college portal            (the heroes do each step as always, and each step that WORKED is remembered)
  you:  click Attendance
  you:  click Mark present
  you:  done, call it attendance
  later: do attendance                 -> the same steps run again, one after another

What it learns: the steps the heroes really did for you while learning, using only these tools: open an app / site / folder / link,
switch to a tab, click a button / link / menu item BY NAME, press a key, type text, play media, volume, brightness, timer, window actions.
It does not record your own mouse or keyboard (so it can never be a keylogger): you tell the heroes each step, by voice or typing.
A step that fails is not remembered. Never teach it a password: typed text is saved as you said it. Click steps never touch secret
fields, and a "Send / Delete / Pay ..." click still asks you first, every time, exactly as it does today.

Replaying: one yes/no for the whole task (it lists the steps), then every step goes through the same execute_tool as always, so the same
permissions, approvals, Emergency Stop and "stop" apply. It stops at the first step that fails and says which one.

Words:  learn this | watch me | let me teach you          start
        done, call it NAME | call it NAME | save it as NAME   finish (while learning)
        undo that step | what have you learned so far       while learning
        cancel learning                                      throw the lesson away
        do NAME | run NAME | repeat NAME                     replay a learned task (only if NAME exists)
        what have you learned | forget the NAME lesson
Turn off with AVENGERS_TEACH=0.
"""
import datetime
import json
import re
import threading
import time

FILE = "learned_tasks.json"
MAX_STEPS, MAX_TASKS = 25, 40
LEARN_TIMEOUT = 20 * 60          # a lesson nobody finishes is thrown away after this long
TEACHABLE = {"open_app", "open_site", "open_target", "open_url", "goto_tab", "click_named", "quick_key", "type_text", "media_play",
             "volume_set", "brightness_set", "focus_timer", "window_do"}
SETTLE = {"open_app": 2.5, "open_site": 3.0, "open_target": 2.0, "open_url": 3.0, "goto_tab": 0.8, "click_named": 1.2, "quick_key": 0.5,
          "type_text": 0.4, "window_do": 0.8, "media_play": 2.0}
RESERVED = {"missions", "mission", "suggestions", "routines", "routine", "tasks", "notes", "learning", "it", "that", "this", "everything"}

_START = re.compile(r"^(?:please\s+)?(?:learn this|learn how i do this|start learning|begin learning|watch me|watch and learn|let me teach you(?: something)?|"
                    r"i(?:'ll| will) teach you(?: something)?|teach you something|record (?:this|a task|my steps))$", re.I)
_SAVE = re.compile(r"^(?:(?:ok(?:ay)?|that(?:'s| is) it|that(?:'s| is) all|all done|finished)[\s,.]*)?(?:(?:done|finished|stop learning|stop recording)[\s,.]*)?"
                   r"(?:call it|name it|save (?:it|this|that) as|save (?:it|this|that) under|save as|name this)\s+(?P<name>.+)$", re.I)
_CANCEL = re.compile(r"^(?:cancel|stop|drop|discard|forget)\s+(?:the\s+)?(?:learning|this lesson|the lesson|recording|teaching)$", re.I)
_DONE_ONLY = re.compile(r"^(?:done|finished|that(?:'s| is) it|stop learning|stop recording)$", re.I)
_UNDO = re.compile(r"^(?:undo|remove|forget|delete|drop)\s+(?:that|the last|last|the previous)\s+step$|^undo\s+that$", re.I)
_SHOW = re.compile(r"^(?:what (?:have|did) you (?:learn(?:ed|t)?|got|record(?:ed)?) so far|show (?:me )?(?:the )?(?:steps|lesson)(?: so far)?|read (?:the )?steps)$", re.I)
_LIST = re.compile(r"^(?:what (?:have|did) you learn(?:ed|t)?|what tasks (?:did|have) you learn(?:ed|t)|list (?:what you(?:'ve| have) )?learn(?:ed|t)(?: tasks| lessons)?|"
                   r"list (?:my )?(?:learned|taught) (?:tasks|lessons)|show (?:me )?(?:the )?(?:learned|taught) (?:tasks|lessons))$", re.I)
_FORGET = re.compile(r"^(?:forget|delete|remove|unlearn)\s+(?:(?:what you learn(?:ed|t) (?:about|for))\s+|(?:the|my)\s+)?(?P<name>.+?)(?:\s+(?:lesson|learned task|taught task))$|"
                     r"^(?:forget|unlearn)\s+what you learn(?:ed|t) (?:about|for)\s+(?P<name2>.+)$", re.I)
_RUN = re.compile(r"^(?:please\s+)?(?:do|run|replay|repeat|perform|play back|start)\s+(?:my\s+|the\s+)?(?P<name>.+?)(?:\s+(?:lesson|task|again|now))*$", re.I)


def norm(name):
    n = re.sub(r"[^a-z0-9 ]+", " ", str(name or "").lower())
    n = re.sub(r"^(?:the|my|a)\s+", "", n.strip())
    n = re.sub(r"\s+(?:lesson|task|routine)$", "", n)
    return re.sub(r"\s+", " ", n).strip()


def describe(step):
    t, a = step["tool"], step.get("args", {})
    return {"open_app": lambda: f"open {a.get('name')}", "open_site": lambda: f"open the site {a.get('name')}",
            "open_target": lambda: f"open {a.get('name')}", "open_url": lambda: f"open {a.get('url')}",
            "goto_tab": lambda: f"go to the {a.get('name')} tab", "click_named": lambda: f"click \"{a.get('name')}\"",
            "quick_key": lambda: f"press {a.get('keys')}", "type_text": lambda: f"type \"{str(a.get('text', ''))[:40]}\"",
            "media_play": lambda: f"play {a.get('query')}", "volume_set": lambda: f"volume {a.get('percent')}%",
            "brightness_set": lambda: f"brightness {a.get('percent')}%", "focus_timer": lambda: f"{a.get('minutes')} minute timer",
            "window_do": lambda: f"{a.get('action')} {a.get('target', '')}".strip()}.get(t, lambda: t)()


def _numbered(steps):
    return "; ".join(f"{i}. {describe(s)}" for i, s in enumerate(steps, 1))


class Teacher:
    def __init__(self, core, sleep=time.sleep, clock=time.time, stopped=None, in_mission=None):
        self.core, self.sleep, self.clock = core, sleep, clock
        self._stopped_fn, self._in_mission = stopped, in_mission
        self.lock = threading.RLock()
        self.learning, self.steps, self.last = False, [], 0.0
        self.replaying = False

    # ---------------------------------------------------------------- storage
    def _file(self):
        return self.core.DATA_DIR / FILE

    def tasks(self):
        try:
            d = json.loads(self._file().read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _store(self, d):
        self.core.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._file().write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")

    def find(self, name):
        n = norm(name)
        d = self.tasks()
        if n in d:
            return n
        hits = [k for k in d if n and (k.endswith(" " + n) or k.startswith(n + " "))]
        return hits[0] if len(hits) == 1 else None

    # ---------------------------------------------------------------- learning
    def _expire(self):
        if self.learning and self.clock() - self.last > LEARN_TIMEOUT:
            self.learning, self.steps = False, []

    def start(self):
        with self.lock:
            self._expire()
            if self.learning:
                return f"I am already learning ({len(self.steps)} steps so far). Say: done, call it NAME, or: cancel learning."
            self.learning, self.steps, self.last = True, [], self.clock()
            return ("Okay boss, I am learning. Tell the heroes each step as usual (open the site, click a button by name...). "
                    "Each step that works is remembered. Never teach me a password. When you finish say: done, call it NAME.")

    def record(self, label, name, args, result, ok):
        """Called after EVERY tool run. Remembers it only while learning, only if it worked, and only for the tools above."""
        with self.lock:
            self._expire()
            if not self.learning or self.replaying or not ok or name not in TEACHABLE:
                return False
            if self._in_mission and self._in_mission():
                return False          # a background mission's steps are not part of your lesson
            if not isinstance(args, dict) or not all(isinstance(v, str) for v in args.values()):
                return False
            if len(self.steps) >= MAX_STEPS:
                return False
            self.steps.append({"who": label, "tool": name, "args": dict(args)})
            self.last = self.clock()
            return True

    def undo(self):
        with self.lock:
            if not self.learning:
                return "I am not learning anything right now."
            if not self.steps:
                return "There is no step to undo yet."
            gone = self.steps.pop()
            return f"Forgot the last step ({describe(gone)}). {len(self.steps)} steps so far."

    def show(self):
        with self.lock:
            if not self.learning:
                return "I am not learning anything right now. Say: learn this."
            return (f"So far {len(self.steps)} steps: " + _numbered(self.steps)) if self.steps else "No steps yet. Tell the heroes the first step."

    def cancel(self):
        with self.lock:
            was = self.learning
            self.learning, self.steps = False, []
            return "Okay boss, I threw that lesson away." if was else "I was not learning anything."

    def save(self, name):
        with self.lock:
            self._expire()
            if not self.learning:
                return "I am not learning anything right now. Say: learn this."
            n = norm(name)
            if not 2 <= len(n) <= 40 or n in RESERVED or n.isdigit():
                return "ERROR: choose a name of 2 to 40 letters, like: done, call it attendance."
            if not self.steps:
                return "I have no steps to save yet. Tell the heroes what to do first."
            try:
                from team import routines
                if routines.find_flow(routines._load(), n):
                    return f"ERROR: you already have a routine called '{n}'. Choose another name."
            except Exception:
                pass
            d = self.tasks()
            if n not in d and len(d) >= MAX_TASKS:
                return f"ERROR: I can keep {MAX_TASKS} learned tasks. Forget one first."
            replaced = n in d
            d[n] = {"steps": self.steps, "created": datetime.date.today().isoformat()}
            self._store(d)
            steps = self.steps
            self.learning, self.steps = False, []
        return (f"Learned '{n}'{' (replacing the old one)' if replaced else ''}: {len(steps)} steps: {_numbered(steps)}. "
                f"Say: do {n}.")

    # ---------------------------------------------------------------- the list
    def list(self):
        d = self.tasks()
        if not d:
            return "I have not learned any task yet. Say: learn this."
        return "I have learned: " + "; ".join(f"{k} ({len(v.get('steps', []))} steps)" for k, v in sorted(d.items())) + "."

    def forget(self, name):
        d = self.tasks()
        k = self.find(name)
        if not k:
            return f"ERROR: I have not learned a task called '{name}'."
        del d[k]
        self._store(d)
        return f"Forgot '{k}'."

    # ---------------------------------------------------------------- replay
    def _stopped(self):
        if self._stopped_fn is not None:
            return self._stopped_fn()
        try:
            from computer_service import client
            return bool(client.state().get("stopped"))
        except Exception:
            return False

    def run(self, name):
        k = self.find(name)
        if not k:
            have = ", ".join(self.tasks()) or "nothing yet"
            return f"ERROR: I have not learned a task called '{name}'. I know: {have}."
        steps = self.tasks()[k].get("steps", [])
        core = self.core
        bad = [s for s in steps if not isinstance(s, dict) or s.get("tool") not in TEACHABLE or s.get("tool") not in core.TOOLS
               or not isinstance(s.get("args", {}), dict) or not all(isinstance(v, str) for v in s.get("args", {}).values())]
        if bad or not steps:
            return f"ERROR: the lesson '{k}' has a step I am not allowed to run. Forget it and teach it again."
        if self._stopped():
            return "BLOCKED: Emergency stop is on, so I ran nothing."
        with self.lock:
            if self.learning:
                return "I am learning right now. Say: done, call it NAME, or: cancel learning. Then run it."
            if self.replaying:
                return "I am already running a learned task."
            self.replaying = True
        try:
            if not core.confirm(f"Run what I learned as '{k}'? It will: {_numbered(steps)}."):
                return "DENIED: you did not approve, so I ran nothing."
            for i, s in enumerate(steps, 1):
                if core.cancelled():
                    return f"Stopped, boss. I did {i - 1} of {len(steps)} steps of '{k}'."
                if self._stopped():
                    return f"BLOCKED: Emergency stop is on. I did {i - 1} of {len(steps)} steps of '{k}'."
                result, ok = core.execute_tool(s.get("who") or "HULK", s["tool"], dict(s.get("args", {})), rule=True)
                if not ok:
                    first = (str(result).strip().splitlines() or [""])[0][:140]
                    return f"I stopped at step {i} of {len(steps)} ({describe(s)}): {first}. The steps before it already ran."
                self.sleep(SETTLE.get(s["tool"], 0.5))
            return f"Done, boss. Ran '{k}': {len(steps)} steps."
        finally:
            self.replaying = False


TEACHER = None


# ------------------------------------------------------------------ strict phrases -> a tool call (also tells the voice layer these are commands)
def teach_fast(text):
    t = TEACHER
    if t is None:
        return None
    s = re.sub(r"^(?:(?:please|hey|ok|okay|now|and)\W+)+", "", str(text or "").strip(), flags=re.I).rstrip(".!? ")
    if _START.match(s):
        return ("CAPTAIN", "learn_start", {})
    if _LIST.match(s):
        return ("CAPTAIN", "learn_list", {})
    m = _FORGET.match(s)
    if m and t.find(m.group("name") or m.group("name2") or ""):
        return ("CAPTAIN", "learn_forget", {"name": m.group("name") or m.group("name2")})
    if t.learning:
        m = _SAVE.match(s)
        if m:
            return ("CAPTAIN", "learn_save", {"name": m.group("name").strip()})
        if _CANCEL.match(s):
            return ("CAPTAIN", "learn_cancel", {})
        if _UNDO.match(s):
            return ("CAPTAIN", "learn_undo", {})
        if _SHOW.match(s):
            return ("CAPTAIN", "learn_show", {})
        if _DONE_ONLY.match(s):
            return ("CAPTAIN", "learn_save", {"name": ""})
    m = _RUN.match(s)
    if m and t.find(m.group("name")):
        return ("CAPTAIN", "learn_run", {"name": m.group("name")})
    return None


# ------------------------------------------------------------------ tools + registration
def learn_start() -> str:
    return TEACHER.start()


def learn_save(name: str = "") -> str:
    if not str(name or "").strip():
        return "Say the name too, for example: done, call it attendance."
    return TEACHER.save(name)


def learn_cancel() -> str:
    return TEACHER.cancel()


def learn_undo() -> str:
    return TEACHER.undo()


def learn_show() -> str:
    return TEACHER.show()


def learn_list() -> str:
    return TEACHER.list()


def learn_forget(name: str) -> str:
    return TEACHER.forget(name)


def learn_run(name: str) -> str:
    return TEACHER.run(name)


S = {"type": "string"}
SPEC = {
    "learn_start": (learn_start, "Start LEARNING a task: the next steps the heroes do successfully are remembered until the user says 'done, call it NAME'.", {}, []),
    "learn_save": (learn_save, "Finish learning and save the steps under a name (name = what the user wants to call it, e.g. attendance).", {"name": S}, ["name"]),
    "learn_cancel": (learn_cancel, "Throw away the lesson in progress.", {}, []),
    "learn_undo": (learn_undo, "Forget the last step of the lesson in progress.", {}, []),
    "learn_show": (learn_show, "Read out the steps learned so far in the lesson in progress.", {}, []),
    "learn_list": (learn_list, "List the tasks the user has taught (learned by doing).", {}, []),
    "learn_forget": (learn_forget, "Forget a learned task. name = its name.", {"name": S}, ["name"]),
    "learn_run": (learn_run, "Replay a task the user taught earlier. name = its name, e.g. attendance. Asks for one yes/no first.", {"name": S}, ["name"]),
}


def _wrap(core):
    orig = core.execute_tool

    def execute_tool(label, name, args, rule=False):
        out = orig(label, name, args, rule)
        try:
            TEACHER.record(label, name, args, out[0], out[1])
        except Exception:
            pass
        return out
    execute_tool._teach_wrapped = True
    core.execute_tool = execute_tool


def install(core):
    global TEACHER
    if TEACHER is None or TEACHER.core is not core:
        def in_mission():
            try:
                from team import missions
                return missions.current() is not None
            except Exception:
                return False
        TEACHER = Teacher(core, in_mission=in_mission)
        if not getattr(core.execute_tool, "_teach_wrapped", False):
            _wrap(core)
    for name, (func, desc, props, req) in SPEC.items():
        core.TOOLS[name] = (func, core._tool(name, desc, props, req))
        if name not in core.SPECIALISTS["CAPTAIN"]["tools"]:
            core.SPECIALISTS["CAPTAIN"]["tools"].append(name)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["teach"] = list(SPEC)
        core.BRAIN_KEYWORDS["teach"] = r"\b(learn(?:ed)? this|teach|taught|lesson|learn(?:ed)? tasks?|call it)\b"
