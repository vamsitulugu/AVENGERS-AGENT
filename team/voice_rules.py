"""Phase 8: spoken alarms, and deleting a file/folder only after a clear yes (always to the Recycle Bin)."""
import os, re, time
from pathlib import Path

ON_ASK = None    # the window sets these to open / close its pop-up
ON_DONE = None
PENDING = None   # {"id", "path", "time"}: one delete waiting for yes/no
ALARM = None     # (text, hour, repeat, time): waiting for "morning" or "evening"
EXPIRY = 60

_POLITE = re.compile(r"^(?:(?:hey|ok|okay|please|can you|could you|would you|will you|boss)\b[\s,]*)+", re.I)


def _clean(text):
    return _POLITE.sub("", text.strip()).strip(" .,!?")


def waiting():
    now = time.time()
    return bool((PENDING and now - PENDING["time"] < EXPIRY) or (ALARM and now - ALARM[3] < EXPIRY))


# ---------------------------------------------------------------- delete
def roots():
    home = Path.home()
    out = [base / n for base in (home, home / "OneDrive") for n in ("Desktop", "Documents", "Downloads")]
    return [p for p in out if p.is_dir()]


def _norm(s):
    return re.sub(r"[\s_\-.]+", "", s.lower())


def find(name, kind=""):
    """Exact name (ignoring case, spaces, _ - .) up to two levels inside Desktop/Documents/Downloads."""
    want, hits, top = _norm(name), [], roots()
    here = Path(__file__).resolve()
    for root in top:
        for p in list(root.glob("*")) + list(root.glob("*/*")):
            if p.name.startswith(".") or p.is_symlink() or p in top or p in here.parents:
                continue
            if (kind == "folder" and not p.is_dir()) or (kind == "file" and not p.is_file()):
                continue
            if os.path.realpath(p) != os.path.abspath(p) and os.name == "nt":
                continue   # junction or link
            if _norm(p.name) == want or (p.is_file() and _norm(p.stem) == want):
                hits.append(p)
    return hits


def recycle(path):
    if os.name != "nt":
        raise RuntimeError("The Recycle Bin is only supported on Windows.")
    import ctypes
    from ctypes import wintypes

    class Op(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                    ("fFlags", ctypes.c_ushort), ("aborted", wintypes.BOOL), ("maps", ctypes.c_void_p), ("title", ctypes.c_void_p)]
    buf = ctypes.create_unicode_buffer(str(path) + "\0")
    # allow undo | no extra confirm | silent | warn before anything would be erased for good
    op = Op(None, 3, ctypes.cast(buf, ctypes.c_void_p), None, 0x40 | 0x10 | 0x04 | 0x4000, False, None, None)
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) or op.aborted or os.path.exists(path):
        raise RuntimeError("Windows did not move it to the Recycle Bin.")


def _stopped():
    try:
        from computer_service import client
        return bool(client.state().get("stopped"))
    except Exception:
        return True   # service unreachable: refuse


def decide(pid, yes):
    """Used by both the voice answer and the pop-up buttons. Returns what happened."""
    global PENDING
    p = PENDING
    if not p or p["id"] != pid:
        return "That request is no longer waiting."
    PENDING = None
    if ON_DONE:
        ON_DONE()
    if not yes:
        return "Okay boss, I kept it."
    if time.time() - p["time"] > EXPIRY:
        return "That took too long, so I kept it. Ask me again."
    if _stopped():
        return "Emergency stop is on or the computer service is off, so nothing was removed."
    try:
        recycle(p["path"])
    except Exception as e:
        return f"I could not remove it: {e}"
    return f"Done boss. {p['path'].name} is in the Recycle Bin."


