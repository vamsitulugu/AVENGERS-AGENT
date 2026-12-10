"""Phase 7: everyday life. Routine checklists with streaks, a morning briefing, named lists (shopping, packing...),
and health basics (water, sleep, medicine times). Free and offline; data is small JSON files in ~/avengers_data.
Health tools only keep what the user types. They give no medical advice."""
import datetime
import re

S = {"type": "string"}


def _today():
    return datetime.date.today()


def _norm(s):
    return re.sub(r"\s+", " ", str(s).strip().lower())


def _split_items(text):
    parts = re.split(r"\s*(?:,|;|\band\b|\n)\s*", str(text))
    return [p.strip(" .") for p in parts if p.strip(" .")]


def streak_of(days, today=None):
    """Consecutive days ending today (or yesterday, if today is not done yet)."""
    today = today or _today()
    d = set(days)
    cur = today if today.isoformat() in d else today - datetime.timedelta(days=1)
    n = 0
    while cur.isoformat() in d:
        n += 1
        cur -= datetime.timedelta(days=1)
    return n


def make_routines(core, load, save):
    def _state():
        return load(core, "routines.json", {}), load(core, "routine_log.json", {})

    def _done_today(log, name):
        return set(log.get(_today().isoformat(), {}).get(name, []))

    def _full_days(routines, log, name):
        items = set(routines.get(name, []))
        return [d for d, per in log.items() if items and items <= set(per.get(name, []))]

    def routine_set(routine: str, items: str) -> str:
        name, its = _norm(routine), _split_items(items)
        if not name or not its:
            return "ERROR: give a routine name and its steps, e.g. set morning routine: wake up, exercise, breakfast."
        routines, log = _state()
        routines[name] = its
        save(core, "routines.json", routines)
        return f"Saved {name} routine with {len(its)} steps: " + ", ".join(its) + "."

    def routine_show(routine: str = "") -> str:
        routines, log = _state()
        names = [_norm(routine)] if _norm(routine) else sorted(routines)
        if not routines:
            return "No routines yet. Say: set morning routine: wake up, exercise, breakfast."
        out = []
        for n in names:
            if n not in routines:
                return f"ERROR: no routine called '{n}'."
            done = _done_today(log, n)
            ticks = sum(1 for i in routines[n] if i in done)
            out.append(f"{n.title()} routine today ({ticks}/{len(routines[n])}), streak {streak_of(_full_days(routines, log, n))} day(s):")
            out += [f"  [{'x' if i in done else ' '}] {i}" for i in routines[n]]
        return "\n".join(out)

    def routine_tick(item: str, routine: str = "") -> str:
        want = _norm(item)
        routines, log = _state()
        hits = []
        for n, its in routines.items():
            if _norm(routine) and n != _norm(routine):
                continue
            exact = [i for i in its if _norm(i) == want]
            hits += [(n, i) for i in (exact or [i for i in its if want and (want in _norm(i) or _norm(i) in want)])]
        if not hits:
            return f"ERROR: no routine step matches '{item}'."
        if len({i for _, i in hits}) > 1 and not any(_norm(i) == want for _, i in hits):
            return "ERROR: several steps match: " + ", ".join(sorted({i for _, i in hits})) + ". Be more specific."
        day = log.setdefault(_today().isoformat(), {})
        msgs = []
        for n, i in hits:
            if _norm(i) != _norm(hits[0][1]):
                continue
            day.setdefault(n, [])
            if i not in day[n]:
                day[n].append(i)
            left = [x for x in routines[n] if x not in day[n]]
            msgs.append(f"Ticked '{i}' in {n} routine." + (f" {len(left)} left." if left else f" {n.title()} routine complete, streak {streak_of(_full_days(routines, log, n))} day(s)."))
        save(core, "routine_log.json", log)
        return " ".join(msgs)

    def routine_remove(routine: str) -> str:
        routines, _ = _state()
        n = _norm(routine)
        if n not in routines:
            return f"ERROR: no routine called '{n}'."
        del routines[n]
        save(core, "routines.json", routines)
        return f"Removed {n} routine."
    return routine_set, routine_show, routine_tick, routine_remove


