"""Avengers, assemble: background missions.

  "Hulk, organize Downloads while Black Widow researches laptops under 60000"
  "Avengers assemble: Iron Man check my RAM and Spider-Man find my resume"
  "Black Widow research the best phones in the background"
  "missions"  /  "cancel missions"  /  "cancel Hulk's mission"

Each hero gets their own thread and runs the normal specialist loop (core.run_specialist), so every tool, safety rule
and approval that already exists still applies. When a hero finishes, the result is checked from the REAL tool results
(the same check the /team command uses), printed, shown in the Lab and spoken in that hero's own voice.

Two heroes at the same time must not fight over the same things, so:
  * The mouse, keyboard, windows, clipboard and camera belong to ONE mission at a time. A mission takes them at its first
    such tool and keeps them until it ends; another mission that needs them waits and says so. A request you type or say
    yourself is told that a hero is using them instead of fighting for them.
  * Tools that change files run one at a time.
  * Every approval question starts with the hero's name, and only one question is asked at a time.
  * At most MAX_RUNNING missions work at once.
"""
import re
import threading
import time

MAX_RUNNING = 3
HANDS_WAIT = 600            # seconds a mission waits for the mouse and keyboard before it gives up
KEEP_DONE = 12              # finished missions kept for "missions" and the Lab panel
SUMMARY_CHARS = 200
_CORE = None

# Names that can only mean a hero (the same "sure" names the agent already trusts when you address someone).
_NAMES = {
    "IRON_MAN": r"iron\s?man|tony\s+stark",
    "CAPTAIN": r"captain\s+america|captain|captian\s+america|captian|steve\s+rogers",
    "SPIDER_MAN": r"spider[\s-]?man|spidey|spidy|peter\s+parker",
    "HULK": r"hulk|bruce\s+banner",
    "BLACK_WIDOW": r"black\s?widow|natasha|natasa",
}
_TITLES = {"IRON_MAN": "Iron Man", "CAPTAIN": "Captain America", "SPIDER_MAN": "Spider-Man", "HULK": "Hulk", "BLACK_WIDOW": "Black Widow"}
_HERO = "(?:" + "|".join(f"(?P<{k.lower()}>{v})" for k, v in _NAMES.items()) + ")"
_HERO_ANY = "(?:" + "|".join(_NAMES.values()) + ")"
_SEP = re.compile(r"\s*,?\s*(?:and\s+)?\b(?:while|meanwhile|at the same time|in parallel|simultaneously)\b\s*,?\s*"
                  r"|\s*,?\s+and\s+(?=" + _HERO_ANY + r"\b)"
                  r"|\s*,\s*(?=" + _HERO_ANY + r"\b)", re.I)
_LEAD = re.compile(r"^(?:(?:please|hey|ok|okay|so|now|just|alright|can you|could you|would you|ask|let|have|tell|get)\W+)+", re.I)
_ASSEMBLE = re.compile(r"^(?:avengers[\s,]*)?assemble\b[\s,:!.\-]*", re.I)
_BACKGROUND = re.compile(r"[\s,]+(?:in\s+the\s+background|in\s+background|as\s+a\s+(?:background\s+)?mission)\W*$", re.I)
_VERBS = {"researches": "research", "organizes": "organize", "organises": "organise", "searches": "search", "finds": "find",
          "checks": "check", "opens": "open", "cleans": "clean", "tidies": "tidy", "reads": "read", "writes": "write",
          "summarizes": "summarize", "summarises": "summarise", "looks": "look", "lists": "list", "shows": "show",
          "makes": "make", "gets": "get", "prepares": "prepare", "collects": "collect", "compares": "compare", "sorts": "sort"}


def _hero_of(m):
    return next(k.upper() for k, v in m.groupdict().items() if v)


def parse_jobs(text):
    """'Hulk organize Downloads while Black Widow researches laptops' -> [{'agent','task'}, ...] or None.
    One hero alone is only a mission when you say 'assemble' or 'in the background', so normal requests are never taken."""
    t = str(text or "").strip().rstrip(".!?")
    assembled = bool(_ASSEMBLE.match(t))
    t = _ASSEMBLE.sub("", t, count=1)
    background = bool(_BACKGROUND.search(t))
    t = _BACKGROUND.sub("", t)
    jobs = []
    for part in _SEP.split(t):
        part = _LEAD.sub("", (part or "").strip(" ,;:"))
        m = re.match(r"^(?:hey\s+)?" + _HERO + r"\b[\s,:\-]*(?:to\s+)?(?P<task>.+)$", part, re.I | re.S)
        if not m:
            return None
        task = m.group("task").strip(" ,;:")
        words = task.split(None, 1)
        if words and words[0].lower() in _VERBS:
            task = _VERBS[words[0].lower()] + (" " + words[1] if len(words) > 1 else "")
        if not task or len(task) < 3:
            return None
        jobs.append({"agent": _hero_of(m), "task": task})
    if not jobs or not (len(jobs) >= 2 or assembled or background):
        return None
    return jobs


