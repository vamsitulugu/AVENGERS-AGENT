"""Planner for the agents: ask what is planned, add to it or remove from it. Same files as the lab Planner."""
import datetime as dt
import re
import time as _time

from . import lab_window as lab
from . import planner
from .power_words import close_intent, wake_intent
from .study_tools import parse_clock

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
DATE = (r"(?:\b(?:on|for|this|next)\s+)?\b(today|tonight|tomorrow|" + "|".join(DAYS) + r"|\d{4}-\d\d-\d\d|"
        r"\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MON.replace("(", "(?:") + r"|" + _MON.replace("(", "(?:") + r"\s+\d{1,2}(?:st|nd|rd|th)?)\b")
TIME = r"(?:\bat\s+)?\b(\d{1,2}(?:[:.]\d\d)?\s*[ap]\.?m\b\.?|\d{1,2}[:.]\d\d\b)|\bat\s+(\d{1,2})\b"
WHERE = r"(?:planner|calendar|calender|time\s?table|schedule)"


def find_date(text):
    """'tomorrow', 'monday', '20 dec', 'dec 20', '2026-12-20' -> date (today when nothing is said)."""
    today, t = dt.date.today(), str(text or "").lower()
    m = re.search(DATE, t)
    w = m.group(1) if m else "today"
    if w in ("today", "tonight"):
        return today
    if w == "tomorrow":
        return today + dt.timedelta(days=1)
    if w in DAYS:
        return today + dt.timedelta(days=(DAYS.index(w) - today.weekday()) % 7)
    if re.match(r"\d{4}-", w):
        return dt.date.fromisoformat(w)
    day, mon = int(re.search(r"\d+", w).group()), MONTHS.index(re.search("|".join(MONTHS), w).group()) + 1
    d = dt.date(today.year, mon, day)
    return d if d >= today else d.replace(year=today.year + 1)


def make(core):
    def data():
        return planner.handle(core.DATA_DIR, {"op": "get"})

    def planner_show(when: str = "today") -> str:
        d, when = data(), str(when or "today").lower()
        if when in ("all", "week"):
            days = [dt.date.today() + dt.timedelta(days=n) for n in range(7)]
        else:
            days = [find_date(when)]
        out = []
        for day in days:
            rows = [(r["time"], "reminder", r["text"]) for r in d["reminders"]
                    if r.get("date") == day.isoformat() or (r.get("repeat") == "daily" and day >= dt.date.today())]
            rows += [(r["time"], "event", r["text"]) for r in d["events"] if r["date"] == day.isoformat()]
            rows += [(r["time"], "class", r["text"]) for r in d["classes"] if r["day"] == day.weekday()]
            if rows:
                out.append(day.strftime("%A %d %B") + ": " + "; ".join(f"{t} {x} ({k})" for t, k, x in sorted(rows)))
        head = "\n".join(out) or ("Nothing in your planner " + ("this week." if len(days) > 1 else "on " + days[0].strftime("%A %d %B") + "."))
        if d["routines"] and dt.date.today() in days:
            head += "\n" + "\n".join(f"{n} routine: {len([s for s in steps if s in d['log'].get(n, [])])} of {len(steps)} done today"
                                     for n, steps in d["routines"].items())
        return head

    def planner_add(kind: str, title: str, time: str, date: str = "today", repeat: str = "once") -> str:
        key = {"reminder": "reminders", "event": "events", "class": "classes"}.get(str(kind).lower().strip(), "events")
        hm = parse_clock(time)
        if not hm:
            return "ERROR: what time? Say it like 5pm or 17:00."
        try:
            day = find_date(date)
            planner.handle(core.DATA_DIR, {"op": key, "text": title, "time": hm, "date": day.isoformat(), "day": day.weekday(), "repeat": repeat})
        except ValueError as e:
            return f"ERROR: {e}"
        if key == "reminders" and "reminder_add" in core.TOOLS:
            core.TOOLS["reminder_add"][0].start()
        when = "every " + day.strftime("%A") if key == "classes" else "every day" if repeat == "daily" else "on " + day.strftime("%A %d %B")
        return f"Added to your planner: {title} ({key[:-2] if key == 'classes' else key[:-1]}) {when} at {hm}."

    def planner_remove(title: str) -> str:
        d, want = data(), str(title).strip().lower()
        found = [(k, r) for k in ("reminders", "events", "classes") for r in d[k] if want and want in r["text"].lower()]
        exact = [x for x in found if x[1]["text"].lower() == want]
        found = exact or found
        if len(found) != 1:
            return f"ERROR: nothing called '{title}' in your planner." if not found else \
                "More than one matches: " + ", ".join(f"{r['text']} at {r['time']}" for _, r in found) + ". Delete it in the Planner screen."
        planner.handle(core.DATA_DIR, {"op": "delete", "kind": found[0][0], "id": found[0][1]["id"]})
        return f"Removed '{found[0][1]['text']}' from your planner."

    return planner_show, planner_add, planner_remove


SCREENS = {"planner": "Today", "planners": "Today", "calendar": "Calendar", "calender": "Calendar", "reminders": "Reminders",
           "routine": "Routine", "routines": "Routine", "timetable": "Timetable", "time table": "Timetable",
           "home": "Home", "chat": "Home", "lab": "Home", "agents": "Agents", "commands": "Commands", "tasks": "Tasks",
           "history": "History", "memory": "Memory", "settings": "Settings"}
# these names also mean something on the PC (Windows Settings...), so they need "tab", "panel", "screen" or "page"
NEEDS_TAB = {"reminders", "home", "chat", "lab", "agents", "commands", "tasks", "history", "memory", "settings"}


def screen_fast(low):
    """'open planner', 'close the calendar', 'show settings tab', 'back to lab' -> a screen inside AVENGERS."""
    if re.match(r"^(?:go )?back to (?:the )?(?:lab|home|chat)$", low):
        return [("CAPTAIN", "lab_screen", {"screen": "Home", "action": "open"})]
    m = re.match(r"^(open|show|go to|switch to|close|hide|exit) (?:the |my |avengers )?(" + "|".join(SCREENS) +
                 r")( (?:tab|panel|screen|page|window))?$", low)
    if not m or (m.group(2) in NEEDS_TAB and not m.group(3)):
        return None
    action = "close" if m.group(1) in ("close", "hide", "exit") else "open"
    if m.group(1) == "show" and m.group(2) not in ("planner", "planners") and not m.group(3):
        return None   # "show my timetable" is a question, answered in words
    return [("CAPTAIN", "lab_screen", {"screen": SCREENS[m.group(2)], "action": action})]


_SELF = r"(?:your(?:self| tab| window| screen| lab)?|(?:the |my )?(?:avengers(?: lab| app| tab| window| screen)?|lab(?: tab| window| screen)?))"


def window_fast(low):
    """'maximize your tab', 'make the lab big', 'minimize avengers'. Other programs keep the old behaviour."""
    low = re.sub(r"^(?:i said |please )+", "", low)
    for action, rx in (("maximize", rf"(?:maximi[sz]e|enlarge|full ?screen) {_SELF}|make (?:it|{_SELF}) (?:big|bigger|full|full ?screen|large)|(?:go )?full ?screen"),
                       ("minimize", rf"minimi[sz]e {_SELF}|hide yourself"),
                       ("restore", rf"(?:restore|shrink) {_SELF}|make (?:it|{_SELF}) (?:small|smaller)")):
        if re.fullmatch(rx, low):
            return [("CAPTAIN", "lab_window", {"action": action})]
    return None


def planner_fast(text):
    """Strict rules for planner sentences. None = not about the planner, so everything else works as before."""
    t = re.sub(r"\s+", " ", text.strip(" .,!?"))
    low = t.lower().replace("’", "'")
    if low == "wake up" or wake_intent(low):
        return [("SAY", "", {"msg": "I am awake, boss. What do you need?"})]
    if close_intent(low):
        return [("CAPTAIN", "close_avengers", {})]
    screen = window_fast(low) or screen_fast(low)
    if screen:
        return screen
    call = lambda name, **a: [("CAPTAIN", name, a)]
    date = re.search(DATE, low)
    day = date.group(1) if date else ""
    bare = re.sub(r"\s+", " ", re.sub(DATE, "", low)).strip()
    if re.match(r"^(?:(?:show|open|check|read|tell)(?: me)? (?:my |the )?(?:planner|calendar|calender|time ?table|schedule|events|classes|plans?)|"
                r"(?:what(?:'s| is| are)?|do i have)(?: there)?(?: in| on)? ?(?:my )?(?:planner|calendar|calender|time ?table|schedule|events?|classes|plans?)|"
                r"what do i have(?: planned)?|do i have (?:anything|any (?:events?|classes|plans))(?: planned)?|"
                r"what (?:events|classes) do i have|(?:my )?(?:planner|schedule|time ?table))(?: for| on)?(?: this week)?$", bare):
        return call("planner_show", when="week" if "week" in low else day or "today")
    m = re.match(r"^(?:remove|delete|cancel) (?:(?:the |my )?(?:event|class) (.+)|(.+?) from (?:my |the )?" + WHERE + ")$", low)
    if m:
        return call("planner_remove", title=m.group(1) or m.group(2))
    remind = low.startswith("remind me") and day not in ("", "today", "tonight", "tomorrow")
    add = re.match(r"^(?:add|put|create|save|schedule|set)\b", low) and re.search(r"\b(?:" + WHERE + r"|event|class|meeting)\b", low)
    if not (add or remind):
        return None
    tm = re.search(TIME, low)
    if not tm:
        return [("SAY", "", {"msg": "What time? Say the whole thing, like: add event project review on 20 December at 5pm."})]
    kind = "reminder" if "remind" in low else "class" if re.search(r"\bclass\b|time ?table", low) else "event"
    title = re.sub(TIME, " ", t, flags=re.I)
    title = re.sub(DATE, " ", title, flags=re.I)
    title = re.sub(r"\b(?:to|in|into|on) (?:my |the )?" + WHERE + r"\b|\b(?:every ?day|daily|every)\b", " ", title, flags=re.I)
    title = re.sub(r"^\s*(?:remind me(?: to)?|(?:add|put|create|save|schedule|set)(?: (?:a|an|the|new))?(?: (?:event|reminder))?)\b", "", title, flags=re.I)
    title = re.sub(r"\s+", " ", title).strip(" ,:-")
    title = re.sub(r"^(?:called|named|to|for) | (?:at|on|for)$", "", title, flags=re.I) or kind.title()
    return call("planner_add", kind=kind, title=title, time=(tm.group(1) or tm.group(2)).replace(" ", ""), date=day or "today",
                repeat="daily" if re.search(r"every ?day|daily", low) else "once")


def install(core):
    S = {"type": "string"}
    spec = {
        "planner_show": ("Show the user's planner: events, classes, reminders and routines. when = today, tomorrow, a weekday, a date or week.", {"when": S}, []),
        "planner_add": ("Add to the user's planner. kind = event, class or reminder.", {"kind": S, "title": S, "time": S, "date": S, "repeat": S}, ["kind", "title", "time"]),
        "planner_remove": ("Remove one item from the planner by its name.", {"title": S}, ["title"]),
    }
    def lab_screen(screen: str, action: str = "open") -> str:
        core.UI_COMMAND = {"id": _time.time(), "screen": str(screen).title(), "action": str(action).lower()}
        name = "Planner" if screen == "Today" else screen
        return f"{name} {'closed' if action == 'close' else 'opened'}."

    spec["lab_screen"] = ("Open or close a screen inside the AVENGERS app: Today (planner), Calendar, Reminders, Routine, Timetable, Home, "
                          "Agents, Commands, Tasks, History, Memory, Settings. action = open or close.", {"screen": S, "action": S}, ["screen"])
    def close_avengers() -> str:
        if not core.confirm("Close AVENGERS and all its windows?"):
            return "Okay boss, I am staying."
        core.QUIT_APP = True   # the lab server sees this and closes everything
        return "Closing AVENGERS. Goodbye, boss."

    spec["close_avengers"] = ("Close the whole AVENGERS app. Only when the user asks to close or exit AVENGERS. It asks them first.", {}, [])
    def lab_window(action: str = "maximize") -> str:
        if not lab.control(str(action).lower()):
            return "ERROR: I could not find the AVENGERS LAB window."
        return {"maximize": "The lab is full size now.", "minimize": "Lab minimized.", "restore": "Lab restored."}[str(action).lower()]

    spec["lab_window"] = ("Maximize, minimize or restore the AVENGERS app's own window.", {"action": S}, ["action"])
    for fn in (*make(core), lab_screen, close_avengers, lab_window):
        desc, props, req = spec[fn.__name__]
        core.TOOLS[fn.__name__] = (fn, core._tool(fn.__name__, desc, props, req))
    for hero in core.SPECIALISTS.values():
        hero["tools"] += [n for n in spec if n not in hero["tools"]]
    # close_avengers is left out so the model's tool list stays short; the spoken rule above handles it
    core.BRAIN_BASE += [n for n in spec if n not in ("close_avengers", "lab_window") and n not in core.BRAIN_BASE]
    core.DISPLAY_TOOLS |= {"planner_show"}
    core.SELF_EXPLAINING |= set(spec)
    core.ACTION_HINT = re.compile(core.ACTION_HINT.pattern + r"|\b(?:planner|calendar|time ?table|schedule)\b", re.I)
