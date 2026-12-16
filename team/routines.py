"""Routines: ONE phrase runs SEVERAL steps.

    "start my study setup"            -> open apps, set the volume, start a focus timer
    "close everything for the night"  -> close the open windows politely, lower the volume

Say "create a routine called gym mode: open spotify, volume 60, 45 minute timer" to make your own.
A routine is plain data in avengers_data/routine_flows.json (you can also edit that file by hand).
(The older "set morning routine: ..." checklists with streaks are a different feature and are untouched.)

Safety: a routine can only use the SAFE_TOOLS below (open / close / volume / brightness / timer / play / speak / notify / lock / theme).
It can never run PowerShell, a terminal, write or delete files, or shut the laptop down. Every step still goes through
execute_tool, so the same permissions, approvals and Emergency Stop apply. close_target keeps asking about unsaved work, and
close_everything only asks windows to close (like the X button): a window with unsaved work shows its own Save box and stays open.
"""
import json
import re
import threading
import time

from computer_service import paths

FILE = "routine_flows.json"
MAX_FLOWS, MAX_STEPS = 40, 15

# the only tools a routine step may use
SAFE_TOOLS = {"open_app", "open_site", "open_target", "close_target", "close_everything", "volume_set", "brightness_set",
              "focus_timer", "media_play", "speak", "notify", "pc_do", "window_do"}
PC_ACTIONS = {"lock", "theme", "settings", "launch"}
ASK_FIRST = {"close_target", "close_everything"}   # one yes/no for the whole routine before it starts
OWNER = {"close_everything": "HULK"}                # everything else uses the hero that already owns the tool

DEFAULTS = {
    "study setup": {
        "phrases": ["study mode", "start studying", "time to study"],
        "steps": [
            {"tool": "open_app", "args": {"name": "chrome"}},
            {"tool": "open_app", "args": {"name": "notepad"}},
            {"tool": "volume_set", "args": {"percent": "30"}},
            {"tool": "focus_timer", "args": {"minutes": "25", "label": "Study session"}},
        ],
    },
    "goodnight": {
        "phrases": ["close everything for the night", "night routine", "good night routine", "shut down for the night"],
        "steps": [
            {"tool": "close_everything", "args": {}},
            {"tool": "volume_set", "args": {"percent": "10"}},
        ],
    },
}


# ------------------------------------------------------------------ storage
def _file():
    return paths.data_dir() / FILE