def _words(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# ------------------------------------------------------------------ who may use the mouse and keyboard
_HANDS_NAMES = {
    "type_text", "quick_key", "media_key", "click_control", "click_here", "click_named", "window_do", "goto_tab", "go_home",
    "open_app", "close_app", "close_target", "open_target", "open_site", "open_url", "open_path", "browser_open", "browser_click",
    "dictate", "dictation_mode", "edit_do", "replace_text", "scratch_that", "screen_copy", "clipboard_set", "clipboard_get",
    "pc_do", "power_do", "lab_window", "lab_screen", "camera_look", "face_scan", "volume_set", "brightness_set", "process_kill",
    "flow_run", "do_task", "read_aloud",
}
_HANDS_PREFIX = ("ui_", "click_", "whatsapp_", "autonomy_", "builder_")
_FILE_NAMES = {"write_file", "fs_move", "fs_copy", "copy_named", "delete_target", "download_file", "organize_apply", "organize_undo",
               "replace_text"}


def tool_kind(name):
    """'hands' | 'files' | None"""
    if name in _HANDS_NAMES or name.startswith(_HANDS_PREFIX):
        return "hands"
    if name in _FILE_NAMES:
        return "files"
    return None


class HandsLock:
    """The mouse, keyboard and windows. One owner at a time; an owner may take it again."""

    def __init__(self):
        self._cv = threading.Condition()
        self.owner = None
        self.label = ""

    def acquire(self, owner, label="", wait=0.0, cancelled=lambda: False, on_wait=None):
        """True when `owner` has it. wait=0 never waits."""
        end, told = time.time() + wait, False
        with self._cv:
            while self.owner not in (None, owner):
                if cancelled() or time.time() >= end:
                    return False
                if not told and on_wait:
                    told = True
                    on_wait(self.label)
                self._cv.wait(0.25)
            self.owner, self.label = owner, label
            return True

    def release(self, owner):
        with self._cv:
            if self.owner == owner:
                self.owner, self.label = None, ""
                self._cv.notify_all()


HANDS = HandsLock()
FILES = threading.RLock()
_SAY = threading.Lock()         # heroes take turns to speak
_ASK = threading.Lock()         # and to ask for approval
_TL = threading.local()


def current():
    return getattr(_TL, "mission", None)


class Mission:
    def __init__(self, mid, agent, task):
        self.id, self.agent, self.task = mid, agent, task
        self.state, self.detail = "running", ""        # running | waiting | done | failed | cancelled
        self.started, self.ended = time.time(), 0.0
        self.cancel = threading.Event()
        self.reason = ""

    @property
    def hero(self):
        return _TITLES.get(self.agent, self.agent)

    def line(self):
        extra = f" ({self.detail})" if self.detail and self.state in ("running", "waiting", "failed") else ""
        return f"{self.hero}: {self.task} - {self.state}{extra}"

    def info(self):
        return {"id": self.id, "label": self.agent, "hero": self.hero, "task": self.task[:80], "state": self.state,
                "detail": self.detail[:140], "started": round(self.started, 1)}


class Manager:
    def __init__(self):
        self.lock = threading.Lock()
        self.items = []
        self.next_id = 1

    def running(self):
        return [m for m in self.items if m.state in ("running", "waiting")]

    def add(self, agent, task):
        with self.lock:
            if len(self.running()) >= MAX_RUNNING:
                return None
            m = Mission(self.next_id, agent, task)
            self.next_id += 1
            self.items.append(m)
            finished = [x for x in self.items if x.state not in ("running", "waiting")]
            for old in finished[:-KEEP_DONE]:
                self.items.remove(old)
            return m

    def find(self, text):
        low = str(text or "").lower()
        for k, rx in _NAMES.items():
            if re.search(r"\b(?:" + rx + r")\b", low):
                return [m for m in self.running() if m.agent == k]
        return self.running()


MANAGER = Manager()


# ------------------------------------------------------------------ running one mission
def _say_text(m):
    first = next((ln.strip(" -*#>") for ln in str(m.detail or "").splitlines() if ln.strip()), "")
    first = re.sub(r"\s+", " ", first)
    if len(first) > 170:
        first = first[:170].rsplit(" ", 1)[0] + "..."
    if m.state == "done":
        return f"Mission complete, boss. {first}" if first else f"{m.task[:60]} is done, boss."
    if m.state == "cancelled":
        return f"I dropped the mission: {m.task[:60]}."
    return f"Mission failed, boss. {m.reason or first}"[:200]


def _announce(m, core):
    core.emit("mission", **m.info())
    text = _say_text(m)
    shown = str(m.detail or "").strip() or m.reason
    print(core.paint(f"\n[MISSION {m.id}] {m.hero} - {m.state.upper()}: {m.task}", "92" if m.state == "done" else "91"))
    for ln in shown.splitlines()[:10]:
        print(f"    {ln[:160]}")
    core.emit("chat", label=m.agent, k="bot", text=f"[mission] {text}")
    if getattr(core, "VOICE_ON", False):
        with _SAY:
            try:
                core.say(m.agent, text)
            except Exception:
                pass


def _work(m, core):
    _TL.mission = m
    try:
        from team import orchestrator
        try:
            reply, actions = core.run_specialist(m.agent, m.task, [])
        except Exception as e:
            reply, actions = f"ERROR: {type(e).__name__}: {e}", [("agent", {}, False, f"ERROR: {type(e).__name__}: {e}")]
        if m.cancel.is_set() or str(reply).startswith("Stopped, boss"):
            m.state, m.detail = "cancelled", ""
        else:
            ok, reason = orchestrator.verify_step(actions, reply)
            m.state, m.reason = ("done", "") if ok else ("failed", reason)
            m.detail = re.sub(r"\n{3,}", "\n\n", str(reply or "").strip())[:1200] if ok else ""
            if ok and not m.detail and actions:
                m.detail = str(actions[-1][3]).strip()[:600]
        m.ended = time.time()
    finally:
        HANDS.release(m.id)
        try:
            _announce(m, core)
        except Exception:
            pass
        _TL.mission = None


def start(jobs, core=None):
    """Start one thread per job. Returns (started missions, number refused because too many were running)."""
    core = core or _CORE
    started, refused = [], 0
    for j in jobs:
        m = MANAGER.add(j["agent"], j["task"])
        if m is None:
            refused += 1
            continue
        started.append(m)
        core.emit("mission", **m.info())
        threading.Thread(target=_work, args=(m, core), daemon=True, name=f"mission-{m.id}").start()
    return started, refused


def status_text():
    live = MANAGER.running()
    recent = [m for m in MANAGER.items if m.state not in ("running", "waiting")][-5:]
    if not live and not recent:
        return "No missions yet. Say, for example: Hulk organize Downloads while Black Widow researches laptops under 60000."
    lines = (["Working now:"] + [f"  {m.line()}" for m in live]) if live else ["Nothing is running right now."]
    if recent:
        lines += ["Finished:"] + [f"  {m.line()}" for m in recent]
    return "\n".join(lines)


def cancel(text=""):
    targets = MANAGER.find(text)
    for m in targets:
        m.cancel.set()
        HANDS.release(m.id) if m.state == "waiting" else None
    return targets


# ------------------------------------------------------------------ voice / typed rules
_STATUS = re.compile(r"^(?:(?:show|list|what(?:'s| is| are)|how(?:'s| are| is))\s+(?:me\s+)?(?:the\s+|my\s+|all\s+)?(?:missions?|heroes)(?:\s+(?:doing|going|status|now))?|missions?(?:\s+status)?)$", re.I)
_CANCEL = re.compile(r"^(?:cancel|stop|drop|abort|end)\s+(?:all\s+|the\s+|my\s+|every\s+)*(?:(?P<h>" + _HERO_ANY + r")(?:'s)?\s+)?(?:background\s+)?(?:missions?|jobs?)$", re.I)


def handle(text, chat_log=None):
    """Called by run_request before anything else. True = this was a mission request and it has been dealt with."""
    core = _CORE
    if core is None:
        return False
    t = re.sub(r"^(?:(?:please|hey|ok|okay)\W+)+", "", str(text or "").strip(), flags=re.I).rstrip(".!? ")
    reply = None
    if _STATUS.match(t):
        reply = status_text()
    elif _CANCEL.match(t):
        done = cancel(t)
        reply = ("Dropping: " + _words(m.hero for m in done) + ".") if done else "No mission is running."
    else:
        try:
            from team import voice_edit
            if voice_edit.STATE.active:      # dictation: what you say is text to type, never an order
                return False
        except Exception:
            pass
        jobs = parse_jobs(t)
        if not jobs:
            return False
        started, refused = start(jobs, core)
        if not started:
            reply = f"{MAX_RUNNING} missions are already running. Wait for one to finish, or say: cancel missions."
        else:
            reply = "On it, boss. " + _words(f"{m.hero} is on '{m.task[:50]}'" for m in started) + "."
            if refused:
                reply += f" I could not start {refused} more, only {MAX_RUNNING} at a time."
    print(core.paint("\n[Captain America] (missions)", "94") + "\n  " + reply)
    if getattr(core, "VOICE_ON", False):
        short = reply if len(reply) < 160 else reply.splitlines()[0][:160]
        with _SAY:
            core.say("CAPTAIN", short)
    if chat_log is not None:
        chat_log.append((str(text), reply))
    core.LAST_OK = True
    core.emit("idle")
    return True


# ------------------------------------------------------------------ safe sharing of the computer (installed around the core)
def _wrap(core):
    orig_exec, orig_emit, orig_cancelled, orig_confirm = core.execute_tool, core.emit, core.cancelled, core.confirm

    def execute_tool(label, name, args, rule=False):
        m, kind = current(), tool_kind(name)
        if kind == "hands":
            if m is not None:
                def waiting(who):
                    m.state, m.detail = "waiting", f"waiting for {who} to finish with the mouse and keyboard"
                    core.emit("mission", **m.info())
                if not HANDS.acquire(m.id, m.hero, wait=HANDS_WAIT, cancelled=lambda: m.cancel.is_set() or core.CANCEL.is_set(), on_wait=waiting):
                    return ("DENIED: cancelled while waiting for the mouse and keyboard." if m.cancel.is_set()
                            else "ERROR: the mouse and keyboard stayed busy too long."), False
                if m.state == "waiting":
                    m.state, m.detail = "running", ""
                    core.emit("mission", **m.info())
            elif not HANDS.acquire("you", "you"):
                return (f"ERROR: {HANDS.label} is using the mouse and keyboard for a background mission. "
                        "Wait for it to finish, or say: cancel missions."), False
            try:
                return orig_exec(label, name, args, rule)
            finally:
                if m is None:
                    HANDS.release("you")
        if kind == "files":
            with FILES:
                return orig_exec(label, name, args, rule)
        return orig_exec(label, name, args, rule)

    def emit(kind, **info):
        m = current()
        if m is None:
            return orig_emit(kind, **info)
        if kind in ("thinking", "tool", "mission", "chat"):   # a mission must never move the Lab's single spotlight or end your request
            return orig_emit(kind, mission=m.id, **info) if kind in ("thinking", "tool") else orig_emit(kind, **info)

    def cancelled():
        m = current()
        return orig_cancelled() or bool(m and m.cancel.is_set())

    def confirm(message):
        m = current()
        if m is None:
            return orig_confirm(message)
        with _ASK:
            return orig_confirm(f"[Mission: {m.hero}] {message}")

    core.execute_tool, core.emit, core.cancelled, core.confirm = execute_tool, emit, cancelled, confirm


# ------------------------------------------------------------------ registration
def mission_start(text):
    jobs = parse_jobs(text) or parse_jobs("assemble " + str(text))
    if not jobs:
        return "ERROR: say who does what, for example: Hulk organize Downloads while Black Widow researches laptops."
    started, refused = start(jobs)
    if not started:
        return f"ERROR: {MAX_RUNNING} missions are already running."
    return "Started: " + "; ".join(m.line() for m in started)


def mission_status():
    return status_text()


def mission_cancel(who=""):
    done = cancel(who)
    return ("Dropping: " + _words(m.hero for m in done)) if done else "No mission is running."


SPEC = {
    "mission_start": (mission_start, "Start background missions: several heroes working at the same time. text = who does what, e.g. 'Hulk organize Downloads while Black Widow researches laptops'.",
                      {"text": {"type": "string"}}, ["text"]),
    "mission_status": (mission_status, "Say which background missions are running or finished.", {}, []),
    "mission_cancel": (mission_cancel, "Cancel background missions. who = a hero name, or empty for all.", {"who": {"type": "string"}}, []),
}


def install(core):
    global _CORE
    if _CORE is not core:
        _CORE = core
        _wrap(core)
    for name, (func, desc, props, req) in SPEC.items():
        core.TOOLS[name] = (func, core._tool(name, desc, props, req))
        if name not in core.SPECIALISTS["CAPTAIN"]["tools"]:
            core.SPECIALISTS["CAPTAIN"]["tools"].append(name)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["missions"] = list(SPEC)
        core.BRAIN_KEYWORDS["missions"] = r"\b(missions?|assemble|background)\b"