def make_lists(core, load, save):
    def list_add(list_name: str, items: str) -> str:
        n, its = _norm(list_name), _split_items(items)
        if not n or not its:
            return "ERROR: say what to add and which list, e.g. add milk, eggs to shopping list."
        data = load(core, "lists.json", {})
        cur = data.setdefault(n, [])
        added = [i for i in its if _norm(i) not in {_norm(x) for x in cur}]
        cur += added
        save(core, "lists.json", data)
        dup = len(its) - len(added)
        return f"Added {len(added)} to {n} list: " + (", ".join(added) or "nothing new") + f".{f' ({dup} already there.)' if dup else ''} Now {len(cur)} item(s)."

    def list_show(list_name: str = "") -> str:
        data = load(core, "lists.json", {})
        n = _norm(list_name)
        if n:
            if n not in data or not data[n]:
                return f"Your {n} list is empty." if n in data else f"ERROR: no list called '{n}'."
            return f"{n.title()} list ({len(data[n])}):\n" + "\n".join(f"  - {i}" for i in data[n])
        if not data:
            return "No lists yet. Say: add milk, eggs to shopping list."
        return "Your lists: " + ", ".join(f"{k} ({len(v)})" for k, v in sorted(data.items())) + "."

    def list_remove(list_name: str, item: str) -> str:
        data = load(core, "lists.json", {})
        n, want = _norm(list_name), _norm(item)
        if n not in data:
            return f"ERROR: no list called '{n}'."
        keep = [i for i in data[n] if want not in _norm(i)]
        if len(keep) == len(data[n]):
            return f"ERROR: '{item}' is not on the {n} list."
        removed = len(data[n]) - len(keep)
        data[n] = keep
        save(core, "lists.json", data)
        return f"Removed {removed} item(s) matching '{item}' from the {n} list. {len(keep)} left."

    def list_clear(list_name: str) -> str:
        data = load(core, "lists.json", {})
        n = _norm(list_name)
        if n not in data:
            return f"ERROR: no list called '{n}'."
        cnt = len(data.pop(n))
        save(core, "lists.json", data)
        return f"Cleared the {n} list ({cnt} item(s) removed)."
    return list_add, list_show, list_remove, list_clear


