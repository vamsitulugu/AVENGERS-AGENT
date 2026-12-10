"""Rule-based (no model) commands for the study and reminder tools.

The small local model kept guessing here: it invented a reminder time, ran reminder_add for "list reminders", and said
"Great job, next card" without calling any tool. These strict rules run first, so the model is not asked at all.
Returns [(label, tool, args)] like core.fast_command, or [("SAY", "", {"msg": ...})] to answer without any tool.
"""
import datetime
import re

_TIME = r"(?:\d{1,2}[:.]\d{2}\s*(?:[ap]\.?m\.?)?|\d{1,2}\s*[ap]\.?m\.?)"
_FILE = r"(.+?\.(?:pdf|docx|txt|md))"
_DAILY = r"(?:every\s*day|daily)"


def _clean(s):
    s = s.strip().strip("<>\"' ").strip()
    return re.sub(r"\s+(\.(?:pdf|docx|txt|md))$", r"\1", s, flags=re.I)


_LAST = {"tool": None, "path": None, "part": 1, "deck": ""}   # the document the user is working through


def _deck_of(path):
    stem = re.sub(r"\.(?:pdf|docx|txt|md)$", "", str(path).strip(), flags=re.I).replace("\\", "/").split("/")[-1]
    return stem.strip()[:40].strip().lower()


def _doc_call(tool, path, part):
    path = _clean(path)
    args = {"path": path, "part": str(part)}
    if tool == "doc_flashcards":
        args["deck"] = _deck_of(path)   # the quiz that follows asks for this deck, not an older card from "general"
    _LAST.update(tool=tool, path=path, part=int(part), deck=_deck_of(path))
    return ("CAPTAIN", tool, args)


def _say(msg):
    return [("SAY", "", {"msg": msg})]


def _relative(n, unit, now):
    mins = int(n) * (60 if unit.lower().startswith(("h")) else 1)
    return (now + datetime.timedelta(minutes=mins)).strftime("%H:%M")


def parse_reminder(text, now=None):
    """'remind me to X at 7pm' / 'in 2 minutes' / 'every day at 6:30am'. -> (what, time, repeat), None, or an error string."""
    now = now or datetime.datetime.now()
    t = text.strip(" .,!?")
    if not re.match(r"^(?:set\s+(?:a\s+)?reminder|remind\s+me|reminder)\b", t, re.I) and not re.match(rf"^{_DAILY}\s+at\b", t, re.I):
        return None
    if "<" in t or ">" in t:
        return "Replace the <...> part with a real time, for example: remind me to drink water at 7pm, or in 2 minutes."
    pats = [
        (rf"^remind\s+me\s+(?:to\s+)?(.+?)\s+{_DAILY}\s+at\s+({_TIME})$", "daily"),
        (rf"^remind\s+me\s+(?:to\s+)?(.+?)\s+at\s+({_TIME})\s+{_DAILY}$", "daily"),
        (rf"^remind\s+me\s+(?:to\s+)?(.+?)\s+at\s+({_TIME})$", "once"),
        (rf"^remind\s+me\s+(?:at\s+)({_TIME})\s+(?:to\s+)(.+)$", "once-swapped"),
        (rf"^{_DAILY}\s+at\s+({_TIME})\s*,?\s*remind\s+me\s+(?:to\s+)?(.+)$", "daily-swapped"),
        (r"^remind\s+me\s+(?:to\s+)?(.+?)\s+in\s+(\d{1,3})\s*(min(?:ute)?s?|hours?|hrs?)$", "relative"),
        (r"^remind\s+me\s+in\s+(\d{1,3})\s*(min(?:ute)?s?|hours?|hrs?)\s+(?:to\s+)(.+)$", "relative-swapped"),
    ]
    for pat, kind in pats:
        m = re.match(pat, t, re.I)
        if not m:
            continue
        g = m.groups()
        if kind == "relative":
            return g[0].strip(), _relative(g[1], g[2], now), "once"
        if kind == "relative-swapped":
            return g[2].strip(), _relative(g[0], g[1], now), "once"
        if kind.endswith("swapped"):
            what, when = g[1], g[0]
        else:
            what, when = g[0], g[1]
        return what.strip(), re.sub(r"\s+", "", when), ("daily" if kind.startswith("daily") else "once")
    return ("I could not find a time in that. Say it like: remind me to drink water at 7pm, "
            "remind me to stretch in 10 minutes, or remind me to revise every day at 6:30am.")