def _load():
    f = _file()
    if not f.exists():   # first run: write the two starter routines so they can be edited or deleted like any other
        _store(DEFAULTS)
        return json.loads(json.dumps(DEFAULTS))
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _store(flows):
    _file().write_text(json.dumps(flows, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ names
_SUFFIX = re.compile(r"\s+(?:routine|setup|set up|mode)$")
_LEAD = re.compile(r"^(?:my|the|a)\s+")


def norm(text):
    t = re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower().replace("'", ""))
    return re.sub(r"\s+", " ", t).strip()


def key_of(name):
    """'My Study Setup routine' -> 'study setup'."""
    n = _LEAD.sub("", norm(name))
    return _SUFFIX.sub("", n) if len(n.split()) > 1 and n.endswith(" routine") else n


def core_of(name):
    """Name without a trailing routine/setup/mode word: 'study setup' -> 'study'."""
    return _SUFFIX.sub("", _LEAD.sub("", norm(name))).strip()


def find_flow(flows, spoken):
    k, c = key_of(spoken), core_of(spoken)
    for name in flows:
        if key_of(name) == k:
            return name
    for name in flows:
        if core_of(name) == c and c:
            return name
    return None


# ------------------------------------------------------------------ plain words -> steps
_WORDS = {"zero": 0, "mute": 0, "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "half": 50, "sixty": 60, "seventy": 70,
          "eighty": 80, "ninety": 90, "full": 100, "max": 100, "maximum": 100}
_NUM = r"(\d{1,3}|zero|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|half|full|max|maximum)"
_VERBS = (r"open|launch|start|close|quit|set|play|say|speak|tell|lock|mute|volume|brightness|turn|switch|dark|light|notify|"
          r"remind|timer|focus|a\s+\d|\d+\s*(?:min|minute|minutes|hour|hours|hr|hrs)")
_SPLIT = re.compile(rf"\s*(?:[;,]|\band\s+then\b|\bthen\b|\bafter\s+that\b)\s*(?:and\s+)?|\s+and\s+(?=(?:{_VERBS})\b)", re.I)
_TIMER = re.compile(r"(?:start\s+|set\s+|run\s+)?(?:an?\s+)?(?:(\d+(?:\.\d+)?)\s*[- ]?\s*(hours?|hrs?|minutes?|mins?)\s*(?:focus\s+|study\s+|pomodoro\s+)?timer|"
                    r"(?:focus\s+|study\s+)?timer\s+(?:for\s+|of\s+)?(\d+(?:\.\d+)?)\s*(hours?|hrs?|minutes?|mins?))"
                    r"(?:\s+(?:for|called|named)\s+(.+))?$", re.I)


def _percent(word):
    w = str(word).strip().lower()
    n = int(w) if w.isdigit() else _WORDS.get(w)
    return None if n is None or not 0 <= n <= 100 else str(n)


def _describe(step):
    t, a = step["tool"], step.get("args", {})
    return {"open_app": lambda: f"open {a.get('name')}", "open_site": lambda: f"open {a.get('name')}",
            "open_target": lambda: f"open {a.get('name')}", "close_target": lambda: f"close {a.get('name')}",
            "close_everything": lambda: "close all open windows (they ask to save if needed)",
            "volume_set": lambda: f"volume {a.get('percent')}%", "brightness_set": lambda: f"brightness {a.get('percent')}%",
            "focus_timer": lambda: f"{a.get('minutes')} minute timer ({a.get('label', 'Timer')})",
            "media_play": lambda: f"play {a.get('query')}", "speak": lambda: f"say \"{a.get('text')}\"",
            "notify": lambda: f"notify \"{a.get('message')}\"",
            "pc_do": lambda: f"{a.get('action')} {a.get('value', '')}".strip(),
            "window_do": lambda: f"{a.get('action')} {a.get('target', '')}".strip()}.get(t, lambda: t)()


_FOLDERS = {"downloads", "documents", "desktop", "pictures", "music", "videos", "this pc", "file explorer"}


def _known_name(n, core):
    n = re.sub(r"^(?:the|my)\s+|\s+app$", "", n.strip().lower())
    try:
        from team import desk_hands
        return (n in getattr(core, "APPS", {}) or n in _FOLDERS or n in desk_hands.PROCESS_ALIASES or bool(desk_hands.site_url(n)))
    except Exception:
        return n in getattr(core, "APPS", {}) or n in _FOLDERS


def parse_step(clause, core, last_verb=None):
    """One plain-English clause -> (step, verb). Raises ValueError with a friendly message when it is not understood."""
    c = re.sub(r"^(?:please|also|and|then|next|first|finally)\s+", "", clause.strip(" .!?"), flags=re.I).strip()
    low = c.lower()
    if not low:
        raise ValueError("empty step")
    if re.match(r"^(?:close|quit|shut)\s+(?:down\s+)?(?:everything|all(?:\s+(?:my|the|open))*(?:\s+(?:apps|windows|programs|applications))?|"
                r"(?:my|all|the)\s+(?:open\s+)?(?:apps|windows|programs))$", low):
        return {"tool": "close_everything", "args": {}}, "close"
    m = _TIMER.match(c)
    if m:
        n = float(m.group(1) or m.group(3))
        unit = (m.group(2) or m.group(4)).lower()
        mins = n * 60 if unit.startswith("h") else n
        if not 0.1 <= mins <= 240:
            raise ValueError("a timer must be between 0.1 and 240 minutes")
        return {"tool": "focus_timer", "args": {"minutes": f"{mins:g}", "label": (m.group(5) or "Timer").strip()[:40].title()}}, "timer"
    if re.match(r"^(?:mute|silence)(?:\s+(?:the\s+)?(?:sound|volume|laptop|pc))?$", low):
        return {"tool": "volume_set", "args": {"percent": "0"}}, "volume"
    m = re.match(rf"^(?:set\s+|turn\s+|put\s+)?(?:the\s+)?(?:volume|sound)\s*(?:to|at|=)?\s*{_NUM}\s*(?:%|percent)?$", low)
    if m:
        p = _percent(m.group(1))
        if p is None:
            raise ValueError("volume must be 0 to 100")
        return {"tool": "volume_set", "args": {"percent": p}}, "volume"
    m = re.match(rf"^(?:set\s+|turn\s+|put\s+)?(?:the\s+)?(?:screen\s+)?brightness\s*(?:to|at|=)?\s*{_NUM}\s*(?:%|percent)?$", low)
    if m:
        p = _percent(m.group(1))
        if p is None:
            raise ValueError("brightness must be 0 to 100")
        return {"tool": "brightness_set", "args": {"percent": p}}, "brightness"
    if re.match(r"^lock(?:\s+(?:the\s+|my\s+)?(?:laptop|pc|computer|screen))?$", low):
        return {"tool": "pc_do", "args": {"action": "lock", "value": ""}}, "lock"
    m = re.match(r"^(?:switch\s+to\s+|turn\s+on\s+|enable\s+|use\s+)?(dark|light)\s+(?:mode|theme)$", low)
    if m:
        return {"tool": "pc_do", "args": {"action": "theme", "value": m.group(1)}}, "theme"
    m = re.match(r"^(?:play|put on)\s+(.+?)(?:\s+(?:on|in)\s+(youtube|spotify))?$", c, re.I)
    if m:
        return {"tool": "media_play", "args": {"query": m.group(1).strip(), "where": (m.group(2) or "youtube").lower()}}, "play"
    m = re.match(r"^(?:say|speak|tell me|announce)\s+(.+)$", c, re.I)
    if m:
        return {"tool": "speak", "args": {"text": m.group(1).strip()[:200]}}, "say"
    m = re.match(r"^(?:notify(?:\s+me)?|remind me|show (?:a )?notification)\s*(?:to|that|about|:)?\s*(.+)$", c, re.I)
    if m:
        return {"tool": "notify", "args": {"title": "Routine", "message": m.group(1).strip()[:200]}}, "notify"
    mo = re.match(r"^(?:open|launch|start)\s+(?:up\s+)?(?:the\s+|my\s+)?(.+)$", c, re.I)
    mc = re.match(r"^(?:close|quit|exit)\s+(?:the\s+|my\s+)?(.+)$", c, re.I)
    if mo:
        verb, name = "open", mo.group(1)
    elif mc:
        verb, name = "close", mc.group(1)
    elif last_verb in ("open", "close") and all(_known_name(n, core) for n in re.split(r"\s*(?:,|\band\b)\s*", c) if n.strip()):
        verb, name = last_verb, c   # "open chrome, notepad" -> the second part has no verb of its own (only for names I know)
    else:
        raise ValueError(f"I did not understand \"{clause.strip()}\"")
    names = [n.strip() for n in re.split(r"\s*(?:,|\band\b)\s*", name) if n.strip()]
    steps = []
    for n in names:
        n = re.sub(r"\s+app$", "", n, flags=re.I).strip()
        if verb == "close":
            steps.append({"tool": "close_target", "args": {"name": n}})
        elif n.lower() in getattr(core, "APPS", {}):
            steps.append({"tool": "open_app", "args": {"name": n.lower()}})
        else:
            try:
                from team import desk_hands
                is_site = bool(desk_hands.site_url(n))
            except Exception:
                is_site = False
            steps.append({"tool": "open_site" if is_site else "open_target", "args": {"name": n}})
    return (steps if len(steps) > 1 else steps[0]), verb


def parse_steps(text, core):
    """'open chrome, volume 30 and a 25 minute timer' -> list of steps. Raises ValueError naming the part it did not understand."""
    out, last = [], None
    for clause in [p for p in _SPLIT.split(str(text or "")) if p and p.strip(" .,!?")]:
        step, last = parse_step(clause, core, last)
        out += step if isinstance(step, list) else [step]
    if not out:
        raise ValueError("no steps found")
    if len(out) > MAX_STEPS:
        raise ValueError(f"a routine can have at most {MAX_STEPS} steps")
    return out


def _valid(step):
    if not isinstance(step, dict) or step.get("tool") not in SAFE_TOOLS or not isinstance(step.get("args", {}), dict):
        return False
    if step["tool"] == "pc_do" and step["args"].get("action") not in PC_ACTIONS:
        return False
    return all(isinstance(v, str) for v in step["args"].values())


# ------------------------------------------------------------------ the tools
def make_tools(core, windows_fn=None, closer=None, sleep=time.sleep, stopped=None):
    def _stopped():
        if stopped is not None:
            return stopped()
        try:
            from computer_service import client
            return bool(client.state().get("stopped"))
        except Exception:
            return False   # the service is off: opening apps and setting the volume still work

    def _windows():
        if windows_fn is not None:
            return windows_fn()
        from team import desk_hands
        return desk_hands.list_top_windows()

    def _close(hwnd):
        if closer is not None:
            return closer(hwnd)
        from team import desk_hands
        return desk_hands.post_close(hwnd)

    def close_everything() -> str:
        """Ask every ordinary open window to close, the same as clicking its X. Never force-kills anything."""
        from team import desk_hands as dh
        skip_proc = (set(dh.NEVER_CLOSE_PROC) - {"applicationframehost"}) | {"explorer", "textinputhost"}
        skip_title = {"microsoft text input application", "windows input experience", "program manager", "task switching", "search"}
        wins = []
        for w in _windows():
            proc, title = str(w.get("proc", "")).lower().removesuffix(".exe"), str(w.get("title", ""))
            if proc in skip_proc or "avengers" in dh.norm(title) or dh.norm(title) in skip_title:
                continue
            wins.append(w)
        if not wins:
            return "No ordinary windows were open, so nothing was closed."
        for w in wins:
            _close(w["hwnd"])
        left = wins
        for _ in range(10):
            sleep(0.5)
            alive = {w["hwnd"] for w in _windows()}
            left = [w for w in wins if w["hwnd"] in alive]
            if not left:
                break
        done = len(wins) - len(left)
        if left:
            names = ", ".join(sorted({str(w.get("title", ""))[:30] for w in left})[:4])
            return (f"Closed {done} of {len(wins)} windows. Still open: {names}. They are probably asking whether to save, "
                    "so I did not force them closed. Answer their boxes and say it again.")
        return f"Closed all {len(wins)} open windows (checked: none are left)."

    def flow_list() -> str:
        flows = _load()
        if not flows:
            return "You have no routines yet. Say: create a routine called study setup: open chrome, volume 30, 25 minute timer."
        lines = [f"Your routines ({len(flows)}):"]
        for name, f in flows.items():
            lines.append(f"  {name}: " + ", ".join(_describe(s) for s in f.get("steps", [])))
        return "\n".join(lines)

    def flow_show(name: str) -> str:
        flows = _load()
        n = find_flow(flows, name)
        if not n:
            return f"ERROR: no routine called '{name}'. " + ("You have: " + ", ".join(flows) + "." if flows else "You have none yet.")
        f = flows[n]
        ph = ", ".join([f"start my {n}"] + list(f.get("phrases", [])))
        return f"Routine '{n}' (say: {ph}):\n" + "\n".join(f"  {i}. {_describe(s)}" for i, s in enumerate(f.get("steps", []), 1))

    def flow_save(name: str, steps: str, phrase: str = "") -> str:
        k = key_of(name)
        if not k or len(k) > 40:
            return "ERROR: give the routine a short name, for example: create a routine called gym mode: open spotify, volume 60."
        try:
            parsed = parse_steps(steps, core)
        except ValueError as e:
            return f"ERROR: {e}. A routine can open or close apps, websites and folders, set volume or brightness, start a timer, play music, speak, notify, lock or switch dark/light mode."
        flows = _load()
        existing = find_flow(flows, k)
        if existing is None and len(flows) >= MAX_FLOWS:
            return f"ERROR: you already have {MAX_FLOWS} routines. Delete one first."
        target = existing or k
        phrases = list(flows.get(target, {}).get("phrases", []))
        if str(phrase).strip() and norm(phrase) not in phrases:
            phrases.append(norm(phrase))
        flows[target] = {"phrases": phrases, "steps": parsed}
        _store(flows)
        verb = "Updated" if existing else "Saved"
        return (f"{verb} routine '{target}' with {len(parsed)} steps: " + ", ".join(_describe(s) for s in parsed) +
                f". Say: start my {target}.")

    def flow_add_step(name: str, step: str) -> str:
        flows = _load()
        n = find_flow(flows, name)
        if not n:
            return f"ERROR: no routine called '{name}'."
        try:
            new = parse_steps(step, core)
        except ValueError as e:
            return f"ERROR: {e}."
        steps = flows[n].get("steps", []) + new
        if len(steps) > MAX_STEPS:
            return f"ERROR: a routine can have at most {MAX_STEPS} steps."
        flows[n]["steps"] = steps
        _store(flows)
        return f"Added to routine '{n}': " + ", ".join(_describe(s) for s in new) + f". It now has {len(steps)} steps."

    def flow_delete(name: str) -> str:
        flows = _load()
        n = find_flow(flows, name)
        if not n:
            return f"ERROR: no routine called '{name}'."
        del flows[n]
        _store(flows)
        return f"Deleted routine '{n}'."

    def flow_run(name: str) -> str:
        flows = _load()
        n = find_flow(flows, name)
        if not n:
            return f"ERROR: no routine called '{name}'. " + ("You have: " + ", ".join(flows) + "." if flows else "You have none yet.")
        steps = flows[n].get("steps", [])
        bad = [s for s in steps if not _valid(s) or s["tool"] not in core.TOOLS]
        if bad or not steps:
            return f"ERROR: routine '{n}' has a step I am not allowed to run ({bad[0].get('tool') if bad else 'no steps'}). Edit or recreate it."
        if _stopped():
            return "BLOCKED: Emergency stop is on, so I ran nothing."
        if any(s["tool"] in ASK_FIRST for s in steps):
            plan = "; ".join(_describe(s) for s in steps)
            if not core.confirm(f"Run the routine '{n}'? It will: {plan}. Windows with unsaved work will ask to save and stay open."):
                return "DENIED: you did not approve, so the routine did not run."
        results, ok_count = [], 0
        for i, s in enumerate(steps, 1):
            if _stopped():
                results.append(f"  stopped before step {i}: Emergency stop is on")
                break
            label = OWNER.get(s["tool"]) or core._tool_owner(s["tool"])
            text, ok = core.execute_tool(label, s["tool"], dict(s.get("args", {})), rule=True)
            first = (text.strip().splitlines() or [""])[0][:110]
            results.append(f"  {'done' if ok else 'FAILED'}: {_describe(s)}" + ("" if ok else f" ({first})"))
            ok_count += bool(ok)
            if s["tool"] in ("open_app", "open_site", "open_target"):
                sleep(1.0)   # let the window appear before the next step
        head = (f"Routine '{n}' finished: all {len(steps)} steps done." if ok_count == len(steps)
                else f"Routine '{n}': {ok_count} of {len(steps)} steps done.")
        return head + "\n" + "\n".join(results)

    return flow_run, flow_save, flow_list, flow_show, flow_delete, flow_add_step, close_everything


# ------------------------------------------------------------------ phrases -> tool calls
_RUN_VERB = re.compile(r"^(?:run|start|do|begin|activate|launch|execute|trigger|open|begin)\s+(?:my\s+|the\s+)?(.+)$")
_ROUTINE_OF = re.compile(r"^(?:my\s+|the\s+)?(.+?)\s+routine$")
_CREATE = re.compile(r"^(?:create|make|save|add|build|new)\s+(?:me\s+)?(?:a\s+|an\s+)?(?:new\s+)?routine\s+(?:called|named|for)\s+[\"']?(.+?)[\"']?\s*"
                     r"(?::|\s+that\s+|\s+which\s+|\s+to\s+|\s+where\s+|\s+with\s+|\s+doing\s+)\s*(.+)$", re.I)
_WHEN = re.compile(r"^when\s+i\s+say\s+[\"']?(.+?)[\"']?\s*(?:[,:]\s*(?:then\s+|please\s+)?(?:do\s+|run\s+)?|\s+(?:then\s+)?(?:do|run)\s+)(.+)$", re.I)
_ADD = re.compile(r"^add\s+(.+?)\s+to\s+(?:my\s+|the\s+)?(.+?)\s+(?:routine|setup|set up|mode)$", re.I)
_DELETE = re.compile(r"^(?:delete|remove|forget|erase)\s+(?:my\s+|the\s+)?(.+?)\s+routine$|^(?:delete|remove)\s+(?:the\s+|my\s+)?routine\s+(?:called\s+|named\s+)?(.+)$", re.I)
_SHOW = re.compile(r"^(?:what(?:'s| is)\s+in|what\s+does|show|read|explain)\s+(?:me\s+)?(?:my\s+|the\s+)?(.+?)\s+(?:routine|setup|set up)(?:\s+do)?$", re.I)
# "show my routines" / "list routines" already belong to the daily checklists, so these phrases are different on purpose
_LIST = re.compile(r"^(?:what|which)\s+routines\s+(?:do\s+i\s+have|can\s+you\s+run|can\s+i\s+run|are\s+there)$|^(?:list|show)\s+(?:me\s+)?(?:my\s+)?(?:saved\s+)?(?:routine\s+shortcuts|automations|automation\s+routines|multi-?step\s+routines)$", re.I)


def routines_fast(text):
    """Strict rules. Returns [(hero, tool, args)] or None. A routine is only run when its name exists, so nothing else is hijacked."""
    t = str(text or "").strip().rstrip(".!?")
    if not t:
        return None
    try:
        flows = _load()
    except Exception:
        return None
    if _LIST.match(t):
        return [("CAPTAIN", "flow_list", {})]
    for pat, with_phrase in ((_CREATE, False), (_WHEN, True)):
        m = pat.match(t)
        if m:
            try:
                parse_steps(m.group(2), _CORE)
            except ValueError as e:
                try:   # the first part is a real action but a later part is not: say so. Otherwise it is not ours (e.g. a checklist).
                    parse_step([c for c in _SPLIT.split(m.group(2)) if c.strip(" .,!?")][0], _CORE)
                except (ValueError, IndexError):
                    return None
                return [("SAY", "", {"msg": f"I did not save the routine. {e}."})]
            args = {"name": m.group(1), "steps": m.group(2)}
            if with_phrase:
                args["phrase"] = m.group(1)
            return [("CAPTAIN", "flow_save", args)]
    m = _ADD.match(t)
    if m and find_flow(flows, m.group(2)):
        return [("CAPTAIN", "flow_add_step", {"name": m.group(2), "step": m.group(1)})]
    m = _DELETE.match(t)
    if m:
        which = m.group(1) or m.group(2)
        if find_flow(flows, which):
            return [("CAPTAIN", "flow_delete", {"name": which})]
        return None
    m = _SHOW.match(t)
    if m and find_flow(flows, m.group(1)):
        return [("CAPTAIN", "flow_show", {"name": m.group(1)})]
    low = norm(t)
    low = re.sub(r"^(?:please\s+)+|\s+please$", "", low)
    for name, f in flows.items():   # an exact phrase: "close everything for the night", "study mode"
        if low in {norm(name), norm(name) + " routine", *[norm(p) for p in f.get("phrases", [])]}:
            return [("CAPTAIN", "flow_run", {"name": name})]
    for pat in (_RUN_VERB, _ROUTINE_OF):
        m = pat.match(low)
        if m:
            n = find_flow(flows, m.group(1))
            if n:
                return [("CAPTAIN", "flow_run", {"name": n})]
    return None


# ------------------------------------------------------------------ registration
S = {"type": "string"}
SPEC = {
    "flow_run": ("Run a saved ROUTINE: one phrase that runs several steps (open apps, set volume, start a timer, close windows). "
                 "name = the routine name, e.g. 'study setup' or 'goodnight'. Not the daily checklist routines.", {"name": S}, ["name"]),
    "flow_save": ("Create or replace a ROUTINE from plain words. name = routine name. steps = plain steps separated by commas, e.g. "
                  "'open chrome, volume 30, 25 minute timer'. phrase = an optional extra phrase that should start it.", {"name": S, "steps": S, "phrase": S}, ["name", "steps"]),
    "flow_list": ("List all saved routines and what each one does.", {}, []),
    "flow_show": ("Show the steps of one saved routine.", {"name": S}, ["name"]),
    "flow_delete": ("Delete a saved routine.", {"name": S}, ["name"]),
    "flow_add_step": ("Add one more step (plain words) to the end of a saved routine.", {"name": S, "step": S}, ["name", "step"]),
    "close_everything": ("Politely ask every ordinary open window to close (like the X button). Windows with unsaved work ask to save and stay open. "
                         "Never closes the desktop, the terminal or AVENGERS.", {}, []),
}
HEROES = {"CAPTAIN": ["flow_run", "flow_save", "flow_list", "flow_show", "flow_delete", "flow_add_step"], "HULK": ["close_everything"]}
ORDER = ("flow_run", "flow_save", "flow_list", "flow_show", "flow_delete", "flow_add_step", "close_everything")


_CORE = None   # set by install(); only used to know which app names exist


def install(core):
    global _CORE
    _CORE = core
    funcs = dict(zip(ORDER, make_tools(core)))
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for hero, names in HEROES.items():
        for n in names:
            if hero in core.SPECIALISTS and n not in core.SPECIALISTS[hero]["tools"]:
                core.SPECIALISTS[hero]["tools"].append(n)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= {"flow_run", "flow_save", "flow_list", "flow_show", "flow_delete", "flow_add_step", "close_everything"}
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["routines"] = list(SPEC)
        core.BRAIN_KEYWORDS["routines"] = r"\b(routines?|setup|set up|good ?night|close everything|scene)\b"