def _ask_delete(name, kind):
    global PENDING
    hits = find(name, kind)
    if not hits:
        return f"I found nothing called {name} in Desktop, Documents or Downloads."
    if len(hits) > 1:
        return "I found more than one, so I removed nothing: " + "; ".join(str(h) for h in hits[:5])
    PENDING = {"id": str(time.time()), "path": hits[0], "time": time.time()}
    if ON_ASK:
        ON_ASK(dict(PENDING))
    what = "folder" if hits[0].is_dir() else "file"
    return f"Boss, is it okay to remove the {what} {hits[0].name}?"


# ---------------------------------------------------------------- alarms
def _alarm_request(t):
    low = t.lower().replace("a.m", "am").replace("p.m", "pm")
    low = re.sub(r"\s*o'?\s*clock", "", low)
    if not re.search(r"\b(alarm|timing|wake me)\b", low):
        return None
    m = re.search(r"\b(?:at|for)\s+(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|in the morning|in the evening|at night)?(?![\w:])", low)
    if not m:
        return None
    head = re.match(r"^(?:add|set|put|schedule|create|wake me)\b(.*)$", low[:m.start()].strip())
    if not head:
        return None
    what = re.sub(r"\b(a|an|the|my|me|for|up|alarm|timing|time|and|set)\b", " ", head.group(1))
    what = " ".join(what.split()) or "alarm"
    hour = m.group(1) + (":" + m.group(2) if m.group(2) else "")
    suffix = {"in the morning": "am", "in the evening": "pm", "at night": "pm"}.get(m.group(3), m.group(3))
    repeat = "daily" if re.search(r"\b(every ?day|daily)\b", low) else "once"
    return what, hour, suffix, repeat


def handle(text):
    """None = not ours. ("SAY", message) or ("ALARM", (text, time, repeat))."""
    global ALARM
    t = _clean(text)
    low = re.sub(r"[,.!?]", "", t.lower()).strip()
    if PENDING and time.time() - PENDING["time"] < EXPIRY:
        if re.fullmatch(r"(?:yes|yeah)(?: boss)?(?: (?:you can|please|go ahead and))? (?:remove|delete)(?: (?:it|that|this|the folder|the file))?", low):
            return "SAY", decide(PENDING["id"], True)
        if re.match(r"(?:no|cancel|don'?t|keep it|stop)\b", low):
            return "SAY", decide(PENDING["id"], False)
        if low in ("yes", "yeah", "ok", "okay"):
            return "SAY", "To be sure, say: yes, remove it. Or say no."
        decide(PENDING["id"], False)   # anything else cancels, then runs normally
    if ALARM and time.time() - ALARM[3] < EXPIRY:
        m = re.fullmatch(r"(?:in the )?(morning|evening|night|am|pm|a m|p m)", low)
        if m:
            what, hour, repeat, _ = ALARM
            ALARM = None
            return "ALARM", (what, hour + ("am" if m.group(1) in ("morning", "am", "a m") else "pm"), repeat)
    a = _alarm_request(t)
    if a:
        what, hour, suffix, repeat = a
        if suffix or int(hour.split(":")[0]) > 12:
            return "ALARM", (what, hour + (suffix or ""), repeat)
        ALARM = (what, hour, repeat, time.time())
        return "SAY", f"Boss, {hour} in the morning or evening?"
    m = re.match(r"^(?:delete|remove)\s+(?:the\s+|that\s+|this\s+|my\s+|a\s+)?(folder|file)(?:\s+(?:called|named))?(?:\s+(.+))?$", t, re.I)
    if m:
        if not m.group(2):
            return "SAY", f"Which {m.group(1).lower()}, boss? Say: delete the {m.group(1).lower()} and its name."
        return "SAY", _ask_delete(m.group(2).strip(), m.group(1).lower())
    m = re.match(r"^(?:delete|remove)\s+(?:the\s+|my\s+)?(.+?)\s+(folder|file)$", t, re.I)
    if m and m.group(1).lower() not in ("that", "this"):
        return "SAY", _ask_delete(m.group(1).strip(), m.group(2).lower())
    return None