def _one(text):
    t = re.sub(r"\s+", " ", text.strip(" .,!?"))
    low = t.lower()
    r = parse_reminder(t)
    if isinstance(r, str):
        return ("SAY", "", {"msg": r})
    if r:
        return ("CAPTAIN", "reminder_add", {"text": r[0], "time": r[1], "repeat": r[2]})
    t = re.sub(r"[<>]", "", t)   # file names typed as <name.pdf>
    low = t.lower()
    if re.match(r"^(?:list|show|what are|what's)(?:\s+me)?(?:\s+all)?(?:\s+(?:my|the))?\s*reminders?(?:\s+list)?$", low):
        return ("CAPTAIN", "reminder_list", {})
    m = re.match(r"^(?:remove|delete|cancel)\s+(?:reminder|alarm)\s+(?:number\s+)?#?(\d+)$", low)
    if m:
        return ("CAPTAIN", "reminder_remove", {"reminder_id": m.group(1)})
    m = re.match(r"^(?:quiz me|test me|start (?:a |the )?quiz|flash ?card quiz|next (?:flash ?)?card|ask me (?:a|the next) (?:question|card))"
                 r"(?:\s+now)?(?:\s+(?:on|from)\s+(?:the\s+)?(.+?)(?:\s+deck)?)?$", low)
    if m:
        return ("CAPTAIN", "flashcard_next", {"deck": (m.group(1) or "").strip()})
    if re.match(r"^(?:flash ?card stats|how many flash ?cards(?: do i have)?|show (?:my )?flash ?cards?)$", low):
        return ("CAPTAIN", "flashcard_stats", {})
    m = re.match(r"^(?:delete|remove)\s+(?:flash ?card|card)\s+#?(\d+)$", low)
    if m:
        return ("CAPTAIN", "flashcard_delete", {"card_id": m.group(1)})
    m = re.match(r"^(?:delete|remove)\s+(?:the\s+)?(?:flash ?card\s+)?deck\s+(.+)$", low)
    if m:
        return ("CAPTAIN", "flashcard_delete", {"deck": m.group(1).strip(" '\"")})
    m = re.match(r"^add\s+(?:a\s+)?flash ?card\s*[:,-]?\s*(.+?)\s*,\s*(.+)$", t, re.I)
    if m and m.group(1).strip() and m.group(2).strip():
        return ("CAPTAIN", "flashcard_add", {"question": m.group(1).strip(), "answer": m.group(2).strip(), "deck": "general"})
    # answering the card that is on screen
    verdict = lambda w: "yes" if w in ("right", "correct", "yes") else "no"
    m = re.match(r"^(?:i\s+)?(?:got|had|answered)\s+(?:it|that|this|the card)\s+(right|wrong|correct|incorrect)$", low) \
        or re.match(r"^(?:i was|my answer was|that was|it was|i am|i'm)\s+(right|wrong|correct|incorrect)$", low) \
        or re.match(r"^(?:the )?answer was\s+(right|wrong|correct|incorrect)(?:\s+for card\s+#?\d+)?$", low)
    if m:
        w = m.group(1)
        cid = re.search(r"card\s+#?(\d+)", low)
        return ("CAPTAIN", "flashcard_answer", {"correct": "yes" if w in ("right", "correct") else "no",
                                                "card_id": cid.group(1) if cid else ""})
    m = re.match(r"^flash ?card answer\s+#?(\d+)\s+(yes|no|right|wrong|correct|incorrect)$", low)
    if m:
        return ("CAPTAIN", "flashcard_answer", {"correct": "yes" if verdict(m.group(2)) == "yes" else "no", "card_id": m.group(1)})
    m = re.match(rf"^summari[sz]e\s+(?:the\s+)?(?:file\s+)?{_FILE}(?:\s+part\s+(\d+))?$", t, re.I)
    if m:
        return _doc_call("doc_summary", m.group(1), m.group(2) or 1)
    m = re.match(rf"^(?:make|create|generate)\s+(?:some\s+)?flash ?cards?\s+(?:from|of|for|using)\s+(?:the\s+)?(?:file\s+)?{_FILE}(?:\s+part\s+(\d+))?$", t, re.I)
    if m:
        return _doc_call("doc_flashcards", m.group(1), m.group(2) or 1)
    m = re.match(r"^(?:next part|part\s+(\d+)|go to part\s+(\d+))$", low)
    if m:
        if not _LAST["tool"]:
            return ("SAY", "", {"msg": "Which file? Say: make flashcards from <file name> first, then part 2."})
        n = int(m.group(1) or m.group(2) or _LAST["part"] + 1)
        return _doc_call(_LAST["tool"], _LAST["path"], n)
    m = re.match(rf"^read\s+(?:the\s+)?(?:file\s+)?{_FILE}(?:\s+part\s+(\d+))?$", t, re.I)
    if m:
        return ("CAPTAIN", "read_document", {"path": _clean(m.group(1)), "part": m.group(2) or "1"})
    from .fast_daily import daily_one   # Phase 7: routines, lists, water, sleep, medicine, briefing
    d = daily_one(t, low)
    return d[0] if d else None


def study_fast(text):
    t = text.strip()
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    if len(lines) > 1:   # several pasted lines = several commands, run in order; any line we do not understand -> ask the model
        out = []
        for line in lines:
            r = study_fast(line)
            if not r or r[0][0] == "SAY":
                return r if (r and not out) else None
            out += r
        return out
    # "make flashcards from x.pdf and quiz me" -> two steps, run one after the other
    m = re.match(r"^(.*?\S)\s*,?\s*(?:and\s+then|and|then)\s+(quiz me(?:\s+now)?)\s*[.!]?$", t, re.I)
    if m:
        first, second = _one(m.group(1)), _one(m.group(2))
        if first and second and first[0] != "SAY":
            if first[1] == "doc_flashcards":
                second = ("CAPTAIN", "flashcard_next", {"deck": first[2]["deck"]})
            return [first, second]
    one = _one(t)
    return [one] if one else None