def make_health(core, load, save):
    def water_log(glasses: str = "1") -> str:
        try:
            n = int(float(str(glasses).strip() or 1))
        except ValueError:
            return "ERROR: glasses must be a number."
        if not 1 <= n <= 20:
            return "ERROR: glasses must be between 1 and 20."
        data = load(core, "water.json", {"goal": 8, "days": {}})
        day = _today().isoformat()
        data["days"][day] = data["days"].get(day, 0) + n
        save(core, "water.json", data)
        return f"Logged {n} glass(es). Water today: {data['days'][day]} of {data.get('goal', 8)} glasses."

    def water_today() -> str:
        data = load(core, "water.json", {"goal": 8, "days": {}})
        got = data["days"].get(_today().isoformat(), 0)
        goal = data.get("goal", 8)
        return f"Water today: {got} of {goal} glasses." + (" Goal reached." if got >= goal else f" {goal - got} to go.")

    def water_goal(glasses: str) -> str:
        try:
            g = int(float(str(glasses)))
        except ValueError:
            return "ERROR: goal must be a number."
        if not 1 <= g <= 30:
            return "ERROR: goal must be between 1 and 30 glasses."
        data = load(core, "water.json", {"goal": 8, "days": {}})
        data["goal"] = g
        save(core, "water.json", data)
        return f"Daily water goal set to {g} glasses."

    def sleep_log(hours: str) -> str:
        try:
            h = float(str(hours).strip())
        except ValueError:
            return "ERROR: hours must be a number like 7 or 6.5."
        if not 0 < h <= 24:
            return "ERROR: hours must be between 0 and 24."
        data = load(core, "sleep.json", {})
        data[_today().isoformat()] = h
        save(core, "sleep.json", data)
        return f"Logged {h:g} hours of sleep for today."

    def sleep_summary() -> str:
        data = load(core, "sleep.json", {})
        recent = sorted(data.items())[-7:]
        if not recent:
            return "No sleep logged yet. Say: I slept 7 hours."
        avg = sum(v for _, v in recent) / len(recent)
        return f"Sleep, last {len(recent)} night(s), average {avg:.1f} h:\n" + "\n".join(f"  {d}: {v:g} h" for d, v in recent)

    def med_add(name: str, time: str) -> str:
        n = _norm(name)
        if not n:
            return "ERROR: what is the medicine called?"
        rem = core.TOOLS["reminder_add"][0](text=f"take {n}", time=time, repeat="daily")
        if rem.startswith("ERROR"):
            return rem
        rid = re.search(r"#(\d+)", rem)
        data = load(core, "meds.json", {"meds": {}, "taken": {}})
        hm = re.search(r"at (\d\d:\d\d)", rem)
        data["meds"][n] = {"time": hm.group(1) if hm else str(time), "reminder": int(rid.group(1)) if rid else None}
        save(core, "meds.json", data)
        return f"Added medicine '{n}' at {data['meds'][n]['time']} every day, with a daily reminder."

    def med_taken(name: str) -> str:
        n = _norm(name)
        data = load(core, "meds.json", {"meds": {}, "taken": {}})
        hit = [m for m in data["meds"] if n and (n == m or n in m)]
        if len(hit) != 1:
            return (f"ERROR: no medicine called '{name}'. Add it first: add medicine {name} at 8am." if not hit
                    else "ERROR: several medicines match: " + ", ".join(hit) + ".")
        day = data["taken"].setdefault(_today().isoformat(), [])
        if hit[0] not in day:
            day.append(hit[0])
        save(core, "meds.json", data)
        return f"Marked '{hit[0]}' as taken today."

    def med_today() -> str:
        data = load(core, "meds.json", {"meds": {}, "taken": {}})
        if not data["meds"]:
            return "No medicines yet. Say: add medicine vitamin D at 8am."
        took = set(data["taken"].get(_today().isoformat(), []))
        return "Medicines today:\n" + "\n".join(f"  [{'x' if m in took else ' '}] {m} at {v['time']}" for m, v in sorted(data["meds"].items(), key=lambda kv: kv[1]["time"]))

    def med_remove(name: str) -> str:
        n = _norm(name)
        data = load(core, "meds.json", {"meds": {}, "taken": {}})
        if n not in data["meds"]:
            return f"ERROR: no medicine called '{n}'."
        rid = data["meds"].pop(n).get("reminder")
        save(core, "meds.json", data)
        if rid:
            try:
                core.TOOLS["reminder_remove"][0](reminder_id=str(rid))
            except Exception:
                pass
        return f"Removed medicine '{n}' and its reminder."
    return water_log, water_today, water_goal, sleep_log, sleep_summary, med_add, med_taken, med_today, med_remove


def make_briefing(core, load, save):
    def _call(name, **kw):
        try:
            return core.TOOLS[name][0](**kw).strip()
        except Exception:
            return ""

    def daily_briefing() -> str:
        t = _today()
        out = [f"Briefing for {t:%A %d %B %Y}"]
        tasks = [l for l in _call("list_tasks").splitlines() if l.startswith("#")]
        out.append(f"Tasks open: {len(tasks)}" + ("" if not tasks else "\n" + "\n".join("  " + l for l in tasks[:5]) + (f"\n  ... {len(tasks) - 5} more" if len(tasks) > 5 else "")))
        rem = [l for l in _call("reminder_list").splitlines() if l.startswith("#")]
        out.append("Reminders: " + ("none" if not rem else "\n" + "\n".join("  " + l for l in rem[:5])))
        ex = _call("exam_list")
        out.append("Exams and deadlines: " + ("none" if not ex or ex.startswith("No ") else "\n" + "\n".join("  " + l for l in ex.splitlines()[:4])))
        fc = _call("flashcard_stats")
        out.append("Flashcards: " + (fc.splitlines()[0] if fc else "none"))
        sp = _call("expense_summary", period="today")
        out.append("Spending today: " + ("nothing logged" if not sp or sp.startswith("No ") else sp.splitlines()[0]))
        routines, log = load(core, "routines.json", {}), load(core, "routine_log.json", {})
        if routines:
            per = log.get(t.isoformat(), {})
            out.append("Routines: " + "; ".join(f"{n} {sum(1 for i in its if i in per.get(n, []))}/{len(its)}" for n, its in sorted(routines.items())))
        w = load(core, "water.json", {"goal": 8, "days": {}})
        out.append(f"Water: {w['days'].get(t.isoformat(), 0)} of {w.get('goal', 8)} glasses")
        sl = load(core, "sleep.json", {})
        if sl:
            last = sorted(sl.items())[-1]
            out.append(f"Last sleep logged: {last[1]:g} h on {last[0]}")
        meds = load(core, "meds.json", {"meds": {}, "taken": {}})
        if meds["meds"]:
            took = set(meds["taken"].get(t.isoformat(), []))
            out.append("Medicines: " + ", ".join(f"{m} {'taken' if m in took else 'due ' + v['time']}" for m, v in sorted(meds["meds"].items())))
        return "\n".join(out)
    return (daily_briefing,)


