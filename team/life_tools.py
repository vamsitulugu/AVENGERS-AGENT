"""Free, offline tools for a student's and a person's everyday life.
All data is stored as small JSON files in ~/avengers_data. Nothing here touches the network or runs commands."""
import ast
import datetime
import json
import math
import operator
import re
import threading

# ------------------------------------------------------------------ storage
def _path(core, name):
    return core.DATA_DIR / name


def _load(core, name, default):
    try:
        return json.loads(_path(core, name).read_text(encoding="utf-8"))
    except Exception:
        return default


def _save(core, name, data):
    core.DATA_DIR.mkdir(parents=True, exist_ok=True)
    _path(core, name).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _today():
    return datetime.date.today()


def _parse_date(text):
    text = str(text).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


# ------------------------------------------------------------------ calculator
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log, "log10": math.log10,
          "abs": abs, "round": round, "factorial": math.factorial, "radians": math.radians, "degrees": math.degrees}
_CONSTS = {"pi": math.pi, "e": math.e}


def _ev(node):
    if isinstance(node, ast.Expression):
        return _ev(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _ev(node.left), _ev(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_ev(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
        return _FUNCS[node.func.id](*[_ev(a) for a in node.args])
    raise ValueError("unsupported expression")


def calc(expression: str) -> str:
    expr = str(expression).replace("^", "**").replace("x", "*") if re.fullmatch(r"[\dxX+\-*/().\s^%]+", str(expression)) else str(expression).replace("^", "**")
    try:
        value = _ev(ast.parse(expr.strip(), mode="eval"))
    except ZeroDivisionError:
        return "ERROR: division by zero."
    except Exception as e:
        return f"ERROR: cannot calculate that ({e}). Use numbers, + - * / ** %, parentheses, sqrt, sin, cos, log, pi."
    if isinstance(value, float):
        value = round(value, 10)
        if value == int(value) and abs(value) < 1e15:
            value = int(value)
    return f"{expression.strip()} = {value}"


# ------------------------------------------------------------------ unit converter
_LEN = {"mm": 0.001, "cm": 0.01, "m": 1, "km": 1000, "in": 0.0254, "ft": 0.3048, "yd": 0.9144, "mi": 1609.344}
_MASS = {"mg": 1e-6, "g": 0.001, "kg": 1, "lb": 0.45359237, "oz": 0.0283495231, "t": 1000}
_VOL = {"ml": 0.001, "l": 1, "tsp": 0.00492892, "tbsp": 0.0147868, "cup": 0.236588, "gal": 3.78541}
_TIME = {"s": 1, "min": 60, "h": 3600, "day": 86400, "week": 604800}
_GROUPS = [_LEN, _MASS, _VOL, _TIME]
_ALIAS = {"meter": "m", "meters": "m", "metre": "m", "metres": "m", "kilometer": "km", "kilometers": "km", "inch": "in",
          "inches": "in", "feet": "ft", "foot": "ft", "mile": "mi", "miles": "mi", "kilogram": "kg", "kilograms": "kg",
          "gram": "g", "grams": "g", "pound": "lb", "pounds": "lb", "lbs": "lb", "ounce": "oz", "liter": "l", "litre": "l",
          "liters": "l", "litres": "l", "hour": "h", "hours": "h", "hr": "h", "minute": "min", "minutes": "min",
          "second": "s", "seconds": "s", "days": "day", "weeks": "week", "centimeter": "cm", "centimeters": "cm",
          "millimeter": "mm", "millimeters": "mm", "gallon": "gal", "gallons": "gal", "cups": "cup"}


def convert_units(value: str, from_unit: str, to_unit: str) -> str:
    try:
        v = float(str(value).replace(",", ""))
    except ValueError:
        return "ERROR: value must be a number."
    a = _ALIAS.get(str(from_unit).strip().lower(), str(from_unit).strip().lower())
    b = _ALIAS.get(str(to_unit).strip().lower(), str(to_unit).strip().lower())
    temps = {"c", "f", "k"}
    if a in temps and b in temps:
        c = v if a == "c" else (v - 32) * 5 / 9 if a == "f" else v - 273.15
        out = c if b == "c" else c * 9 / 5 + 32 if b == "f" else c + 273.15
        return f"{v:g} {a.upper()} = {round(out, 4):g} {b.upper()}"
    for g in _GROUPS:
        if a in g and b in g:
            return f"{v:g} {a} = {round(v * g[a] / g[b], 6):g} {b}"
    return f"ERROR: cannot convert {from_unit} to {to_unit}. Supported: length, mass, volume, time, temperature (C, F, K)."


# ------------------------------------------------------------------ flashcards (Leitner boxes)
_BOX_DAYS = {1: 1, 2: 2, 3: 4, 4: 8, 5: 16}


def make_flashcards(core):
    last = {"id": None}

    def flashcard_add(question: str, answer: str, deck: str = "general") -> str:
        q, a = str(question).strip(), str(answer).strip()
        if not q or not a:
            return "ERROR: both question and answer are needed."
        cards = _load(core, "flashcards.json", [])
        cid = max([c["id"] for c in cards], default=0) + 1
        cards.append({"id": cid, "deck": str(deck).strip().lower() or "general", "q": q, "a": a, "box": 1,
                      "due": _today().isoformat()})
        _save(core, "flashcards.json", cards)
        return f"Added flashcard #{cid} to deck '{str(deck).strip().lower() or 'general'}'."

    def flashcard_next(deck: str = "") -> str:
        cards = _load(core, "flashcards.json", [])
        due = [c for c in cards if c["due"] <= _today().isoformat() and (not deck or c["deck"] == str(deck).strip().lower())]
        if not due:
            return "No flashcards due right now."
        c = sorted(due, key=lambda x: (x["box"], x["id"]))[0]
        last["id"] = c["id"]
        return f"Question: {c['q']}\n(card #{c['id']}, deck {c['deck']}, box {c['box']}, {len(due)} due. Tell me if you got it right or wrong.)"

    def flashcard_answer(correct: str, card_id: str = "") -> str:
        try:
            cid = int(str(card_id).lstrip("#")) if str(card_id).strip() else last["id"]
            if cid is None:
                return "ERROR: no card is waiting. Ask me to quiz you first."
        except ValueError:
            return "ERROR: card_id must be a number."
        cards = _load(core, "flashcards.json", [])
        for c in cards:
            if c["id"] == cid:
                ok = str(correct).strip().lower() in ("true", "yes", "y", "1", "correct")
                c["box"] = min(5, c["box"] + 1) if ok else 1
                c["due"] = (_today() + datetime.timedelta(days=_BOX_DAYS[c["box"]])).isoformat()
                _save(core, "flashcards.json", cards)
                return f"{'Correct' if ok else 'Wrong'}. The answer was: {c['a']}\nNext review on {c['due']} (box {c['box']})."
        return f"ERROR: no flashcard #{cid}."

    def flashcard_stats() -> str:
        cards = _load(core, "flashcards.json", [])
        if not cards:
            return "No flashcards yet."
        due = sum(1 for c in cards if c["due"] <= _today().isoformat())
        decks = {}
        for c in cards:
            decks[c["deck"]] = decks.get(c["deck"], 0) + 1
        return f"{len(cards)} cards, {due} due today. Decks: " + ", ".join(f"{k} ({v})" for k, v in sorted(decks.items()))
    return flashcard_add, flashcard_next, flashcard_answer, flashcard_stats


# ------------------------------------------------------------------ exams / deadlines and grades
def make_exams(core):
    def exam_add(subject: str, date: str, topics: str = "") -> str:
        d = _parse_date(date)
        if not d:
            return "ERROR: date not understood. Use YYYY-MM-DD, e.g. 2026-12-20."
        exams = _load(core, "exams.json", [])
        exams.append({"subject": str(subject).strip(), "date": d.isoformat(), "topics": str(topics).strip()})
        _save(core, "exams.json", exams)
        return f"Saved: {str(subject).strip()} on {d.isoformat()} ({(d - _today()).days} days away)."

    def exam_list() -> str:
        exams = sorted(_load(core, "exams.json", []), key=lambda e: e["date"])
        exams = [e for e in exams if e["date"] >= _today().isoformat()]
        if not exams:
            return "No upcoming exams or deadlines."
        return "\n".join(f"{e['subject']}: {e['date']} ({(datetime.date.fromisoformat(e['date']) - _today()).days} days)"
                         + (f" - {e['topics']}" if e["topics"] else "") for e in exams)

    def study_plan(subject: str, hours_per_day: str = "2") -> str:
        """Day-by-day split of the time left before the nearest matching exam. Pure arithmetic, no model."""
        exams = [e for e in _load(core, "exams.json", []) if str(subject).strip().lower() in e["subject"].lower()
                 and e["date"] >= _today().isoformat()]
        if not exams:
            return f"ERROR: no upcoming exam found for '{subject}'. Add it with exam_add first."
        e = sorted(exams, key=lambda x: x["date"])[0]
        try:
            hpd = float(hours_per_day)
        except ValueError:
            return "ERROR: hours_per_day must be a number."
        days = (datetime.date.fromisoformat(e["date"]) - _today()).days
        if days <= 0:
            return f"{e['subject']} is today. Do a light revision and rest."
        topics = [t.strip() for t in re.split(r"[,;]", e["topics"]) if t.strip()] or ["all topics"]
        learn_days = max(1, days - max(1, days // 4))
        lines = [f"Plan for {e['subject']} ({days} days, {hpd:g} h/day = {days * hpd:g} h total):"]
        for i in range(learn_days):
            lines.append(f"Day {i + 1}: learn {topics[i * len(topics) // learn_days]}")
        for i in range(learn_days, days):
            lines.append(f"Day {i + 1}: revise + practice questions" + (" + rest early" if i == days - 1 else ""))
        return "\n".join(lines[:40])

    def grade_calc(scores: str, target: str = "") -> str:
        """scores like 'quiz 80 20, midterm 70 30'  (name score weight%). Optional target final percentage."""
        rows, wsum, total = [], 0.0, 0.0
        for part in str(scores).split(","):
            m = re.match(r"\s*(.+?)\s+(-?\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s*%?\s*$", part)
            if not m:
                return "ERROR: use 'name score weight' separated by commas, e.g. quiz 80 20, midterm 70 30."
            name, sc, w = m.group(1), float(m.group(2)), float(m.group(3))
            rows.append(name); wsum += w; total += sc * w
        if wsum <= 0 or wsum > 100.0001:
            return f"ERROR: weights add up to {wsum:g}%. They must be between 0 and 100."
        cur = total / wsum
        out = f"Current weighted average: {cur:.2f}% (over {wsum:g}% of the grade)."
        if str(target).strip():
            try:
                t = float(target)
            except ValueError:
                return "ERROR: target must be a number."
            left = 100 - wsum
            if left <= 0:
                out += " All weights are used, nothing left to improve."
            else:
                need = (t * 100 - total) / left
                out += f" To finish on {t:g}% you need {need:.1f}% on the remaining {left:g}%." + (" (Not reachable.)" if need > 100 else "")
        return out
    return exam_add, exam_list, study_plan, grade_calc


# ------------------------------------------------------------------ money and habits and journal
def make_life(core):
    def expense_add(amount: str, category: str = "other", note: str = "") -> str:
        try:
            amt = float(str(amount).replace(",", "").replace("₹", "").replace("$", ""))
        except ValueError:
            return "ERROR: amount must be a number."
        if amt <= 0:
            return "ERROR: amount must be above zero."
        rows = _load(core, "expenses.json", [])
        rows.append({"date": _today().isoformat(), "amount": amt, "category": str(category).strip().lower() or "other", "note": str(note).strip()})
        _save(core, "expenses.json", rows)
        return f"Logged {amt:g} under '{str(category).strip().lower() or 'other'}'."

    def expense_summary(period: str = "month") -> str:
        rows = _load(core, "expenses.json", [])
        today = _today()
        p = str(period).strip().lower()
        if p == "today":
            keep = [r for r in rows if r["date"] == today.isoformat()]
        elif p == "week":
            keep = [r for r in rows if r["date"] >= (today - datetime.timedelta(days=6)).isoformat()]
        else:
            keep = [r for r in rows if r["date"][:7] == today.isoformat()[:7]]
        if not keep:
            return f"No expenses logged for {p or 'this month'}."
        cats = {}
        for r in keep:
            cats[r["category"]] = cats.get(r["category"], 0) + r["amount"]
        lines = [f"Total ({p}): {sum(cats.values()):g}"] + [f"  {k}: {v:g}" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])]
        return "\n".join(lines)

    def habit_log(habit: str) -> str:
        name = str(habit).strip().lower()
        if not name:
            return "ERROR: habit name needed."
        data = _load(core, "habits.json", {})
        days = set(data.get(name, []))
        days.add(_today().isoformat())
        data[name] = sorted(days)
        _save(core, "habits.json", data)
        return f"Logged '{name}' for today. Streak: {_streak(days)} day(s)."

    def habit_status() -> str:
        data = _load(core, "habits.json", {})
        if not data:
            return "No habits logged yet."
        t = _today().isoformat()
        return "\n".join(f"{h}: streak {_streak(set(d))}, {'done' if t in d else 'not done'} today" for h, d in sorted(data.items()))

    def journal_add(text: str) -> str:
        if not str(text).strip():
            return "ERROR: nothing to write."
        with open(core.DATA_DIR / "journal.md", "a", encoding="utf-8") as f:
            f.write(f"\n## {datetime.datetime.now():%Y-%m-%d %H:%M}\n{str(text).strip()}\n")
        return "Journal entry saved."

    return expense_add, expense_summary, habit_log, habit_status, journal_add


def _streak(days):
    d, n = _today(), 0
    if d.isoformat() not in days:
        d -= datetime.timedelta(days=1)
    while d.isoformat() in days:
        n += 1
        d -= datetime.timedelta(days=1)
    return n


# ------------------------------------------------------------------ focus timer (non-blocking)
def make_timer(core):
    timers = []

    def focus_timer(minutes: str = "25", label: str = "Focus session") -> str:
        try:
            m = float(minutes)
        except ValueError:
            return "ERROR: minutes must be a number."
        if not 0.1 <= m <= 240:
            return "ERROR: choose between 0.1 and 240 minutes."

        def ring():
            try:
                core.notify("AVENGERS timer", f"{label}: time is up ({m:g} min).")
                core.say("CHAT", f"{label} is finished.") if getattr(core, "VOICE_ON", False) else None
            except Exception:
                pass
        t = threading.Timer(m * 60, ring)
        t.daemon = True
        t.start()
        timers.append(t)
        return f"Timer started: {label}, {m:g} minutes. I will notify you when it ends."
    return (focus_timer,)


# ------------------------------------------------------------------ registration
S = {"type": "string"}
SPEC = {
    "calc": ("Calculate a maths expression the user asked for (+ - * / ** %, brackets, sqrt, sin, cos, log, pi). Use it ONLY when the user wants a calculation, never to log, count or summarise something else.", {"expression": S}, ["expression"]),
    "convert_units": ("Convert length, mass, volume, time or temperature between units.", {"value": S, "from_unit": S, "to_unit": S}, ["value", "from_unit", "to_unit"]),
    "flashcard_add": ("Add a study flashcard (question and answer) to a deck.", {"question": S, "answer": S, "deck": S}, ["question", "answer"]),
    "flashcard_next": ("Show the next flashcard that is due for review. Optional deck.", {"deck": S}, []),
    "flashcard_answer": ("Record whether the user got the CURRENT flashcard right (correct = yes or no); card_id is optional. Schedules the next review.", {"correct": S, "card_id": S}, ["correct"]),
    "flashcard_stats": ("Show how many flashcards exist and how many are due.", {}, []),
    "exam_add": ("Save an exam or deadline: subject, date (YYYY-MM-DD) and optional comma-separated topics.", {"subject": S, "date": S, "topics": S}, ["subject", "date"]),
    "exam_list": ("List upcoming exams and deadlines with days left.", {}, []),
    "study_plan": ("Build a day-by-day study plan for a saved exam. hours_per_day defaults to 2.", {"subject": S, "hours_per_day": S}, ["subject"]),
    "grade_calc": ("Weighted grade calculator. scores = 'name score weight, ...' e.g. 'quiz 80 20, midterm 70 30'. Optional target percentage.", {"scores": S, "target": S}, ["scores"]),
    "expense_add": ("Log money spent: amount, category (food, travel, books...), optional note.", {"amount": S, "category": S, "note": S}, ["amount"]),
    "expense_summary": ("Summarise spending by category for today, week or month.", {"period": S}, []),
    "habit_log": ("Mark a habit (e.g. exercise, reading, water) as done today and show the streak.", {"habit": S}, ["habit"]),
    "habit_status": ("Show all habits with their streaks.", {}, []),
    "journal_add": ("Save a private journal entry.", {"text": S}, ["text"]),
    "focus_timer": ("Start a background timer (study or break) that sends a desktop notification when it ends. Default 25 minutes.", {"minutes": S, "label": S}, []),
}
HEROES = {  # who gets what (added on top of what they already have)
    "CAPTAIN": ["flashcard_add", "flashcard_next", "flashcard_answer", "flashcard_stats", "exam_add", "exam_list", "study_plan",
                "grade_calc", "expense_add", "expense_summary", "habit_log", "habit_status", "journal_add", "calc"],
    "SPIDER_MAN": ["focus_timer", "calc", "convert_units"],
    "IRON_MAN": ["calc", "convert_units"],
    "HULK": ["calc"],
    "BLACK_WIDOW": ["calc"],
}
DISPLAY = {"flashcard_next", "flashcard_stats", "exam_list", "study_plan", "grade_calc", "expense_summary", "habit_status", "calc", "convert_units"}
ROUTE_RULES = [  # inserted before the generic rules so study / life requests reach Captain
    ("CAPTAIN", r"\b(flash ?cards?|quiz me|exam|deadline|study plan|revision|syllabus|gpa|grade|habit|streak|journal|expenses?|budget|spent)\b"),
    ("SPIDER_MAN", r"\b(timer|pomodoro|focus session|stopwatch)\b"),
    ("SPIDER_MAN", r"\b(convert|how many)\b.*\b(km|kg|lb|miles?|cm|inch(es)?|feet|celsius|fahrenheit|litres?|liters?)\b"),
    ("SPIDER_MAN", r"^\s*(calculate|calc|what is|what's)\s+[\d(][\d\s+\-*/().^%]*$"),
]


def install(core):
    funcs = {}
    for maker in (make_flashcards, make_exams, make_life, make_timer):
        for fn in maker(core):
            funcs[fn.__name__] = fn
    funcs["calc"], funcs["convert_units"] = calc, convert_units
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for hero, names in HEROES.items():
        for n in names:
            if hero in core.SPECIALISTS and n not in core.SPECIALISTS[hero]["tools"]:
                core.SPECIALISTS[hero]["tools"].append(n)
    core.DISPLAY_TOOLS |= DISPLAY
    # the tool's own sentence is the reply (the model never rewrites it, so it cannot invent numbers)
    from . import study_tools
    study_tools.install(core, _load, _save, funcs["flashcard_add"])
    from . import daily_tools
    daily_tools.install(core, _load, _save)
    core.SELF_EXPLAINING |= {"flashcard_add", "flashcard_answer", "exam_add", "expense_add", "habit_log", "journal_add",
                             "focus_timer", "flashcard_stats", "calc", "convert_units"}
    for i, rule in enumerate(ROUTE_RULES):
        core.ROUTE_RULES.insert(1 + i, rule)
    # Captain's description now covers the whole life, not only tasks
    core.SPECIALISTS["CAPTAIN"]["role"] += (" You are also the study and life coach: flashcards, exams, study plans, grades, "
                                           "spending, habits and journal. Do exactly what was asked and nothing else: log spending with expense_add, quiz with flashcard_next, "
                                           "and never invent amounts or calculations.")
