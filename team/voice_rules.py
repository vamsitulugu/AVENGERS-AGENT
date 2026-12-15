"""Phase 8: spoken alarms, and deleting a file/folder only after a clear yes (always to the Recycle Bin)."""
import os, re, time
from pathlib import Path

ON_ASK = None    # the window sets these to open / close its pop-up
ON_DONE = None
ON_SLEEP = None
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
    bases = [home] + sorted(home.glob("OneDrive*"))
    out = [base / n for base in bases for n in ("Desktop", "Documents", "Downloads")] + _windows_folders()
    return list(dict.fromkeys(p for p in out if p.is_dir()))


def _windows_folders():
    """Where Windows itself says Desktop / Documents / Downloads are (they may be moved into OneDrive)."""
    if os.name != "nt":
        return []
    out = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            for value in ("Desktop", "Personal", "{374DE290-123F-4565-9164-39C4925E467B}"):
                try:
                    out.append(Path(os.path.expandvars(winreg.QueryValueEx(key, value)[0])))
                except OSError:
                    pass
    except OSError:
        pass
    return out


def _is_link(p):
    """Symlink or junction. OneDrive's own cloud markers are NOT links and must stay findable."""
    return p.is_symlink() or getattr(os.lstat(p), "st_reparse_tag", 0) == 0xA0000003


def _norm(s):
    words = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
    s = re.sub(r"\b(" + "|".join(words) + r")\b", lambda m: str(words.index(m.group(1))), s.lower())
    return re.sub(r"[\s_\-.]+", "", s)


def find(name, kind="", where=""):
    """Exact name (ignoring case, spaces, _ - .) up to two levels inside Desktop/Documents/Downloads."""
    want, hits, top = _norm(name), [], roots()
    here = Path(__file__).resolve()
    for root in top:
        if where and root.name.lower() != where:
            continue
        for p in list(root.glob("*")) + list(root.glob("*/*")):
            if p.name.startswith(".") or _is_link(p) or p in top or p in here.parents:
                continue
            if (kind == "folder" and not p.is_dir()) or (kind == "file" and not p.is_file()):
                continue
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


def _ask_delete(name, kind, where=""):
    global PENDING
    hits = find(name, kind, where)
    if not hits:
        return f"I found nothing called {name}. I looked in: " + "; ".join(str(r) for r in roots())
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
    # "hey kid, can you please delete ..." (a misheard name before the verb). Only harmless filler words may be skipped.
    t = re.sub(r"^(?:(?:hey|kid|hulk|iron|man|spider|peter|captain|avengers|boss|ok|okay|please|can|could|would|will|you)\b[\s,]*)+(?=(?:delete|remove)\b)",
               "", t, flags=re.I)
    low = re.sub(r"[,.!?]", "", t.lower()).strip()
    if PENDING and time.time() - PENDING["time"] < EXPIRY:
        if (re.fullmatch(r"(?:yes|yeah)(?: boss)?(?: (?:you can|you may|please|go ahead and))* (?:remove|delete)"
                         r"(?: (?:it|that|this|the))?(?: (?:folder|file))?", low)
                or re.fullmatch(r"(?:(?:yes|yeah|yep|ok|okay|sure|please|boss) ?)*(?:go ahead|do it|do that|proceed|approve|remove|delete)?(?: (?:it|that|this|now|please|boss))*", low) and low
                or re.fullmatch(r"(?:remove|delete) (?:it|that|this)(?: (?:please|now|boss))?", low)):
            return "SAY", decide(PENDING["id"], True)
        if re.match(r"(?:no|cancel|don'?t|do not|keep it|stop)\b", low):
            return "SAY", decide(PENDING["id"], False)
        if not re.match(r"(?:delete|remove)\b", low):   # a new delete request replaces the old one below
            return "SAY", "I am still waiting, boss. Say: yes, remove it. Or say no."
    if ALARM and time.time() - ALARM[3] < EXPIRY:
        m = re.fullmatch(r"(?:in the )?(morning|evening|night|am|pm|a m|p m)", low)
        if m:
            what, hour, repeat, _ = ALARM
            ALARM = None
            return "ALARM", (what, hour + ("am" if m.group(1) in ("morning", "am", "a m") else "pm"), repeat)
    if low in ("are you there", "please respond", "can you hear me", "are you listening"):
        return "SAY", "Yes boss, I am here. What can we do for you?"
    if re.fullmatch(r"(?:(?:captain|hulk|iron man|team|avengers) )?(?:you can go(?: now)?|that is all|dismissed|go to rest)", low):
        if ON_SLEEP:
            ON_SLEEP()
        return "SAY", "Okay boss. Call me when you need me."
    a = _alarm_request(t)
    if a:
        what, hour, suffix, repeat = a
        if suffix or int(hour.split(":")[0]) > 12:
            return "ALARM", (what, hour + (suffix or ""), repeat)
        ALARM = (what, hour, repeat, time.time())
        return "SAY", f"Boss, {hour} in the morning or evening?"
    # "delete the folder test1 on my desktop" / "test one in desktop. please delete that"
    where = ""
    m = re.match(r"^(.+?)\s+(?:in|on)\s+(?:my\s+|the\s+)?(desktop|documents|downloads)\b[\s.,]*(?:please\s+)?(?:delete|remove)\s+(?:it|that|this)$", t, re.I)
    if m:
        return "SAY", _ask_delete(m.group(1).strip(), "", m.group(2).lower())
    m = re.search(r"\s+(?:in|on|from)\s+(?:my\s+|the\s+)?(desktop|documents|downloads)(?:\s+folder)?$", t, re.I)
    if m:
        where, t = m.group(1).lower(), t[:m.start()]
    t = re.sub(r"\b(folder|file)\s+(?:(?:which|that)(?:\s+is|'s)?\s+)?(?:named|called|with the name)(?:\s+(?:with|as))?(?:\s+the)?(?=\s)", r"\1", t, flags=re.I)
    m = re.match(r"^(?:delete|remove)\s+(?:the\s+|that\s+|this\s+|my\s+|a\s+)?(folder|file)(?:\s+(.+))?$", t, re.I)
    if m:
        if not m.group(2):
            return "SAY", f"Which {m.group(1).lower()}, boss? Say: delete the {m.group(1).lower()} and its name."
        return "SAY", _ask_delete(m.group(2).strip(), m.group(1).lower(), where)
    m = re.match(r"^(?:delete|remove)\s+(?:the\s+|my\s+)?(.+?)\s+(folder|file)$", t, re.I)
    if m and m.group(1).lower() not in ("that", "this"):
        return "SAY", _ask_delete(m.group(1).strip(), m.group(2).lower(), where)
    # never let the model guess paths for a delete it was not clearly told
    if (re.search(r"\b(delete|remove)\b", low) and (where or re.search(r"\b(folder|file|desktop|documents|downloads|that)\b", low))
            and not re.search(r"\b(task|reminder|list|flash ?card|card|deck|routine|medicine|note|memory)s?\b", low)):
        return "SAY", "I removed nothing, boss. Say: delete the folder, then its name."
    return None