SPEC = {
    "routine_set": ("Create or replace a routine (e.g. morning, night) with comma separated steps.", {"routine": S, "items": S}, ["routine", "items"]),
    "routine_show": ("Show a routine (or all) with today's ticks and streak.", {"routine": S}, []),
    "routine_tick": ("Tick off one routine step as done today.", {"item": S, "routine": S}, ["item"]),
    "routine_remove": ("Delete a routine by name.", {"routine": S}, ["routine"]),
    "list_add": ("Add comma separated items to a named list such as shopping or packing.", {"list_name": S, "items": S}, ["list_name", "items"]),
    "list_show": ("Show one named list, or all list names when list_name is empty.", {"list_name": S}, []),
    "list_remove": ("Remove an item from a named list.", {"list_name": S, "item": S}, ["list_name", "item"]),
    "list_clear": ("Delete a whole named list.", {"list_name": S}, ["list_name"]),
    "water_log": ("Log glasses of water drunk today (default 1).", {"glasses": S}, []),
    "water_today": ("How much water was drunk today versus the goal.", {}, []),
    "water_goal": ("Set the daily water goal in glasses.", {"glasses": S}, ["glasses"]),
    "sleep_log": ("Log hours slept last night.", {"hours": S}, ["hours"]),
    "sleep_summary": ("Show the last 7 nights of sleep and the average.", {}, []),
    "med_add": ("Add a medicine the user named, at a clock time every day, with a reminder. Never suggest medicines or doses.", {"name": S, "time": S}, ["name", "time"]),
    "med_taken": ("Mark a medicine as taken today.", {"name": S}, ["name"]),
    "med_today": ("Show today's medicines and which are taken.", {}, []),
    "med_remove": ("Remove a medicine and its reminder.", {"name": S}, ["name"]),
    "daily_briefing": ("One summary of today: tasks, reminders, exams, flashcards, spending, routines, water, sleep, medicines.", {}, []),
}
DISPLAY = {"routine_show", "list_show", "sleep_summary", "med_today", "daily_briefing", "water_today"}
ROUTE_RULES = [
    ("CAPTAIN", r"\b(routine|shopping list|packing list|grocery list|my lists?|drank water|water (?:goal|today)|i slept|sleep (?:log|summary)|medicines?|briefing|brief me)\b"),
]


def install(core, load, save):
    funcs = {}
    for fn in (*make_routines(core, load, save), *make_lists(core, load, save), *make_health(core, load, save), *make_briefing(core, load, save)):
        funcs[fn.__name__] = fn
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
        if name not in core.SPECIALISTS["CAPTAIN"]["tools"]:
            core.SPECIALISTS["CAPTAIN"]["tools"].append(name)
    core.DISPLAY_TOOLS |= DISPLAY
    core.SELF_EXPLAINING |= set(SPEC)
    core.ACTION_HINT = re.compile(core.ACTION_HINT.pattern + r"|\b(?:routine|shopping list|packing list|grocery list|water|slept|medicines?|briefing)\b", re.I)
    for i, rule in enumerate(ROUTE_RULES):
        core.ROUTE_RULES.insert(1 + i, rule)
    core.SPECIALISTS["CAPTAIN"]["role"] += (" For daily life use routine_*, list_*, water_*, sleep_*, med_* and daily_briefing. "
                                           "Never give medical advice, doses or diagnoses; only record what the user says.")
